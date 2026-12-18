# FY-4B AGRI instrument parameters

Obtain the local files from the providers below. Only this guide and checksums are distributed here. See [download and placement instructions](../docs/downloads.md).

| Location | Source | Use |
| --- | --- | --- |
| `agri/FY4B_AGRI_SRF_CH13_Pub.txt`, `agri/FY4B_AGRI_SRF_CH14_Pub.txt` | [NSMC spectral response functions](https://gsics.nsmc.org.cn/portal/cn/fycv/srf.html), FY4B_AGRI_SRF.zip | Original wavelength (µm) and response samples |
| `agri/agri_c13_c14_luts.npz` | Generated from the two NSMC files | Temperature and band-integrated radiance lookup used by both calibration and estimation |
| `rttov/rtcoef_fy4_2_agri_srf_ch13.txt`, `rttov/rtcoef_fy4_2_agri_srf_ch14.txt` | [NWP SAF spectral responses for FY-4B AGRI](https://nwp-saf.eumetsat.int/downloads/rtcoef_info/visir_srf/rtcoef_fy4_2_agri_srf.html) | Optional wavenumber (cm⁻¹) response tables for inspection and verification |
| `rttov/rtcoef_fy4_2_agri_o3co2.dat` | [NWP SAF coefficient catalogue](https://nwp-saf.eumetsat.int/site/software/rttov/download/coefficients/) | Original optical-depth coefficients used in the paper, dated 2022-09-01 in the file header |

Place the response ZIP or two text files in `parameters/agri/`. From the project root, run `python -m fy4b_lst srf` to verify [file hashes](sha256.json) and build the local lookup tables. Files in `parameters/rttov/` are checked when present.

For raw scenes, install RTTOV 14.1 and its Python wrapper separately. The original data providers retain their respective terms. Check those terms before public redistribution.
