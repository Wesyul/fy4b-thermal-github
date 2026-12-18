"""Render the sampling figure (Fig. 3) from the accompanying time series; all times use NPT."""

from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.offsetbox import AnchoredOffsetbox, DrawingArea, HPacker, TextArea, VPacker

out = Path(__file__).resolve().parents[2] / "outputs" / "fig3"
src = out
W = 183.0
LEGEND_PT = 7.65
FILENAME = "Figure_3_Gyirong_sampling"
EDGE = "#352B45"


def marker_size(shape, diameter, edge_width, white_rim=False):
    # Equalise the area enclosed by the visible contour, including mitered corners.
    # For white rims the visible contour lies on the inner edge of the stroke.
    r = edge_width if white_rim else -edge_width
    if shape == "o":
        return diameter + r
    if shape == "D":
        return diameter * np.sqrt(np.pi) / 2 + r
    if shape == "^":
        return diameter * np.sqrt(np.pi / 2) + r * (1 + np.sqrt(5)) / 2
    raise ValueError(shape)


DIAM = {"overview": 5.53, "key": 5.72, "detail": 6.97, "summary": 5.78}

text = "#172632"
gray = "#354650"
navy = "#173A54"
slate = "#466181"
teal = "#14665D"
warm = "#B6351B"
collapse = "#A51D3D"
symbols = {"MODIS": ("o", "#316D7D"), "Landsat": ("^", "#A56D3B"), "Sentinel-3": ("D", "#715D83")}
platforms = {
    "Terra/MODIS": ("MODIS", False),
    "Aqua/MODIS": ("MODIS", True),
    "Landsat 8": ("Landsat", False),
    "Landsat 9": ("Landsat", True),
    "S3A": ("Sentinel-3", False),
    "S3B": ("Sentinel-3", True),
}
yer = {2024: slate, 2025: teal, 2026: warm}
ORANGE = "#F0A277"
PALE = "#FBE8DC"


def setup():
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["DejaVu Sans", "Arial", "Liberation Sans"],
            "font.size": 7.4,
            "axes.labelsize": 8.1,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": False,
            "axes.edgecolor": gray,
            "axes.linewidth": 0.80,
            "axes.labelpad": 3.5,
            "text.color": text,
            "axes.labelcolor": text,
            "xtick.labelsize": 7.35,
            "ytick.labelsize": 7.35,
            "xtick.color": gray,
            "ytick.color": gray,
            "xtick.labelcolor": text,
            "ytick.labelcolor": text,
            "xtick.major.width": 0.72,
            "ytick.major.width": 0.72,
            "xtick.major.pad": 2.6,
            "ytick.major.pad": 2.5,
            "xtick.major.size": 2.7,
            "ytick.major.size": 2.7,
            "legend.frameon": False,
            "legend.fontsize": LEGEND_PT,
            "pdf.fonttype": 42,
            "svg.fonttype": "none",
            "svg.hashsalt": "thermal-figures-1216",
            "figure.facecolor": "white",
            "savefig.facecolor": "white",
            "path.simplify": False,
            "lines.solid_capstyle": "round",
            "lines.solid_joinstyle": "round",
        }
    )


def head(ax, letter, title, offset=-15, pad=5):
    for label, x, size in [(letter, offset, 10.8), (title, 0, 9.45)]:
        ax.annotate(
            label,
            (0, 1),
            xycoords="axes fraction",
            xytext=(x, pad),
            textcoords="offset points",
            va="bottom",
            ha="left",
            weight="bold",
            fontsize=size,
            annotation_clip=False,
        )


def new(h):
    return plt.figure(figsize=(W / 25.4, h / 25.4), dpi=150)


def pub(fig, name):
    fig.canvas.draw()
    ren = fig.canvas.get_renderer()
    for ax in fig.axes:
        for o in (
            *ax.texts,
            *ax.get_xticklabels(),
            *ax.get_yticklabels(),
            ax.xaxis.label,
            ax.yaxis.label,
        ):
            if not o.get_visible() or not o.get_text():
                continue
            b = o.get_window_extent(ren)
            if min(b.width, b.height) > 0 and (
                b.x0 < -1 or b.x1 > fig.bbox.x1 + 1 or b.y0 < -1 or b.y1 > fig.bbox.y1 + 1
            ):
                raise RuntimeError(f"Clipped text: {o.get_text()}, {b}")
    ax = fig.axes[0]
    hdr = next(artist for artist in ax.artists if artist.get_gid() == "sampling-legend")
    kb = hdr.get_window_extent(ren)
    title = next(t for t in ax.texts if t.get_text() == "Gyirong").get_window_extent(ren)
    assert kb.y1 <= title.y1 + 0.5 and kb.x0 > title.x1 and kb.y0 > ax.bbox.y1 + 2
    for ext in ("pdf", "png"):
        fig.savefig(out / (name + "." + ext), dpi=320, facecolor="white")
    plt.close(fig)


rule = "#ADBDC7"


def marks(ax, x, y, shape, color, size, open_marker=False, z=5):
    """Sizes in points. Plot all marks at their true time and LST."""
    if open_marker:
        ax.plot(
            x,
            y,
            ls="none",
            marker=shape,
            mfc="white",
            mec="white",
            mew=1.9,
            ms=size,
            zorder=z - 0.1,
            clip_on=False,
        )
    (artist,) = ax.plot(
        x,
        y,
        ls="none",
        marker=shape,
        mfc="white" if open_marker else color,
        mec=color if open_marker else "white",
        mew=1.16 if open_marker else 0.68,
        ms=size,
        zorder=z,
        clip_on=False,
    )
    return artist


def series(ax, t, temp, lw):
    ax.axhline(10, ls=(0, (3.6, 2.35)), lw=0.65, color=gray, zorder=1.9)
    ax.fill_between(t, 10, temp, where=temp >= 10, interpolate=True, color=ORANGE, lw=0, zorder=1.4)
    ax.plot(t, temp, lw=lw, color=navy, zorder=2)
    ax.set_ylabel("Land surface T (°C)")
    ax.yaxis.set_label_coords(-0.061, 0.50)


def sample_legend(ax, handles, x=1, y=1.025, hl=1.35, pad=1.05):
    return ax.legend(
        handles=handles,
        loc="lower right",
        bbox_to_anchor=(x, y),
        ncol=len(handles),
        borderaxespad=0,
        borderpad=0.25,
        handlelength=hl,
        handletextpad=0.4,
        columnspacing=pad,
        fontsize=LEGEND_PT,
    )


def header(ax):
    # The legend and title share the same top anchor, with a small optical inset for the keys.
    for lbl, x, size in [("a", -15, 10.8), ("Gyirong", 0, 9.45)]:
        ax.annotate(
            lbl,
            xy=(0, 1),
            xycoords="axes fraction",
            xytext=(x, 27.0),
            textcoords="offset points",
            fontsize=size,
            weight="bold",
            ha="left",
            va="top",
            annotation_clip=False,
        )

    def word(label):
        return TextArea(label, textprops=dict(fontsize=LEGEND_PT, weight="normal", color=text))

    def combine(elements, space):
        return HPacker(children=elements, align="center", pad=0, sep=space)

    def entry(label, platform):
        mission, op = platforms[platform]
        mk, hue = symbols[mission]
        box = DrawingArea(8.3, 8.5, 0, 0)
        diamond = mission == "Sentinel-3"
        stroke = 0.60 if diamond else (0.91 if op else 0.36)
        ms = marker_size(mk, DIAM["key"], stroke)
        box.add_artist(
            Line2D(
                [4.15],
                [4.25],
                ls="none",
                marker=mk,
                ms=ms,
                mfc="none" if op else hue,
                mec=EDGE if diamond else hue,
                mew=stroke,
            )
        )
        return combine([box, word(label)], 1.05)

    def item(name, pair):
        return combine([word(name)] + [entry(label, k) for label, k in pair], 3.8)

    groups = [
        item("MODIS", [("Terra", "Terra/MODIS"), ("Aqua", "Aqua/MODIS")]),
        item("Landsat", [("8", "Landsat 8"), ("9", "Landsat 9")]),
        item("Sentinel-3", [("3A", "S3A"), ("3B", "S3B")]),
    ]
    line = DrawingArea(14, 8.5, 0, 0)
    line.add_artist(Line2D([0.25, 13.75], [4.25, 4.25], color=navy, lw=1.12))
    sw = DrawingArea(13, 8.5, 0, 0)
    sw.add_artist(mpl.patches.Rectangle((0, 1.45), 13, 5.6, lw=0, fc=ORANGE))
    upper = combine(
        [combine([line, word("FY-4B · 15 min")], 3.5), combine([sw, word("LST ≥ 10 °C")], 3.5)], 14
    )
    lower = combine(groups, 14)
    block = VPacker(children=[upper, lower], align="right", pad=0, sep=1.95)
    key = AnchoredOffsetbox(
        loc="upper right",
        child=block,
        frameon=False,
        pad=0,
        borderpad=0,
        bbox_to_anchor=(1, 1 + 25.5 / (ax.get_position().height * ax.figure.get_figheight() * 72)),
        bbox_transform=ax.transAxes,
    )
    key.set_gid("sampling-legend")
    ax.add_artist(key)


def draw_overpasses(rows, data):
    for index, (system, (mk, hue)) in enumerate(symbols.items()):
        g = data.loc[data.schedule == system].sort_values("time").copy()
        g["marker_x"] = g.day
        for op in (False, True):
            part = g.loc[g.platform.map(lambda p: platforms[p][1]) == op]
            if part.empty:
                continue
            y = np.full(len(part), 3 + index, dtype=float)
            diamond = system == "Sentinel-3"
            stroke = 0.52 if diamond else (0.90 if op else 0.32)
            size = marker_size(mk, DIAM["overview"], stroke, white_rim=not op and not diamond)
            if op and not diamond:
                rows.plot(
                    part.marker_x,
                    y,
                    ls="none",
                    marker=mk,
                    ms=size,
                    mfc="none",
                    mec="white",
                    mew=1.38,
                    zorder=5.5,
                    clip_on=False,
                )
            (artist,) = rows.plot(
                part.marker_x,
                y,
                ls="none",
                marker=mk,
                ms=size,
                mfc="none" if op else hue,
                mec=EDGE if diamond else (hue if op else "white"),
                mew=stroke,
                zorder=6 if op else 5,
                clip_on=False,
            )
            artist.set_gid("overpass-" + system + ("-open" if op else "-solid"))


def overview(ax, rows, data, periods):
    both = [ax, rows]
    for a in both:
        a.set_xlim(0, 15)
        a.axvspan(13, 14, fc="#E6EFF3", lw=0, zorder=-2)
    for p, q in periods:
        rows.axvspan(p, q, fc="#FBD6BF", lw=0, zorder=-1)
    ref = data.query('schedule=="15min"')
    series(ax, ref.day.to_numpy(), ref.FY_LST_C.to_numpy(), 0.88)
    ax.set(ylim=(-36, 20), yticks=(-30, -10, 10), xticks=[])
    ax.spines["bottom"].set_visible(False)
    header(ax)
    names = ["1 h", "4 h", "12 h", "MODIS", "Landsat 8/9", "Sentinel-3"]
    rows.set(
        ylim=(5.58, -0.54),
        yticks=range(6),
        yticklabels=names,
        xticks=np.arange(15) + 0.5,
        xticklabels=[f"08-{n:02d}" for n in range(11, 26)],
    )
    rows.set_xlabel("Date", labelpad=2.3)
    rows.tick_params(axis="y", length=0, pad=4, labelsize=LEGEND_PT)
    rows.tick_params(axis="x", length=2.2, labelsize=6.73)
    rows.spines["left"].set_visible(False)
    for i in range(6):
        rows.axhline(i, color="#B7C4CD" if i < 3 else "#D2DDE2", lw=0.43, zorder=0.2)
    rows.axhline(2.5, color=rule, lw=0.62)
    for i, key in enumerate(["60min", "240min", "720min"]):
        g = data.loc[data.schedule == key]
        high = g.daylight & (g.FY_LST_C >= 10)
        rows.vlines(g.day, i - 0.295, i + 0.295, lw=0.38 if i == 0 else 0.65, color=slate, zorder=2)
        rows.vlines(g.loc[high, "day"], i - 0.36, i + 0.36, lw=1.05, color=warm, zorder=2.2)
    draw_overpasses(rows, data)


def detail(ax, data, periods):
    ref = data.loc[(data.schedule == "15min") & (data.hour >= 5.5) & (data.hour <= 18.5)]
    pts = data.loc[
        (data.hour >= 0)
        & (data.hour < 24)
        & data.daylight
        & data.schedule.isin(["240min", "MODIS", "Sentinel-3"])
    ]

    for p, q in periods:
        if 13 <= p < 14:
            ax.axvspan(24 * (p - 13), 24 * (q - 13), fc=PALE, lw=0, zorder=-1)
    series(ax, ref.hour.to_numpy(), ref.FY_LST_C.to_numpy(), 1.13)
    ax.set(
        xlim=(6, 18),
        ylim=(-12.3, 19.8),
        yticks=[-10, 0, 10],
        xticks=np.arange(6, 19, 2),
        xticklabels=[f"{k:02d}:00" for k in range(6, 19, 2)],
    )
    ax.set_xlabel("Time", labelpad=2.3)
    head(ax, "b", "08-24")
    g = pts.loc[pts.schedule == "240min"]
    marks(ax, g.hour, g.FY_LST_C, "s", slate, 5.9, True)
    for p in pts.loc[pts.schedule != "240min"].itertuples():
        system, op = platforms[p.platform]
        mk, hue = symbols[system]
        ms = marker_size(mk, DIAM["detail"], 1.16 if op else 0.68, white_rim=not op)
        artist = marks(ax, p.hour, p.FY_LST_C, mk, hue, ms, op, z=6)
        artist.set_gid("detail-" + system + ("-open" if op else "-solid"))
    sample_legend(
        ax,
        [Line2D([], [], marker="s", ls="none", ms=5.5, mfc="white", mec=slate, mew=1.15, label="4 h")],
        hl=1.18,
    )
    peak = ref.loc[ref.FY_LST_C.idxmax()]
    final = pts.loc[pts.loc[pts.schedule == "240min", "FY_LST_C"].idxmax()]
    gap = peak.FY_LST_C - final.FY_LST_C

    xend = 13.10
    for point, color in [(peak, warm), (final, slate)]:
        ax.plot(
            (point.hour, xend),
            (point.FY_LST_C,) * 2,
            color=color,
            lw=0.75,
            ls=(0, (1.36, 1.7)),
            zorder=2.6,
        )
    ax.annotate(
        "",
        xy=(xend, peak.FY_LST_C),
        xytext=(xend, final.FY_LST_C),
        arrowprops=dict(
            arrowstyle="<->", color=warm, lw=0.93, shrinkA=0.1, shrinkB=0.1, mutation_scale=8
        ),
    )
    ax.text(
        xend + 0.20,
        14.2,
        f"{gap:.2f} K",
        ha="left",
        va="center",
        color=warm,
        fontsize=9.2,
        weight="bold",
    )


def peaks(ax):
    data = pd.read_csv(src / "Fig3_peaks.csv")
    ref = data.FY_reference_full_15d_C.iloc[0]
    head(ax, "c", "Mean daily maximum LST")
    ax.set(
        xlim=(-0.70, 7.65),
        ylim=(len(data) - 0.5, -0.55),
        yticks=np.arange(len(data)),
        yticklabels=data.label,
        xticks=(0, 2, 4, 6),
        xlabel="Temperature (°C)",
    )
    ax.tick_params(axis="y", length=0, pad=5, labelsize=LEGEND_PT)
    ax.axvline(ref, color=rule, lw=0.6, zorder=0)
    ax.axhline(7.5, color=rule, lw=0.58)
    dx = 0.947
    ax.annotate(
        "Difference (K)",
        (dx, 1),
        xycoords="axes fraction",
        xytext=(0, 5),
        textcoords="offset points",
        ha="center",
        va="bottom",
        color=warm,
        fontsize=LEGEND_PT,
        weight="semibold",
    )
    for i, row in data.iterrows():
        val = row.mean_daily_sampled_peak_C
        if i:
            ax.plot([val, ref], [i, i], color=navy, lw=0.84, ls=(0, (2.4, 1.6)))
            ax.scatter(ref, i, s=22, edgecolor=navy, facecolor="white", lw=0.9, zorder=3)
        if row.schedule in symbols:
            mk, hue = symbols[row.schedule]
            ms = marker_size(mk, DIAM["summary"], 0.68, white_rim=True)
            artist = marks(ax, val, i, mk, hue, ms, False, z=4)
            artist.set_gid("mean-" + row.schedule)
        else:
            ax.scatter(val, i, s=24, color=navy, lw=0, zorder=4)
        ax.text(
            val - 0.13,
            i,
            f"{val:.2f}",
            ha="right",
            va="center",
            fontsize=8.1,
            color=navy,
            weight="normal" if i else "bold",
        )
        ax.text(
            dx,
            i,
            f"{row.window_gap_K:.2f}",
            transform=ax.get_yaxis_transform(),
            ha="center",
            va="center",
            color=warm,
            fontsize=8.6,
        )
    sample_legend(
        ax,
        [
            Line2D([], [], color=navy, marker="o", ls="none", ms=4.3, label="Fixed intervals"),
            Line2D([], [], color=navy, marker="o", ls="none", ms=4.3, mfc="white", label="FY-4B (15 d)"),
        ],
        x=0.861,
        y=1.025,
        hl=1.05,
        pad=1.1,
    )


def fig3():
    setup()
    height = 180
    fig = new(height)

    def panel(top, h):
        return fig.add_axes([0.166, 1 - (top + h) / height, 0.802, h / height])

    data = pd.read_csv(src / "Fig3_samples.csv.gz")
    data["time"] = pd.to_datetime(data.time_NPT, format="mixed")
    first = pd.Timestamp("2026-08-11", tz="Asia/Kathmandu")
    data["day"] = (data.time - first).dt.total_seconds() / 86400
    data["hour"] = (data.day - 13) * 24
    periods = pd.read_csv(src / "Fig3_intervals.csv")
    periods = [
        tuple((pd.Timestamp(t) - first).total_seconds() / 86400 for t in r) for r in periods.values
    ]
    overview(panel(14.5, 26.5), panel(41.5, 24.5), data, periods)
    detail(panel(82, 30.5), data, periods)
    peaks(panel(129, 40))
    pub(fig, FILENAME)


if __name__ == "__main__":
    fig3()
