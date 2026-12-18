"""Geometric solar elevation at the calculation time, in UTC."""

import numpy as np
import pandas as pd


def solar(ts, lon, lat):
    d = pd.DatetimeIndex(ts)
    h = d.hour + d.minute / 60 + d.second / 3600 + d.microsecond / 3.6e9
    gamma = 2 * np.pi / np.where(d.is_leap_year, 366, 365) * (d.dayofyear - 1 + (h - 12) / 24)
    dec = (
        0.006918
        - 0.399912 * np.cos(gamma)
        + 0.070257 * np.sin(gamma)
        - 0.006758 * np.cos(2 * gamma)
        + 0.000907 * np.sin(2 * gamma)
        - 0.002697 * np.cos(3 * gamma)
        + 0.00148 * np.sin(3 * gamma)
    )
    eq = 229.18 * (
        0.000075
        + 0.001868 * np.cos(gamma)
        - 0.032077 * np.sin(gamma)
        - 0.014615 * np.cos(2 * gamma)
        - 0.040849 * np.sin(2 * gamma)
    )
    mean_h = (h + lon / 15) % 24
    true_h = (mean_h + eq / 60) % 24
    angle = np.deg2rad(15 * (true_h - 12))
    latitude = np.deg2rad(lat)
    sine = np.sin(latitude) * np.sin(dec) + np.cos(latitude) * np.cos(dec) * np.cos(angle)
    return np.rad2deg(np.arcsin(np.clip(sine, -1, 1))), eq, mean_h
