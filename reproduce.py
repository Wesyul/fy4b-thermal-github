"""Default: reanalyse published estimates. --raw: reconstruct with local FY-4B inputs."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def verify_inputs():
    files = json.loads((ROOT / "manifest.json").read_text(encoding="utf8"))
    for name, meta in files.items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != meta["sha256"]:
            raise ValueError(f"File changed: {name}")
    print(f"{len(files)} project data and parameter files verified.", flush=True)


def reference_curves():
    import numpy as np
    import pandas as pd

    from fy4b_lst.paper import REF, paper_cases

    curves = {}
    for key, case in paper_cases().items():
        d = pd.read_csv(REF / f"{key}.csv.gz", float_precision="round_trip")
        d["site"], d["year"] = case["site"], case["year"]
        d["pixel_id"] = case["emissivity"]["pixel_id"]
        for col, local in [("slot_utc", "local_slot"), ("obs_mid_utc", "local_time")]:
            d[local] = pd.to_datetime(d[col], utc=True, format="mixed").dt.tz_convert(case["timezone"])
        d["lst_valid"] = np.isfinite(d[["lst_q05_k", "lst_q50_k", "lst_q95_k"]]).all(axis=1)
        curves[key] = d
    return curves


def analyse_reference():
    import pandas as pd

    from fy4b_lst.paper import REF, durations
    from fy4b_lst.plots import plot_curve

    print("Using archived estimates for analysis only. No satellite retrieval is run.", flush=True)
    out = ROOT / "outputs/reference"
    out.mkdir(parents=True, exist_ok=True)
    curves = reference_curves()
    scan = durations(curves)
    pd.testing.assert_frame_equal(scan, pd.read_csv(REF / "durations.csv"), check_exact=True)
    scan.to_csv(out / "durations.csv", index=False)
    for key, d in curves.items():
        plot_curve(d, out / f"{key}.png")
    print(scan[scan.threshold_C == 10].to_string(index=False), flush=True)
    return REF / "gyirong_2026.csv.gz"


def run(*args):
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--raw",
        action="store_true",
        help="Read local FY-4B scenes with RTTOV and reconstruct all six windows.",
    )
    args = parser.parse_args()
    verify_inputs()
    if args.raw:
        run("-m", "fy4b_lst", "srf")
        run("-m", "fy4b_lst", "run", "--config", "examples/paper_raw.json")
        curve = ROOT / "outputs/paper_raw/gyirong_2026/curve.csv"
    else:
        curve = analyse_reference()
    run("analyses/fig2_era5land/run.py")
    run("analyses/fig3_resampling/run.py", "--curve", str(curve))
    print("Results:", ROOT / "outputs")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        raise SystemExit(e.returncode) from None
