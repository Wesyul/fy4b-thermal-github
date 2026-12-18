"""Select registered pixels and run the same estimator on each one."""

import re
from pathlib import Path

import numpy as np
import pandas as pd

from .jobs import configure, predict, window, write_json
from .pipeline import STEP
from .raw import prepare_input, raw_paths

ROOT = Path(__file__).resolve().parents[1]
GEO = [
    "pixel_id",
    "native_row",
    "native_col",
    "longitude",
    "latitude",
    "footprint_mean_elevation_m",
    "satellite_zenith_deg",
]


def pixel_rows(catalog, bbox):
    pixels = pd.read_csv(catalog, dtype={"pixel_id": str})
    if not set(GEO) <= set(pixels.columns):
        raise ValueError(f"Required geometry columns: {GEO}")
    if bbox:
        w, s, e, n = bbox
        if not (-180 <= w <= e <= 180 and -90 <= s <= n <= 90):
            raise ValueError("Expected a bounding box [west, south, east, north]")
        pixels = pixels.loc[pixels.longitude.between(w, e) & pixels.latitude.between(s, n)]
    if pixels.empty or pixels.pixel_id.duplicated().any():
        raise ValueError("Provide at least one matching pixel and unique pixel IDs")
    if not np.isfinite(pixels[GEO[1:]].to_numpy(float)).all():
        raise ValueError("Pixel geometry must be finite")
    for row in pixels.to_dict("records"):
        key = row["pixel_id"]
        if not isinstance(key, str) or not re.fullmatch("[A-Za-z0-9_-]+", key) or key.isdigit():
            raise ValueError("Use a non-numeric pixel ID consisting of letters, digits, - or _")
        if not (
            -180 <= row["longitude"] <= 180
            and -90 <= row["latitude"] <= 90
            and 0 <= row["satellite_zenith_deg"] < 90
            and all(0 <= row[k] < 2748 and row[k] == int(row[k]) for k in ("native_row", "native_col"))
        ):
            raise ValueError(f"Invalid location, view angle or native index for {key}")
        yield row


def emissivity_spec(row, catalog):
    key = row["pixel_id"]
    if pd.notna(row.get("epsilon13")):
        if not 0 < float(row["epsilon13"]) <= 1 or pd.isna(row.get("source")):
            raise ValueError("Specify 0 < epsilon13 <= 1 and its source")
        return dict(pixel_id=key, source=row["source"], value=float(row["epsilon13"]))
    if any(pd.isna(row.get(k)) for k in ["aster", "footprints"]):
        raise ValueError("Supply ASTER GED tile and footprint files, or epsilon13 and source")
    return dict(
        pixel_id=key,
        source="ASTER GED v3",
        weights=str(ROOT / "data/aster/ASTER_to_AGRI_C13_weights.csv"),
        aster=str((catalog.parent / row["aster"]).resolve()),
        footprints=str((catalog.parent / row["footprints"]).resolve()),
    )


def parse_date(value, zone):
    t = pd.Timestamp(value)
    if t.tzinfo is None:
        t = t.tz_localize(zone)
    return t.tz_convert("UTC")


def run_region(conf, base, out, args):
    zone = conf["timezone"]
    start = parse_date(args.start or conf["start"], zone)
    end = parse_date(args.end or conf["end"], zone)
    dates = dict(start_utc=start.isoformat(), end_utc=end.isoformat())
    window(dates)
    catalog = (base / conf["pixels"]).resolve()
    cal = conf.get("calibration", {})
    models = getattr(args, "models", None)
    mode = "frozen" if models else cal.get("mode", "auto")
    if mode not in ("auto", "prefix", "frozen"):
        raise ValueError("calibration.mode must be auto, prefix or frozen")
    if mode == "frozen":
        if args.action == "fit":
            raise ValueError("Choose auto or prefix for fit")
        model_dir = models or (base / cal["models"])
    else:
        if not cal.get("start"):
            raise ValueError("Choose a calibration.start before the requested period")
        first = parse_date(cal["start"], zone)
        last = parse_date(cal["end"], zone) if cal.get("end") else start
        window(dict(start_utc=first.isoformat(), end_utc=last.isoformat()))
        if last > start or (mode == "prefix" and ("files" in cal or last != start)):
            raise ValueError(
                "Training must precede the target. A prefix ends at target start and shares its input file."
            )
    for row in pixel_rows(catalog, args.bbox or conf.get("bbox")):
        key = row["pixel_id"]
        dest = (out / key).resolve()
        dest.mkdir(parents=True, exist_ok=True)
        print(f"Processing {key} ({mode})", flush=True)
        geometry = dest / "geometry.csv"
        pd.DataFrame([row], columns=GEO).to_csv(geometry, index=False)
        job = dict(
            **dates,
            site=key,
            timezone=zone,
            geometry=str(geometry),
            lut=str(ROOT / "parameters/agri/agri_c13_c14_luts.npz"),
            emissivity=emissivity_spec(row, catalog),
        )

        def prepare(source, begin, stop, folder):
            fields = dict(pixel_id=key, site=key, year=begin.tz_convert(zone).year)
            raw = dict(job, **raw_paths(source, base, **fields))
            raw.update(start_utc=begin.isoformat(), slots=int((stop - begin) / STEP))
            if "surface_levels_hpa" in source:
                raw["surface_levels_hpa"] = source["surface_levels_hpa"]
            return str(prepare_input(raw, base, folder, args.coef, args.worker))

        if "inputs" in conf:
            job["inputs"] = str(
                (base / conf["inputs"].format(pixel_id=key, year=start.tz_convert(zone).year)).resolve()
            )
        else:
            job["inputs"] = str(dest / "target/inputs.csv.gz")
        if mode == "frozen":
            job["parameters"] = str((model_dir / key / "parameters.json").resolve())
        else:
            training = dict(
                mode="prefix" if mode == "prefix" else "history",
                start_utc=first.isoformat(),
                end_utc=last.isoformat(),
            )
            for name in ("min_pixel_rows", "min_pixel_dates", "required_hours", "day_grouping"):
                if name in cal:
                    training[name] = cal[name]
            if "files" in cal:
                if not isinstance(cal["files"], list):
                    raise ValueError("calibration.files must be a list")
                training["files"] = [
                    str((base / name.format(pixel_id=key)).resolve()) for name in cal["files"]
                ]
            elif mode == "prefix":
                if "inputs" not in conf:
                    job["inputs"] = prepare(
                        conf, first, start if args.action == "fit" else end, dest / "target"
                    )
            elif "inputs" not in conf or any(k in cal for k in ("products", "data_dir", "observations")):
                training["files"] = [prepare({**conf, **cal}, first, last, dest / "training")]
            job["training"] = training
        fit_only = args.action == "fit"
        configured = configure(job, base, dest, fit_only)
        write_json(dest / "job.local.json", configured)
        if fit_only:
            continue
        if "inputs" not in conf and mode != "prefix":
            configured["inputs"] = prepare(conf, start, end, dest / "target")
        predict(configured, base, dest, not args.no_plots)
