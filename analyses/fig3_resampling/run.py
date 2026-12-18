"""Figure 3. Resample one FY-4B record, then compute daytime maxima."""

from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "outputs/fig3"
ZONE = "Asia/Kathmandu"


def resample(d, visits):
    times = pd.to_datetime(d.obs_mid_utc, format="mixed", utc=True).dt.tz_convert(ZONE)
    slots = pd.to_datetime(d.slot_utc, format="mixed", utc=True).dt.tz_convert(ZONE)
    if not pd.DatetimeIndex(slots).equals(
        pd.date_range("2026-08-11", periods=1440, freq="15min", tz=ZONE)
    ):
        raise ValueError("Expected the Gyirong 15-day window")
    if not np.isfinite(d.lst_q50_k).all() or d.daylight.dtype != bool:
        raise ValueError("Missing LST or invalid daylight flags")
    ref = pd.DataFrame(
        dict(
            schedule="15min",
            platform="FY-4B",
            time_NPT=times,
            FY_time=times,
            FY_LST_C=d.lst_q50_k - 273.15,
            daylight=d.daylight,
        )
    )
    tables = [ref]
    for minutes in (30, 60, 120, 240, 360, 480, 720):
        tables.append(ref.iloc[:: minutes // 15].assign(schedule=f"{minutes}min"))
    passes = visits.copy()
    passes["time_NPT"] = pd.to_datetime(passes.time_utc, format="mixed", utc=True).dt.tz_convert(ZONE)
    if passes.duplicated(["platform", "time_NPT"]).any():
        raise ValueError("Duplicate overpass")
    for key in ("MODIS", "Landsat", "Sentinel-3"):
        subset = passes[passes.schedule == key].sort_values("time_NPT")
        matches = []
        for p in subset.itertuples():
            separation = (times - p.time_NPT).abs()
            i = separation[times.dt.date == p.time_NPT.date()].idxmin()
            if separation[i] > pd.Timedelta(seconds=450):
                raise ValueError(f"Overpass too far from a same-day FY estimate: {p.source}")
            record = ref.loc[i].to_dict()
            record.update(schedule=key, platform=p.platform, time_NPT=p.time_NPT)
            matches.append(record)
        tables.append(pd.DataFrame(matches))
    return pd.concat(tables, ignore_index=True)


def summary(data, threshold=10.0):
    rows = []
    platforms = {"Landsat": "Landsat 8/9", "MODIS": "MODIS", "Sentinel-3": "Sentinel-3"}
    daily = []
    for name, table in data.groupby("schedule", sort=False):
        day = table[table.daylight]
        peaks = day.groupby(day.time_NPT.dt.date).FY_LST_C.max()
        if name == "15min":
            full = peaks
        paired = full.loc[peaks.index]
        if name in platforms:
            label = f"{platforms[name]} · {len(peaks)} d"
        else:
            minutes = int(name[:-3])
            label = f"{minutes} min" if minutes < 60 else f"{minutes // 60} h"
        daily.append(
            pd.DataFrame(
                dict(
                    schedule=name,
                    date=peaks.index,
                    maximum_C=peaks.to_numpy(),
                    reference_C=paired.to_numpy(),
                )
            )
        )
        rows.append(
            dict(
                schedule=name,
                threshold_C=threshold,
                paired_days=len(peaks),
                mean_daily_sampled_peak_C=peaks.mean(),
                mean_daily_FY_reference_peak_C=paired.mean(),
                peak_deficit_K=(paired - peaks).mean(),
                reference_high_days=int((full >= threshold).sum()),
                sampled_high_days=int((peaks >= threshold).sum()),
                high_samples=int((day.FY_LST_C >= threshold).sum()),
                all_times=len(table),
                daylight_times=len(day),
                FY_reference_full_15d_C=full.mean(),
                window_gap_K=full.mean() - peaks.mean(),
                label=label,
            )
        )
    return pd.DataFrame(rows), pd.concat(daily, ignore_index=True)


def intervals(data, x=10):
    """Threshold crossings for figure shading only."""
    ref = data[data.schedule == "15min"]
    y = ref.FY_LST_C.to_numpy()
    t = ref.time_NPT.to_list()
    above = (y >= x) & ref.daylight.to_numpy()
    edges = [t[0]] if above[0] else []
    for i in np.flatnonzero(above[1:] != above[:-1]):
        f = (x - y[i]) / (y[i + 1] - y[i]) if (y[i] >= x) != (y[i + 1] >= x) else 0.5
        edges.append(t[i] + (t[i + 1] - t[i]) * f)
    if above[-1]:
        edges.append(t[-1])
    return pd.DataFrame(dict(start_NPT=edges[::2], end_NPT=edges[1::2]))


def main():
    import argparse

    from render import fig3

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--curve",
        type=Path,
        default=ROOT / "tests/reference/gyirong_2026.csv.gz",
        help="Gyirong FY-4B estimates for Fig. 3. Defaults to the archived paper output.",
    )
    source = parser.parse_args().curve
    if not source.is_file():
        raise SystemExit(f"Missing curve: {source}")
    print("Figure 3 input curve:", source)
    data = resample(pd.read_csv(source), pd.read_csv(HERE / "overpasses.csv"))
    peaks, daily = summary(data)
    OUT.mkdir(exist_ok=True, parents=True)
    peaks.to_csv(OUT / "Fig3_peaks.csv", index=False)
    daily.to_csv(OUT / "daily.csv", index=False)
    data.to_csv(OUT / "Fig3_samples.csv.gz", index=False)
    intervals(data).to_csv(OUT / "Fig3_intervals.csv", index=False)
    pd.testing.assert_frame_equal(
        peaks, pd.read_csv(ROOT / "tests/reference/fig3.csv"), atol=1e-6, rtol=0
    )
    fig3()
    print("Figure 3: 11 schedules verified", OUT)


if __name__ == "__main__":
    main()
