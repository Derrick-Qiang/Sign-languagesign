# 工具脚本

按用途维护工具源码。

| 目录 | 用途 |
| --- | --- |
| [recognition](recognition/) | 模型环境、检查、推理基准、评测和训练 |
| [diagnostics](diagnostics/) | 实时链路、浏览器、故障回放与验证 |
| [data](data/) | 数据审计、样本清单、转换和导出 |
| [animation](animation/) | 数字人、动作资源、手部和姿态诊断 |
| [runtime](runtime/) | 桌面启动、服务管理和局域网入口 |
| [experiments](experiments/) | 原有实验入口 |

在仓库根目录可运行 `python -m scripts.recognition.download_uni_sign --help`，也可沿用 `python scripts/download_uni_sign.py --help`。已经迁移的旧 Python 文件仍可直接执行、导入或按文件路径加载。旧版 PowerShell 和 Node 命令也由原位置转发。各工具接受的参数、相对输入路径和可选依赖以对应命令为准。

P-1 记录使用的下列脚本仍在本目录，以保留当时的文件路径与摘要。

- `align_slrt_csl_daily_subset.py` 和 `align_slrt_csl_daily_train100.py`
- `evaluate_unisign_csldaily_pose.py` 和 `evaluate_unisign_csldaily_video.py`
- `check_slrt_reproduction_assets.py` 及它按原路径核对的 `extract_slrt_hrnet_pose.py`、`convert_slrt_predictions_to_slt.py` 和 `setup_slrt_official_layout.py`

`demo_sentences.txt` 保留在原位置，供演示片段生成和此前保存的命令引用。模型与数据的实跑条件见 [P-1 执行报告](../docs/experiments/P-1/P1_EXECUTION_REPORT.md)。

以下脚本也保留原位置和字节。既有分析、评测或训练记录会在继续运行时检查源码路径或 SHA-256。

- `evaluate_slrt_datasets.py`
- `evaluate_train_accuracy_linux.py`
- `validate_slrt_llm_scenes.py`
- `validate_training_application.py`
