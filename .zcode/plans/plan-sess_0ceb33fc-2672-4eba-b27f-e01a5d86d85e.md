# 人工核对页面（/communicate/review.html）实施计划

## Context

竞赛演示前需要人工核对两类质量：①训练集视频的识别结果是否与标注一致（识别情况），②数字人手势是否符合句意（动作标准性）。四套本地评测产物已具备全部逐条数据，但没有人工浏览界面——结果散落在 JSONL/CSV 里，无法高效人工核验。本页面把四套数据并成一致的三语对照界面：视频 + 正确标注 + 识别结果 + 数字人播放，并支持人工标记与导出。

用户未对板块选择作答，按推荐执行：四个板块全做、3D 播放器+渲染视频并列、支持核对标记导出、独立 URL 不进顶栏。

## 数据源（全部只读，逐条可回溯）

| 板块 key | 产物目录 | 内容 |
|---|---|---|
| `candidates` | `artifacts/demo-candidates-20261126/` | 300 候选句 × 3 签者 910 段；`eval/results.json`（reference+识别文本+exact 标志）+ `manifest.json`（clip 路径+SHA+帧区间）+ `inputs/*.mp4` |
| `train` | `artifacts/train-accuracy-linux-20261123/` | 200 句；`eval/records.json`（expected/clip/raw/live 三通道文本、gt_gloss、predicted_gloss、exact 标志）+ `inputs/*.mp4`；beam 分数从 `artifacts/rejection-signal-linux-20261124/outputs.jsonl` 按 sample_id 连接（同批裁剪片段） |
| `avatar100` | `artifacts/avatar-accuracy-linux-20261123/` | 100 段动作；`eval/references.json`（句意）+ `eval/records.json`（上传/实时识别）+ `clips/*.mp4`（渲染视频）；3D 播放复用现有 `GET /v1/animation/motions/{asset_id}`（registry 已挂载） |
| `compare30` | `artifacts/avatar-human-compare-20261124/` | 30 句同源对照；`eval/recognition-records.json`（avatar/human 双方 gloss+sentence+exact）+ `manifest.json`（human-clips/NNN.mp4、avatar-clips/NNN.mp4、动作 JSON 路径+SHA；动作已迁入 `artifacts/avatar-train-sentences-20261112/motions`） |

## 改动清单

### 后端（新建 1 个 + 改 2 个）

1. **新建 `slbridge/review_routes.py`**（LF），仿 `slbridge/communication_demos.py` 的 mount 工厂模式：
   - `mount_review_routes(app, *, artifacts_root, marks_path, compare_motion_root=None)`
   - `GET /v1/review/datasets` — 四板块元数据与可用性
   - `GET /v1/review/datasets/{key}/items` — 服务端完成 JSON 连接，返回按句分组的条目（每条含视频相对路径、参考文本、各通道识别文本、exact 标志、gloss 对比、可选 beam_score）
   - `GET /v1/review/media/{key}/{sub}/{name}` — 视频 FileResponse（starlette 0.48 支持 Range，仓库已实测 206）；名称正则白名单（仿 `communication_demos.py:13-15`）、resolve 后强制限制在对应产物子目录、MP4 ftyp 头检查、≤32MB
   - `GET /v1/review/motions/compare/{index}` — 读动作 JSON（`artifacts/avatar-train-sentences-20261112/motions/`），按 manifest 记录的 SHA256 校验后返回；目录缺失时 404 带原因（前端降级为仅视频）
   - `GET/PUT /v1/review/marks`、`GET /v1/review/marks/export.csv` — 人工核对标记存储（`artifacts/review-marks/marks.json`，按 dataset+item_id 键控，记录 status/note/reviewer/timestamp，temp+rename 原子写）
2. **改 `artifacts/linux-runtime/server.py`**（LF）：`build_app()` 增加 `review_artifacts_root/marks_path` 参数（默认 `ROOT/'artifacts'` 与 `ROOT/'artifacts/review-marks/marks.json'`），调用 `mount_review_routes`；`__main__` 加可选 CLI 参数（不改 profile.json，默认值即可用）
3. **改 `slbridge/communication_routes.py`**（**CRLF，必须保字节换行**）：`_STATIC` 加入 `review.html`、`review.css`、`review-app.mjs`

### 前端（新建 3 个 + 改 1 个）

4. **新建 `slbridge/animation/web/communication/review.html` / `review.css` / `review-app.mjs`**：
   - 顶部自带简头（品牌 + 语言菜单，复用 `i18n.mjs` 的 `initLanguage`，三语）；不进 shell 顶栏，独立页
   - 四板块 tab（含计数）；列表筛选：全部 / 仅不一致 / 已核对 / 未核对 + 文本搜索
   - 明细面板：
     - `candidates`/`train`：裁剪视频播放器 + 标注文本 + 识别文本（逐通道、一致/不一致徽标）+ GT gloss vs SLRT 词（train）+ 解码分数列（标注"解码分数，非正确概率"）
     - `avatar100`：渲染视频 + MotionStage 3D 播放器（`import {MotionStage} from '/animation/static/stage.js'`，assist 页 `communication/app.js:1,171` 已有同范式）+ 句意 + 上传/实时识别 + motion_review 字段原样展示
     - `compare30`：真人/数字人视频并排 + 联动播放/暂停 + 双方识别文本与 exact 徽标 + 3D 动作（可选，动作目录缺失时降级）
   - 标记控件：通过 / 有问题 + 备注 + 核对人（localStorage 记住），PUT 后行上显示已核对徽标；导出 CSV 按钮
   - 每个板块固定展示一句数据边界说明（三语）：train=训练集拟合检查非泛化；avatar100=跨域回认描述数据（识别与目标不一致为已知结果），motion_review 仅动作级非语言认证；candidates=演示候选筛选结果；compare30=同源成对对照
5. **改 `slbridge/animation/web/communication/i18n.mjs`**（LF）：新增 `rv.*` 键（tab、筛选、列名、按钮、标记、边界说明）三语

### 测试与验收（新建 3 个）

6. **`tests/test_review_routes.py`**（pytest）：tmp_path 构造四套微型 fixture（按真实 schema），断言 items 合并正确、媒体 200/ftyp、路径穿越拒绝、marks 读写与 CSV 导出。运行：`/media/dglguser/datadisk/software/anaconda3/envs/signlanguage-bridge/bin/python -m pytest tests/test_review_routes.py -q`
7. **`tests/review_app.test.mjs`**（Node，仿 `tests/communication_shell.test.mjs` 的 DOM shim 范式）：列表渲染、不一致筛选、标记流程 payload、语言切换。运行：`node --import ./tests/animation-test-loader.mjs --test tests/review_app.test.mjs`
8. **`artifacts/linux-runtime/check_review_page.py`**（仿 `check_meeting_lan.py`）：headless Chrome 打开 `http://127.0.0.1:8879/communicate/review.html`，断言四 tab 渲染、切换板块、打开一条明细、视频请求 200、标记写入并回读，输出 JSON+截图证据到 `artifacts/linux-runtime/review-page-check/`

### 报告

9. **`docs/reports/review-page-2026-11-26.md`**：范围、证据（测试与浏览器验收输出）、边界（不新增任何识别/评测结论；页面内分数与徽标全部来自既有产物）

## 实施注意（来自坑点记忆）

- **CRLF**：`communication_routes.py` 是 CRLF 文件，用 Edit 精确替换（保留换行），改后 `grep -c $'\r'` 行数比对
- **i18n.mjs 模块顶层禁止访问 DOM**（Node 测试无 DOM 导入）
- **新增静态文件必须加白名单**，否则 404
- **页面文案不得把识别结果/一致性写成"准确率"**；beam 分数必须标注非正确概率；avatar 回认是跨域描述数据
- review 页不发任何轮询请求（静态数据），不触碰 8765 识别服务

## 验证

1. pytest + Node 定向测试通过；既有基线不受影响（`tests/test_communication*.py` 不改动）
2. `python3 artifacts/linux-runtime/manage.py restart --service product` 后：
   - `curl http://127.0.0.1:8879/v1/review/datasets` 返回四板块计数
   - `curl -I http://127.0.0.1:8879/v1/review/media/candidates/-/S001783_P0000_T00.mp4` 200
   - 浏览器验收脚本全绿 + 截图人工确认
3. `python scripts/pre_demo_check.py --skip-live` 保持全绿（确认未破坏产品服务）
