"""Figure 2, independent of the FY-4B reconstruction. All statistics use civil days."""

from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "outputs/fig2"


def load_inputs(event):
    with np.load(HERE / (event.event_id + ".npz"), allow_pickle=False) as a:
        index = pd.to_datetime(a["utc_s"], unit="s", utc=True)
        temp = pd.Series(a["t2m_C"], index=index)
        wet = pd.DataFrame({k: a[k] for k in ("rain_proxy", "sf", "tp")}, index=index)
    return temp, wet


def hourly_bins(wet, date):
    """Allocate UTC end-labelled hourly amounts to local hours by temporal overlap."""
    t0 = (date - pd.Timedelta(days=15)).tz_convert("UTC")
    index = pd.date_range(t0.ceil("h"), periods=433, freq="h")
    v = wet.reindex(index).to_numpy()
    fraction = date.utcoffset().total_seconds() / 3600 % 1
    if fraction:
        return fraction * v[:-1] + (1 - fraction) * v[1:]
    return v[1:]


def climatology(temp, i, n):
    # Centre each of five calendar dates using its own historical mean at the same hour.
    samples = np.array([[year[k * 24 : k * 24 + n] for k in range(5)] for year in temp[i + 1 : i + 31]])
    means = samples.mean(0)
    p90 = means[2] + np.quantile((samples - means).reshape(150, n), 0.9, axis=0)
    return means[2], p90


def compute(event):
    series, wet = load_inputs(event)
    date = pd.Timestamp(event.event_date, tz=ZoneInfo(event.timezone))
    shift = -0.006 * (event.target_height_m - event.model_height_m)
    years = [date - pd.DateOffset(years=k) for k in range(61)]
    temp = []
    for day in years:
        first = (day - pd.Timedelta(days=17)).tz_convert("UTC").ceil("h")
        t = pd.date_range(first, periods=22 * 24, freq="h")
        temp.append(series.reindex(t).to_numpy())
    bins = np.array([hourly_bins(wet, y) for y in years[:31]])
    if not np.isfinite(bins).all():
        raise ValueError(f"Incomplete precipitation for {event.event_id}")
    metrics = []
    for i, day in enumerate(years[:31]):
        n = 432 if i == 0 else 360
        actual = temp[i][48 : 48 + n]
        mean, p90 = climatology(temp, i, n)
        if not np.isfinite([actual, mean, p90]).all():
            raise ValueError(f"Incomplete temperature for {event.event_id} in {day.year}")
        if i == 0:
            start = (date - pd.Timedelta(days=15)).tz_convert("UTC").ceil("h")
            times = pd.date_range(start, periods=n, freq="h").tz_convert(date.tz)
            hourly = pd.DataFrame(
                dict(
                    event_id=event.event_id,
                    time_local=times,
                    day=(times - date).total_seconds() / 86400,
                    actual_T2m_C=actual + shift,
                    historical_mean_T2m_C=mean + shift,
                    historical_Q90_T2m_C=p90 + shift,
                )
            )
        for depth in (3, 15):
            w = slice(360 - 24 * depth, 360)
            delta = actual[w] - p90[w]
            rain, snow, _ = bins[i, w].sum(0)
            metrics.append(
                dict(
                    event_id=event.event_id,
                    year=day.year,
                    window_days=depth,
                    H=int((delta > 0).sum()),
                    E90_C_h=np.maximum(delta, 0).sum(),
                    R_mm=rain,
                    SF_mm=snow,
                )
            )
    metrics = pd.DataFrame(metrics)
    records = []
    for depth, h in metrics.groupby("window_days"):
        a = h[["H", "E90_C_h", "R_mm", "SF_mm"]].to_numpy()
        diff = a[1:] - a[0]
        ranks = 100 * ((diff < -1.0e-8).mean(0) + 0.5 * (abs(diff) < 1.0e-8).mean(0))
        row = h.iloc[0].drop("year").to_dict()
        row.update(zip(["P_H", "P_E90", "P_R", "P_SF"], ranks))
        records.append(row)
    totals = bins.reshape(31, 18, 24, 3).sum(2)
    rain, sf, tp = totals[0].T
    daily = pd.DataFrame(
        dict(
            event_id=event.event_id,
            day=np.arange(-15, 3),
            date=pd.date_range(date - pd.Timedelta(days=15), periods=18).strftime("%Y-%m-%d"),
            actual_R_mm=rain,
            actual_TP_mm=tp,
            plot_rain_mm=np.maximum(tp - sf, 0),
            plot_snow_mm=sf,
            historical_mean_TP_mm=totals[1:, :, 2].mean(0),
            historical_Q90_TP_mm=np.quantile(totals[1:, :, 2], 0.9, axis=0),
        )
    )
    return pd.DataFrame(records), hourly, daily, metrics


def main():
    events = pd.read_csv(HERE / "events.csv")
    values = [compute(e) for e in events.itertuples(index=False)]
    summary, hourly, daily, past = [pd.concat(v, ignore_index=True) for v in zip(*values)]
    OUT.mkdir(exist_ok=True, parents=True)
    for tab, name in zip([summary, hourly, daily, past], ["summary", "hourly", "daily", "all_years"]):
        tab.to_csv(OUT / (name + ".csv"), index=False)
    pd.testing.assert_frame_equal(
        summary, pd.read_csv(ROOT / "tests/reference/fig2.csv"), check_dtype=False, rtol=0, atol=1e-5
    )
    from render import draw

    draw(events, hourly, daily, OUT)
    print("Figure 2: all five events and both windows verified", OUT)


if __name__ == "__main__":
    main()
