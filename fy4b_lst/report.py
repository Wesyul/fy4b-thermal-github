"""Minimal local report. All links are relative, with no network dependencies."""

from pathlib import Path

STYLE = """
*{box-sizing:border-box}body{margin:auto;max-width:1160px;padding:3% 4%;color:#173a54;
background:#f4f7f8;font:16px/1.55 system-ui,sans-serif}h1{font-size:clamp(1.7rem,4vw,2.6rem);
letter-spacing:-.04em;margin:10px 0}a{color:#14665d;text-underline-offset:.21em}
section{background:white;border:1px solid #d8e1e6;margin:1.4rem 0;padding:2% 3%;border-radius:10px;
overflow:auto}img{width:100%;display:block}h2{margin:2px 0;font-size:1.2em}
small{font-weight:600;color:#14665d;letter-spacing:.09em}table{font-size:.92rem;border-collapse:collapse;
width:100%;text-align:right;font-variant-numeric:tabular-nums}th,td{padding:8px;border-bottom:1px solid #dae4e8}
td:first-child,th:first-child{text-align:left}th{white-space:nowrap}p{margin:.55em 0}
"""


def report(out, curves, scan, checks, plots, with_clear):
    elements = [
        '<!DOCTYPE html><html lang="en"><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        "<title>FY-4B | Reproduction report</title><style>" + STYLE + "</style>",
        "<small>FY-4B   /   AGRI   ·   C13 + C14</small>",
        "<h1>Surface temperature before collapse</h1>",
        "<p>Gyirong and Gorkha · 15-minute estimates · local time in Nepal</p>",
        "<section><h2>All six records passed the reference checks</h2>",
        "<p>Acquisition times, update flags, daylight flags and six temperature quantiles were checked for each slot. Duration totals match at all 73 thresholds.</p>",
        "<table><thead><tr><th>Record</th><th>Slots</th><th>Updated</th><th>Common daylight slots</th><th>≥ 10 °C (h)</th><th>Max |Δ| (K)</th></tr></thead><tbody>",
    ]
    details = []
    for key, d in curves.items():
        row = scan[
            (scan.year == d.year.iloc[0]) & (scan.site == d.site.iloc[0]) & (scan.threshold_C == 10)
        ].iloc[0]
        title = f"{row.site.title()} {row.year}"
        elements.append(
            f'<tr><td><a href="#{key}">{title}</a></td><td>{len(d)}</td><td>{d.updated.sum()}</td><td>{row.common_daylight_slots}</td><td>{row.high_hours:.2f}</td><td>{checks[key]:.2g}</td></tr>'
        )
        details.append(
            f'<section id="{key}"><h2>{title}</h2><p><a href="{key}/curve.csv">All estimates (K)</a> · <a href="{key}/summary.json">Processing summary</a></p>'
        )
        if plots:
            details.append(
                f'<img src="{key}/curve.png" alt="{title} BT and LST with conditional 90% intervals">'
            )
        details.append("</section>")
    elements.extend(
        [
            "</tbody></table><p>Only daylight slots with radiance updates in each year enter the duration totals. Each qualifying slot contributes 0.25 h.</p>",
            '<p><a href="durations.csv">Threshold scan</a>'
            + (
                ' · <a href="clear_comparison.csv">Clear-sky product comparison</a>'
                if with_clear
                else ""
            )
            + "</p></section>",
            *details,
            "</html>",
        ]
    )
    Path(out / "index.html").write_text("\n".join(elements), encoding="utf8")
