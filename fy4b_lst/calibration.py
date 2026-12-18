"""Strict-clear regional or single-pixel calibration with an explicit time boundary."""

import json

import numpy as np
import pandas as pd

from .estimation import fit_parameters
from .radiance import load_luts, to_bt, to_radiance


def utc(value):
    t = pd.Timestamp(value)
    if pd.isna(t) or t.tzinfo is None:
        raise ValueError("Time boundary needs Z or a UTC offset")
    return t.tz_convert("UTC")


def fit(sources, luts, timezone, start, end, target_pixel=None):
    """sources contains (input CSV, longitude or None) pairs. Window is [start, end)."""
    start, end = utc(start), utc(end)
    if end <= start:
        raise ValueError("Empty calibration window")
    chunks = []
    for path, longitude in sources:
        d = pd.read_csv(path, float_precision="round_trip")
        d.obs_mid_utc = pd.to_datetime(d.obs_mid_utc, format="mixed", utc=True)
        if d.obs_mid_utc.isna().any():
            raise ValueError("Invalid calibration timestamp")
        d = d[
            (d.obs_mid_utc >= start)
            & (d.obs_mid_utc < end)
            & (d.preliminary_evidence == "A_strict_clear")
        ].copy()
        if "slot_utc" in d:
            slots = pd.to_datetime(d.slot_utc, format="mixed", utc=True)
            d = d[(slots >= start) & (slots < end)]
        if longitude is not None:
            if d.pixel_id.nunique() > 1:
                raise ValueError("Supply per-row longitude for multi-pixel training")
            d["longitude"] = longitude
        chunks.append(d)
    d = pd.concat(chunks, ignore_index=True)
    if d.duplicated(["pixel_id", "obs_mid_utc"]).any():
        raise ValueError("Duplicate strict-clear training timestamps for the same pixel")
    d["year"] = d.obs_mid_utc.dt.year
    for c in (13, 14):
        tau = d[f"c{c}_tau"]
        rad = to_radiance(d[f"c{c}_toa_bt_k"], c, luts)
        d[f"surface{c}"] = to_bt((rad - d[f"c{c}_up_rad"]) / tau.where((tau > 0) & (tau <= 1)), c, luts)
    d = d[
        d.surface13.between(180, 340) & d.skin_temperature_k.between(120, 360) & np.isfinite(d.longitude)
    ].copy()
    if target_pixel and target_pixel not in set(d.pixel_id):
        raise ValueError("No valid strict-clear training data for this pixel")
    d = d[d.surface14.between(180, 340)].copy()
    if d.empty or (target_pixel and target_pixel not in set(d.pixel_id)):
        raise ValueError("No strict-clear training rows with both channels valid")
    d["direct_surface_leaving_equivalent_bt_k"] = d.surface13
    model = fit_parameters(d, luts, sorted(d.year.unique().tolist()), timezone)
    local = d.obs_mid_utc.dt.tz_convert(timezone)
    coverage = {}
    for pixel, g in d.groupby("pixel_id"):
        hours = local.loc[g.index].dt.hour
        coverage[pixel] = {
            "rows": len(g),
            "dates": int(local.loc[g.index].dt.date.nunique()),
            "hours_present": sorted(hours.unique().tolist()),
            "counts_by_hour": np.bincount(hours, minlength=24).tolist(),
        }
    model["calibration"] = {
        "start_utc": start.isoformat(),
        "end_exclusive_utc": end.isoformat(),
        "first_sample_utc": d.obs_mid_utc.min().isoformat(),
        "last_sample_utc": d.obs_mid_utc.max().isoformat(),
        "day_grouping": timezone,
        "coverage": coverage,
    }
    return model


def refit_paper(root, out):
    """Check the coefficients against the separately archived fitted parameters."""
    out.mkdir(exist_ok=True, parents=True)
    luts = load_luts(root / "parameters/agri/agri_c13_c14_luts.npz")
    for site in ("gyirong", "gorkha"):
        model = fit(
            [(root / f"data/training/{site}.csv.gz", None)],
            luts,
            "Asia/Shanghai",
            "2024-01-01T00:00Z",
            "2026-01-01T00:00Z",
        )
        archived = json.loads((root / f"models/{site}.json").read_text())

        def compare(a, b):
            if isinstance(b, dict):
                for key, value in b.items():
                    compare(a[key], value)
            elif isinstance(b, list) and isinstance(b[0], str):
                if a != b:
                    raise ValueError("Training pixel IDs changed")
            else:
                np.testing.assert_allclose(a, b, atol=1e-7, rtol=0)

        compare(model, archived)
        (out / f"{site}.json").write_text(
            json.dumps(model, indent=2, allow_nan=False) + "\n", encoding="utf8"
        )
        print(f"{site}: {model['background']['training_rows']} clear samples, parameters verified")
