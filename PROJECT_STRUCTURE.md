# SignBridge 当前目录与模块导航

核对日期：2026-12-02（America/Sao_Paulo）。本页描述当前实际目录；物理迁移方案另见[目录整理设计](docs/superpowers/specs/2026-12-02-project-structure-design.md)。

部署入口与当前双语应用首批迁移已完成，详见[迁移与验收记录](docs/reports/project-structure-bc-2026-12-02.md)。核心后端和生产前端已完成分组，见[第二批迁移记录](docs/reports/project-structure-d-2026-12-02.md)。工具和历史原型均已归位，见 [E 批迁移与验收](docs/reports/project-structure-e-2026-12-02.md)。完整统计、风险与逐文件台账见[扫描报告](docs/reports/project-structure-audit-2026-12-02/README.md)。旧总览原文保留在[整理前快照](docs/reports/project-structure-audit-2026-12-02/project-structure-before.md)，其中历史恢复和校验声明没有在本轮重新验证。

## 先找到要运行或修改的应用

| 要做的事 | 前端／客户端 | 服务与启动入口 |
| --- | --- | --- |
| 当前 Mac CSL／Libras 双语学习原型 | [双语应用源码](prototypes/learning/README.md) | [serve.py](prototypes/learning/serve.py)，默认 8878；[交接与构建规则](prototypes/learning/HANDOFF.md) |
| 识别 API、模型路由与实时词事件 | 无独立前端 | [api_cli.py](slbridge/transport/http/api_cli.py) → [api.py](slbridge/transport/http/api.py)，默认回环 8765 |
| Linux 产品通信与人工核对 | [communication 前端目录](slbridge/web/communication/) | [产品装配器](slbridge/product/app.py)、[产品 CLI](slbridge/product/cli.py)、[Linux 管理脚本](scripts/runtime/manage_linux.py)，机器入口默认 8879；本机旧脚本薄转发 |
| 数字人动作工作台、生成与组合 | [animation 网页目录](slbridge/web/animation/) | [animation 模块](slbridge/animation/)、[独立 CLI](slbridge/animation/cli.py) |
| 旧咖啡馆 2.5D 学习演示 | [2.5D HTML](prototypes/archive/SignBridge_Journey_2.5D.html) | [learning_demo.py](slbridge/product/learning_demo.py)，默认 8794；不是双语应用的完整挂载 |
| Qt 桌面与关键点工作台 | [desktop.py](slbridge/clients/desktop/desktop.py)、[keypoint_desktop.py](slbridge/clients/desktop/keypoint_desktop.py) | [desktop_cli.py](slbridge/clients/desktop/desktop_cli.py)、[keypoint_cli.py](slbridge/clients/desktop/keypoint_cli.py)；`app/desktop_app.py` 是兼容入口 |

这里的端口是源码默认或既有部署约定，不表示相应服务此刻已启动。当前服务状态需实时检查。

## 维护源码与前后端边界

```text
slbridge/                          主 Python 包
  transport/http/                  HTTP 路由、API 契约和异步识别任务
  recognition/                     模型适配、推理和模型生命周期
  realtime/                        实时识别、分段和 LLM 草稿
  product/                         产品应用、通信网关、核对和设置
  capture/                         采集、媒体、关键点、字幕与会话
  datasets/                        数据集、特征、提取和训练
  clients/desktop/                 Qt 桌面与关键点工作台
  slrt/                            SLRT 模型及前端
  animation/                       数字人、动作、生成和组合
  web/
    animation/                     数字人、场景和生成页面
    communication/                 产品通信、设置和核对页面
  旧平铺模块                       导入兼容入口，解析到对应实现
app/                               现行 Qt 启动与旧 Python 兼容入口
legacy/app/                        旧采集、分类器训练和 Tk 应用
scripts/
  recognition/                     模型准备、识别训练与评测工具
  diagnostics/                     回放、分析与回归诊断工具
  data/                            审核、数据准备与导出
  runtime/                         启动、Linux 管理和 LAN 转发
  animation/                       数字人、动作与呈现工具
  experiments/                     既有实验工具
  旧平铺脚本                       命令兼容入口及 12 个依赖原路径或字节的工具
prototypes/archive/                两个旧原型、咖啡馆素材与原始导入 ZIP
configs/                           配置模板与部分本地运行配置
tests/                             Python 与 Node 验证
prototypes/learning/
  prepare.py、serve.py、libras_live.py 构建、应用/API服务、独立worker
  paths.py                         显式项目、输入、输出与模型路径
  frontend/                        六份手写JS/CSS、Libras配置/场景图
  sources/csl-eight-chapters/       八章源HTML与素材
artifacts/learning-preview/         可重建发布目录及build-sources.json
artifacts/learning-runtime/         本机证书、进程快照、日志与迁移备份
docs/product-prototype/            产品文档与旧预览兼容入口
  SignBridge_Bilingual_Preview/     薄wrapper、导航与相对链接
  vendor/mediapipe/                 同源前端模型与WASM，保持原位
```

生产前端采用原生 HTML、CSS 和 ES 模块，slbridge/web/package.json 声明 ESM。维护双语应用时修改原型构建器、前端源或共享模块，再重建发布副本。旧 Python 导入和网页资源包路径继续解析到新位置。Git 工作区另有旧网页目录的符号链接。

## 资产、运行态和实验记录

课程预览所需的模型、人物及参考媒体路径见[本机资源](prototypes/learning/README.md#本机资源)。

| 目录 | 当前职责 | 整理规则 |
| --- | --- | --- |
| `models/` | 权重和 Mac 推理工具／依赖环境 | 不整体搬；`libras-env` 是实际运行依赖，不是普通缓存 |
| `external/` | SignSparK、检索词库、SOKE、VLibras 等外部依赖 | 保留来源、许可、哈希与当前路径，不混入主源码 |
| `assets/` | Godette 多版本源／导出／验证、冻结动作 ZIP | 版本差异有含义，不按大小或同名删除 |
| `libras-course/` | 课程视频、模型包、索引、旧源码快照、上传副本 | 根课程文件正被双语服务读取；交付副本先登记 |
| `artifacts/` | 运行态、实验产物及误放的实际部署代码 | 不能整体当缓存；部署业务代码已提取，新机器配置和历史实验仍须区分 |
| `experiments/p1/`、根 P-1 计划包 | 冻结实验、协议与复现依据 | 不机械改路径、hash、GT 隔离或历史命令 |
| `question/` | 8 组编号用户问题诊断 | 保留编号与原始证据路径 |
| `evidence/`、`manifests/` | 验收证据、来源、传输与恢复清单 | 新迁移新增记录，不覆写历史快照 |
| `docs/reports/`、`research/`、`experiments/` | 技术报告、调研及历史实验文档 | 区分报告日期与当前状态；保留相对引用 |
| `.venv-*`、缓存、egg-info | 本机环境和生成元数据 | 在确认所有者后单独处理；不等同于可立即删除 |

## 使用与协作

- 工具类别、旧命令示例和冻结脚本清单见 [脚本导航](scripts/README.md)。
- 依赖和 7 个已发布命令见 [pyproject.toml](pyproject.toml)；各模型额外依赖见根目录 `requirements-*.txt`。
- 技术文档入口：[docs/README.md](docs/README.md)。
- 模型、摄像头、评测与 LLM 工作先遵守 [AGENTS.md](AGENTS.md)，读取[项目坑点](docs/agents/model-evaluation-pitfalls.md)。
- 新文件先确认属于手写源码、可重建输出、配置模板、机器运行态、外部输入或冻结证据；避免把新应用继续放在文档目录，把唯一启动代码继续放在 artifacts。
- 分批迁移映射：[migration-map.csv](docs/reports/project-structure-audit-2026-12-02/migration-map.csv)；逐文件职责：[module-ownership.csv](docs/reports/project-structure-audit-2026-12-02/module-ownership.csv)。
