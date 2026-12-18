"""One pixel per run. The state can be serialized to JSON between time steps."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from . import __version__
from .emissivity import resolve
from .estimation import ObservationModel, _prediction, boolean, transition, update
from .radiance import load_luts, to_bt, to_radiance
from .solar import solar

QUANTILES = ("q05_k", "q50_k", "q95_k")
FIELDS = [f"{variable}_{q}" for variable in ("bt", "lst") for q in QUANTILES]
STEP = pd.Timedelta(minutes=15)
EVIDENCE = {
    "A_strict_clear",
    "U_probable_clear",
    "B_candidate_good_cloud_QA",
    "B_candidate_weak_cloud_QA",
    "X_no_usable_cloud_physics",
}


def read_inputs(path):
    d = pd.read_csv(path, dtype={"frame_key": str}, float_precision="round_trip")
    if d.empty or d.pixel_id.isna().any() or d.pixel_id.nunique() != 1:
        raise ValueError("Input needs one nonempty pixel ID per table")
    for col in ("slot_utc", "obs_mid_utc"):
        if not d[col].astype(str).str.contains(r"(?:Z|[+-]\d\d:?\d\d)$").all():
            raise ValueError(f"Input {col} must have a timezone suffix")
        d[col] = pd.to_datetime(d[col], utc=True, format="mixed")
    if d.slot_utc.duplicated().any() or not d.slot_utc.is_monotonic_increasing:
        raise ValueError("Expected unique slots in time order")
    for col in ("cbm24", "cloud_pressure_from_product", "observation_time_is_nominal_fallback"):
        d[col] = boolean(d[col])
    return d


def surface_temperature(bt, down, epsilon, luts):
    """Quantile mapping with fixed C13 emissivity and clear-atmosphere downwelling."""
    emitted = (to_radiance(bt, 13, luts) - (1 - epsilon) * down) / epsilon
    return to_bt(emitted, 13, luts)


@dataclass(frozen=True)
class State:
    config_id: str
    slot: str
    # Last row, including model-only values interpolated onto the timeline.
    latest: tuple
    # Native recursion remains independent of how many gaps were displayed.
    native: tuple | None

    def dump(self):
        return json.dumps(asdict(self), allow_nan=False)

    @classmethod
    def load(cls, text):
        return cls(**json.loads(text))


class Estimator:
    def __init__(self, config, base):
        self.config = config
        base = Path(base)
        (self.geometry,) = pd.read_csv(base / config["geometry"]).itertuples(index=False)
        self.pixel = self.geometry.pixel_id
        self.params = json.loads((base / config["parameters"]).read_text(encoding="utf8"))
        self.luts = load_luts(base / config["lut"])
        self.settings = ObservationModel(**config.get("observation_model", {}))
        self.epsilon = resolve(config["emissivity"], self.pixel, base)
        bg = self.params["background"]
        self.pixel_index = bg["pixels"].index(self.pixel)
        self.beta = np.asarray(bg["coefficients"], float)
        if (
            self.beta.size != 5 + len(bg["pixels"])
            or self.pixel not in self.params["spectrum"]["pixel_offsets"]
        ):
            raise ValueError("Parameters do not match the target pixel")
        # A new input partition or output time window does not invalidate a checkpoint.
        digest = hashlib.sha256(
            json.dumps(
                [__version__, asdict(self.settings), self.params, self.geometry._asdict(), self.epsilon],
                sort_keys=True,
            ).encode()
        )
        for pair in self.luts.values():
            for array in pair:
                digest.update(array.tobytes())
        self.config_id = digest.hexdigest()

    def background(self, time, skin):
        if not 120 < skin < 360:
            raise ValueError(f"Missing or invalid SKT at {time}")
        hour = (time.hour + time.minute / 60 + time.second / 3600 + self.geometry.longitude / 15) % 24
        t = 2 * np.pi * hour / 24
        v = [1, skin - 273.15, np.sin(t), np.cos(t), np.sin(2 * t), np.cos(2 * t)]
        offset = self.beta[5 + self.pixel_index] if self.pixel_index else 0.0
        return float(self.beta[:6] @ v + offset)

    def step(self, row, state=None, *, batch=False):
        """Consume one UTC slot (typed mapping or named tuple), returning record and new state."""
        if isinstance(row, Mapping):
            row = SimpleNamespace(**row)
        slot, time = (pd.Timestamp(t).tz_convert("UTC") for t in (row.slot_utc, row.obs_mid_utc))
        if row.pixel_id != self.pixel or slot.floor("15min") != slot or abs(time - slot) > STEP:
            raise ValueError(f"Invalid pixel or time alignment at {slot}")
        if state is not None:
            if (
                state.config_id != self.config_id
                or slot <= pd.Timestamp(state.slot)
                or time <= pd.Timestamp(state.latest[0])
            ):
                raise ValueError("Wrong state, duplicate or out-of-order input")
            if not batch and slot != pd.Timestamp(state.slot) + STEP:
                raise ValueError("Fill skipped slots explicitly with model-only inputs before resuming")
        native = pd.notna(row.frame_key) and bool(row.frame_key)
        if native:
            key = pd.to_datetime(str(row.frame_key), format="%Y%m%d%H%M%S", utc=True)
            if key.round("15min") != slot or row.preliminary_evidence not in EVIDENCE:
                raise ValueError(f"Invalid acquisition ID or cloud classification at {slot}")
            if any(
                not isinstance(x, (bool, np.bool_))
                for x in (
                    row.cbm24,
                    row.cloud_pressure_from_product,
                    row.observation_time_is_nominal_fallback,
                )
            ):
                raise TypeError("Supply real booleans for cloud and timing flags")
        bg = self.background(time, row.skin_temperature_k)
        last_native = state.native if state else None
        prev = last_native if native else (state.latest if state else None)
        if prev is None:
            mu, var = bg, float(self.params["background"]["initial_prior_sigma_k"]) ** 2
        else:
            steps = max(1, round((time - pd.Timestamp(prev[0])).total_seconds() / 900)) if native else 1
            mu, var = transition(*prev[1:], bg, steps, self.params["dynamics"])
        if native:
            post = update(row, mu, var, self.luts, self.params["spectrum"], self.settings)
        else:
            post = _prediction(mu, var, "no_input_frame", "missing_frame_prediction")
        moments = (time.isoformat(), post["post_mean_k"], post["post_variance_k2"], bg)
        next_state = State(self.config_id, slot.isoformat(), moments, moments if native else last_native)
        bt = np.array([post[q] for q in QUANTILES])
        down = float(row.c13_down)
        lst = (
            surface_temperature(bt, down, self.epsilon, self.luts)
            if down > 0 and np.isfinite(down)
            else np.full(3, np.nan)
        )
        actual = native and not row.observation_time_is_nominal_fallback
        rec = dict(
            pixel_id=self.pixel,
            slot_utc=slot,
            obs_mid_utc=time,
            measured_time_utc=time if actual else pd.NaT,
            time_source="row" if actual else ("nominal" if native else "gap"),
            frame_key=row.frame_key,
            native_frame=native,
            updated=post["n_channels"] == 2,
            category=post["category"],
            action=post["route_action"],
            background_k=bg,
            prior_k=mu,
            post_mean_k=post["post_mean_k"],
            post_variance_k2=post["post_variance_k2"],
            c13_down=down,
            emissivity=self.epsilon,
            emissivity_source=self.config["emissivity"]["source"],
            lst_valid=bool(np.isfinite(lst).all()),
            **dict(zip(FIELDS, [*bt, *lst])),
        )
        rec["daylight"] = (
            bool(solar([time], self.geometry.longitude, self.geometry.latitude)[0][0] > 0)
            if not batch
            else None
        )
        return rec, next_state

    def run(self, table):
        start = pd.Timestamp(self.config["start_utc"]).tz_convert("UTC")
        expected = pd.date_range(start, periods=int(self.config["slots"]), freq=STEP)
        if not len(expected) or not pd.DatetimeIndex(
            table.loc[table.slot_utc >= start, "slot_utc"]
        ).equals(expected):
            raise ValueError(
                "Supply exactly one row per 15-minute output slot, including missing frames"
            )
        state = None
        rows = []
        for row in table.itertuples(index=False):
            rec, state = self.step(row, state, batch=True)
            if rec["slot_utc"] >= start:
                rows.append(rec)
        d = pd.DataFrame(rows)
        d.insert(0, "site", self.config["site"])
        d.insert(1, "year", self.config["year"])
        d["local_time"] = d.obs_mid_utc.dt.tz_convert(self.config["timezone"])
        d["local_slot"] = d.slot_utc.dt.tz_convert(self.config["timezone"])
        d["daylight"] = solar(d.obs_mid_utc, self.geometry.longitude, self.geometry.latitude)[0] > 0
        return d, state
