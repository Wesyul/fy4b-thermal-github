"""Parameter selection, temporal split and pixel jobs for non-paper runs."""

import json
import re
from pathlib import Path

import pandas as pd

from .calibration import fit, utc
from .pipeline import STEP, Estimator, read_inputs
from .radiance import load_luts


def read_config(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, obj):
    path.write_text(
        json.dumps(obj, indent=2, allow_nan=False, ensure_ascii=False) + "\n", encoding="utf8"
    )


def window(c):
    start = utc(c["start_utc"])
    stop = utc(c["end_utc"]) if "end_utc" in c else start + STEP * c["slots"]
    if start.floor("15min") != start or stop.floor("15min") != stop or stop <= start:
        raise ValueError("Use increasing, offset-aware 15-minute boundaries for [start, end)")
    if "slots" in c and (stop - start) / STEP != c["slots"]:
        raise ValueError("slots and end_utc disagree")
    return start, stop


def configure(job, base, output, fit_only=False):
    """Freeze one model before filtering. Historical fits never see the target period."""
    c = job.copy()
    start, stop = window(c)
    c.update(slots=int((stop - start) / STEP), year=start.tz_convert(c["timezone"]).year)
    (geo,) = pd.read_csv(base / c["geometry"]).itertuples(index=False)
    if geo.pixel_id != c["emissivity"]["pixel_id"]:
        raise ValueError("Check geometry/emissivity pixel")
    spec = c.pop("training", {})
    mode = spec.get("mode", "frozen")
    output.mkdir(parents=True, exist_ok=True)
    if mode == "frozen":
        if fit_only or not c.get("parameters"):
            raise ValueError("Provide parameters for a frozen run, or specify a training mode")
        model = read_config(base / c["parameters"])
        if "calibration" not in model:
            raise ValueError("For archived 2024/25 parameters use the reproduce command")
        if (
            utc(model["calibration"]["end_exclusive_utc"]) > start
            or utc(model["calibration"]["last_sample_utc"]) >= start
        ):
            raise ValueError("Calibration includes target observations")
    elif mode in ("history", "prefix"):
        if "parameters" in c:
            raise ValueError("Select a frozen model or fit one, not both")
        end = utc(spec.get("end_utc", start))
        if end > start:
            raise ValueError("Calibration must end before or at target start")
        if mode == "prefix" and ("files" in spec or end != start):
            raise ValueError("prefix trains on the same input, stopping at target start")
        files = spec.get("files", [c["inputs"]])
        if not files or not isinstance(files, list):
            raise ValueError("training.files must be a nonempty list")
        begin = (
            utc(spec["start_utc"])
            if "start_utc" in spec
            else min(
                pd.to_datetime(
                    pd.read_csv(base / f, usecols=["obs_mid_utc"]).obs_mid_utc, format="mixed", utc=True
                ).min()
                for f in files
            )
        )
        if begin >= end:
            raise ValueError(
                "No prior history. Extend inputs or explicitly move the target start after a training prefix."
            )
        sources = [(base / f, None if spec.get("regional", False) else geo.longitude) for f in files]
        model = fit(
            sources,
            load_luts(base / c["lut"]),
            spec.get("day_grouping", c["timezone"]),
            begin,
            end,
            geo.pixel_id,
        )
        if not spec.get("regional", False) and model["background"]["pixels"] != [geo.pixel_id]:
            raise ValueError("Unexpected training pixels. Explicitly select regional calibration.")
        coverage = model["calibration"]["coverage"][geo.pixel_id]
        if coverage["rows"] < spec.get("min_pixel_rows", 1) or coverage["dates"] < spec.get(
            "min_pixel_dates", 1
        ):
            raise ValueError(
                "Target pixel fails the configured sample count or date coverage requirement"
            )
        missing = sorted(set(spec.get("required_hours", [])) - set(coverage["hours_present"]))
        if missing:
            raise ValueError(f"No strict-clear samples at required local hours {missing}")
        print(
            f"{geo.pixel_id}: {coverage['rows']} clear samples over {coverage['dates']} local dates, "
            f"{len(coverage['hours_present'])}/24 hours represented"
        )
        model["calibration"]["mode"] = mode
        model["calibration"]["target_geometry"] = geo._asdict()
    else:
        raise ValueError("training.mode must be frozen, history or prefix")
    if model["calibration"].get("target_geometry", geo._asdict()) != geo._asdict():
        raise ValueError("Target geometry changed since calibration")
    if geo.pixel_id not in model["background"]["pixels"]:
        raise ValueError("Untrained pixel")
    dest = output / "parameters.json"
    if mode == "frozen" and dest.resolve() == (base / c["parameters"]).resolve():
        raise ValueError("Use an output folder separate from the source model")
    write_json(dest, model)
    c["parameters"] = str(dest.resolve())
    return c


def pixel_job(job, base, output, fit_only=False, make_plot=True):
    c = configure(job, base, output, fit_only)
    if fit_only:
        return
    return predict(c, base, output, make_plot)


def predict(c, base, output, make_plot=True):
    start, end = window(c)
    table = read_inputs(base / c["inputs"])
    table = table[(table.slot_utc >= start) & (table.slot_utc < end)]
    est = Estimator(c, base)
    result, state = est.run(table)
    save_run(result, state, output)
    if make_plot:
        from .plots import plot_curve

        plot_curve(result, output / "curve.png")
    return result


def save_run(result, state, output):
    output.mkdir(parents=True, exist_ok=True)
    result.to_csv(output / "curve.csv", index=False)
    (output / "state.json").write_text(state.dump() + "\n", encoding="utf8")
    write_json(
        output / "summary.json",
        dict(
            pixel_id=result.pixel_id.iloc[0],
            slots=len(result),
            updated=int(result.updated.sum()),
            lst_valid=int(result.lst_valid.sum()),
            first_slot_utc=result.slot_utc.iloc[0].isoformat(),
            last_slot_utc=result.slot_utc.iloc[-1].isoformat(),
            emissivity=float(result.emissivity.iloc[0]),
            model_id=state.config_id,
        ),
    )


def select_jobs(config, base, bbox=None, start=None, end=None):
    """Select registered pixels by centre coordinate, with an optional UTC time override."""
    jobs = config.get("jobs", {"pixel": config})
    result = {}
    for key, c in jobs.items():
        if not re.fullmatch("[A-Za-z0-9_-]+", key):
            raise ValueError("Job keys must be simple directory names")
        (geo,) = pd.read_csv(base / c["geometry"]).itertuples(index=False)
        if bbox:
            w, s, e, n = bbox
            if not (w <= geo.longitude <= e and s <= geo.latitude <= n):
                continue
        c = c.copy()
        if start or end:
            a, b = window(c)
            c.pop("slots", None)
            c.update(start_utc=start or a.isoformat(), end_utc=end or b.isoformat())
        a, b = window(c)
        c["slots"] = int((b - a) / STEP)
        result[key] = c
    if not result:
        raise ValueError("No registered pixels in the requested region")
    return result
