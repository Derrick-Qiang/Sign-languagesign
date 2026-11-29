# Realtime Runtime Stability Phase 1 — 实施报告

- 日期：2026-11-28
- 基线：本地 `HEAD = 3c0dee22e0e0d14e636c46638a1fa78be6c9a685`（工作区 dirty，含 11-28 归因实验未提交改动）
- 范围：Realtime Runtime Stability Phase 1（**非**全面 V2 架构重构，未替换现场生产实例）
- 结论：阶段一、二、三的既定项均已完成；实时相关 pytest 本地 **87 passed / 1 failed**（唯一失败项仅因本机缺 `torch`，与本次改动无关），Node **24 passed**，两份修复前后对照均 PASS。CI 仍覆盖 torch/GPU 环境项。

## 1. 背景与边界

本轮把上一版审查报告中的"Realtime Runtime V2 全面重构"收敛为**有边界的稳定性专项**：

- 只做"可恢复状态 + 可观测 + 回归门禁"，不做目录迁移、不动 GPU 调度、不扩队列、不放宽缺帧阈值、不改模型/权重/窗口/投票/置信度。
- 明确 **工程稳定 ≠ 识别准确率**；M1–M7 / E01–E12 陌生签者归因实验不受干扰。
- 完整保留 `question/05–08` 实验产物与 11-28 的未提交前端改动（`__cslRtDump` 前端诊断、boundary 防重、渲染去重），本轮在其上增量叠加。

### 1.1 与审查报告的三处事实订正（已在源码核对确认）

| 报告断言 | 本地实测 | 处理 |
|---|---|---|
| `_blocked` 位于 `realtime_engine.py:128-135` | 实际在 `realtime_segment.py:81-84 / :102` | 本轮按 segment 落地 |
| §5.5 需要新增"不可变句段快照" | `PoseSegment` 已是 `frozen=True`，`_translate` 已把 `segment`+`points` 复制进队列 | **不重复建设**，保持现状 |
| GitHub 用 `evidence and translator` 门控 | 本地为 `translator and (evidence or translate_without_words)`，默认 `False` | 保持 `translate_without_words=False` 运行配置 |

另：`communication_live.py:44-45` 的 status 白名单会静默过滤新增顶层字段——后续若升级状态契约必须同步修改此处。

## 2. 改动清单

### 2.1 新增

| 文件 | 作用 |
|---|---|
| `slbridge/run_manifest.py` | 运行版本 manifest：git commit/short/branch/dirty、build_id、protocol、realtime/slrt 配置 SHA、SLRT/Uni-Sign checkpoint SHA、python/torch 版本、device、预处理版本；`collect_run_manifest` / `write_run_manifest` / `python -m slbridge.run_manifest` CLI。零副作用、CPU 安全。 |
| `tests/test_run_manifest.py` | manifest 采集、原子写、缺文件/无 git 不抛异常（3 例） |
| `tests/test_realtime_resync.py` | RESYNC 状态机、连续运动不建新句、停顿/手动分句恢复、截断句不提交、门控统计、溢出后恢复翻译（6 例） |
| `.github/workflows/ci.yml` | CPU 质量门禁：安装 numpy/pillow/fastapi/httpx/pytest/opencv-headless，跑实时 pytest + Node 客户端测试；**不下载任何模型权重** |
| `scripts/experiment_stability_before_after.py` | 后端"相同输入"修复前后对照（旧 HEAD segment vs 新 segment） |
| `scripts/experiment_client_stale_before_after.mjs` | 前端"相同事件序列"修复前后对照 |

### 2.2 修改

| 文件 | 关键改动 | 说明 |
|---|---|---|
| `slbridge/realtime_segment.py` | 新增 `state`/`resyncing`/`resync_reason` 属性与 `_enter_resync()`；overflow 统一走 `_enter_resync('utterance_limit')` | 与 HEAD **行为等价**（同帧溢出、同样不提交截断句），仅把隐式 `_blocked` 语义化为可恢复 RESYNC 并暴露状态 |
| `slbridge/realtime_engine.py` | `_word` 计 `word_events`/`word_events_retracted`/`words_gated_inactive`；`performance()` 增加 `tracker_state`/`resync_reason` | 用于区分"模型没出词"与"出词但被引擎门控丢弃"；不改变词门控触发条件 |
| `slbridge/animation/web/communication/realtime-client.mjs` | `sentence` 分支新增 `stale = utterance_id < this.utterance`；仅非 stale 才更新 `draft`/主字幕与 rejected 文案 | 迟到旧句不再覆盖当前主字幕，仍 push 进 `captions` 历史 |
| `tests/realtime_client.test.mjs` | 追加"迟到旧句不覆盖当前主字幕、但保留历史"用例 | |

### 2.3 明确未改动

`translate_without_words=False` 运行配置、后端句段快照机制、窗口/投票/置信度参数、GPU 调度、任何队列上限、缺帧容忍阈值、目录结构。

## 3. 验证结果

### 3.1 测试矩阵

| 类别 | 命令 | 结果 |
|---|---|---|
| 核心实时 pytest | `pytest test_realtime_resync test_realtime_segment test_realtime_engine test_run_manifest test_realtime_worker test_realtime_protocol -q` | **52 passed** |
| 服务/路由/延迟 pytest | `pytest test_realtime_service test_realtime_routes test_realtime_latency -q` | **19 passed** |
| 实时全量 pytest | 上述全部 + review/slrt_options/preprocessing/pose（`--continue-on-collection-errors`） | **87 passed, 1 failed** |
| Node 客户端 | `node --test tests/realtime_client.test.mjs` | **24 passed / 0 failed** |
| 语法 | `py_compile` engine/segment/run_manifest/新测试 | OK |
| 后端修复前后对照 | `python scripts/experiment_stability_before_after.py` | **PASS** |
| 前端修复前后对照 | `node scripts/experiment_client_stale_before_after.mjs` | **PASS** |

**依赖补装说明**：初次执行时本机缺 `fastapi`/`uvicorn`/`python-multipart`；已通过本机 7890 代理从官方源补装（`fastapi==0.118.0`、`uvicorn==0.37.0`、`python-multipart==0.0.20`），`service`/`routes`/`latency` 随即 **19 passed**。

**唯一未本地执行**：`test_slrt_realtime_options.py::test_frontend_uses_configured_detector_reuse` 需 `torch`，本机未装（该项与本次改动无关）；由 CI 或具备 torch/GPU 的环境覆盖。

### 3.2 修复前后对照证据

后端（`experiment_stability_before_after.py`，连续高举手运动 → 溢出）：

```
before: overflow_frame=17, state_after_overflow=resyncing, manual_segment_is_none=true, resync_reason=null
after : overflow_frame=17, state_after_overflow=resyncing, manual_segment_is_none=true, resync_reason="utterance_limit"
behaviour_preserved=true, observability_added=true  → RESULT: PASS
```

前端（`experiment_client_stale_before_after.mjs`，事件：utt1 词 → utt1 committed → utt0 迟到 committed）：

```
before: current_caption="迟到旧句", history=["当前句","迟到旧句"]
after : current_caption="当前句",   history=["当前句","迟到旧句"]
stale_no_longer_covers_main=true, history_kept_both=true  → RESULT: PASS
```

结论：后端重构**行为保持**、仅新增可观测状态；前端迟到旧句**确实修复**且历史保留。

## 4. 未解决问题与风险

1. **RESYNC 仍是"停顿/手动分句才恢复"**：持续运动不自动恢复（符合本轮用户约束）。若用户长时间连续动作不停顿，仍需手动分句——真正的"超时兜底/词级保活"属后续控制层评审项，需先做实验，不在本轮。
2. **RESYNC 期间词仍被门控**（`tracker.active=False`）：本轮只加统计，不改词穿透。是否在 resync 期间保留词级显示需评审。
3. **控制协议无 ack/幂等**（`realtime_routes.py:69` 严格要求 `set(data)=={'type'}`，加 `request_id` 会破坏现有路由；status 白名单亦需同步）：属阶段一评审后再决定。
4. **帧连续性阈值**未动，三处独立判定 (`engine:167`、`segment:56`、`stream:126`) 仍要求严格连续——须以单变量实验确定后再统一。
5. `service`/`routes`/`latency` 已在本地跑通（19 passed）；仅 `test_slrt_realtime_options` 的 1 项因缺 torch 未跑，需 torch 环境补验。

## 5. 回滚方案

本轮所有改动**均未提交**，回滚到基线只需：

```
git checkout -- slbridge/realtime_segment.py slbridge/realtime_engine.py \
  slbridge/animation/web/communication/realtime-client.mjs tests/realtime_client.test.mjs
# 删除本轮新增文件
rm -f slbridge/run_manifest.py tests/test_run_manifest.py tests/test_realtime_resync.py \
  .github/workflows/ci.yml scripts/experiment_stability_before_after.py \
  scripts/experiment_client_stale_before_after.mjs
```

注意：回滚**不要**触碰 11-28 的未提交产物（`question/05–08`、`realtime-app.mjs`、`realtime.html`、`realtime_page_recovery.test.mjs` 及 `scripts/browser_replay_cdp.py` 等）。

## 6. 下一阶段评审项（Phase 1 完成后决定）

1. 控制协议升级：`boundary/finish/stop/reset_utterance` 增 `request_id` + ack + 幂等（需同步改 `realtime_routes.py:69`、`communication_live.py` 透传与 status 白名单）。
2. 帧连续性单变量实验（0/1/2 帧容忍对照：Gloss WER、误切句率、重置次数），据结果再统一 `FrameContinuityPolicy`。
3. 背压分级（只做降级+反馈，不扩队列）、GPU 调度与延迟预算（均需先实验、后评审）。
4. 用 `scripts/experiment_*` 的相同协议，在具备 torch/GPU 的环境补跑 `test_slrt_realtime_options` 与真实回放对照。

## 7. 复现命令

```
python -m pytest tests/test_realtime_resync.py tests/test_realtime_segment.py \
  tests/test_realtime_engine.py tests/test_run_manifest.py tests/test_realtime_worker.py \
  tests/test_realtime_protocol.py tests/test_realtime_service.py tests/test_realtime_routes.py \
  tests/test_realtime_latency.py -q
node --test tests/realtime_client.test.mjs
python scripts/experiment_stability_before_after.py
node scripts/experiment_client_stale_before_after.mjs
python -m slbridge.run_manifest --out run_manifest.json --device cpu
```