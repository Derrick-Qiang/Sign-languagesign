# GPT 决策提示词：实时手语识别下一步路线（2026-11-28）

## 使用方式

将下面「提示词正文」整段复制给 GPT。若 GPT 支持读取文件，把「路径清单」一并投喂；不支持时，提示词里已包含关键结论与数据。

## 提示词正文

你是资深手语识别与工程落地顾问。请基于以下事实，为“实时手语识别比赛 demo”做出明确的下一步技术路线决策，并给出可执行里程碑。不要泛泛而谈，必须引用给到的数据。

### 项目背景

- 目标：现场/在线会议场景的连续手语实时识别，需要比赛 demo 稳定可演示。
- 现有资产：SLRT（CSL-Daily 连续词识别，RGB+63 点热力图双流）、Uni-Sign（CSL-Daily 句级翻译）、CSL-Daily 句子级 gloss 与 133 点、CE-CSL 跨域数据集。
- 硬约束：不允许自己录像采集训练数据，只能复用现有资产；仓库内没有 SLRT/CTC 训练代码，微调需要外部代码或权重；画面必须 512 方形自适应裁切，框选需可实时核对调整。

### 已确认的关键事实（请以此为准）

1. 工程链路问题已修复：翻译饿死、过载终止、长句截断、无词幻觉、letterbox 缩放均已处理。实时服务不再因工程问题中断。
2. 同域实时评测（CSL-Daily seen train，200 条，走实时 WS 链路）：
   - 句 BLEU-4 89.38，句 exact 196/200，主词 WER 21.98%，blank 窗口 57.3%。
   - 这是“见过签者、换句子”的成绩，不是跨签者泛化。
3. 跨签者/跨域（CE-CSL test，48 条，12 签者，每签者 4 条）：
   - blank 90.6%，词表内词召回仅 13.2%（已排除 OOV），WER 92.1%，参考 OOV 41.2%。
   - 同一数据集内不同签者，词表内召回从 52.1% 到 0%，blank 77.4%–98.3%。
   - 同词多签者受控（14 组）：blank 组内差 12.0pp，WER 组内差 6.4pp。
   - CSL 同句多签者受控（19 句、53 条）：blank 78.6%、WER 10.2%，组内 WER 差 20.6pp。
4. 轻量模型（同域，20 类孤立词或 2001 类句子）：
   - MLP 孤立词 top1：官方点 74.4%（20 万样本）、RTMPose 点 42.5%（148 样本）。
   - DTW 模板 top1：22.0%（简化）到 42.0%（高维指尖）。
   - 点 CTC 句子级 test WER：53.96%（53 点）、56.41%（133 点+速度），均明显差于 SLRT 的 21.98%。
5. 输入域扰动（12 条同域视频）：
   - 人物占比 100%→80%→60%→40% 时，blank 41.7%→43.8%→46.4%→71.0%，WER 16.5%→18.1%→31.4%→90.0%。
   - 16:9 letterbox 相比 512 方图：blank 41.7%→61.3%，WER 16.5%→48.7%。
   - 变暗 50%：blank 41.7%→51.1%，WER 16.5%→28.8%。
   - 面部遮挡：blank 基本不变，WER 16.5%→28.6%。
   - 背景替换：blank/WER 变化较小。
6. 手部 ROI 二次裁剪、提高采集分辨率（512→1280）均未带来有效提升（模型输入固定 256×192）。

### 根因判断（待你复核）

- 输入协议/构图影响最大；
- 签者差异显著且真实；
- 词表 OOV 不是主因（排除后召回仍仅 13.2%）；
- 光照、清晰度、面部遮挡为次要但可改善因素；
- 背景影响较小。

### 必须回答的决策问题

Q1. 下一步重心选哪一个，并说明为什么（必须引用上面的数据）：
- A：工程化优先，把 SLRT 输入域对齐做到极致（512 方形裁切、人物占比≥80%、光照、清晰度、面部可见），保留 SLRT 主路径；
- B：继续轻量分类模型（MLP/CTC），做固定词表的可控 demo；
- C：域适配，用 CE-CSL 或目标数据微调 SLRT、或替换为 CE-CSL 多签者权重；
- D：混合方案（请给出具体组合与顺序）。

Q2. 若比赛 demo 时间有限，给出 3–5 个里程碑，每个里程碑包含：目标、验收指标（如 blank 比例、WER、词表内召回、首词延迟）、所需资源、主要风险。

Q3. 明确列出“投入产出比低、不建议继续投入”的方向，并说明依据。

Q4. 给出最终建议的验收门槛：达到什么指标可以认为 demo 可用，达不到时的降级方案是什么。

### 输出要求

1. 先给结论（A/B/C/D + 一句话理由）。
2. 再给里程碑表。
3. 明确指出不可行或高风险选项。
4. 不要建议“自己录像采集训练数据”，这被明确禁止。
5. 不要建议继续堆叠已被证明同域都弱于 SLRT 的轻量模型作为主力。
6. 控制在可执行范围，不要给出无法验证的空泛方案。

## 路径清单

报告与数据（仓库相对路径）：

- `docs/reports/realtime-recognition-experiments-2026-11-28.md`（完整实验汇总）
- `artifacts/live-train-full-20261127/`（同域 200 条实时评测）
- `artifacts/blank-perturbation-20261128/`（背景/面部/光照/模糊）
- `artifacts/framing-blank-20261128/`（人物占比/letterbox）
- `artifacts/cecsl-cross-domain-20261128/`（跨域 48 条 + 分签者）
- `artifacts/signer-control-20261128/`（同词/同句多签者受控）
- `artifacts/pose-mlp-isolated-20261127/`（MLP 孤立词）
- `artifacts/pose-ctc-sentence-20261127/`、`artifacts/pose-ctc-all-20261127/`（点 CTC）

脚本：

- `scripts/validate_realtime_pipeline.py`
- `scripts/experiment_blank_perturbation.py`
- `scripts/experiment_cecsl_cross_signer.py`
- `scripts/experiment_signer_control.py`
- `scripts/train_pose_mlp_isolated.py`
- `scripts/train_pose_ctc_sentence.py`

关键代码：

- `slbridge/realtime_engine.py`（翻译调度、自适应 stride）
- `slbridge/realtime_worker.py`（背压/队列）
- `slbridge/realtime_segment.py`（分段、慢动作运动判定）
- `slbridge/slrt/stream.py`、`slbridge/slrt/decoder.py`（滑窗/投票/软 blank）
- `slbridge/animation/web/communication/realtime-capture.mjs`（512 自适应裁切）

数据：

- `data/csl-daily/`（同域数据、133 点、句子 gloss）
- `data/ce-csl/`（跨域/跨签者数据）