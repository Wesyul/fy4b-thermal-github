"""Thin mapping adapter for a queue or database. All timestamps include an offset."""

import math
from pathlib import Path

import numpy as np
import pandas as pd

from .calibration import utc
from .jobs import read_config
from .pipeline import Estimator, State


def json_value(value):
    if isinstance(value, np.generic):
        value = value.item()
    if pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Non-finite output value")
    return value


class PixelStream:
    """One fitted parameter set per pixel. Commit result and checkpoint together."""

    def __init__(self, config_file, parameter_file, job=None):
        cfg = read_config(config_file)
        if job is not None:
            cfg = cfg["jobs"][job]
        cfg.pop("training", None)
        cfg["parameters"] = str(Path(parameter_file).resolve())
        self.est = Estimator(cfg, Path(config_file).resolve().parent)
        calibration = self.est.params["calibration"]
        self.first_slot = utc(calibration["end_exclusive_utc"])
        if (
            calibration.get("target_geometry", self.est.geometry._asdict())
            != self.est.geometry._asdict()
        ):
            raise ValueError("Target geometry changed since calibration")

    def advance(self, record, checkpoint=None):
        """Accept a prepared row. For a known missing frame, supply null frame_key."""
        row = dict(record)
        if utc(row["slot_utc"]) < self.first_slot:
            raise ValueError("Input overlaps the calibration period")
        for name in (
            "c13_toa_bt_k",
            "c14_toa_bt_k",
            "c13_tau",
            "c14_tau",
            "c13_up_rad",
            "c14_up_rad",
            "cloud_top_pressure_hpa",
            "c13_cloud_rad",
            "c14_cloud_rad",
            "surface_pressure_hpa",
            "c13_down",
        ):
            if row.get(name) is None:
                row[name] = np.nan
        state = None if checkpoint is None else State.load(checkpoint)
        rec, new_state = self.est.step(row, state)
        rec["model_id"] = self.est.config_id
        return {key: json_value(val) for key, val in rec.items()}, new_state.dump()
