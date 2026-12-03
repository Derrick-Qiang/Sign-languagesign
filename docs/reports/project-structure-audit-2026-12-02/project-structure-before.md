# SignLanguage Bridge 项目分层结构总览

> 本文件汇总了从 Google Drive 云盘恢复（2026-11-29 快照）及本地新增的产品/原型文档后的完整项目分层结构。所有 11,124 个云盘文件与 3 份 5.2 GiB SignSparK 分流权重已通过 `SHA256SUMS.txt` 逐一校验。

---

## 第一层：核心代码与服务层（Application & Service Layer）

| 目录 / 文件 | 体积 | 职责说明 |
| --- | ---: | --- |
| `slbridge/` | 2.4 MB | 核心 Python 包：识别服务（`api_cli.py`, 8765 端口）、实时识别流水线（`realtime_*.py`）、LLM 辅助（`llm_assistance.py`, `gloss_draft.py`）、数字人产品服务与前端页面（`slbridge/animation/web/communication/`） |
| `app/` | 40 KB | 桌面 / 应用层入口与辅助封装 |
| `scripts/` | 1.6 MB | 训练、评测、预生成演示片段、性能分析与上线前自检脚本（如 `pre_demo_check.py`, `summarize_realtime_trace.py`） |

---

## 第二层：模型与权重资产层（Models, Weights & Runtime Assets Layer）

| 目录 / 文件 | 体积 | 职责说明 |
| --- | ---: | --- |
| `models/emnlp24-online/CSL-Daily/` | — | 实时 SLRT（EMNLP 2024 双流 S3D）权重与 CSL-Daily 词表 |
| `models/uni-sign/rtmlib-cache/hub/checkpoints/` | — | YOLOX 人体检测与 RTMW 全身姿态估计权重（SLRT 姿态前端） |
| `models/` 合计 | 619 MB | 识别端在线模型与姿态前端权重 |
| `external/SignSparK/segmented-checkpoints/{body,face,hand}/ema_0.9999_200000.pt` | 15.6 GB | SignSparK 身体、面部、手部三流生成权重（各约 5.2 GiB，已从 `Downloads` 校验归位） |
| `external/SignSparK/source/` & `text-assets/` | ~28 MB | SignSparK 源码、文本资源 |
| `external/SignSparK_Retrieval/t2g/CSL-Daily/` | ~1.35 GB | 文字到手语词（T2G）检索/规划模型 |
| `external/SignSparK_Retrieval/word-library-v1/` | — | 词动作资源库（5,916 个动作单元） |
| `external/SOKE/` | ~531 MB | `gesture-corpus-100-20261106/presentation/` 展示资源与 `dependencies/SMPLX_NEUTRAL.npz` 身体模型 |
| `external/` 合计 | 18 GB | 数字人动作生成与检索外部依赖及权重 |
| `artifacts/linux-runtime/` | 20 MB | 运行时服务配置（`profile.json`, `realtime.json`, `slrt.json`）及 Godette v14A 数字人 GLB 模型（`presentation-v14a/`） |
| `assets/` | 100 MB | 项目静态资源与媒体素材 |

---

## 第三层：配置、依赖与校验清单层（Configs, Dependencies & Manifests Layer）

| 目录 / 文件 | 体积 | 职责说明 |
| --- | ---: | --- |
| `configs/` | 96 KB | 运行配置模板（`*.example.json`）及数字人配置（`configs/animation/*.linux.json`） |
| `manifests/` | 1.8 MB | 模型下载状态、哈希校验与清单 |
| `manifests/cloud-backup-20261129/` | — | 本次云盘恢复元信息：`SHA256SUMS.txt`、`备份说明.md`、`远端工作树状态.txt` |
| `pyproject.toml` & `requirements*.txt` | — | Python 包定义、CLI 入口及按模块拆分的需求文件（`core`, `api`, `slrt`, `unisign`, `signspark`, `onnx` 等） |

---

## 第四层：测试、实验与诊断层（Tests, Experiments & Evidence Layer）

| 目录 / 文件 | 体积 | 职责说明 |
| --- | ---: | --- |
| `tests/` | 1.8 MB | Pytest 单元测试与 Node 前端页面恢复测试（`realtime_page_recovery.test.mjs`） |
| `experiments/` | 27 MB | 离线验证脚本与实验记录（`validate_libras.py`, `validate_desktop.py`, `libras_rf.py` 等） |
| `evidence/` | 9.0 MB | 验收与评测证据归档 |
| `question/` | 30 MB | 分阶段问题诊断样本（`01-yolox` 至 `08-blank-recall`） |
| `SignLanguageBridge_P-1_实验计划包/` | 592 KB | P-1 实验计划包（`PLAN.md`, `schemas/`, `templates/`） |

---

## 第五层：产品规划、交互原型与文档层（Product, Prototype & Docs Layer）

| 目录 / 文件 | 体积 | 职责说明 |
| --- | ---: | --- |
| `docs/product-prototype/` | — | **最新产品规划与交互原型**：`01`–`04` V0.4/V0.5 需求与开发规范、`SignBridge_Journey_2.5D.html`、`SignBridge_Journey_Multilingual.html` 及 `signbridge-cafe-assets/` |
| `docs/`（其余目录） | 45 MB（含上项） | 技术架构、模型集成指南（`uni-sign-integration.md`, `slrt-integration.md`, `realtime-csl.md`）、`reports/`、`research/`、`agents/` 等 |
| `README.md` / `README.zh-CN.md` | — | 仓库主说明文档（双语） |

---

## 迁移与环境提示

1. 原云盘备份来自远端 Linux，`artifacts/linux-runtime/` 与 `configs/animation/*.linux.json` 中包含远端 Linux 绝对路径，如在本机或新服务器运行需按实际路径调整。
2. `~/Downloads/` 中的原始 `.zip` 分卷压缩包目前仍保留在下载目录，确认无误后可自行清理以释放约 2.3 GB 空间；3 个 `ema_0.9999_200000-*.pt` 权重文件已直接归位至 `external/SignSparK/segmented-checkpoints/`。
