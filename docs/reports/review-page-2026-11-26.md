# 人工核对页面（/communicate/review.html，2026-11-26）

## 范围

为竞赛演示前的人工核对新增一个三语网页：并排展示训练视频、正确标注与识别结果，并播放数字人动作（渲染视频 + 3D 舞台），支持逐条人工标记（通过/有问题/备注/核对人）与 CSV 导出。页面只读已有评测产物，不新增任何识别或评测结论。

入口：`http://<本机>:8879/communicate/review.html`（独立 URL，不进产品顶栏导航；页面导航可回产品三页）。数据全部来自四套冻结产物，板块计数：

| 板块 | 产物 | 计数 |
|---|---|---|
| 候选句 | `artifacts/demo-candidates-20261126/` | 300 句 / 910 版本 |
| 训练集 200 句 | `artifacts/train-accuracy-linux-20261123/` | 200 |
| 数字人 100 段 | `artifacts/avatar-accuracy-linux-20261123/` | 100 |
| 真人/数字人对照 | `artifacts/avatar-human-compare-20261124/` | 30 句 / 60 条 |

## 实现

- 后端 `slbridge/review_routes.py`：`mount_review_routes(app, *, artifacts_root, marks_path, compare_motion_root=None, ffmpeg=None, video_cache_dir=None)`。端点：`GET /v1/review/datasets`（可用性与计数）、`GET /v1/review/datasets/{key}/items`（服务端完成 JSON 连接并附带已有标记）、`GET /v1/review/media/{key}/{sub}/{name}`（名称正则白名单 + resolve 限根 + ftyp 校验 + ≤32MB）、`GET /v1/review/motions/compare/{index}`（`artifacts/avatar-train-sentences-20261112/motions` 动作 JSON，SHA256 与 manifest 记录一致才返回）、`GET/PUT /v1/review/marks`、`GET /v1/review/marks/export.csv`（原子写、带锁）。
- 视频转码：四套产物视频均为 MPEG-4 Part 2（`mpeg4` 512×512），Chrome `<video>` 不支持解码。media 端点在配置 ffmpeg 时按**源文件 SHA256** 键控按需转码 H.264（libx264 veryfast、去音轨、+faststart），缓存在 `artifacts/review-video-cache/`（新目录，不触碰冻结产物）；转码失败返回 409，前端在视频框内显示提示。未配置 ffmpeg 时回源（完整下载可用，浏览器不可解码）。profile 已有的 `--ffmpeg`（rd4ad 环境）被传入。
- 前端 `review.html/review.css/review-app.mjs`（`slbridge/animation/web/communication/`，加入 `communication_routes.py` 白名单）：四板块 tab（计数 + 缺产物标注）、筛选（全部/仅不一致/已核对/未核对）+ 文本搜索、明细面板（视频、MotionStage 3D 播放、正确标注、逐通道识别结果与一致徽标、GT 词 vs 识别词、解码分数）、人工核对标记（核对人名 localStorage 记忆）。对照板块双方视频并排 + "双方同时播放"；候选句多签者版本用条目内 tab 切换。i18n `rv.*` 键三语。
- 3D 播放复用既有 `/v1/animation/motions/{asset_id}`（100 段 registry 动作）与 `/animation/static/stage.js`；30 句对照动作用新 compare motions 端点。文案遵守既有结论边界：解码分数标注"不是正确概率"；数字人板块说明跨域回认、0 段一致是已知结果、`demo_motion_only` 仅动作级；训练集板块说明是拟合检查非泛化。
- `server.py` 增加可选参数 `--review-artifacts-root/--review-marks-path/--review-video-cache-dir`（默认值即可用，profile.json 未改）。

## 验证证据（2026-11-26 实跑）

- pytest：`tests/test_review_routes.py` 12 passed（items 合并、分数连接、媒体守卫、SHA 拒绝篡改动作、marks 读写/清除/CSV 导出、422 校验、缺产物降级、转码缓存与 409）。回归：`test_communication*.py` 32 + 新增 = **42 passed**。
- Node：`tests/review_app.test.mjs` 5 passed（tab 渲染与缺产物标注、不一致徽标与筛选、标记 PUT payload 与组级徽标、搜索与三通道/分数、语言切换）。回归：communication/meeting/realtime/shell 共 **26 passed**。
- 浏览器验收 `artifacts/linux-runtime/check_review_page.py`（隔离 headless Chrome）：四 tab 渲染与计数（300/910、200/200、100/100、30/60）、明细/三通道/分数、3D 舞台加载完成（软渲染约 13 秒后状态清空、画布出现）、对照板块双视频 + 联动播放、标记保存（reviewer/时间戳回读）与清除、**0 个未捕获 JS 异常**、全部 review 请求 2xx（视频 Range 206）。截图 6 张与 `review-check.json` 在 `artifacts/linux-runtime/review-page-check/`。
- 服务：`manage.py restart --service product` 后接口实测 `200/206`；转码首击 0.29 s（34 帧样本）；`scripts/pre_demo_check.py --skip-live` 全绿（模型身份/队列 32/状态延迟 41 ms/产品页 200）。
- CRLF：`slbridge/communication_routes.py` 逐行保留（CR 计数 91→92，新增行随上下文）。

## 2026-11-27 增补：壳集成与 3D 体验修复

- **识别核对已接入产品壳顶栏**：`shell.html` 导航新增"识别核对"（`#/review`），`shell.js` VIEWS 增加对应视图；review 页引入 `embed.mjs`（壳内隐藏自身头部、语言同步、连接位上报"本地核对数据"）。壳内 3.1 s 完成加载（LAN 实测），头部与产品完全一致；直连 `review.html` 仍可用。
- **3D"实时渲染"诊断结论**：服务端三场景（数字人 100 首条、对照板块数字人条目、换句加载）在 LAN headless 探测下全部正常加载、零异常——用户报告的问题为体验层：人物 GLB（原模型 1.6 MB + v14A 呈现模型 17.4 MB）首次加载 10–30 秒且原提示只有"正在读取…"。已改：页面打开 1.2 s 后**后台预加载人物**（首次点开即播）、加载文案改为"正在加载人物模型（首次约 10–30 秒）…"、不可用时说明原因（WebGL 不支持或加载失败）。
- **逐句数字人 3D 对照已接入（2026-11-27）**：SOKE 全量参数库在 `data/SOKE/full-library-20261107/`，核对页新增 `GET /v1/review/motions/corpus/{sample_id}`；训练集 200 句中 193 句、候选 910 个版本中 871 个可在明细面板直接播放数字人 3D 动作。其余 7 + 39 段属 `incomplete_frames`，待补 npz。`server.py` 默认自动加载该库，可用 `--corpus` 覆盖；动作与真人句同源（CSL-Daily 拟合），仅动作级展示、不作语言验收。
- **动作质量分级与排序（2026-11-27 增补）**：SOKE 每段用 `hand_max_step_degrees` 与 `mapped_step_events_over60` 分三档——`good`（手部最大帧间跳变 ≤60° 且 >60° 事件 ≤3）、`fair`（≤100° 且 ≤15）、`poor`（其余）。`/v1/review/datasets/{key}/items` 返回 `motion_quality`（含 grade、手部最大跳变、>60°/>30° 事件数），核对页列表显示"动作好/中/差"徽标、默认按动作质量优先排序、3D 区显示质量摘要。当前训练集 8 good / 116 fair / 69 poor，候选 37 / 512 / 322。注意原 `quality_warning`（>30°）在 SOKE 全库 100% 命中，已不足以区分，故改用上述分档。
- **对照数量扩展（2026-11-27 增补）**：compare30 由固定 30 条扩为 523 组 / 1124 条——原 30 条预渲染对照保留，另并入训练集 193 句与候选 300 组（871 个版本）的“真人视频 vs 实时 3D”扩展（数字人侧为实时 3D，非预渲染；复用各板块识别结果，组带 `source` 字段）。datasets 0.7 s / items 0.6 s。
- **播放倍速（2026-11-27 增补）**：3D 播放与对照双视频均支持 1x / 0.75x / 0.5x。
- 回归：Node review 5、pytest review 15 通过；无头浏览器验收 JS 0 错误、对照 tab 523 · 1124。

## 边界（阅读页面结论时必须知道）

- 页面展示的全部数字与徽标来自既有冻结产物的程序比对（逐字/词序列），**不是人工语义评审结果**；人工核对结论仅存本机 `artifacts/review-marks/marks.json`，不回写任何评测产物。
- 解码分数为长度惩罚 beam 对数分，不是正确概率；且该分数仅与训练集板块的样本连接（来自 `rejection-signal-linux-20261124` 上传链路分布）。
- 数字人板块（100 段）是跨域回认描述数据：识别输出与目标句不一致为已知实测结果；`motion_review=demo_motion_only`、`language_review=unverified`，页面如实展示不升级。
- 30 句对照的识别结果来自 2026-11-24 单次协议记录（真人 29/30、数字人 3/30 的背景见 R37 报告第 8 节）。
- 3D 播放依赖浏览器 WebGL：本机桌面真实 Chrome 需 PRIME Vulkan 参数才有硬件渲染（见坑点记忆）；headless/软件渲染下约 13 秒加载。动作目录（`artifacts/avatar-train-sentences-20261112/motions`）缺失时对照板块自动降级为仅视频。
- 未测：局域网异机浏览器访问（仅本机 127.0.0.1 验收）、葡语文案的母语复核、大量并发标记写入。
