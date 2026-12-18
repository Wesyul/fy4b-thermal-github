# Input files and data sources

Configuration paths are relative to their JSON file. See [downloads and local paths](downloads.md) for the required products. The meteorological subsets used for FY-4B and Figure 2 cover different time ranges and locations.

| Included path | Contents |
| --- | --- |
| data/paper | Time windows, input specifications, scalar emissivities and scan IDs |
| [parameters](../parameters/README.md) | Source information and expected file hashes |
| models | Two regional fits based on 2024 and 2025 |
| data/era5 | Twelve hourly point NetCDFs for the six FY-4B runs |
| data/aster, data/geometry | Spectral weights, pixel footprints and metadata |
| tests/reference | Archived temperature estimates and expected summary tables |
| analyses | Five meteorological subsets and a derived schedule of 94 overpasses |

## Data credits

The meteorological subsets in `data/era5/` and `analyses/fig2_era5land/` contain modified Copernicus Climate Change Service (C3S) information (2026). ERA5 and ERA5-Land are produced by ECMWF. The original products are available from the Copernicus Climate Data Store under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

- Hersbach et al. [ERA5 hourly data on pressure levels from 1940 to present](https://doi.org/10.24381/cds.bd0915c6) · [CDS licence record](https://cds.climate.copernicus.eu/api/catalogue/v1/collections/reanalysis-era5-pressure-levels).
- Muñoz Sabater, J. [ERA5-Land hourly data from 1950 to present](https://doi.org/10.24381/cds.e2161bac) · [CDS licence record](https://cds.climate.copernicus.eu/api/catalogue/v1/collections/reanalysis-era5-land).

Project processing included temporal and spatial subsetting, interpolation to pixel centres for the profile inputs, unit conversion and precipitation processing for Figure 2, and repackaging as NetCDF or NumPy arrays. Neither the European Commission nor ECMWF is responsible for the use of the data or for the analysis presented here.

The study team computed the archived temperature estimates using FY-4B AGRI observations from [NSMC](https://satellite.nsmc.org.cn/DataPortal/en/home/index.html), [RTTOV](https://nwp-saf.eumetsat.int/site/software/rttov/) and [ASTER GED v3](https://doi.org/10.5067/COMMUNITY/ASTER_GED/AG100.003). The [download guide](downloads.md) identifies the original data sources for the derived overpass schedule, including NASA MODIS, USGS Landsat and Copernicus Sentinel-3. The original providers' terms apply to their products.

## Process local products

Download the full-disc, 4 km FY-4B AGRI products from the Fengyun Satellite Data Service. Use one directory tree per product. Preserve the two UTC timestamps in each original filename. Supply L1 FDI and L2 CLM, CTT, CTP, CFR and CLP. The reader expects the 2748 × 2748 grid and the HDF5 layout used for the 105° E observations. A different projection or instrument needs its own navigation and calibration. Row and column are zero-based. Provide centre longitude and latitude in degrees, mean footprint elevation in metres and satellite zenith angle in degrees.

Use ERA5 hourly pressure-level data (10.24381/cds.bd0915c6) and ERA5-Land hourly fields (10.24381/cds.e2161bac) in NetCDF. Provide spatial interpolation neighbours and both UTC hours bracketing every observation. The supplied point extracts only apply to the original locations. Avoid overlapping time ranges for the same variable.

- t in K and q in kg/kg on 1, 2, 3, 5, 7, 10, 20, 30, 50, 70, 100, 125, 150, 175, 200, 225, 250, 300, 350, 400, 450, 500, 550, 600, 650 and 700 hPa.
- z as geopotential in m²/s² on 400–700 hPa at 50 hPa intervals. The chosen levels must bracket footprint height. To extend the pressure range, set surface_levels_hpa to the full ordered list of near-surface levels and supply matching t, q and z.
- ERA5-Land skt and t2m in K. Date coordinates are valid_time or time, level coordinates pressure_level or level, spatial coordinates latitude and longitude.

For ASTER GED v3, provide one AG100 v003 HDF5 tile covering the footprint and a WGS84 GeoJSON polygon with `pixel_id`. Alternatively, supply `epsilon13` and `source` in the pixel catalogue. Both paper sites already have emissivity values.

## Run from local scenes

Install the Python packages from [requirements.txt](../requirements.txt). Configure RTTOV 14.1 separately. If its compiled `pyrttov` wrapper uses another environment, set `RTTOV_PYTHON` to that environment's Python executable and configure its module and shared-library paths.

| Input | Default location |
| --- | --- |
| AGRI response archive | `parameters/agri/FY4B_AGRI_SRF.zip` |
| RTTOV coefficients | `parameters/rttov/rtcoef_fy4_2_agri_o3co2.dat` or `RTTOV_COEF` |
| Extracted FY-4B files | One subfolder per product under `local/FY4B/` |
| ERA5 and ERA5-Land for new regions | `local/ERA5/pressure.nc` and `local/ERA5_Land/land.nc` |
| Pixel catalogue for new regions | `local/pixels.csv` |

Run `python reproduce.py --raw` to rebuild the six cases. To select a subset, copy [paper_raw.json](../examples/paper_raw.json) to `examples/one.local.json`, edit `cases` and run the commands below.

```sh
python -m fy4b_lst srf
python -m fy4b_lst run --config examples/one.local.json
```

The paper uses 11–25 August for Gyirong and 26 September–10 October for Gorkha in 2024, 2025 and 2026. Dates use `Asia/Kathmandu`. Include the Gyirong acquisitions starting at 16:00 UTC on 10 August. Check [the acquisition list](../data/paper/acquisitions.csv.gz) for exact scan IDs. The full report requires all six cases.

Check `issues.csv` for product issues and `frame_differences.csv` for missing or extra scans. `verification.json` records the comparison with the archived results.

## Prepared CSV or database rows

A raw run writes `outputs/paper_raw/{case}/inputs.csv.gz`. Use these files for the [prepared regional example](../examples/advanced/region_prepared.json). Files in `tests/reference/` contain outputs. Refitting the original paper models requires separate local training data.

| Field | Definition |
| --- | --- |
| pixel_id, slot_utc | One row per pixel per nominal 15-minute UTC slot. Use timestamps with Z or an explicit offset |
| frame_key, obs_mid_utc | UTC scan start as YYYYMMDDHHMMSS or empty for a missing frame, and the actual row midpoint or fallback calculation time |
| observation_time_is_nominal_fallback | True for a native frame lacking usable row time |
| c13_toa_bt_k, c14_toa_bt_k | Calibrated top-of-atmosphere brightness temperatures in K |
| clm, clm_dqf, cbm24, preliminary_evidence | Cloud classification and quality inputs. Use agri.evidence and the supplied reader for the categorical field |
| cloud_top_pressure_hpa, surface_pressure_hpa, cloud_pressure_from_product | Cloud-top pressure, surface pressure and usable cloud-pressure flag |
| c13_tau, c14_tau | Atmospheric transmittances |
| c13_up_rad, c14_up_rad, c13_cloud_rad, c14_cloud_rad | Clear atmospheric path radiance and cloudy end-member radiance at the sensor |
| skin_temperature_k, c13_down | ERA5-Land skin temperature in K and RTTOV Rad2DnClear in C13 |

Radiances use mW m⁻² sr⁻¹ (cm⁻¹)⁻¹. For the streaming interface, see the [Technical Guide](technical-guide.md#outputs-and-streaming).
