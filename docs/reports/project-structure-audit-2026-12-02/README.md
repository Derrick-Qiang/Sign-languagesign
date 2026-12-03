# 项目目录全盘扫描与整理台账

扫描日期：2026-12-02（America/Sao_Paulo）。工作区：`仓库根目录`。

后续进展：[部署入口与双语应用首批迁移记录](../project-structure-bc-2026-12-02.md)。下文保留扫描阶段的原始状态和统计口径。

本轮已完成文件系统盘点、源码入口与路径依赖审查、重复副本核对、目录导航整理。**源码、模型、课程文件及运行目录尚未迁移；迁移方案待审阅。** 本报告描述当前磁盘与源码事实，不重新确认历史模型成绩、摄像头验收或远端服务状态。

## 1. 扫描范围与口径

- 递归枚举工作区，包括隐藏目录、Git、本地环境、被忽略的模型与外部资源；使用文件元数据统计，不加载模型，不跟随符号链接。
- 扫描快照共 **63,004 个普通文件、25.08 GiB 逻辑大小、9 个符号链接**，读取错误为 0。此数字包含 `.git`、虚拟环境和缓存，不能当作项目源码量。
- Git 索引有 **2,160 个受跟踪路径**；扫描开始时有 **25 个已修改的受跟踪文件**，另有大量未跟踪文件。既有改动已单独留存摘要核对，本轮不覆盖其产品代码。
- 对 `slbridge/`、`app/`、`scripts/`、`tests/` 的 Python 源码做 AST 静态分析，列出 **1,006 条项目导入记录**；不代表完整动态依赖图。
- 目录清单共 **604 行**；源码、配置和文档职责台账共 **1,627 行**。台账排除缓存、vendor 和二进制正文；不替代第三方许可或资产校验清单。
- 内容重复仅在报告列出的候选范围逐文件核对，未对全部 25 GiB 权重做重哈希。相同字节不自动意味着可以删除。
- 数值来自新增报告前的快照；`du` 的分配空间与此处 `lstat().st_size` 的逻辑大小有差异。后续新增文档不回写扫描快照。

| 顶层目录 | 普通文件数，含缓存 | 逻辑大小 MiB | 受跟踪文件数 | 主要职责 |
| --- | ---: | ---: | ---: | --- |
| `slbridge/` | 319 | 4.14 | 191 | 核心包、识别服务、产品网关、桌面、动画及包内网页 |
| `app/` | 6 | 0.03 | 5 | 桌面兼容启动器、早期采集与训练 |
| `scripts/` | 122 | 1.72 | 105 | 数据准备、评测、诊断、动画工具 |
| `tests/` | 324 | 5.90 | 185 | Python 与 Node 测试，含本地生成缓存 |
| `configs/` | 25 | 0.02 | 23 | 配置示例、本地模型与产品画像 |
| `docs/` | 550 | 124.20 | 376 | 技术文档、历史报告与混入的运行原型 |
| `models/` | 16,856 | 5,118.70 | 0 | 权重，以及混入的 Mac 依赖环境和工具 |
| `external/` | 6,325 | 17,942.71 | 0 | 外部权重、源码、动作词库和人物依赖 |
| `artifacts/` | 1,045 | 540.98 | 0 | 运行态、实际部署代码与实验输出混放 |
| `libras-course/` | 220 | 481.77 | 0 | 课程输入、旧模型源码快照、交付副本 |
| `experiments/` | 393 | 26.12 | 378 | 研究实验与 P-1 冻结证据 |
| `question/` | 750 | 28.46 | 750 | 八组编号问题诊断证据 |

迁移对照见 [目录映射](migration-map.csv) 与 [模块职责](module-ownership.csv)。

## 2. 真实前后端和应用入口

| 业务 | 前端／客户端 | 后端／入口 | 说明 |
| --- | --- | --- | --- |
| 双语教学原型 | `docs/product-prototype/SignBridge_Bilingual_Preview/` 内的 HTML、JS、CSS 与生成资源 | 同目录 `serve.py`；CSL 调用现有 `slbridge.realtime_service`，Libras 调用独立 worker | 当前 Mac 双语学习入口，默认 8878；生成源与产物混放 |
| 产品通信 | `slbridge/animation/web/communication/` | `slbridge/communication*.py`、`review_routes.py`；实际产品装配在 `artifacts/linux-runtime/server.py` | `/communicate/` 默认产品壳；通过网关访问回环识别服务 |
| 识别 API | 无独立 SPA | `slbridge/api_cli.py` → `slbridge/api.py` | 默认回环 8765；v1/v2/v3，模型生命周期与路由 |
| 数字人工作台 | `slbridge/animation/web/` | `slbridge/animation/`；部分入口通过识别 API 装配 | 动作库、场景、文字生成与组合 |
| 旧 2.5D 教学演示 | `docs/product-prototype/SignBridge_Journey_2.5D.html` | `slbridge/learning_demo.py` | 默认 8794；可转发整段识别，区别于双语专用服务 |
| Qt 桌面与关键点工作台 | `slbridge/desktop*.py`、`keypoint_desktop.py` | `desktop_cli.py`、`keypoint_cli.py` | `app/desktop_app.py` 是兼容 wrapper，不是 Web 前端 |

没有发现 Vite、React 或 Vue 构建工程。`slbridge/animation/web/package.json` 只声明 ESM，供浏览器模块与 Node 测试使用。不能套用不存在的 Node 前端安装／构建命令。

## 3. 主要问题及证据

1. **真正部署源码藏在忽略目录。** `.gitignore` 排除整个 `artifacts/`，但 Linux 产品的 `server.py` 和 `manage.py` 在其内部。单纯扫描 Git 文件会漏掉主产品装配器。应先提取版本化部署源码；机器画像、证书、PID、日志、人物资源继续作为本地运行数据。
2. **核心包过度平铺。** `slbridge/` 根层有 79 个 Python 文件；全包 128 个 Python 文件，约 31,164 行。HTTP 装配、模型生命周期、实时链路、GUI 和数据工具混排；已有 `slrt/`、`animation/` 反而具有较完整边界。首先按职责建立索引，再逐组迁移并保留公开导入路径。
3. **通信前端被放在动画子树里。** 网页加载位置由 `communication_routes.py:14`、`animation/api.py` 等确定；`pyproject.toml` 还负责把网页打进 Python 包。不能只把网页移动到根 `frontend/` 后遗漏安装包资源。
4. **文档目录承载正在运行的应用。** 双语预览有 Python 服务、浏览器代码、模型接线及生成副本；`prepare.py` 读取八章源 HTML、课程文件、动作词库和本机人物资源。应把手写代码与可重建输出分开。
5. **“副本”实际是构建输入。** `SignBridge_Bilingual_Preview/prepare.py:19,406` 读取 `SignBridge_Integrated_Delivery(1)_副本/SignBridge_Journey_8Chapters.html`。此目录不能因名称而直接归档或删除。
6. **模型目录混有运行环境。** `models/macos-inference-20261202/` 包含解释器环境、Node 依赖、Uni-Sign 源码、FFmpeg；其中 `libras-env/bin/python` 被当前 worker 固定引用，FFmpeg/ffprobe 又有绝对符号链接。它不是纯权重缓存。
7. **脚本依赖所在层级。** 大量脚本用 `Path(__file__).resolve().parents[1]` 推导仓库根；测试也通过字符串路径加载脚本。先集中路径解析，再分组移动。
9. **文档“当前入口”已漂移。** 旧目录总览的体积与用途已不准确；文档首页仍首推旧 2.5D。新导航应区分当前 Mac 双语原型、Linux 产品源码与历史实验状态。
10. **旧教学挂载不等于双语应用挂载。** `communication_routes.py` 的 `/learning-demo/` 可选挂载只提供 HTML 与 MediaPipe；它不提供双语包的独立 JS/CSS、assets、animation 和 `/local/*`。仅替换 HTML 环境变量不足以完成整合。

## 4. 重复副本核对与处置判断

| 候选 | 已核对事实 | 处置建议 |
| --- | --- | --- |
| 根 `SignLanguageBridge_P-1_实验计划包/` 与 `docs/experiments/P-1/` | 16 个普通文件按相对路径 SHA256 全部一致 | 保留；P1 收集器和冻结协议仍引用根包，不作为普通去重目标 |
| `libras-course/上传用_Libras课程资料/` | 5 个文件与根课程文件同名同 SHA256；重复约 238.55 MiB | 登记为交付副本，可后续归档；不自动删除原始媒体或课程根输入 |
| 双语预览 `animation/static/` 与 `assets/practice/` | 10 个渲染文件、5 个采集文件分别与主源码一致 | 发布副本，后续由构建产生；不手工维护两份 |
| `libras-course/模型与代码/slbridge/animation/web/` | 42 个同路径文件中 20 相同、22 不同 | 旧模型包源码快照，保留来源；禁止整树覆盖当前代码 |
| 本机原型交接包 | 5 个正文文件与旁边解压文件逐字节相同，另有 5 项 Mac 元数据 | 可归档原始导入包；不是当前构建源的替代品 |
| Godette 多版本人物、动作 ZIP | 包含不同源文件、导出、署名、验收证据 | 不视为冗余；由资产版本清单管理 |

以上 41 组对应文件的路径、字节数与 SHA256 已写入[重复副本核对明细](duplicate-evidence.csv)，全部摘要一致。

## 5. 整理边界

本轮文档整理已将目录盘点、文件职责、Python 导入和迁移映射集中在此处，并更新根目录总览与文档导航。旧 `PROJECT_STRUCTURE.md` 原文保存在 [整理前快照](project-structure-before.md)，其中历史恢复、校验和体积声明不代表本轮重新验证。

物理迁移采用 [目录整理设计](../../superpowers/specs/2026-12-02-project-structure-design.md) 的分批方案，尚未执行。机器可读映射见 [迁移台账](migration-map.csv)，逐文件归属见 [模块职责台账](module-ownership.csv)，静态导入见 [Python 导入清单](python-imports.csv)。

以下边界在迁移时必须保留：

- 当前未提交改动及未跟踪的手写源码，不使用清空、重置或覆盖式目录替换。
- `experiments/p1/FREEZE.json`、原始输入、预测、GT 隔离、run ID、历史哈希和命令。目录整理不改写冻结实验。
- `question/`、`evidence/`、`manifests/` 和历史报告的证据路径；必要时新建迁移记录，不覆盖旧来源清单。
- `models/`、`external/`、课程视频、依赖环境与符号链接；先明确配置和所有者，避免换了路径后加载另一份模型。
- API URL、WebSocket 同源校验、7 个已发布 console scripts、桌面启动 wrapper 与序列化模型的旧类导入路径。
- 包安装后的静态资源；验证不仅覆盖源码 checkout，还要覆盖安装分发内容。

## 6. 本轮核验

已完成：全树元数据读取、目录与文件归属统计、项目 Python 静态导入解析、上述指定候选重复核对。交付检查确认 37 个本轮报告／导航相对链接有效、CSV 行数与报告一致、扫描开始时 25 个受跟踪文件的已有修改保留；`docs/README.md` 仅在原文前追加导航，其余 24 个文件摘要不变。工作区扫描期间出现的并行新文件不回写初始快照，本报告按扫描时间解释。

迁移设计已由独立实施审阅者检查，未发现阻止制定实施计划的重要缺口或与 28 行映射的实质矛盾；此项是方案审阅，不是迁移或产品功能验收。

没有运行推理、训练或模型评测；没有重启服务、清理缓存、删除副本、移动源码或更改模型配置。本轮不因目录盘点而宣称端到端产品验收通过。
