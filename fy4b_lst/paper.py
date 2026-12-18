"""Run the six archived cases, then independently verify their results."""

from pathlib import Path

import numpy as np
import pandas as pd

from .jobs import read_config, save_run, write_json
from .pipeline import FIELDS, Estimator, read_inputs
from .plots import plot_curve

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data" / "paper"
REF = ROOT / "tests/reference"


def durations(curves):
    records = []
    for site in sorted({frame.site.iloc[0] for frame in curves.values()}):
        values = {}
        for frame in curves.values():
            if frame.site.iloc[0] != site:
                continue
            d = frame.loc[frame.updated & frame.daylight & frame.lst_valid]
            values[frame.year.iloc[0]] = pd.Series(
                d.lst_q50_k.to_numpy() - 273.15, index=d.local_slot.dt.strftime("%m-%d %H:%M")
            )
        common = pd.DataFrame(values).dropna().sort_index(axis=1)
        for year, temp in common.items():
            for t in np.arange(0, 18.01, 0.25):
                records.append(
                    dict(
                        site=site,
                        year=year,
                        threshold_C=t,
                        common_daylight_slots=len(common),
                        high_hours=0.25 * int((temp >= t).sum()),
                    )
                )
    return pd.DataFrame(records)


def compare_clear(curves):
    pairs = pd.read_csv(REF / "official_clear.csv", dtype={"frame_key": str})
    ours = pd.concat(curves.values(), ignore_index=True).dropna(subset=["frame_key"])
    data = pairs.merge(ours, on=["frame_key", "site"], validate="1:1")
    if len(data) != len(pairs):
        raise ValueError("Missing official match")
    records = []
    for site, g in data.groupby("site"):
        err = g.lst_q50_k - g.official_raw_K
        if not np.isfinite(err).all():
            raise ValueError("Invalid matched temperatures")
        records.append(dict(site=site, n=len(g), mae_K=abs(err).mean(), rmse_K=np.sqrt((err**2).mean())))
    return pd.DataFrame(records)


def check(curves, scan, atol):
    checks = {}
    for key, d in curves.items():
        ref = pd.read_csv(REF / f"{key}.csv.gz")
        for col in ["slot_utc", "obs_mid_utc"]:
            np.testing.assert_array_equal(
                d[col].to_numpy(), pd.to_datetime(ref[col], utc=True, format="mixed").to_numpy()
            )
        for col in ["native_frame", "daylight", "updated"]:
            np.testing.assert_array_equal(d[col], ref[col])
        np.testing.assert_allclose(d[FIELDS], ref[FIELDS], rtol=0, atol=atol)
        checks[key] = float(abs(d[FIELDS] - ref[FIELDS]).max().max())
        print(f"{key}: {len(d)} slots | max deviation {abs(d[FIELDS] - ref[FIELDS]).max().max():.3g} K")
    if scan is not None:
        expected = pd.read_csv(REF / "durations.csv")
        expected = expected[expected.site.isin(scan.site.unique())].reset_index(drop=True)
        pd.testing.assert_frame_equal(scan, expected, check_dtype=False, check_exact=True)
    return checks


def paper_cases():
    return read_config(BASE / "cases.json")


def prepare_paper_raw(key, c, conf, base, dest, rt):
    """Re-extract the selected paper window. No archived in-window FY data enter this path."""
    from .raw import prepare_input, raw_paths

    paths = raw_paths(conf, base, case=key, site=c["site"], year=c["year"])
    job = dict(c, **paths)
    job.pop("inputs")
    policy = conf.get("frame_policy", "paper")
    if policy not in ("paper", "all"):
        raise ValueError("frame_policy must be paper or all")
    job.update(case=key, frame_policy=policy, acquisitions="acquisitions.csv.gz")
    startup = conf.get("startup", "raw")
    if startup not in ("archive", "raw"):
        raise ValueError("startup must be archive or raw")
    if startup == "raw" and "startup_file" in c:
        job.pop("startup_file")
        job["prepare_from_utc"] = f"{c['year']}-08-10T16:00Z"
        job["native_startup_only"] = True
    return prepare_input(job, BASE, dest, *rt)


def reproduce(out, rebuild=None, refitted=None, plots=True, *, config=None, base=None, rt=None):
    """Run all windows or a named subset, then compare to independent reference files."""
    conf = config or {}
    cases = paper_cases()
    keys = conf.get("cases", list(cases))
    if (
        not isinstance(keys, list)
        or not keys
        or len(keys) != len(set(keys))
        or not set(keys) <= cases.keys()
    ):
        raise ValueError(f"Choose unique case names from {list(cases)}")
    raw = conf.get("workflow") == "paper_raw"
    if raw and (rt is None or base is None or rebuild is not None):
        raise ValueError("Paper raw mode needs FY product paths and a working RTTOV installation")
    out.mkdir(parents=True, exist_ok=True)
    mode = "paper_raw" if raw else ("rebuild" if rebuild else "paper")
    status = {"workflow": mode, "cases": keys, "verified": False}
    if raw:
        status["startup"] = conf.get("startup", "raw")
        status["frame_policy"] = conf.get("frame_policy", "paper")
        status["source"] = "observations" if "observations" in conf else "FY4B"
    write_json(out / "verification.json", status)
    curves = {}
    for key in keys:
        c = cases[key]
        dest = out / key
        print(f"Processing {key}", flush=True)
        if raw:
            path = prepare_paper_raw(key, c, conf, base, dest, rt)
        elif rebuild:
            from .raw import prepare_input

            path = prepare_input(c, BASE, dest, *rebuild, rebuild=True)
        else:
            path = BASE / c["inputs"]
        if refitted:
            c["parameters"] = str((refitted / (c["site"] + ".json")).resolve())
        table = read_inputs(path)
        if not raw and "startup_file" in c:
            startup = read_inputs(BASE / c["startup_file"])
            if (startup.slot_utc >= pd.Timestamp(c["start_utc"])).any():
                raise ValueError("Unexpected in-window row in startup data")
            table = pd.concat([startup, table], ignore_index=True)
        d, state = Estimator(c, BASE).run(table)
        curves[key] = d
        save_run(d, state, dest)
        write_json(dest / "parameters.json", read_config(BASE / c["parameters"]))
        if plots:
            plot_curve(d, dest / "curve.png")
    complete = {
        k: d
        for k, d in curves.items()
        if all(f"{d.site.iloc[0]}_{year}" in curves for year in (2024, 2025, 2026))
    }
    scan = durations(complete) if complete else None
    if scan is not None:
        scan.to_csv(out / "durations.csv", index=False)
    tolerance = 5e-4 if (rebuild or raw) else 1e-6
    status["atol_K"] = tolerance
    try:
        checks = check(curves, scan, tolerance)
    except AssertionError as exc:
        status["error"] = str(exc)
        write_json(out / "verification.json", status)
        raise ValueError(
            f"Reference mismatch. Inspect {out} for inputs, issues and curves. {exc}"
        ) from exc
    status.update(
        verified=True, max_abs_K=checks, durations_checked=sorted({cases[k]["site"] for k in complete})
    )
    if scan is not None:
        print(scan.loc[scan.threshold_C == 10].to_string(index=False))
    if len(keys) == len(cases):
        from .report import report

        with_clear = (REF / "official_clear.csv").is_file()
        if with_clear:
            clear = compare_clear(curves)
            clear.to_csv(out / "clear_comparison.csv", index=False)
            print(clear.round(3).to_string(index=False))
        else:
            print("Optional product comparison skipped. No local official_clear.csv.")
        status["clear_sky_comparison"] = with_clear
        report(out, curves, scan, checks, plots, with_clear)
    write_json(out / "verification.json", status)
