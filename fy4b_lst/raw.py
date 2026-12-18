"""Prepare a regular one-pixel time line from local full-disc products and ERA5."""

import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from .agri import extract
from .calibration import utc
from .pipeline import STEP, read_inputs
from .profiles import atmosphere

PRODUCTS = ("FDI", "CLM", "CTT", "CTP", "CFR", "CLP")
DEFAULT_COEF = Path(__file__).resolve().parents[1] / "parameters/rttov/rtcoef_fy4_2_agri_o3co2.dat"


def raw_paths(conf, base, **fields):
    """Resolve local product trees, allowing a different layout per case or year."""

    def resolve(name):
        return str((base / name.format(**fields)).resolve())

    data = conf.get("data_dir", "../local")
    products = conf.get("products", {p: f"{data}/FY4B/{p}" for p in PRODUCTS})
    if set(products) != set(PRODUCTS):
        raise ValueError(f"Set product directories for {', '.join(PRODUCTS)}")
    paths = {"products": {k: resolve(v) for k, v in products.items()}}
    for key, default in [("pressure", "ERA5/pressure.nc"), ("land", "ERA5_Land/land.nc")]:
        names = conf.get(key, [f"{data}/{default}"])
        if not isinstance(names, list) or not names:
            raise ValueError(f"{key} must be a nonempty list of NetCDF paths")
        paths[key] = [resolve(name) for name in names]
    if "observations" in conf:
        paths["observations"] = resolve(conf["observations"])
    return paths


OBS_FIELDS = [
    "pixel_id",
    "frame_key",
    "obs_mid_utc",
    "observation_time_is_nominal_fallback",
    "clm",
    "clm_dqf",
    "cbm24",
    "cloud_top_pressure_hpa",
    "preliminary_evidence",
    "c13_toa_bt_k",
    "c14_toa_bt_k",
]


def load_observations(c, base, pixel, first, stop, out):
    key = pixel.pixel_id.iloc[0]
    if "observations" in c:
        obs = pd.read_csv(
            base / c["observations"],
            usecols=OBS_FIELDS,
            dtype={"frame_key": str},
            float_precision="round_trip",
        )
        obs = obs.loc[obs.frame_key.notna() & obs.pixel_id.eq(key)].copy()
        obs["obs_mid_utc"] = pd.to_datetime(obs.obs_mid_utc, format="mixed", utc=True)
        print("Reading local FY observation table", c["observations"])
    else:
        products = {k: base / v for k, v in c["products"].items()}
        if set(products) != set(PRODUCTS):
            raise ValueError("Check FDI/CLM/CTT/CTP/CFR/CLP directories")
        for name, directory in products.items():
            if not directory.is_dir():
                raise FileNotFoundError(f"Missing {name} directory: {directory}")
        print(f"Extracting {key} from {first} to {stop} (exclusive)", flush=True)
        obs, issues = extract(products, pixel, first, stop)
        issues.to_csv(out / "issues.csv", index=False)
        obs = obs[OBS_FIELDS].copy()
        obs.to_csv(out / "observations.csv.gz", index=False)
        print(f"Loaded {len(obs)} frames, {len(issues)} product issues. See {out / 'issues.csv'}")
    obs["slot_utc"] = pd.to_datetime(obs.frame_key, format="%Y%m%d%H%M%S", utc=True).dt.round("15min")
    obs = obs.loc[obs.slot_utc.ge(first) & obs.slot_utc.lt(stop)].copy()
    if "acquisitions" in c:
        frames = pd.read_csv(base / c["acquisitions"], dtype={"frame_key": str})
        stamps = pd.to_datetime(frames.frame_key, format="%Y%m%d%H%M%S", utc=True).dt.round("15min")
        expected = set(
            frames.loc[frames.case.eq(c["case"]) & stamps.ge(first) & stamps.lt(stop), "frame_key"]
        )
        found = set(obs.frame_key)
        missing = expected - found
        extra = found - expected
        policy = c["frame_policy"]
        differences = [(k, "missing") for k in sorted(missing)] + [
            (k, "excluded" if policy == "paper" else "extra") for k in sorted(extra)
        ]
        pd.DataFrame(differences, columns=["frame_key", "status"]).to_csv(
            out / "frame_differences.csv", index=False
        )
        print(f"Paper schedule: {len(missing)} missing and {len(extra)} extra frames (policy={policy})")
        if policy == "paper":
            if missing:
                raise ValueError(f"Missing paper acquisitions. See {out / 'frame_differences.csv'}")
            obs = obs.loc[obs.frame_key.isin(expected)].copy()
    if obs.empty or obs.obs_mid_utc.isna().any():
        raise ValueError("Provide FY observations and row times covering this pixel and period")
    return obs


def rt_call(atmos, coefficient, python=None):
    # Using a separate interpreter allows a legacy NumPy ABI in the compiled wrapper.
    with tempfile.TemporaryDirectory() as temp:
        inp = Path(temp) / "profiles.npz"
        out = Path(temp) / "terms.npz"
        np.savez(inp, **atmos)
        subprocess.run(
            [
                python or sys.executable,
                str(Path(__file__).with_name("rttov_worker.py")),
                str(inp),
                str(coefficient),
                str(out),
            ],
            check=True,
        )
        with np.load(out, allow_pickle=False) as result:
            return dict(result)


def prepare_input(c, base, out, coefficient, python=None, rebuild=False):
    def path(s):
        return base / s

    if not Path(coefficient).is_file():
        raise FileNotFoundError(f"RTTOV coefficient missing: {coefficient}. See docs/downloads.md")
    for key in ("pressure", "land"):
        for file in c[key]:
            if not path(file).is_file():
                raise FileNotFoundError(f"Missing {key} input: {path(file)}")
    pixel = pd.read_csv(path(c["geometry"]))
    (geo,) = pixel.itertuples(index=False)
    start = utc(c["start_utc"])
    stop = start + c["slots"] * STEP
    out.mkdir(parents=True, exist_ok=True)
    if rebuild:
        # Rebuild the configured window from an optional prepared input table.
        table = read_inputs(path(c["inputs"]))
        startup = table[table.slot_utc < start]
        d = table.loc[table.slot_utc >= start].copy()
    else:
        first = utc(c.get("prepare_from_utc", c["start_utc"]))
        if first > start or first.floor("15min") != first:
            raise ValueError("prepare_from_utc must be a 15-minute boundary at or before start")
        obs = load_observations(c, base, pixel, first, stop, out)
        grid = pd.DataFrame({"slot_utc": pd.date_range(first, stop, inclusive="left", freq=STEP)})
        d = grid.merge(obs, how="left", on="slot_utc", validate="1:1")
        d["pixel_id"] = geo.pixel_id
        for col in ("longitude", "latitude"):
            d[col] = float(getattr(geo, col))
        offset = (obs.obs_mid_utc - obs.slot_utc).median().round("s")
        d["obs_mid_utc"] = d.obs_mid_utc.fillna(d.slot_utc + offset)
        startup = None
        if "startup_file" in c:
            if first != start:
                raise ValueError("Choose either archived or raw startup, not both")
            startup = read_inputs(path(c["startup_file"]))
            if (startup.slot_utc >= start).any() or not startup.pixel_id.eq(geo.pixel_id).all():
                raise ValueError("Startup must precede this window and match the pixel")
        if c.get("native_startup_only"):
            d = d[(d.slot_utc >= start) | d.frame_key.notna()].copy()
    atm = atmosphere(
        d,
        geo,
        [path(x) for x in c["pressure"]],
        [path(x) for x in c["land"]],
        c.get("surface_levels_hpa"),
    )
    terms = rt_call(atm, coefficient, python)
    for k, values in terms.items():
        d[k] = values
    d["skin_temperature_k"] = atm["skin"]
    d["surface_pressure_hpa"] = atm["ps"]
    if startup is not None and not startup.empty:
        d = pd.concat([startup, d], ignore_index=True)
    target = out / "inputs.csv.gz"
    d.to_csv(target, index=False)
    return target
