# Technical Guide

[Quick start](../README.md) · [Input files](data.md) · [Download checklist](downloads.md)

Run commands from the project root. Install the Python dependencies once with `python -m pip install -r requirements.txt`.

## Entry points

| Task | Command | Output folder |
| --- | --- | --- |
| Run the bundled example | `python reproduce.py` | `outputs/reference/` plus both figures |
| Rebuild the paper cases with local data and RTTOV | `python reproduce.py --raw` | `outputs/paper_raw/` plus both figures |
| Run Figure 2 independently | `python analyses/fig2_era5land/run.py` | `outputs/fig2/` |
| Run Figure 3 independently | `python analyses/fig3_resampling/run.py` | `outputs/fig3/` |

For Figure 3, add `--curve outputs/paper_raw/gyirong_2026/curve.csv` to use the reconstructed record. List package commands with `python -m fy4b_lst --help`.

## Calibration modes

For a new region, copy [new_region.json](../examples/new_region.json) to `examples/study.local.json`. Set the [pixel catalogue](../data/geometry/pixels.csv), [input paths](data.md#process-local-products), time zone and `bbox` (west, south, east, north). The top-level `start` and `end` control the output period. All date ranges include the start and exclude the end.

| Mode | Choose it when you have | Fits new parameters? |
| --- | --- | --- |
| `auto` (default) | Earlier observations and a calibration period you can specify | Yes |
| `prefix` | One continuous record whose first part you can reserve for calibration | Yes |
| `frozen` | Saved parameters for the same pixels and geometry | No |

For output from **11 to 25 August 2026**, set `start` to `2026-08-11` and `end` to `2026-08-26`. Replace the value of `calibration` in the JSON file with **one** of the following objects.

**`auto` — fit from historical data.** This example uses 11–25 August 2025. Set the calibration start date and choose an end date no later than the output start. The end defaults to the output start.

```json
{"mode": "auto", "start": "2025-08-11", "end": "2025-08-26"}
```

**`prefix` — reserve the start of a continuous record.** Supply data for 1–25 August 2026. The first ten days are used for calibration, and output begins on 11 August. Use the same input for both periods and omit `calibration.files`.

```json
{"mode": "prefix", "start": "2026-08-01"}
```

**`frozen` — reuse an existing fit.** The example expects `outputs/fit/<pixel_id>/parameters.json` for each selected pixel. These parameters must have been fitted before the output period. Paths in JSON are relative to the configuration file.

```json
{"mode": "frozen", "models": "../outputs/fit"}
```

### Run a regional job

After preparing the instrument files, build the local tables once and run your selected configuration.

```sh
python -m fy4b_lst srf
python -m fy4b_lst run --config examples/study.local.json --out outputs/study
```

To save a fit separately, choose `auto` or `prefix` for the first command below. The second command uses `--models` to select `frozen` automatically, overriding the mode in the file. Command-line paths are relative to the working directory.

```sh
python -m fy4b_lst fit --config examples/study.local.json --out outputs/fit
python -m fy4b_lst run --config examples/study.local.json --models outputs/fit --out outputs/study
```

**Paper cases.** Use `python reproduce.py` for archived curves or `python reproduce.py --raw` to rebuild them with the bundled paper models. The regional `frozen` option expects a per-pixel fit directory created by a regional job.

## Where to find the code

| Task | Files |
| --- | --- |
| Start a run and read command-line options | [reproduce.py](../reproduce.py), [`__main__.py`](../fy4b_lst/__main__.py), [package version](../fy4b_lst/__init__.py) |
| Select pixels and run jobs | [catalog.py](../fy4b_lst/catalog.py), [jobs.py](../fy4b_lst/jobs.py) |
| Read FY-4B scenes and prepare pixel records | [agri.py](../fy4b_lst/agri.py), [raw.py](../fy4b_lst/raw.py) |
| Load meteorological data and call RTTOV | [profiles.py](../fy4b_lst/profiles.py), [rttov_worker.py](../fy4b_lst/rttov_worker.py) |
| Manage instrument tables, emissivity and daylight flags | [radiance.py](../fy4b_lst/radiance.py), [emissivity.py](../fy4b_lst/emissivity.py), [solar.py](../fy4b_lst/solar.py) |
| Fit parameters and run the temperature estimator | [calibration.py](../fy4b_lst/calibration.py), [estimation.py](../fy4b_lst/estimation.py), [pipeline.py](../fy4b_lst/pipeline.py) |
| Process one record at a time | [stream.py](../fy4b_lst/stream.py), [streaming example](../examples/streaming.py) |
| Check paper cases and generate plots and reports | [paper.py](../fy4b_lst/paper.py), [plots.py](../fy4b_lst/plots.py), [report.py](../fy4b_lst/report.py) |
| Analyse ERA5-Land data for Figure 2 | [run.py](../analyses/fig2_era5land/run.py), [render.py](../analyses/fig2_era5land/render.py) |
| Resample the FY-4B record for Figure 3 | [run.py](../analyses/fig3_resampling/run.py), [render.py](../analyses/fig3_resampling/render.py) |

## Outputs and streaming

In each pixel folder, open `curve.png` for a quick look or `curve.csv` for the time series. The `bt_q50_k` and `lst_q50_k` fields are medians in kelvin. The `q05` and `q95` fields give the interval bounds. Check `updated` for an observation update and `lst_valid` for LST availability.

Keep `parameters.json` to reuse a fit and `state.json` to resume a stream. Send one [prepared row](data.md#prepared-csv-or-database-rows) per pixel per 15-minute UTC slot to `PixelStream.advance`. Save the returned result and checkpoint together. The [streaming example](../examples/streaming.py) shows how to restart using local Gyirong inputs.
