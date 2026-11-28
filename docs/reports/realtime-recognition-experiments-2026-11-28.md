# 实时手语识别实验与排查汇总（2026-11-28）

## 1. 目的与结论

本轮工作验证“SLRT + Uni-Sign 现有资产能否支撑实时连续手语识别”，并定位实时效果差的原因。

结论：

1. 实时链路的工程问题已修复：会话不再被迫停止、翻译不再饿死、长句不再截断、无词不再幻觉输出、画面改为 512 方形自适应裁切。
2. 识别率低是模型跨域/跨签者问题，不是链路问题：SLRT 同域词 WER 21.98%，跨域 CE-CSL blank 90.6%、词表内召回仅 13.2%、不同签者 0–52%。
3. 轻量模型不可替代 SLRT：点 CTC 同域 WER 53.96–56.41%，MLP 孤立词 top1 42.5–74.4%，同域都输给 SLRT。
4. 工程能优化输入（裁切、人物占比、光照、清晰度、面部可见），但解决不了签者差异；跨签者只能多签者数据微调或换权重。

## 2. 实验协议与口径声明

阅读本报告时必须区分以下协议，不能跨协议直接比较：

- **同域**：CSL-Daily seen train 短句，512 方图，官方/RTMPose 点，实时 WS 或离线回放。
- **跨域**：CE-CSL test，1920×1080，不同签者/场景，SLRT 仍为 CSL-Daily 权重。
- **点位来源**：官方 HRNet 133 点、512 RTMPose 点、1280 RTMPose 点，三者不可混用。
- **样本规模**：每张表注明样本数；小样本结果只作方向性参考。
- **未覆盖**：摄像头现场的逐项受控实验未做，现场部分来自 live-events 日志。

## 3. 实时链路工程修复

| 问题 | 修复 | 验证 |
|---|---|---|
| 翻译任务饿死（`translation_wait_limit` 全拒） | 积压 >16 帧才推迟，等待≥1 秒强制翻译 | 200 条评测 `translation_rejected=0` |
| 队列满直接终止会话（overload） | 丢最旧帧保留会话；队列 32→64；自适应 stride 4/6/8 | 突发 200 帧：0 error、正常 finished |
| 长句 8 秒/256 帧被丢弃 | 上限改 20 秒/512 帧 | 长句不再作废 |
| Uni-Sign 无动作也输出 | `translate_without_words=false` | 无词不再出句 |
| 等比缩放留黑边 | 采集改 cover 中心裁切 512 方图；预览显示实际发送画面；框选实时可见 | 前端 19 项测试通过 |
| 浏览器缓存旧脚本 | 入口加 `?v=20261128` | 线上回读确认 |

相关文件：`slbridge/realtime_engine.py`、`slbridge/realtime_worker.py`、`slbridge/realtime_service.py`、`slbridge/realtime_segment.py`、`slbridge/animation/web/communication/realtime-capture.mjs`、`realtime-app.mjs`、`selection.mjs`、`realtime.html`、`realtime.css`。

## 4. 同域实时评测

### 4.1 完整 200 条 seen train 短片（WS 实时链路）

| 指标 | 数值 |
|---|---:|
| 句 BLEU-4 | 89.38 |
| 句完全一致 | 196/200 |
| 字符编辑相似度 | 0.9966 |
| 主词 WER | 21.98%（S77 / D196 / I18，参考 1324 词） |
| blank 窗口比例 | 57.3%（3954/6905） |
| 有非空译文 | 200/200 |
| 首词延迟 P50 / P95 | 715ms / 1586ms |
| 句末额外延迟 P50 / P95 | 1316ms / 2070ms |

### 4.2 30 条子集（更早期，偏乐观）

WER 16.56%、BLEU 87.61、exact 29/30。完整 200 条更可信。

## 5. 模型探索

### 5.1 DTW 模板（20 类孤立词，留一签者，官方点）

| 特征 | top1 | top5 |
|---|---:|---:|
| 简化特征 | 22.0% | 54.8% |
| 指尖高维（rich） | 42.0% | 72.5% |
| 全关节+角度（joint） | 35.4% | 69.7% |
| 手形+轨迹融合 | 38.5% | 71.9% |

### 5.2 MLP 孤立词（20 类）

| 点位 | 训练规模 | top1 | top5 |
|---|---|---:|---:|
| 官方 HRNet 点 | 20 万 | 74.4% | 100% |
| 512 RTMPose 点 | 148 样本 | 42.5% | 88.2% |
| 官方点 | 148 样本 | 50.6% | 96.1% |

### 5.3 点 CTC（句子级 2001 类，同域 dev/test）

| 输入 | test WER |
|---|---:|
| 53 点（身体+双手） | 53.96% |
| 133 点 + 速度 | 56.41% |
| 对照：SLRT 双流 | 21.98% |

### 5.4 手部 ROI 二次裁剪（负结果，5 样本）

MPJPE 0.452→0.494、帧间抖动 0.119→0.177、手部置信度 0.62→0.28。独立 hand 检测器在 512 全图上检不到手。

### 5.5 512 vs raw 1280（同 RTMPose，20 词，n=53）

| 特征 | 数据源 | top1 | top5 |
|---|---|---:|---:|
| rich | 官方点 | 26.4% | 49.1% |
| rich | 512 RTMPose | 22.6% | 54.7% |
| rich | raw 1280 RTMPose | 26.4% | 56.6% |
| joint | 官方点 | 15.1% | 56.6% |
| joint | 512 RTMPose | 9.4% | 41.5% |
| joint | raw 1280 RTMPose | 7.5% | 43.4% |

手部 bbox 中位：512 为 50.6px、raw 为 123.1px，但 Wholebody 输入固定 256×192，收益被缩放抵消。

## 6. 输入域扰动（12 条同域视频）

### 6.1 背景/面部/光照/模糊

| 扰动 | blank | WER |
|---|---:|---:|
| 原始 | 41.7% | 16.5% |
| 背景纯灰 | 40.6% | 10.2% |
| 背景噪声 | 40.0% | 26.5% |
| 面部遮挡 | 41.1% | 28.6% |
| 整图模糊 | 46.1% | 24.7% |
| 变暗 50% | 51.1% | 28.8% |

### 6.2 人物占比 / letterbox

| 构图 | blank | WER |
|---|---:|---:|
| 512 方图（100%） | 41.7% | 16.5% |
| 人物 80% | 43.8% | 18.1% |
| 人物 60% | 46.4% | 31.4% |
| 人物 40% | 71.0% | 90.0% |
| 16:9 letterbox | 61.3% | 48.7% |

结论：人物占画面 ≥80% 几乎无损；60% 开始退化；letterbox 明显有害，必须 cover 自适应裁切。

## 7. 跨签者 / 跨域受控实验

### 7.1 CE-CSL 跨域（48 条，12 签者，每签者 4 条）

| 指标 | 数值 |
|---|---:|
| blank 比例 | 90.6% |
| 平均 top1 概率 | 0.607 |
| 全部词召回 | 7.6% |
| 词表内词召回（排除 OOV） | 13.2% |
| WER | 92.1% |
| 参考 OOV | 41.2% |

分签者词表内召回：F 52.1%、C 38.3%、D 33.8%、A 20.8%、K 8.3%、J 5.0%，B/E/G/H/I/L 均为 0%；blank 77.4%–98.3%。

### 7.2 同词多签者（CE-CSL 14 组、28 条）

blank 88.6%、WER 94.4%；同一词语内 blank 最大差 12.0pp、WER 最大差 6.4pp。

### 7.3 CSL-Daily 同句多签者（19 句、53 条，1280 原片）

blank 78.6%、WER 10.2%；同一句内 blank 最大差 17.4pp、WER 最大差 20.6pp。

### 7.4 现场摄像头日志

| 会话 | 窗口 | blank | 输出词 | 句子 |
|---|---:|---:|---:|---:|
| 12:27 | 233 | 226（97.0%） | 1 | 3（2 句无词，已关闭无词翻译） |
| 14:15 | 104 | 93（89.4%） | 4 | 1 |

## 8. 根因分层

| 因素 | 证据 | 影响 |
|---|---|---|
| 输入协议/构图 | 512 方图 blank 41.7% → 1280 横屏 78.6% → CE-CSL 1920 90.6% | 最大 |
| 签者差异 | 同数据集同协议下词表内召回 0–52%；同句组内 WER 差 20.6pp | 显著 |
| 词表 OOV | CE-CSL 41.2%，但排除后召回仍仅 13.2% | 不是主因 |
| 光照/清晰度 | 变暗 blank +9.4pp、模糊 WER +8pp | 中等 |
| 面部遮挡 | WER 16.5%→28.6% | 中等 |
| 背景 | blank/WER 变化小 | 次要 |

## 9. 现场输入对齐操作卡

1. 关闭页面重开或 Ctrl+F5（入口已带 `?v=20261128`）。
2. 摄像头模式，采集预览必须是 512 方形、无黑边；有黑边说明仍是旧代码或缓存。
3. 点“框选手语者”，拖框包含脸、双手、上半身，人物占画面高度 ≥80%，框接近方形。
4. 光照：正面均匀、不暗、无逆光。
5. 清晰度：对焦、无运动模糊。
6. 面部：不遮挡、不低头、正对镜头。
7. 背景：整洁、占比小。
8. 做 2–3 句，看日志 `blank_windows / window_count`：
   - <70%：构图基本对齐，剩余主要是签者差异；
   - 70–90%：继续排查构图/光照/清晰度；
   - >90%：先确认 cover 与人物占比，再考虑签者域。

## 10. 复现命令

```bash
# 同域 200 条实时评测
python scripts/validate_realtime_pipeline.py run \
  --source-run artifacts/train-accuracy-linux-20261123 \
  --output artifacts/live-train-full-20261127 --all
python scripts/validate_realtime_pipeline.py evaluate \
  --source-run artifacts/train-accuracy-linux-20261123 \
  --output artifacts/live-train-full-20261127

# 输入域扰动
python scripts/experiment_blank_perturbation.py --samples 12 \
  --variants original,bg_gray,bg_noise,face_black,blur,dark \
  --output artifacts/blank-perturbation-20261128

# 构图占比
python scripts/experiment_blank_perturbation.py --samples 12 \
  --variants original,scale80,scale60,scale40,letterbox \
  --output artifacts/framing-blank-20261128

# 跨域 / 同词 / 同句多签者
python scripts/experiment_cecsl_cross_signer.py --per-signer 4 \
  --output artifacts/cecsl-cross-domain-20261128
python scripts/experiment_signer_control.py --dataset cecsl --pairs 14 \
  --output artifacts/signer-control-20261128
python scripts/experiment_signer_control.py --dataset csl --pairs 20 \
  --output artifacts/signer-control-20261128

# MLP 孤立词、点 CTC
python scripts/train_pose_mlp_isolated.py --epochs 20 --output artifacts/pose-mlp-isolated-20261127
python scripts/train_pose_ctc_sentence.py --epochs 20 --output artifacts/pose-ctc-sentence-20261127
```

## 11. 产物索引

- `artifacts/live-train-full-20261127/`：200 条同域实时评测。
- `artifacts/pose-mlp-isolated-20261127/`：MLP 孤立词。
- `artifacts/pose-ctc-sentence-20261127/`、`artifacts/pose-ctc-all-20261127/`：点 CTC。
- `artifacts/hand-roi-refine-20261127/`：手部 ROI 负结果。
- `artifacts/resolution-pose-rich-20261127/`、`artifacts/resolution-pose-joint-20261127/`：分辨率对照。
- `artifacts/blank-perturbation-20261128/`：背景/面部/光照/模糊。
- `artifacts/framing-blank-20261128/`：人物占比/letterbox。
- `artifacts/cecsl-cross-domain-20261128/`：跨域 48 条 + 分签者。
- `artifacts/signer-control-20261128/`：同词/同句多签者受控。

## 12. 限制与后续

- 仓库内没有 SLRT/CTC 训练代码，无法直接微调；CE-CSL 权重是否存在待确认。
- CE-CSL 词表体系与 CSL-Daily 不同，无法构造“整句词表内”子集；只能按词粒度统计词表内召回。
- 摄像头现场结论来自 live-events 日志，未做逐项受控；受控实验均在离线数据上完成。
- 跨签者提升的根本路径是多签者数据微调或换权重；工程手段仅能对齐输入域。