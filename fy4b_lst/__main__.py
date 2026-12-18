"""Run from the project root with python -m fy4b_lst."""

import argparse
import os
from pathlib import Path

from .calibration import refit_paper
from .jobs import pixel_job, read_config, select_jobs
from .paper import ROOT, paper_cases, reproduce
from .raw import DEFAULT_COEF


def main():
    p = argparse.ArgumentParser(description="FY-4B C13 surface-leaving BT and LST")
    sub = p.add_subparsers(required=True, dest="action")
    for name, helptext in [
        ("srf", "Build local Planck tables from NSMC files and check optional RTTOV parameters"),
        ("reproduce", "Run & verify the six paper curves"),
        ("refit", "Re-fit the two paper models from clear training samples"),
        ("rebuild", "Recompute RTTOV terms and verify the six paper curves"),
        ("aster", "Recompute ASTER C13 footprint emissivities"),
        ("prepare", "Extract local FY-4B products and compute RTTOV terms"),
        ("fit", "Fit parameter JSON for each selected pixel"),
        ("run", "Run a paper, raw-data or regional example"),
    ]:
        q = sub.add_parser(name, help=helptext)
        if name == "aster":
            q.add_argument(
                "--tiles",
                type=Path,
                default=ROOT / "local/ASTER",
                help="Directory with gyirong.h5 and gorkha.h5",
            )
        if name in ("fit", "run", "prepare"):
            q.add_argument("--config", type=Path, required=True)
            q.add_argument("--bbox", type=float, nargs=4, metavar=("W", "S", "E", "N"))
            q.add_argument("--start", help="Output start (inclusive, with UTC offset)")
            q.add_argument("--end", help="Output end (exclusive, with UTC offset)")
        if name in ("run", "reproduce", "rebuild"):
            q.add_argument("--no-plots", action="store_true")
        if name in ("reproduce", "rebuild"):
            q.add_argument("--refitted", type=Path, help="Validated model folder from refit")
        if name in ("prepare", "rebuild", "run", "fit"):
            q.add_argument("--coef", default=os.getenv("RTTOV_COEF") or str(DEFAULT_COEF))
            q.add_argument("--worker", default=os.getenv("RTTOV_PYTHON"))
        if name == "run":
            q.add_argument(
                "--models", type=Path, help="Use a fit output directory for the selected jobs"
            )
            q.add_argument("--input", type=Path, help="Override input file for a single pixel")
        if name not in ("aster", "srf"):
            q.add_argument("--out", type=Path)
    args = p.parse_args()
    name = args.action
    if name == "srf":
        from .radiance import check_parameters

        check_parameters(ROOT / "parameters")
        return
    if name == "aster":
        from .emissivity import from_aster

        data = ROOT / "data"
        for k, c in paper_cases().items():
            if c["year"] != 2026:
                continue
            e = c["emissivity"]
            s = c["site"]
            tile = args.tiles / f"{s}.h5"
            if not tile.is_file():
                raise FileNotFoundError(f"Missing {tile}. See docs/downloads.md for AG100 v003.")
            value = from_aster(
                tile,
                data / "geometry/footprints.geojson",
                e["pixel_id"],
                data / "aster/ASTER_to_AGRI_C13_weights.csv",
            )
            if round(value["emissivity"], 8) != e["value"]:
                raise ValueError(f"Emissivity mismatch for {k}")
            print(s, value)
        return
    default = {"reproduce": "paper", "prepare": "raw"}.get(name, name)
    workflow = None
    if name in ("run", "fit", "prepare"):
        base = args.config.resolve().parent
        conf = read_config(args.config)
        workflow = conf.get("workflow")
        if workflow not in (None, "paper", "paper_raw", "region"):
            p.error("Unknown workflow")
        if workflow:
            if name == "prepare":
                p.error("Use run for workflow configurations")
            if getattr(args, "input", None):
                p.error("Set the input paths in the workflow configuration")
            if workflow in ("paper", "paper_raw"):
                if name != "run" or any([args.start, args.end, args.bbox, args.models]):
                    p.error("Paper dates, geometry and models are fixed. Select windows via cases.")
                default = workflow
            elif name == "run":
                default = "new_region"
    out = (args.out or ROOT / "outputs" / default).resolve()
    if workflow in ("paper", "paper_raw"):
        reproduce(out, config=conf, base=base, rt=(args.coef, args.worker), plots=not args.no_plots)
    elif workflow == "region":
        from .catalog import run_region

        run_region(conf, base, out, args)
    elif name == "refit":
        refit_paper(ROOT, out)
    elif name in ("reproduce", "rebuild"):
        rt = (args.coef, args.worker) if name == "rebuild" else None
        reproduce(out, rt, args.refitted, not args.no_plots)
    else:
        jobs = select_jobs(conf, base, args.bbox, args.start, args.end)
        for key, c in jobs.items():
            folder = out / key if "jobs" in conf else out
            print("Processing", key)
            if name == "prepare":
                from .raw import prepare_input

                prepare_input(c, base, folder, args.coef, args.worker)
            else:
                if name == "run" and args.models:
                    trained = args.models / key if "jobs" in conf else args.models
                    c.pop("training", None)
                    c["parameters"] = str((trained / "parameters.json").resolve())
                if name == "run" and args.input:
                    if len(jobs) > 1:
                        p.error("--input supports one pixel at a time")
                    c["inputs"] = str(args.input.resolve())
                pixel_job(
                    c,
                    base,
                    folder,
                    fit_only=name == "fit",
                    make_plot=not getattr(args, "no_plots", False),
                )
    print("Output:", out)


if __name__ == "__main__":
    try:
        main()
    except (FileNotFoundError, ValueError, KeyError) as exc:
        raise SystemExit(f"Input or verification error: {exc}") from exc
