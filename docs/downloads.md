# 数据下载与放置

在项目根目录运行 `python -m pip install -r requirements.txt` 安装依赖。请将账号、令牌、原始数据和本机路径留在仓库之外或已忽略的本地目录。

| 目标 | 需要自行准备 |
| --- | --- |
| 复算论文统计、重绘曲线和图 2、图 3 | 安装依赖后直接运行 `python reproduce.py` |
| 从两地原始观测估计亮温及地表温度 | 下方第 1–3 项。第 4 项已提供提取数据，第 5 项已提供像元汇总值 |
| 新区域和新时段 | 第 1–5 项，另备像元几何和覆盖标定期的数据 |
| 核查 ASTER 发射率 | 第 5 项，无需 RTTOV |

## 1. 风云四号 B 星观测

进入[风云卫星数据服务网](https://satellite.nsmc.org.cn/DataPortal/en/home/index.html)，选择 FY-4B AGRI、全圆盘、4 km。下载 L1 FDI 和 L2 的 CLM、CTT、CTP、CFR、CLP。使用原始文件名及其中的两个 UTC 时间戳。解压后每个产品放在单独目录中，可在产品下再按年份分目录。

```text
local/
  FY4B/
    FDI/
    CLM/
    CTT/
    CTP/
    CFR/
    CLP/
```

当前读取器按卫星星下点 105°E、2748 × 2748 格网及对应产品布局编写。对 2024、2025、2026 三年分别准备下列时段。表中最后一列为论文实际采用的最后一帧起始时刻，筛选以[逐帧清单](../data/paper/acquisitions.csv.gz)为准。

| 位置 | 当地日期 | 首帧起始 UTC | 末帧起始 UTC |
| --- | --- | --- | --- |
| 吉隆 | 8 月 11–25 日 | 8 月 10 日 16:00 | 8 月 25 日 15:45 |
| 廓尔喀 | 9 月 26 日至 10 月 10 日 | 9 月 25 日 18:15 | 10 月 10 日 18:00 |

吉隆包含输出窗口之前的初始化帧。逐帧清单仅含案例编号及扫描标识。程序以该清单核对输入，多余帧会记录并排除，缺少清单内的帧会报错。仅测试一组时，将 `examples/paper_raw.json` 复制到同目录下的 `one.local.json`，将 `cases` 改为 `["gorkha_2026"]`。按第 2–3 项配置后运行以下命令。

```sh
python -m fy4b_lst srf
python -m fy4b_lst run --config examples/one.local.json
```

## 2. AGRI 光谱响应

在[国家卫星气象中心光谱响应函数页面](https://gsics.nsmc.org.cn/portal/cn/fycv/srf.html)选择 **FY-4B → AGRI → SRF（ZIP）**。创建 `parameters/agri/`，放入 `FY4B_AGRI_SRF.zip`。也可只放解压出的以下两个文件。

- `FY4B_AGRI_SRF_CH13_Pub.txt`
- `FY4B_AGRI_SRF_CH14_Pub.txt`

运行 `python -m fy4b_lst srf`，程序优先读 ZIP，核对原始字节的 SHA-256，在本机生成 `parameters/agri/agri_c13_c14_luts.npz`。若哈希不同，先核对版本和原始换行符。不得把新版响应文件当作完成了旧版校验。

## 3. RTTOV 软件与系数

- 从 [NWP SAF 下载页](https://nwp-saf.eumetsat.int/site/software/rttov/download/)按提供方要求获取 RTTOV。论文运行环境为 RTTOV 14.1，需独立安装并编译可导入的 `pyrttov`。若使用单独的 Python 环境，请将 `RTTOV_PYTHON` 指向其解释器，并为其设置模块路径和动态库路径。
- 从 [NWP SAF 系数总目录](https://nwp-saf.eumetsat.int/site/software/rttov/download/coefficients/)或 [v13 系数目录](https://nwp-saf.eumetsat.int/site/software/rttov/download/coefficients/rttov-v13-coefficient-download/)查找 54 层、v13 predictors、O3 + CO2、VIS/IR 的 ASCII 系数包。解压后只需将 `rtcoef_fy4_2_agri_o3co2.dat` 放到 `parameters/rttov/`。论文文件头日期为 2022-09-01。[RTTOV v14 说明](https://nwp-saf.eumetsat.int/site/software/rttov/download/coefficients/rttov-v14-coefficient-download/)列出了对 v13 ASCII 系数的兼容性。
- 也可使用 `RTTOV_COEF` 或 `--coef` 指定外部文件。若使用外部路径，请自行比对 [SHA-256](../parameters/sha256.json)。`srf` 仅校验放在默认目录的系数。
- [NWP SAF AGRI 波数响应表](https://nwp-saf.eumetsat.int/downloads/rtcoef_info/visir_srf/rtcoef_fy4_2_agri_srf.html)供核查。常规运行无需另下这两份文本。更多说明见[参数目录](../parameters/README.md)。

## 4. ERA5 和 ERA5-Land

论文原有六个窗口已提供逐小时点数据及初始化所需的时间边界。若自行下载，可在本地配置里用 `pressure` 和 `land` 列表替换默认路径。单个变量的时间段不可重叠。

- [ERA5 气压层](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-pressure-levels?tab=download)下载温度、比湿和位势，默认新区域路径为 `local/ERA5/pressure.nc`。
- [ERA5-Land](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land?tab=download)下载地表皮肤温度和 2 m 气温，默认新区域路径为 `local/ERA5_Land/land.nc`。图 2 的独立分析另用总降水和降雪。
- 选择 NetCDF，范围覆盖像元中心两侧的网格点及所有观测时刻前后整点。层次和变量名见[数据格式](data.md)。新区域还须覆盖标定期。

## 5. ASTER GED v3

从 [NASA Earthdata Search](https://search.earthdata.nasa.gov/search?q=AG100) 检索 `AG100`，选择版本 003、100 m、HDF5。[数据集 DOI](https://doi.org/10.5067/COMMUNITY/ASTER_GED/AG100.003)。两地默认配置已保存按像元足迹汇总的 C13 发射率。需要独立复算时，将下列文件复制到本机并按表中路径命名。

| 位置 | 原始瓦片 | 本机路径 | 论文值 |
| --- | --- | --- | ---: |
| 吉隆 | `AG100.v003.29.085.0001.h5` | `local/ASTER/gyirong.h5` | 0.96642882 |
| 廓尔喀 | `AG100.v003.29.084.0001.h5` | `local/ASTER/gorkha.h5` | 0.95990540 |

运行 `python -m fy4b_lst aster`。新地点需在 `local/pixels.csv` 中提供覆盖整个像元足迹的瓦片和足迹边界，或给出独立计算的像元发射率。见[新地区操作说明](operations.md)。

## 6. 可选的独立检验

- 官方晴空产品来自第 1 项的 FY-4B AGRI L2 LST。若已按论文条件配好时次，将 `site,frame_key,official_raw_K` 三列保存为 `tests/reference/official_clear.csv`，单位为 K。六组全部通过时，程序会额外计算 MAE 和 RMSE。缺少该表会跳过这一步。
- `python -m fy4b_lst refit` 需要本地 `data/training/gyirong.csv.gz` 和 `gorkha.csv.gz` 中的多像元标定样本，字段见 [calibration.py](../fy4b_lst/calibration.py)。下载两处目标像元不足以重新拟合原论文的区域参数。默认直接读取已标定的两组模型。
- 图 3 仅使用自行整理的[过境时间与产品标识](../analyses/fig3_resampling/overpasses.csv)。原始产品入口为 [Terra MOD03](https://ladsweb.modaps.eosdis.nasa.gov/missions-and-measurements/products/MOD03/)、[Aqua MYD03](https://ladsweb.modaps.eosdis.nasa.gov/missions-and-measurements/products/MYD03/)、[Landsat 8–9 Collection 2 Level-1](https://doi.org/10.5066/P975CC9B) 和 [Sentinel-3 SLSTR L2](https://planetarycomputer.microsoft.com/dataset/sentinel-3-slstr-lst-l2-netcdf)。最后一项是 Microsoft Planetary Computer 的产品目录。
