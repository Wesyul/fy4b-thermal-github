# FY-4B thermal reconstruction

[中文入门](README.zh-CN.md) · [Technical Guide](docs/technical-guide.md) · [Data and sources](docs/data.md) · [Downloads](docs/downloads.md)

Estimate pixel-scale brightness temperature (BT) and land surface temperature (LST) from FY-4B AGRI observations. Each 15-minute record includes a median, a conditional 90% interval and an update flag.

## Quick start

Open a terminal in the folder containing `reproduce.py`. Use Python 3.10 or 3.11.

```sh
python -m pip install -r requirements.txt
python reproduce.py
```

This example uses six archived temperature series for Gyirong and Gorkha. It runs offline after installation. Open `outputs/reference/` for the curves and `durations.csv`. The separate Figure 2 and Figure 3 analyses write to `outputs/fig2/` and `outputs/fig3/`.

## Use your own observations

For raw scenes, first [download the required products](docs/downloads.md) and [configure RTTOV 14.1](docs/data.md#run-from-local-scenes). RTTOV and the instrument files are supplied separately.

**Rebuild the paper records** with the included regional models and your local FY-4B scenes.

```sh
python reproduce.py --raw
```

Open `outputs/paper_raw/index.html` to review the results.

**Run a new region.** Copy [new_region.json](examples/new_region.json) to `examples/study.local.json`. Set the pixel catalogue, time zone and output dates. Choose a [calibration mode](docs/technical-guide.md#calibration-modes) (`auto`, `prefix` or `frozen`) and follow the [input checklist](docs/data.md#process-local-products).

```sh
python -m fy4b_lst srf
python -m fy4b_lst run --config examples/study.local.json --out outputs/study
```

Each pixel has a folder under `outputs/study/` with `curve.csv`, `curve.png` and a run summary. See the [Technical Guide](docs/technical-guide.md) for parameter reuse, streaming and individual figure commands.

## Tests

```sh
python -m unittest discover -s tests -v
```

Tests that require missing local files are marked as skipped. See [data credits](docs/data.md#data-credits) for the sources of the bundled data.
