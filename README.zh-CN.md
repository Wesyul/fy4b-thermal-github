# FY-4B 像元亮温与地表温度估计

[English](README.md) · [技术文档（英文）](docs/technical-guide.md) · [数据下载与放置](docs/downloads.md) · [新区域与逐帧接口](docs/operations.md)

项目每 15 分钟输出像元亮温和地表温度的中位数、条件 90% 区间及观测更新标记。

## 第一次运行

用 Python 3.10 或 3.11，在包含 `reproduce.py` 的项目根目录打开终端。所有流程共用一个 `requirements.txt`。

```sh
python -m pip install -r requirements.txt
python reproduce.py
```

这一步读取吉隆和廓尔喀的六条已有曲线，安装依赖后可离线运行。

- `outputs/reference/` 存放六条曲线图和累计时长表 `durations.csv`。
- `outputs/fig2/` 存放五起事件的 ERA5-Land 分析结果和图 2。
- `outputs/fig3/` 存放吉隆的重采样结果和图 3。

## 从原始观测重新计算

按[下载说明](docs/downloads.md)准备 FY-4B 产品、仪器参数和 RTTOV 14.1。论文两地的标定参数、气象提取数据和发射率已随包提供。

```sh
python reproduce.py --raw
```

运行结束后打开 `outputs/paper_raw/index.html` 查看结果。

## 换地区或接入数据库

将 [new_region.json](examples/new_region.json) 复制为同目录下的 `study.local.json`，按[操作说明](docs/operations.md)设置像元清单、时区和输出期。按手头的数据选择[标定模式](docs/technical-guide.md#calibration-modes)。有历史资料用 `auto`，用连续数据的开头一段标定时选 `prefix`，复用同一像元的已有参数时选 `frozen`。

```sh
python -m fy4b_lst srf
python -m fy4b_lst run --config examples/study.local.json --out outputs/study
```

在 `outputs/study/` 下按像元查看 `curve.csv`、`curve.png` 和运行摘要。逐帧处理可参考 [streaming.py](examples/streaming.py)。

## 测试

```sh
python -m unittest discover -s tests -v
```

依赖本地文件的测试在缺少输入时会标记为跳过。数据来源及署名见[数据说明](docs/data.md#data-credits)。
