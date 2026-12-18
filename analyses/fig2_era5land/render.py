"""Five events sharing a civil-day axis, with three days of context after the boundary."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator


def draw(events, hourly, daily, out):
    navy, green, purple, orange, red = "#173A54", "#14665D", "#72489A", "#B6351B", "#A51D3D"
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 8,
            "axes.labelsize": 8,
            "axes.spines.right": False,
            "axes.spines.top": False,
            "axes.edgecolor": navy,
            "text.color": navy,
            "axes.labelcolor": navy,
            "ytick.color": navy,
            "xtick.color": navy,
            "pdf.fonttype": 42,
            "legend.frameon": False,
        }
    )
    fig = plt.figure(figsize=(8.5, 11.3))
    grid = fig.add_gridspec(len(events), 1, left=0.09, right=0.986, bottom=0.053, top=0.918, hspace=0.58)
    for i, e in enumerate(events.itertuples()):
        a, b = grid[i, 0].subgridspec(2, 1, height_ratios=(1.7, 1), hspace=0.11).subplots(sharex=True)
        t = hourly.loc[hourly.event_id == e.event_id]
        w = daily.loc[daily.event_id == e.event_id]
        a.set_title(f"{chr(97 + i)}     {e.name}", loc="left", fontsize=10, fontweight="bold")
        a.set_title(e.event_date, loc="right", fontsize=8, fontweight="bold")
        a.text(
            15 / 18 - 0.01,
            1.06,
            "Event date",
            transform=a.transAxes,
            ha="right",
            va="bottom",
            weight="bold",
            color=red,
        )
        for ax in (a, b):
            ax.set_xlim(-15, 3)
            ax.axvspan(0, 3, fc="#EDF2F4", lw=0, zorder=-3)
            ax.axvline(0, color=red, ls=(0, (4, 2.6)), lw=1.1, zorder=6)
            ax.yaxis.set_major_locator(MaxNLocator(3))
            ax.tick_params(length=2.5, pad=3, labelsize=7.2)
        a.tick_params(axis="x", bottom=False, labelbottom=False)
        a.set_ylabel("2 m T (°C)")
        b.set_ylabel("TP (mm d⁻¹)")
        x = t.day.to_numpy()
        y = t.actual_T2m_C.to_numpy()
        q = t.historical_Q90_T2m_C.to_numpy()
        (mean,) = a.plot(
            x, t.historical_mean_T2m_C, color=green, lw=1.0, ls=(0, (3, 2)), label="30-year mean"
        )
        (p90,) = a.plot(x, q, color=purple, lw=1.0, ls=(0, (3, 2)), label="Historical P90")
        (line,) = a.plot(x, y, color=navy, lw=1.1, label="2 m air temperature")
        above = a.fill_between(
            x, q, y, where=y >= q, interpolate=True, color=orange, alpha=0.50, lw=0, label="Above P90"
        )
        x = w.day + 0.5
        rain = b.bar(x, w.plot_rain_mm, color="#377C9E", width=0.68, label="Rain")
        snow = b.bar(
            x,
            w.plot_snow_mm,
            bottom=w.plot_rain_mm,
            color="#A486BC",
            width=0.68,
            label="Snow (water equivalent)",
        )
        b.plot(x, w.historical_mean_TP_mm, color=green, lw=1.0, ls=(0, (3, 2)))
        b.plot(x, w.historical_Q90_TP_mm, color=purple, lw=1.0, ls=(0, (3, 2)))
        b.set_ylim(bottom=0)
        b.set_xticks(x, [s[5:] for s in w.date])
    b.set_xlabel("Date", labelpad=5)
    fig.legend(
        handles=[line, mean, p90, above, rain, snow],
        ncol=3,
        loc="upper center",
        bbox_to_anchor=(0.53, 0.993),
        fontsize=8.6,
        handlelength=2.6,
        columnspacing=4,
    )
    for ext in ("pdf", "png"):
        fig.savefig(out / f"Figure_2_ERA5_Land.{ext}", dpi=300)
    plt.close(fig)
