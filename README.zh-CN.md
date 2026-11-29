# 中巴手语桥 · SignLanguage Bridge

面向中国与巴西听障人群交流的研究与演示系统。当前形态是 **Web 为主、双服务进程**：识别服务（8765）加载手语模型，产品服务（8879）提供页面、动作生成与人工核对；两边通过本机回环 HTTP/WebSocket 解耦。

**更新：2026-11-29。** 本 README 描述当前代码与本机运行配置，历史验收记录按各自日期理解。数据、模型权重、人物包与运行产物均在本地，不随 Git 分发。

语言：[English](README.md) · [中文](README.zh-CN.md)

## 本次更新内容

| 方向 | 变更 | 证据 |
|---|---|---|
| 实时运行时 | 有边界的稳定性专项：可恢复的 `RESYNC` 状态、resync 与词门控计数、迟到旧句不再覆盖当前主字幕 | [阶段一报告](docs/reports/realtime-runtime-stability-phase1-2026-11-28.md) |
| 实时协议 | 可选 `boundary_ack`：`boundary` 可携带递增整数 `request_id`，重复请求不重复切句，超容量显式拒绝，旧格式 `{"type":"boundary"}` 仍可用 | `slbridge/realtime_worker.py`、`slbridge/realtime_protocol.py` |
| SLRT 断句 | 真实停顿（`word_pause`）与定词后自动断句；超长输入保存为 `interrupted: true`，不当作完整句子交付 | [SLRT 草稿交付](docs/reports/realtime-slrt-draft-delivery-2026-11-29.md) |
| LLM 草稿 | 已定词段可异步生成中文草稿，任务绑定同一句段，服务端校验词槽与连接成分 | `slbridge/gloss_draft.py`、`docs/realtime-csl.md` |
| LLM 设置页 | `/communicate/llm-settings.html` 可编辑启用开关、服务地址、模型、思考模式、超时、`max_tokens` 与 API Key；不回传明文密钥，无活动会话时保存立即生效 | `slbridge/config_routes.py`（`GET/PUT /v1/config/llm`） |
| 可观测性 | `slbridge/run_manifest.py` 记录 commit/分支/dirty、配置与权重 SHA、运行时版本；浏览器与服务端采样日志，配 `scripts/summarize_realtime_trace.py` 汇总 | `python -m slbridge.run_manifest --help` |
| CI | `.github/workflows/ci.yml` 跑 CPU pytest 与 Node 客户端测试，不下载任何模型权重 | `.github/workflows/ci.yml` |

## 当前能力一览

| 方向 | 当前实现 | 状态边界 |
|---|---|---|
| 上传视频 → 中文 | CSL-Daily Uni-Sign pose-only stage1，完整片段推理 | 训练集拟合 198/200；未见句仅 7/200，不可演示库外句 |
| 实时视频 → 增量词 + 句末中文 | SLRT 滑窗出 Gloss 词，句界后 Uni-Sign 补整句中文 | 训练集实时句末 197/200；出词 WER 24.09%，不作最终结果展示 |
| 实时视频 → 词 + 可选 LLM 草稿 | SLRT 逐段出词，异步 `gloss_draft` 任务绑定同一段 | 草稿链路已端到端验证；语义质量未人工审核 |
| 中文 → 中国手语动作 | T2G 规划 + 词动作快速组合；可选 SignSparK 完整生成 | 快速组合秒级；完整生成 GPU 串行，约 4 分钟/4 秒句 |
| 数字人表达 | Godette v14A 运行时 GLB，动作 JSON 实时驱动 | 动作与语言质量均未验收；数字人回认不作为识别输入 |
| 人工核对 | `/communicate/review.html` 四板块并排核对与标记导出 | 页面只读冻结产物，不产生新的识别或评测结论 |
| 会议字幕 | 屏幕/视频分段录制、逐段提交识别、字幕历史 | 局域网 HTTP 已修复；屏幕共享需安全上下文（HTTPS 或 localhost） |
| 巴西手语 | MediaPipe 225 维 + 12 词 RF 试点，中葡释义草案 | 未部署为实时链路，释义未核验 |
| CE-CSL 词序列 | TFNet RGB/CTC ONNX，独立 v2/v3 API | 500 段测试语料 WER 32.80%（ONNX CUDA），非产品默认 |

## 系统架构

```mermaid
flowchart LR
    B["浏览器<br/>/communicate/ · /communicate/realtime.html<br/>/communicate/review.html · /animation/ · /generate/"]
    P["产品服务 8879<br/>server.py<br/>页面 · 识别网关 · 动作装配 · 核对"]
    R["识别服务 8765<br/>api_cli.py<br/>模型管理器 · v1/v2/v3 API · WS"]
    U["Uni-Sign pose stage1<br/>整句 SLT → 中文"]
    S["SLRT online CSL<br/>滑窗 → Gloss 词"]
    T["CE-CSL TFNet<br/>ONNX CTC → Gloss 序列"]
    G["动作与生成<br/>动作归档 · SOKE 语料 · 词库<br/>SignSparK · v14A GLB"]

    B -->|HTTP/WS 同源| P
    P -->|loopback HTTP/WS| R
    R --> U
    R --> S
    R --> T
    P --> G
```

### 为什么分成两个进程

- **模型隔离**：8765 进程持有 GPU 权重与模型锁；页面刷新、静态资源更新、核对页重启都不触发模型重载。
- **页面隔离**：8879 只编排业务，不导入模型代码；识别服务不可用时，文字回复、动作生成与核对页仍可工作。
- **身份校验**：`artifacts/linux-runtime/manage.py` 读取 `profile.json`，按 `/proc/<pid>/cmdline` 核对进程身份后再启停，避免误杀同端口进程。模型进程与页面进程可以分别重启。

### 页面入口

| 路径 | 页面 | 职责 |
|---|---|---|
| `/communicate/` | `shell.html` | 产品壳，内嵌会议、实时、表达、核对四个视图 |
| `/communicate/meeting.html` | 会议字幕 | 视频/屏幕分段录制、逐段提交识别、字幕历史 |
| `/communicate/realtime.html` | 实时字幕 | 摄像头/视频/共享画面连续识别，词与句末中文 |
| `/communicate/assist.html` | 文字表达 | 输入中文 → 规划 → 快速组合或 SignSparK 生成 → 数字人播放 |
| `/communicate/llm-settings.html` | LLM 设置 | 编辑服务端 LLM 配置（启用、服务地址、模型、思考模式、超时、`max_tokens`、API Key） |
| `/communicate/review.html` | 人工核对 | 四板块视频/3D/标注/识别结果并排、逐条标记与 CSV 导出 |
| `/animation/` | 动画工作台 | 100 段动作归档检索、单条加载、原始/修订对照 |
| `/generate/` | 文字生成页 | 快速组合与 SignSparK 完整生成的研究入口 |

`server.py`（位于本机运行目录）在启动时装配动画路由、文字生成、词组合、沟通与核对路由；`/communicate/` 默认落到 `shell.html`。产品服务**不直接加载识别模型**，只通过 `RecognitionGateway` 访问 `127.0.0.1:8765`，且只允许回环地址。

## 快速开始（本机 Linux）

已验证环境为 Anaconda 的 `signlanguage-bridge`（识别 + 产品）与 `signspark`（SignSparK 生成）。本机运行画像、模型目录与页面脚本在 `artifacts/linux-runtime/`，该目录是本地运行态，不纳入版本控制。

```bash
conda activate signlanguage-bridge

python artifacts/linux-runtime/manage.py status
python artifacts/linux-runtime/manage.py restart                    # 两端一起重启，会重载模型
python artifacts/linux-runtime/manage.py restart --service product # 只重启页面/静态资源

python scripts/pre_demo_check.py --skip-live                       # 演示前自检，exit 0 为通过
```

入口：<https://127.0.0.1:8879/communicate/>（局域网访问使用本机 IP，例如 `https://10.45.25.55:8879/communicate/`）。8765 只监听回环；8879 监听 `0.0.0.0` 并以 TLS 提供页面。详细 Conda 与人物接入说明见 [本机运行说明](artifacts/linux-runtime/README-Conda.md)。

8879 使用本地 CA 签发的服务器证书（`artifacts/linux-runtime/tls/`，SAN 含 `10.45.25.55`、`127.0.0.1`、`localhost`）。**客户端必须导入一次 `tls/rootCA.pem` 才能无警告访问并启用摄像头/屏幕共享**；IP 变化后用 `python artifacts/linux-runtime/issue_tls_cert.py --ip <新IP> --ip 127.0.0.1 --dns localhost` 重签服务器证书（根 CA 复用，客户端无需重新导入），再重启 `product`。

修改前端静态资源或路由后重启 `product`；修改模型目录、实时配置或权重后重启 `recognition`。**演示前重启识别服务后必须先跑一个暖机会话**，首个连续会话的句末翻译偶发被 1.5 秒等待上限拒绝。

### 本机实际配置

| 文件 | 作用 |
|---|---|
| `artifacts/linux-runtime/profile.json` | 两端命令、端口、conda 前缀、人物版本与 SHA256 |
| `artifacts/linux-runtime/recognition-catalog.json` | 模型别名 → 本地 bundle 目录 |
| `artifacts/linux-runtime/realtime.json` | 实时停顿 0.8 s、单句上限 8 s、输入队列 32、LLM 配置 |
| `artifacts/linux-runtime/slrt.json` | SLRT 资源、RTMPose 前端、窗口 16/步长 4/投票 3 |
| `configs/animation/word-composition.linux.json` | 快速组合词库与 T2G 规划器 |
| `configs/animation/generation.linux.json` | SignSparK 源码、文本资产、三流权重与输出目录 |

`configs/*.example.json` 是可提交的 schema 模板；本机实际配置（如 `configs/model_defaults.json`）被 `.gitignore` 排除。

## 识别链路

### 三条中文链路及默认选择

- **Uni-Sign pose-only stage1（产品默认）**：`csl_daily_pose_only_slt.pth`，输入 RTMPose WholeBody 133 点（取身体/双手/面部 69 点，x、y、置信度），输出整句中文。整句模型使用对称时间卷积与双向 mT5 encoder，**不是原生流式模型**；实时页面是在句界后用已缓存姿态重新推理。
- **SLRT（实时词）**：EMNLP 2024 双流 S3D，CSL-Daily 2001 类，`window_size=16`、`stride=4`、`vote_size=3`。逐窗出 Gloss 词，只作为过程中的证据，不直接当最终中文。
- **CE-CSL TFNet（可选）**：RGB/CTC，输出完整片段的 Gloss 序列，ONNX CPU/CUDA 与 v2 API。当前产品 profile 未使用它，保留为跨域研究与独立 API 能力。
- **Libras RF（试点）**：MediaPipe 225 维关键点 + 12 词随机森林，输出待核验的中葡释义。

本机 `recognition` 命令把 `csl` 路由固定为 `unisign_pose_stage1`，`libras` 为 `libras-rf`；`SLBRIDGE_ENV=prod` 时模型默认解析同样落到 stage1，dev/test 才使用 stage2。

### 实时链路：增量词与句末中文

```mermaid
flowchart LR
    A["浏览器选区 JPEG 帧<br/>512×512 · ≤180 KiB"] --> B["RTMPose 133 点<br/>共享姿态前端"]
    B --> C["SLRT 窗口识词"]
    C --> D["WebSocket 增量 word 事件"]
    B --> E["有界句段姿态缓存"]
    C --> E
    E -->|"停顿/手动句界/EOF"| F["Uni-Sign 句末整句翻译"]
    F --> G["sentence 事件与历史"]
    C --> H["可选 LLM 辅助核对"]
    G --> H
    H --> I["单独的建议或风险提示"]
```

- 模型端能力：`GET /v3/realtime`；WebSocket：`WS /v3/realtime`，协议 `csl-realtime-v1`；产品端对应 `/v1/communication/realtime`。
- 词模式：`"sentence_translation": false` 时 SLRT 自己持有 RTMPose 前端，实时会话可独立于整段识别模型启动，并在停顿、手动句界或自然 EOF 时发送 `word_segment`。静息姿态帧计入 `idle_pose_frames`，不产生 SLRT 滑窗；源缺口与姿态中断清除旧上下文。
- 自动断句使用源视频时间。常规停顿需要动作和新词均安静至少 `pause_seconds`（默认 0.8 秒），并有空白窗口或手部回到休息区。已有定词且全部结算时，连续空白窗口达到两倍 `pause_seconds` 也可结束本段，事件原因为 `word_pause`。手动结束与自然 EOF 同样保存已定词。
- 段长超限时保留已定词、标记 `interrupted: true`，并把状态机置为可恢复的 `RESYNC`（`resync_reason="utterance_limit"`）。恢复只发生在停顿或手动分句，持续运动不会自动恢复；RESYNC 期间词仍被门控，引擎只将其计入 `words_gated_inactive`。
- 单 GPU 采用词优先调度：先处理当前帧与积压，再执行已完成句末翻译；最多两个句末任务按句序等待，等待超过 1.5 s 明确拒绝并保留实时词，不无限排队、不覆盖前一句。
- 单个 CSL 会话持有模型租约。输入队列（`queue_size`，默认 32 帧约 1.07 s）满时淘汰帧并累计 `input_dropped`；已接受的分句及其前缀受保护，后到的帧不能占用已接受句界。
- `ready.capabilities.boundary_ack=true` 时，客户端可发送带递增整数 `request_id` 的 `boundary`，服务端用 `boundary_ack` 返回对应 ID 与状态；已接受的重复请求不会再次切句，超出控制队列容量的请求显式拒绝，原格式 `{"type":"boundary"}` 仍可用。
- 句末结果携带源 epoch、采样帧号、会话 ID、句号与修订号，逐项校验以拒绝迟到结果；浏览器后台、跳播或换源都会取消会话。
- LLM 草稿（`gloss_drafts`）需要服务端 `llm.enabled` 与受控代理。只对已定词段起草，任务绑定同一段（`kind=gloss_draft`），原词始终保留。模型只收到识别词与已交付中文，不发送视频、姿态、练习目标句或评测参考。
- 帧上限 512×512，JPEG ≤180 KiB，单消息 ≤256 KiB；凭据保留在服务端，请求 Origin 须匹配页面；会话最长 30 分钟。

详细协议、分段规则与操作说明见 [实时中国手语](docs/realtime-csl.md) 与 [产品使用说明](docs/communication-product.md)。

### 采样日志

开始前勾选“为下次识别记录采样日志”，复现后下载 `sampling-browser-<session_id>.json`；配置了 `event_log_dir` 的识别服务还会写入 `sampling-<session_id>.jsonl`。浏览器侧记录采样槽、跳过槽、JPEG 大小与耗时、发送积压与逐帧 ACK；服务端记录入队、解码、淘汰、处理、姿态拒绝与每个 SLRT 窗口的源帧号。两端用一条命令汇总：

```bash
python scripts/summarize_realtime_trace.py --browser sampling-browser-SESSION.json --server sampling-SESSION.jsonl
```

### 已实测指标

| 场景 | 结果 | 来源与范围 |
|---|---|---|
| CE-CSL 测试 500 段，PyTorch/CUDA | 逐句平均 WER 32.4794%，语料 WER 32.8289% | 冻结词表与划分；WER 不是分类准确率 |
| CE-CSL 测试 500 段，ONNX CUDA | 32.4394% / 32.7961%，499/500 条词序列一致 | 差异项单独保留；见 [GPU 报告](docs/reports/ctc-gpu-inference-2026-10-11.md) |
| Uni-Sign CSL-Daily test 1,176 段 | BLEU-4 25.55（论文 25.61），1,029/1,176 与作者快照逐字一致 | 本机复现上游模型，非产品泛化 |
| Uni-Sign 跨域 CE-CSL 500 段 | 严格整句 0/500，BLEU-zh 7.99、chrF 9.38、字符编辑相似度 22.51% | 仅跨域诊断；[报告](docs/reports/unisign-cecsl-cross-domain-accuracy-2026-10-23.md) |
| 训练集 200 句（10 签者各 20 句），上传 | 198/200 整句一致，BLEU-4 89.55，P50/P95 1.37/2.03 s | 训练集拟合，不是泛化；[报告](docs/reports/train-and-avatar-accuracy-linux-2026-11-23.md) |
| 训练集 200 句，实时句末 | 197/200，首词 P50/P95 764/1750 ms，句末附加 P50 1358 ms | 28,993 帧零丢帧、零翻译拒绝；私有无轮询实例 |
| 训练集 200 句，实时出词 | 词 WER 24.09%，词序列完全一致 48/200 | 出词与句末中文是两个指标 |
| 未见测试句 200 句 | 7/200 整句一致，BLEU-4 3.9 | 演示只能使用练过的句子 |
| 拒答信号（上传链路） | beam 分数 AUC 0.995/0.999；阈值 -0.62 时已见正确句零误标、标出 87.6% 未见错误 | 标不出词级近误；实时链路未校准 |
| 实时稳定性回归（2026-11-28） | 87 passed / 1 failed（唯一失败仅缺 `torch`），Node 24 passed，修复前后对照均 PASS | 有边界稳定性专项，行为保持并新增可观测；[报告](docs/reports/realtime-runtime-stability-phase1-2026-11-28.md) |
| SLRT 断句与草稿（2026-11-29） | 510 帧回放 ×3：零丢帧、定词一致（「你们 · 好」）、边界提前 0.40/0.47 s；DeepSeek 草稿 2.29 s（合成词）、595 ms 服务端（浏览器回放） | 单会话回放，不等同摄像头或泛化准确率；[报告](docs/reports/realtime-slrt-draft-delivery-2026-11-29.md) |

## 动作与数字人链路

### 两条生成路径

```mermaid
flowchart LR
    X["中文输入"] --> Y["T2G 规划器<br/>mBART beam=4<br/>文字 → Gloss"]
    Y --> Z["快速组合<br/>词条检索 + 6 帧过渡"]
    Y --> W["SignSparK 完整生成<br/>body/hand/face 三流扩散"]
    Z --> M["动作 JSON"]
    W --> M
    M --> V["Godette v14A GLB<br/>Three.js 实时播放"]
```

- **快速组合**：本地词库检索、逐词拼接与过渡插值，缺词或检测到已知遗漏时阻止播放。本机实测三次热请求约 147/104/128 ms（历史报告数据，非 P95）。
- **SignSparK 完整生成**：三流各约 5.58 GB 权重，按 304 帧训练形状生成后裁剪，扩散 steps=50，子进程 GPU worker 有界队列。可选 4/6/8/10 秒，帧数 = 秒数 × 30；本机实测约 240–250 秒/4 秒句，首次 T2G 加载约 9.7 s。
- **为什么慢且需要 GPU**：三套 UNet 权重 + 50 步扩散 + 串行单 worker；CPU 只做编排与队列。这个生成器不能与识别模型抢同一块显存，故独立 `signspark` 环境与子进程。

### 动作数据与人物

- **动作归档**：`assets/action_archive/signbridge-chrome-extension-motion-demo-20261022.zip`，不可变校验（SHA256），55 关节骨架，供 `/animation/` 与对话页整句匹配。
- **SOKE 全量参数库**：`data/SOKE/full-library-20261107/`，索引 20,654 段、可转换 19,877 段、7,376 个不同文本、10 位签者；训练/验证/测试 18,401/1,077/1,176。产品服务默认把它接入**核对页的 3D 播放**（`/v1/review/motions/corpus/{sample_id}`）；`/animation/` 的整库检索需用 `slbridge-animation --corpus <目录>` 显式挂载。
- **词库**：`external/SignSparK_Retrieval/word-library-v1/`，当前 5,916 个词动作单元、1,990 个标签、133,687 条输入标注（95 个候选因缺少原生 LMDB 片段失败）。标签数不等于可用词条数。
- **人物**：Godette v14A，运行时 GLB `535fc9ab…`，独立 presentation bundle 校验 manifest 与 SHA；许可 CC BY 4.0。人物资源在 `artifacts/linux-runtime/presentation-v14a/`。

### 动作质量分级

核对页按 SOKE 每段的 `hand_max_step_degrees` 与 `mapped_step_events_over60` 分三档：

- `good`：手部最大帧间跳变 ≤60°，且 >60° 事件 ≤3；
- `fair`：≤100°，且 >60° 事件 ≤15；
- `poor`：其余。

当前有对应动作的 193 段训练集为 8 good / 116 fair / 69 poor，871 个候选版本为 37 / 512 / 322。这只是动作级分档，不构成语言、手形语义或自然度验收。

## 人工核对页

入口 `/communicate/review.html`（也嵌入产品壳的“识别核对”视图）。四个板块：

| 板块 | 产物 | 计数 |
|---|---|---|
| 候选句 | `artifacts/demo-candidates-20261126/` | 300 句 / 910 个签者版本 |
| 训练集 | `artifacts/train-accuracy-linux-20261123/` | 200 句 |
| 数字人 | `artifacts/avatar-accuracy-linux-20261123/` | 100 段 |
| 真人/数字人对照 | `artifacts/avatar-human-compare-20261124/` | 30 句 / 60 条，扩展后 523 组 / 1,124 条 |

实现要点：

- 后端 `slbridge/review_routes.py`：数据集与条目、媒体白名单、动作 JSON、人工标记读写与 CSV 导出。媒体端点按**源文件 SHA256** 键控转码 H.264（源产物是 MPEG-4 Part 2，Chrome 不能直接解码），缓存在 `artifacts/review-video-cache/`，不改写冻结产物。
- SOKE 3D 播放：训练集 193/200、候选 871/910 有对应动作；其余属 `incomplete_frames`。
- 前端支持全部/仅不一致/已核对/未核对筛选、文本搜索、逐通道一致徽标、解码分数、三语界面、1x/0.75x/0.5x 倍速。
- 页面展示的数字来自冻结产物的程序比对，**不是人工语义评审**；人工标记只写本机 `artifacts/review-marks/marks.json`。解码分数是长度惩罚 beam 对数分，不是正确概率。详见 [核对页报告](docs/reports/review-page-2026-11-26.md)。

## 数据、模型与外部资产

| 目录 | 内容 | 是否入 Git |
|---|---|---|
| `data/` | CE-CSL、CSL-Daily 原始视频与标注、Libras、SOKE 全量库 | 否 |
| `models/` | Uni-Sign、CE-CSL TFNet、SLRT、Spoken2Sign、旧 RF 模型与上游源码 | 否 |
| `artifacts/` | 索引、split、评测产物、运行画像、日志、转码缓存 | 否 |
| `external/` | SignSparK 源码与三流权重、SOKE 依赖、词库、T2G 模型 | 否（按传输清单管理） |
| `assets/` | 动作归档、Godette 人物与预览资源 | 是（仅小文件） |
| `configs/` | schema 与 example 配置 | 是（本机实际配置除外） |

本机 2026-11-27 实测体量：`data/` 约 89 GB、`models/` 约 46 GB、`external/` 约 18 GB、`artifacts/` 约 1.5 GB。外部资产的来源、SHA256 与传送方式见 [external/TRANSFER.md](external/TRANSFER.md)。

## 实验与评测

### P-1 可复现性实验（2026-10-26）

`experiments/p1/` 保存 PLAN、run manifest、模型输出与指标。核心结论：

| 实验 | 结果 |
|---|---|
| E01 Pilot-50 复现 | 三路 50/50 成功，与历史快照 100% 逐字一致 |
| E02 同任务翻译 | A(视频) BLEU-4 24.8157；A2(官方 pose) 25.5846；B0(Gloss join) 12.2183；A/A2 oracle 上限 26.598 |
| E03 置信度 | SLRT raw 分数 ECE 0.3041（不是概率）；OOF Platt 后 ECE 0.026、AUC 0.745；Uni-Sign 无导出分数 |
| E04 GPU 性能 | 热启动 e2e P50：Uni-Sign pose 277.6 ms、video 2,690.4 ms、SLRT 9,865.1 ms |
| E05 前缀/在线 | Uni-Sign pose 80/80 前缀可用，但相邻前缀改写率 67%，无原生 Partial；SLRT partial 需 11 帧 lookahead |
| E06 规则仲裁 | A2 调用率 38.1%、+0.17 BLEU、错停优胜 5.2%；LLM 分支 BLOCKED |

要点：Uni-Sign 是整句重估模型，不能把离线整句延迟写成实时首稳；SLRT 分数只能排序，必须按签者分组校准；融合潜在收益存在，但规则级联收益很小。完整证据见 [P-1 执行报告](docs/experiments/P-1/P1_EXECUTION_REPORT.md) 与 [项目级索引](docs/reports/p1-experiments-2026-10-26.md)。

### 竞赛演示基线（2026-11-24/25）

- 演示脚本应从候选句清单中选取：300 句 × 910 个签者版本中，294 句的全部版本整句一致（版本级 99.3%）。
- 演示只能用练过的句子；未见句 7/200。
- 连续会话队列 16→32 后 6/6 存活、79/80 句与单句一致；曾触发死锁的状态查询已修复。
- 摄像头、陌生签者、现场网络仍是最大未知项；摄像头权限只在 `localhost` 可用。
- 排练与冻结点见 [竞赛演示优化执行计划](docs/竞赛演示优化_执行计划_2026-11-24.md)。

## 目录结构

```text
slbridge/                 核心包
  api*.py                 FastAPI、模型生命周期、v1/v2/v3 契约
  realtime_*.py           WebSocket 实时会话、引擎、协议、句段、worker、trace、核对
  communication*.py       产品页面、网关、示范目录、实时桥
  config_routes.py        服务端 LLM 配置读写（GET/PUT /v1/config/llm）
  gloss_draft.py          已定词段的异步 LLM 草稿任务
  run_manifest.py         运行版本 manifest 采集与 CLI
  review_routes.py        核对页后端
  uni_sign*.py            Uni-Sign 适配、姿态预处理、RGB/pose 前端
  slrt/                   SLRT 双流 S3D 模型与 CLI
  animation/              动作注册、SOKE 语料、词组合、SignSparK、呈现包、Web 源码
  desktop*.py             PySide6 桌面（可选，非当前主入口）
configs/                  模型/实时/动画配置与 example
tests/                    pytest 与 Node 前端测试（186 个文件，46 个 .test.mjs）
scripts/                  评测、探针、自检、动画与实时工具
experiments/p1/           P-1 实验基础设施、run 记录、评测器
docs/                     设计、接入、坑点记忆、报告与实验索引
assets/                   动作归档、Godette 人物与预览
app/                      旧桌面启动包装与历史采集/训练脚本
.github/workflows/ci.yml  CPU 质量门禁
```

## 测试

```bash
# 后端与接口（CPU 可跑，缺可选依赖的模块会跳过）
pytest -q
pytest -k test_review_routes

# 前端（Node 18+）
node --test tests/*.test.mjs
```

- `pytest` 配置 `testpaths=["tests"]`、`pythonpath=["."]`。
- 真实模型/视频测试多为 opt-in：`SLBRIDGE_RGB_POSE_GPU=1` 才跑 GPU 复现；缺少 `torch`/`cv2`/`rtmlib` 或真实视频时 `importorskip`/`skip`。
- 非回环启动识别服务需要 `SLBRIDGE_API_TOKEN`；`SLBRIDGE_ENV` 控制模型默认解析。
- 前端测试通过 `slbridge/animation/web/package.json` 声明 ESM，Node 直接导入 `.js`。
- CI（`.github/workflows/ci.yml`）安装 numpy/pillow/fastapi/httpx/pytest/opencv-headless，跑实时 pytest 与 Node 客户端测试，不下载任何模型权重。

2026-11-28/29 实时改动使用的回归命令：

```bash
python -m pytest tests/test_realtime_resync.py tests/test_realtime_segment.py \
  tests/test_realtime_engine.py tests/test_run_manifest.py tests/test_realtime_worker.py \
  tests/test_realtime_protocol.py tests/test_realtime_service.py tests/test_realtime_routes.py \
  tests/test_realtime_latency.py -q
node --test tests/realtime_client.test.mjs
python scripts/experiment_stability_before_after.py
node scripts/experiment_client_stale_before_after.mjs
python -m slbridge.run_manifest --out run_manifest.json --device cpu
```

## 已知限制与合规边界

- **未见句不泛化**：训练集 198/200，但未见测试句 7/200。演示脚本必须限定在已见句内。
- **数字人动作未验收**：100 段跨域回认中，上传通道实际尝试的 89 段（11 段超过 15 秒上限）全部输出流利但无关的中文、0 段与目标一致；实时通道 92/100 因停顿门控不触发而零输出。30 句同源对照中真人 29/30、数字人 3/30。根因是数字人手部关键点坐标与臂身轨迹；单独修手指几何或缩放手部都不解决问题，不要把数字人画面送入识别通道当作动作验证。
- **连续实时会话余量薄**：队列 32 缓解了过载，但句末翻译仍在采集线程内执行（P50 约 296 ms，最长约 612 ms），重启首句与并发轮询仍可能触发拒句。
- **摄像头与屏幕共享**：需要安全上下文。8879 已用本地 CA 证书提供 HTTPS，客户端导入 `tls/rootCA.pem` 后可在局域网使用 `getUserMedia`/`getDisplayMedia`；未导入证书而手动忽略警告时，浏览器仍视为非安全上下文，摄像头不可用。也可用 SSH 本地转发到 `localhost`。
- **桌面与标点**：Libras 中葡释义、CE-CSL 跨语言句子翻译未通过人工语义审核；页面的“确认”只表示本人核对，不是语义正确概率。
- **许可**：Uni-Sign 权重 CC BY-NC 4.0（禁止商用），上游固定提交无 LICENSE 文件；SOKE 数据 CC BY-NC-ND 4.0；Godette 人物 CC BY 4.0；Spoken2Sign 含 MPG 许可声明。公开来源不代表已获商业使用授权。
- **工程可用不等于验收通过**：页面可播放、请求返回 200、日志无异常，都不能替代识别准确率、语言语义、手形、穿模或自然度验收。

新踩的坑请按 [项目坑点记忆](docs/agents/model-evaluation-pitfalls.md) 的格式补充触发条件、证据、避免办法与日期，并区分“已修复”“待验证”“验收未通过”。

## 可选模块与历史能力

以下能力仍保留，但不是当前 Web 演示主路径：

- **PySide6 桌面与关键点工作台**：`slbridge-desktop`、`slbridge-keypoints`；操作见 [视频与摄像头字幕](docs/视频摄像头与字幕_使用说明_2026-10-09.md) 与 [关键点工作台](docs/keypoint-workbench-usage.md)。
- **CE-CSL / Uni-Sign / SLRT 独立 CLI**：`slbridge-cecsl`、`slbridge-api`、`slbridge-slrt`；接入见 [CE-CSL 接入说明](docs/CE-CSL_TFNet_ONNX接入与验证_2026-10-09.md)、[Uni-Sign 接入说明](docs/uni-sign-integration.md)、[SLRT 接入说明](docs/slrt-integration.md)。
- **模型 API 与 ONNX**：统一模型管理器、v1 分类、v2 词序列、v3 多语言路由；见 [API/ONNX 使用说明](docs/模型运行API与ONNX_使用说明_2026-10-09.md)。
- **Libras RGB 试点**：12 条目 / 360 视频，accuracy 63.9%、macro-F1 0.603；见 [训练与验证](docs/巴西手语训练与验证_2026-10-09.md)。
- **旧桌面原型与采集/训练脚本**：`app/` 保留；训练请使用 `slbridge` CLI。

## 文档导航

- 项目协作规则与优先级：[AGENTS.md](AGENTS.md)
- 全量文档索引：[docs/README.md](docs/README.md)
- 坑点与评测边界（改模型/评测前必读）：[docs/agents/model-evaluation-pitfalls.md](docs/agents/model-evaluation-pitfalls.md)
- 产品与实时：[communication-product.md](docs/communication-product.md) · [realtime-csl.md](docs/realtime-csl.md)
- 动画与人物：[csl-animation-workspace.md](docs/csl-animation-workspace.md) · [动画整合状态](docs/reports/animation-consolidated-status-2026-11-08.md) · [v14A Linux 接入](docs/reports/godette-v14a-linux-deployment-2026-11-20.md)
- 最新实测：[训练集与数字人评测](docs/reports/train-and-avatar-accuracy-linux-2026-11-23.md) · [核对页](docs/reports/review-page-2026-11-26.md) · [会议字幕局域网修复](docs/reports/meeting-lan-subtitles-2026-11-20.md)
- 最新实时报告：[运行时稳定性阶段一](docs/reports/realtime-runtime-stability-phase1-2026-11-28.md) · [SLRT 草稿交付](docs/reports/realtime-slrt-draft-delivery-2026-11-29.md) · [识别差距实验](docs/reports/realtime-recognition-experiments-2026-11-28.md)
- 实验：[P-1 执行报告](docs/experiments/P-1/P1_EXECUTION_REPORT.md) · [项目级实验索引](docs/reports/p1-experiments-2026-10-26.md)
- 核心设计（历史基线）：[核心框架设计](docs/核心框架设计_2026-10-09.md) · [核心验收](docs/reports/core-implementation-2026-10-09.md)