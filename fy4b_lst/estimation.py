"""Frozen forward-only FY-4B C13/C14 brightness-temperature estimation.

No future observation is used in the filtering recursion. The target is C13 surface-leaving radiance-equivalent
brightness temperature, not thermodynamic ice or air temperature.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .radiance import to_bt, to_radiance


@dataclass(frozen=True)
class ObservationModel:
    sigma0_k: float = 1.0
    rho: float = 0.5
    temperature_step_k: float = 0.25
    cloud_weight_step: float = 0.025
    good_cloud_sigma_k: float = 3.0
    other_cloud_sigma_k: float = 5.0
    # Preserves the old production branch if a non-restored CLM=2 row has CTP.
    # There are no updated rows of this kind in the two manuscript source curves.
    probable_clear_cloud_sigma_k: float = 10.0

    def __post_init__(self):
        if self.sigma0_k <= 0 or abs(self.rho) >= 1:
            raise ValueError("sigma0 must be positive and abs(rho)<1")
        if self.temperature_step_k <= 0 or not 0 < self.cloud_weight_step <= 1:
            raise ValueError("Invalid numerical grid step")


def boolean(values):
    tokens = values.fillna("").astype(str).str.lower()
    mapping = {"true": True, "1": True, "1.0": True, "false": False, "0": False, "0.0": False, "": False}
    if not tokens.isin(mapping).all():
        raise ValueError("Invalid boolean value")
    return tokens.map(mapping).astype(bool)


def prepare(data):
    data = data.copy()
    data["obs_mid_utc"] = pd.to_datetime(data.obs_mid_utc, utc=True, format="mixed")
    if "year" not in data:
        data["year"] = data.obs_mid_utc.dt.year
    if data.duplicated(["pixel_id", "year", "obs_mid_utc"]).any():
        raise ValueError("Duplicate FY pixel/time rows")
    return data.sort_values(["pixel_id", "year", "obs_mid_utc"]).reset_index(drop=True)


def background_design(data, pixels):
    t = pd.to_datetime(data.obs_mid_utc, utc=True, format="mixed")
    hour = (
        t.dt.hour.to_numpy()
        + t.dt.minute.to_numpy() / 60
        + t.dt.second.to_numpy() / 3600
        + data.longitude.to_numpy() / 15
    ) % 24
    theta = 2 * np.pi * hour / 24
    columns = [
        np.ones(len(data)),
        data.skin_temperature_k.to_numpy() - 273.15,
        np.sin(theta),
        np.cos(theta),
        np.sin(2 * theta),
        np.cos(2 * theta),
    ]
    columns += [data.pixel_id.eq(pixel).to_numpy(float) for pixel in pixels[1:]]
    return np.column_stack(columns)


def add_background(data, parameters):
    data = data.copy()
    bg = parameters["background"]
    unknown = set(data.pixel_id) - set(bg["pixels"])
    if unknown:
        raise ValueError(f"Untrained pixels: {sorted(unknown)}")
    data["background_mean_k"] = background_design(data, bg["pixels"]) @ np.asarray(bg["coefficients"])
    data["background_initial_sigma_k"] = float(bg["initial_prior_sigma_k"])
    return data


def _ridge(x, y):
    penalty = np.eye(x.shape[1])
    penalty[0, 0] = 0
    penalty[1:6, 1:6] *= 0.1
    return np.linalg.solve(x.T @ x + penalty, x.T @ y)


def fit_parameters(data, luts, training_years, timezone):
    """Fit strict-clear background, AR(1) dynamics and C13/C14 spectrum.

    Training-year selection is explicit. Strict-clear reference BT must already
    have been calculated from the same radiance LUT and atmospheric terms.
    """
    data = prepare(data)
    train = data.loc[
        data.year.isin(training_years)
        & data.preliminary_evidence.eq("A_strict_clear")
        & data.direct_surface_leaving_equivalent_bt_k.between(180, 340)
        & data.skin_temperature_k.notna()
    ].copy()
    if len(train) < 30:
        raise ValueError("At least 30 strict-clear calibration records are required")
    train["local_date"] = train.obs_mid_utc.dt.tz_convert(timezone).dt.strftime("%Y-%m-%d")
    pixels = sorted(data.pixel_id.unique())
    if set(pixels) - set(train.pixel_id):
        raise ValueError("Every target pixel must have strict-clear training records")
    if train.local_date.nunique() < 2:
        raise ValueError("Day-held-out calibration needs at least two local dates")
    x = background_design(train, pixels)
    y = train.direct_surface_leaving_equivalent_bt_k.to_numpy()
    cv = np.full(len(train), np.nan)
    for date in sorted(train.local_date.unique()):
        held = train.local_date.eq(date).to_numpy()
        cv[held] = x[held] @ _ridge(x[~held], y[~held])
    residual_cv = y - cv
    rmse = float(np.sqrt(np.mean(residual_cv**2)))
    robust = float(1.4826 * np.median(np.abs(residual_cv - np.median(residual_cv))))
    beta = _ridge(x, y)
    bg = dict(
        pixels=pixels,
        coefficients=beta.tolist(),
        training_rows=len(train),
        training_years=list(training_years),
        pixel_count=len(pixels),
        initial_prior_sigma_k=max(rmse, robust, 1),
        leave_one_local_day_out_rmse_k=rmse,
        leave_one_local_day_out_mae_k=float(np.mean(np.abs(residual_cv))),
        leave_one_local_day_out_bias_k=float(np.mean(residual_cv)),
        robust_cv_sigma_k=robust,
    )
    train["residual_k"] = y - x @ beta
    pairs = []
    for _, group in train.groupby("pixel_id", sort=True):
        group = group.sort_values("obs_mid_utc")
        prev = group.shift(1)
        dt = (group.obs_mid_utc - prev.obs_mid_utc).dt.total_seconds() / 900
        valid = group.local_date.eq(prev.local_date) & dt.between(0.75, 24.25) & prev.residual_k.notna()
        pairs.extend(
            (float(old), float(new), max(1, int(round(step))))
            for old, new, step in zip(
                prev.loc[valid, "residual_k"], group.loc[valid, "residual_k"], dt[valid]
            )
        )
    if len(pairs) < 20:
        raise ValueError("Too few within-day strict-clear pairs for AR(1) fitting")
    arr = np.asarray(pairs)
    r0, r1, steps = arr[:, 0], arr[:, 1], arr[:, 2].astype(int)
    best = None
    for phi in np.linspace(0, 0.995, 996):
        accum = (1 - phi ** (2 * steps)) / max(1 - phi**2, 1e-12)
        innovation = r1 - phi**steps * r0
        q = max(float(np.mean(innovation**2 / accum)), 0.04)
        nll = float(np.sum(np.log(q * accum) + innovation**2 / (q * accum)))
        if best is None or nll < best[0]:
            best = (nll, float(phi), q)
    _, phi, q = best
    dynamics = dict(
        phi_per_15min=phi,
        process_variance_k2_per_15min=q,
        process_sigma_k_per_15min=float(np.sqrt(q)),
        pair_count=len(pairs),
    )
    rad14 = (
        train.c14_toa_rad.to_numpy()
        if "c14_toa_rad" in train
        else to_radiance(train.c14_toa_bt_k, 14, luts)
    )
    surface14 = to_bt((rad14 - train.c14_up_rad.to_numpy()) / train.c14_tau.to_numpy(), 14, luts)
    valid = np.isfinite(surface14) & (surface14 >= 180) & (surface14 <= 340)
    train = train.loc[valid]
    if len(train) < 10:
        raise ValueError("Too few clear-sky spectral calibration records")
    sx = np.column_stack(
        [
            np.ones(len(train)),
            train.direct_surface_leaving_equivalent_bt_k.to_numpy() - 270,
            *[train.pixel_id.eq(pixel).to_numpy(float) for pixel in pixels[1:]],
        ]
    )
    penalty = np.eye(sx.shape[1]) * 5
    penalty[:2, :2] = 0
    sb = np.linalg.solve(sx.T @ sx + penalty, sx.T @ surface14[valid])
    spec = dict(
        intercept=float(sb[0]),
        slope=float(sb[1]),
        pixel_offsets={p: 0.0 if i == 0 else float(sb[i + 1]) for i, p in enumerate(pixels)},
        residual_sigma_k=max(float(np.sqrt(np.mean((surface14[valid] - sx @ sb) ** 2))), 0.5),
        training_rows=len(train),
        pixel_count=len(pixels),
    )
    return dict(training_years=list(training_years), background=bg, dynamics=dynamics, spectrum=spec)


def transition(mean, variance, old_background, new_background, steps, dynamics):
    phi = float(dynamics["phi_per_15min"])
    q = float(dynamics["process_variance_k2_per_15min"])
    if not 0 <= phi < 1 or q <= 0:
        raise ValueError("Expected stationary AR(1): 0<=phi<1, q>0")
    k = max(int(steps), 1)
    accum = (1 - phi ** (2 * k)) / max(1 - phi**2, 1e-12) if phi < 0.999999 else float(k)
    return (
        float(new_background + phi**k * (mean - old_background)),
        float(max(phi ** (2 * k) * variance + q * accum, 0.04)),
    )


def _prediction(mean, variance, category, reason):
    sigma = float(np.sqrt(max(variance, 0.04)))
    return dict(
        q05_k=mean - 1.6448536269514722 * sigma,
        q50_k=mean,
        q95_k=mean + 1.6448536269514722 * sigma,
        post_mean_k=mean,
        post_sd_k=sigma,
        post_variance_k2=variance,
        category=category,
        route_action=reason,
        n_channels=0,
        gain=0.0,
        e_mean=np.nan,
        e_q05=np.nan,
        e_q50=np.nan,
        e_q95=np.nan,
    )


def update(row, mean, variance, luts, spectrum, settings=ObservationModel(), hide=False):
    evidence = str(row.preliminary_evidence)
    category = (
        "strict_clear"
        if evidence == "A_strict_clear"
        else "probable_clear"
        if evidence == "U_probable_clear"
        else "cloud_candidate"
        if evidence.startswith("B_candidate") and row.cloud_pressure_from_product
        else "background_only"
    )
    if hide or category == "background_only":
        return _prediction(mean, variance, category, "hidden_observation" if hide else "dynamic_only")
    if not np.isfinite([row.c13_toa_bt_k, row.c14_toa_bt_k]).all():
        return _prediction(mean, variance, category, "dynamic_missing_dual_channel")
    clear = category == "strict_clear" or (category == "probable_clear" and bool(row.cbm24))
    if not np.isfinite([row.c13_tau, row.c14_tau, row.c13_up_rad, row.c14_up_rad]).all() or not (
        0 < row.c13_tau <= 1 and 0 < row.c14_tau <= 1
    ):
        return _prediction(mean, variance, category, "dynamic_invalid_clear_rt")
    if not clear:
        ps = float(getattr(row, "surface_pressure_hpa", 1100.001))
        valid = (
            np.isfinite(row.cloud_top_pressure_hpa)
            and 50 <= row.cloud_top_pressure_hpa <= 1100
            and row.cloud_top_pressure_hpa < ps - 1e-3
            and row.cloud_pressure_from_product
            and np.isfinite([row.c13_cloud_rad, row.c14_cloud_rad]).all()
        )
        if not valid:
            return _prediction(mean, variance, category, "dynamic_missing_cloud_input")
    sigma = float(np.sqrt(max(variance, 0.04)))
    t = np.arange(
        max(180, mean - 6 * sigma),
        min(340, mean + 6 * sigma) + settings.temperature_step_k / 2,
        settings.temperature_step_k,
    )
    if len(t) < 3:
        return _prediction(mean, variance, category, "dynamic_numerical_fallback")
    e = (
        np.array([0.0])
        if clear
        else np.arange(0, 1 + settings.cloud_weight_step / 2, settings.cloud_weight_step)
    )
    ew = np.ones(len(e)) / len(e)
    t13, r13 = luts[13]
    t14, r14 = luts[14]
    s14 = (
        spectrum["intercept"]
        + spectrum["slope"] * (t - 270)
        + spectrum["pixel_offsets"].get(row.pixel_id, 0)
    )
    c13 = row.c13_up_rad + row.c13_tau * np.interp(t, t13, r13)
    c14 = row.c14_up_rad + row.c14_tau * np.interp(s14, t14, r14)
    if clear:
        pred13, pred14 = c13[:, None], c14[:, None]
        cloud_sigma = 0.0
    else:
        pred13 = (1 - e[None, :]) * c13[:, None] + e[None, :] * row.c13_cloud_rad
        pred14 = (1 - e[None, :]) * c14[:, None] + e[None, :] * row.c14_cloud_rad
        cloud_sigma = (
            settings.probable_clear_cloud_sigma_k
            if category == "probable_clear"
            else settings.good_cloud_sigma_k
            if evidence == "B_candidate_good_cloud_QA"
            else settings.other_cloud_sigma_k
        )
    delta13 = row.c13_toa_bt_k - np.interp(pred13, r13, t13, left=np.nan, right=np.nan)
    delta14 = row.c14_toa_bt_k - np.interp(pred14, r14, t14, left=np.nan, right=np.nan)
    s13 = np.sqrt(settings.sigma0_k**2 + (cloud_sigma * e) ** 2)[None, :]
    s14 = np.sqrt(
        settings.sigma0_k**2 + ((1 - e) * spectrum["residual_sigma_k"]) ** 2 + (cloud_sigma * e) ** 2
    )[None, :]
    z13, z14 = delta13 / s13, delta14 / s14
    rho = settings.rho
    logw = (
        -0.5 * (z13**2 + z14**2 - 2 * rho * z13 * z14) / (1 - rho**2)
        - np.log(s13 * s14)
        - 0.5 * ((t - mean) / sigma)[:, None] ** 2
        + np.log(ew[None, :] + 1e-300)
    )
    if not np.isfinite(logw).any():
        return _prediction(mean, variance, category, "dynamic_numerical_fallback")
    weights = np.exp(logw - np.nanmax(logw))
    weights[~np.isfinite(weights)] = 0
    weights /= weights.sum()
    wt, we = weights.sum(axis=1), weights.sum(axis=0)
    q05, q50, q95 = np.interp([0.05, 0.5, 0.95], np.cumsum(wt), t)
    e05, e50, e95 = np.interp([0.05, 0.5, 0.95], np.cumsum(we), e)
    post_mean = float(np.sum(t * wt))
    post_var = float(np.sum((t - post_mean) ** 2 * wt))
    return dict(
        q05_k=float(q05),
        q50_k=float(q50),
        q95_k=float(q95),
        post_mean_k=post_mean,
        post_variance_k2=max(post_var, 0.01),
        post_sd_k=float(np.sqrt(max(post_var, 0.01))),
        n_channels=2,
        gain=float(1 - post_var / variance),
        category=category,
        route_action="restore_clear_approximation"
        if clear and category == "probable_clear"
        else "valid_observation_update",
        e_mean=float(np.sum(e * we)),
        e_q05=float(e05),
        e_q50=float(e50),
        e_q95=float(e95),
    )
