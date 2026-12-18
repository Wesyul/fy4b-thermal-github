"""Offline plots of estimates, including conditional intervals."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as dates
import matplotlib.pyplot as plt

NAVY = "#183c55"
RED = "#b6381f"


def plot_curve(d, path):
    fig, axes = plt.subplots(2, 1, figsize=(11, 4.7), sharex=True, layout="constrained")
    time = d.local_time
    for ax, prefix, title, color in zip(
        axes, ["bt", "lst"], ["C13 surface-leaving BT", "Land surface temperature"], [NAVY, RED]
    ):
        ax.fill_between(
            time,
            d[prefix + "_q05_k"] - 273.15,
            d[prefix + "_q95_k"] - 273.15,
            color=color,
            alpha=0.2,
            lw=0,
            label="Conditional 90% interval",
        )
        ax.plot(time, d[prefix + "_q50_k"] - 273.15, color=color, lw=1.2, label="Median")
        ax.set_ylabel("Temperature (°C)")
        ax.set_title(title, loc="left", weight="bold", fontsize=11)
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", alpha=0.25)
        ax.margins(x=0)
    axes[0].legend(loc="lower right", bbox_to_anchor=(1, 1), ncol=2, frameon=False, fontsize=9)
    tz = time.dt.tz
    loc = dates.AutoDateLocator(tz=tz)
    axes[-1].xaxis.set_major_locator(loc)
    axes[-1].xaxis.set_major_formatter(dates.ConciseDateFormatter(loc, tz=tz))
    axes[-1].set_xlabel(f"Local time ({tz})")
    fig.suptitle(
        f"{d.site.iloc[0]}   /   {d.pixel_id.iloc[0]}   /   {time.iloc[0]:%Y-%m-%d} – {time.iloc[-1]:%Y-%m-%d}",
        fontsize=12,
        weight="bold",
    )
    fig.savefig(path, dpi=200)
    plt.close(fig)
