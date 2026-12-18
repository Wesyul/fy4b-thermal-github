"""Extract native AGRI pixels and original cloud products from local files.

Pixel geometry is an explicit input table, including the chosen native row and
column. The extraction does not substitute neighbouring pixels or cloud tops.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

STAMP = re.compile(r"_(\d{14})_(\d{14})_")


def index_product(root, product, start=None, stop=None):
    paths = {}
    for p in sorted(Path(root).rglob("*")):
        if not p.is_file() or p.suffix.upper() not in {".NC", ".HDF"}:
            continue
        m = STAMP.search(p.name)
        if m is None:
            continue
        if m[1] in paths and (start is not None or stop is not None):
            slot = pd.to_datetime(m[1], format="%Y%m%d%H%M%S", utc=True).round("15min")
            if (start is not None and slot < pd.Timestamp(start)) or (
                stop is not None and slot >= pd.Timestamp(stop)
            ):
                continue
        if m[1] in paths:
            raise ValueError(f"Ambiguous {product} acquisition {m[1]}; specify one product directory")
        paths[m[1]] = p
    return paths


def _sample(handle, name, rows, cols):
    r0, c0 = int(rows.min()), int(cols.min())
    ds = handle[name]
    a = np.asarray(ds[r0 : int(rows.max()) + 1, c0 : int(cols.max()) + 1])
    return a[rows - r0, cols - c0].astype(float)


def evidence(clm, dqf, cfr, cle, ctt, ctp, phase, bits):
    if clm == 3 and dqf == 1:
        return "A_strict_clear"
    if clm == 2 and dqf == 1:
        return "U_probable_clear"
    physical = (
        0 <= cfr <= 1 and 0 <= cle <= 1 and 150 <= ctt <= 330 and 50 <= ctp <= 1100 and 1 <= phase <= 5
    )
    if clm in (0, 1) and physical:
        return "B_candidate_good_cloud_QA" if bits >= 2 else "B_candidate_weak_cloud_QA"
    return "X_no_usable_cloud_physics"


def extract(products, geometry, start_utc=None, end_utc_exclusive=None):
    import h5py

    required = {"pixel_id", "native_row", "native_col"}
    if not required <= set(geometry):
        raise ValueError(f"Geometry needs {sorted(required)}")
    indexes = {p: index_product(root, p, start_utc, end_utc_exclusive) for p, root in products.items()}
    if not indexes.get("FDI"):
        raise ValueError("No FDI frames found")
    if (
        not np.isfinite(geometry[["native_row", "native_col"]]).all().all()
        or (geometry[["native_row", "native_col"]] % 1 != 0).any().any()
    ):
        raise ValueError("Use integer row and column indices")
    rows, cols = geometry.native_row.to_numpy(int), geometry.native_col.to_numpy(int)
    if (rows < 0).any() or (cols < 0).any() or rows.max() >= 2748 or cols.max() >= 2748:
        raise ValueError("Expected zero-based FY-4B indices, 0 to 2747")
    output, issues = [], []
    for frame, fdi in indexes["FDI"].items():
        nominal = pd.to_datetime(frame, format="%Y%m%d%H%M%S", utc=True)
        if start_utc and nominal.round("15min") < pd.Timestamp(start_utc):
            continue
        if end_utc_exclusive and nominal.round("15min") >= pd.Timestamp(end_utc_exclusive):
            continue
        try:
            with h5py.File(fdi, "r") as h:
                if h["Data/NOMChannel13"].shape != (2748, 2748):
                    raise ValueError("Expected full-disk FY-4B 105E AGRI 4-km grid (2748,2748)")
                times = np.asarray(h["NOMObs/NOMObsTime"][int(rows.min()) : int(rows.max()) + 1])[
                    rows - rows.min()
                ]
                bt, zero = {}, []
                for c in (13, 14):
                    dn = _sample(h, f"Data/NOMChannel{c}", rows, cols)
                    lut = np.asarray(h[f"Calibration/CALChannel{c}"][:], float)
                    valid = np.isfinite(dn) & (dn >= 0) & (dn < len(lut))
                    v = np.full(len(rows), np.nan)
                    v[valid] = lut[dn[valid].astype(int)]
                    v[(v < 150) | (v > 360)] = np.nan
                    bt[c] = v
                    zero.append(bool((dn == 0).all()))
                if all(zero):
                    empty = []
                    for c in (13, 14):
                        ds = h[f"Data/NOMChannel{c}"]
                        fill = int(np.asarray(ds.attrs.get("FillValue", 65535)).ravel()[0])
                        full = ds[:]
                        signal = full[full != fill]
                        empty.append(bool(signal.size and (signal == 0).all()))
                    if all(empty):
                        raise ValueError("Both full Earth-disc thermal channels contain zero signal")
        except (OSError, KeyError, ValueError) as exc:
            issues.append(dict(frame_key=frame, product="FDI", error=str(exc)))
            continue
        arrays = {}
        fields = {
            "CLM": ("CLM", "DQF", "CBM"),
            "CFR": ("CFR", "DQF"),
            "CTT": ("CTT", "CLE", "DQF"),
            "CTP": ("CTP", "DQF"),
            "CLP": ("CLP", "DQF"),
        }
        for product, names in fields.items():
            arrays[product] = {n: np.full(len(rows), np.nan) for n in names}
            path = indexes.get(product, {}).get(frame)
            try:
                if path is None:
                    raise FileNotFoundError("missing_product_file")
                with h5py.File(path, "r") as h:
                    for name in names:
                        arrays[product][name] = _sample(h, name, rows, cols)
            except (OSError, KeyError, ValueError) as exc:
                issues.append(dict(frame_key=frame, product=product, error=str(exc)))
        for i, pixel in enumerate(geometry.pixel_id):
            a, b = times[i]
            aa = (
                pd.to_datetime(str(int(a)).zfill(17), format="%Y%m%d%H%M%S%f", utc=True, errors="coerce")
                if np.isfinite(a)
                else pd.NaT
            )
            bb = (
                pd.to_datetime(str(int(b)).zfill(17), format="%Y%m%d%H%M%S%f", utc=True, errors="coerce")
                if np.isfinite(b)
                else pd.NaT
            )
            fallback = (
                pd.isna(aa)
                or pd.isna(bb)
                or bb < aa
                or aa < nominal
                or bb > nominal + pd.Timedelta("15min")
            )
            mid = nominal + pd.Timedelta("7min30s") if fallback else aa + (bb - aa) / 2
            cl, cf, ct, cp, phase = [arrays[p] for p in ("CLM", "CFR", "CTT", "CTP", "CLP")]
            cbm, ctp = cl["CBM"][i], cp["CTP"][i]
            bits = (int(ct["DQF"][i]) & 3) if np.isfinite(ct["DQF"][i]) else -1
            label = evidence(
                cl["CLM"][i],
                cl["DQF"][i],
                cf["CFR"][i],
                ct["CLE"][i],
                ct["CTT"][i],
                ctp,
                phase["CLP"][i],
                bits,
            )
            output.append(
                dict(
                    year=int(mid.year),
                    pixel_id=pixel,
                    frame_key=frame,
                    obs_mid_utc=mid,
                    observation_time_is_nominal_fallback=bool(fallback),
                    clm=cl["CLM"][i],
                    clm_dqf=cl["DQF"][i],
                    cbm=cbm,
                    cbm24=bool(np.isfinite(cbm) and cbm >= 0 and ((int(cbm) >> 23) & 1)),
                    cloud_top_pressure_hpa=ctp if 50 <= ctp <= 1100 else np.nan,
                    cloud_fraction=cf["CFR"][i],
                    cloud_emissivity=ct["CLE"][i],
                    cloud_top_temperature_k=ct["CTT"][i],
                    cloud_phase=phase["CLP"][i],
                    ctt_quality_bits=bits,
                    preliminary_evidence=label,
                    c13_toa_bt_k=bt[13][i],
                    c14_toa_bt_k=bt[14][i],
                )
            )
    if not output:
        raise ValueError("No readable frames in requested time range")
    if not any(d["preliminary_evidence"] != "X_no_usable_cloud_physics" for d in output):
        raise ValueError(
            "No valid cloud classifications in the entire extract. Check companion products."
        )
    data = pd.DataFrame(output).merge(geometry, on="pixel_id", validate="many_to_one")
    return data.sort_values(["pixel_id", "obs_mid_utc"]), pd.DataFrame(
        issues, columns=["frame_key", "product", "error"]
    )
