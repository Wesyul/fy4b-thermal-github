# 新区域与逐帧处理

## 一、复用本机处理过的像元数据

先按[下载说明](downloads.md)准备观测和参数，完成吉隆三年的原始观测计算。下列命令使用本机生成的 `outputs/paper_raw/gyirong_*/inputs.csv.gz` 进行标定和参数复用。只看论文曲线和统计可直接运行 `python reproduce.py`。

```sh
python -m fy4b_lst fit --config examples/advanced/region_prepared.json --out outputs/fit
python -m fy4b_lst run --config examples/advanced/region_prepared.json --models outputs/fit --out outputs/practice
```

打开 `outputs/practice/FY4B_R0646_C0919/curve.png`。这个示例用吉隆 2024 和 2025 年的输入标定单个像元。复现论文时请用随包提供的区域参数。

## 二、换成自己的地区

1. 建立 `local/pixels.csv`，表头参考 [pixels.csv](../data/geometry/pixels.csv)。每行指定 pixel_id、FY-4B 原始行列号、像元中心经纬度、足迹平均海拔、观测天顶角。行列号从 0 开始，pixel_id 用字母开头。程序按像元中心筛选清单，所需行列号和观测几何由上游导航提供。
2. 论文使用 ASTER GED v3。可填入已汇总的 C13 发射率 `epsilon13` 和来源 `source`。要从原始数据计算，改用 `aster` 和 `footprints` 两列，分别给出可覆盖整个足迹的 AG100 文件和带 pixel_id 的 GeoJSON，路径相对于清单。更换发射率只影响 LST 换算。
3. 将 [new_region.json](../examples/new_region.json) 复制为同级的 `study.local.json`。配置文件内的路径均相对于该文件。命令行的路径相对于运行目录。
4. 设定 `bbox` 为西、南、东、北四个经纬度。省略该字段时处理整份清单。选好 `timezone` 和输出时段 `start`、`end`。未写偏移的时间按指定时区解释，开始时刻包含在内，结束时刻排除，要求在 UTC 的 15 分钟整刻。跨年资料可放在同一产品树下。
5. 按[数据说明](data.md)放入原始文件。默认从 `local/FY4B/` 取整景文件，ERA5 和 ERA5-Land 数据需覆盖标定和输出时段。也可用 `inputs` 指向每个像元的预计算表，例如 `../local/inputs/{pixel_id}.csv.gz`。每个像元独立计算和保存。
6. 首次使用在项目根目录执行 `python -m fy4b_lst srf`，然后执行 `python -m fy4b_lst run --config examples/study.local.json --out outputs/study`。也可用 `--bbox`、`--start`、`--end` 临时改变范围。若缩短目标窗口，先核对标定截止时间。另一次试验建议通过 `--out` 指定不同目录。

## 三、选择标定模式

| 使用情况 | 配置 | 处理方法 |
| --- | --- | --- |
| 有往年同期或更早的资料 | `calibration.mode = auto`（默认） | 需指定标定起点。标定终点不迟于输出期起点，省略时取输出期起点 |
| 只有一段连续资料 | `calibration.mode = prefix` | calibration.start 至目标 start 用于标定，后段输出曲线。若需完整 15 天，另备更早的前置时段 |
| 已保存同一像元的参数 | `calibration.mode = frozen` | 由 `calibration.models` 指定参数目录。检查标定时间和像元几何后直接复用参数 |

三种模式的 JSON 示例见[技术文档](technical-guide.md#calibration-modes)。运行时指定 `--models outputs/fit` 会覆盖配置中的模式，自动启用 `frozen`。复现论文两地的原始观测结果请用 `python reproduce.py --raw`，该命令会自动加载论文区域参数。

例如资料从 8 月 1 日到 25 日，若需估计 11 至 25 日，可把顶层 start 设为 8 月 11 日、end 设为 8 月 26 日，另将 calibration 设为以下内容。前置天数应结合晴空覆盖和验证效果确定。

```json
{"mode": "prefix", "start": "2026-08-01"}
```

auto 模式下，已有标定 CSV 时可在 calibration.files 中提供多个路径，每个文件限同一像元，文件名支持 `{pixel_id}`。若用整景，可以在 calibration 中单独指定 pressure、land 和 products。未给 files 且顶层提供 inputs 时，默认从同一表筛选标定记录。若标定期和目标期使用不同的整景目录，分别指定 data_dir 或 products。

标定失败时请先核对输入日期和晴空样本数量。标定完成后在输出目录查看 `parameters.json`。同一像元的后续任务可通过 `--models` 复用参数。要从上一帧继续处理，请保留 `state.json`。

## 四、数据库和消息队列

按第一节生成吉隆三年的输入表后运行 `python examples/streaming.py`，示例连续处理 8 条记录，第 5 条前重启处理对象，输出保存在 `outputs/stream/`。对于上面的单像元练习，可按下列方式接入预计算记录。

```python
from pathlib import Path
from fy4b_lst.stream import PixelStream

folder = Path("outputs/practice/FY4B_R0646_C0919")
worker = PixelStream(folder / "job.local.json", folder / "parameters.json")
checkpoint = None
# record 为数据库的一条预处理记录。
result, next_checkpoint = worker.advance(record, checkpoint)
```

每个像元按 slot_utc 顺序处理。下一条记录传入上一步的 next_checkpoint。入库时以 pixel_id、slot_utc 和 model_id 为唯一键，结果和检查点应在同一事务内提交。模型或发射率变更后需要重新初始化。批处理指定新的 start 会重新初始化，如需连续递推可接上同一模型的 state.json。

已知缺帧时传入空 frame_key、pixel_id、slot_utc、obs_mid_utc、skin_temperature_k 与 c13_down。重复、乱序或跳步会触发检查。迟到的观测可以从受影响时次之前的检查点重放。接口接收预处理数据，数据库驱动和调度由部署环境提供。计算时次所需的 ERA5 时间插值取决于两侧整点资料是否到齐。
