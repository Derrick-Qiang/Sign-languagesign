# 核心后端与生产前端迁移验收

2026-12-02，圣保罗时区。已完成 D 批，并在 Mac 上用迁移后的源码重启双语应用。局域网仍经现有代理访问。入口、迁移边界和当前维护位置分别见[项目目录导航](../../PROJECT_STRUCTURE.md)和[已批准方案](../superpowers/specs/2026-12-02-project-structure-design.md)。

| 维护目录 | 职责 |
| --- | --- |
| `slbridge/transport/http/` | 版本化识别路由、API 数据契约和异步识别任务 |
| `slbridge/recognition/` | 推理运行时、模型包、适配器和导出工具 |
| `slbridge/realtime/` | 实时识别协议、引擎、分段、跟踪和 LLM 草稿 |
| `slbridge/product/` | 产品应用、通信网关、设置、核对和旧教学演示 |
| `slbridge/capture/` | 视频、音视频容器、关键点、字幕和会话 |
| `slbridge/datasets/` | 数据集、提取、特征和训练 |
| `slbridge/clients/desktop/` | Qt 界面、桌面和关键点启动器 |
| `slbridge/web/animation/`、`slbridge/web/communication/` | 生产网页、ES 模块和样式 |

旧的 70 个平铺 Python 模块通过兼容入口引用对应的实现对象。旧导入、历史序列化类名，以及通过旧模块执行的命令均已核验。生产识别 API 的 29 条路由记录、22 个 OpenAPI 路径和 WebSocket 路径与迁移前一致。现有 7 个 CLI 加 2 个旧导出命令的帮助输出相同。

生产页面的 54 个文件摘要与迁移前一致。从干净源码分发包重建 wheel 后，已从安装目录验证 10 个页面或资源的 URL、内容类型和字节。测试也确认 3 个包元数据请求返回 404。浏览器打开了生产实时识别页并切换到核对页。这个本机测试页验证页面和路由，未接入生产识别服务。

旧 Python 资源包 `slbridge.animation.web` 和 `slbridge.animation.web.communication` 仍可由 `importlib.resources` 直接导入读取。工作区的旧网页目录通过符号链接兼容。安装包只存放规范位置的资源文件，直接拼接旧目录或从动画资源根拼接通信页面的安装脚本应改用规范位置或通信资源包。

已发布的 Libras 模型将媒体提取器的文件摘要作为输入校验的一部分。提取器保留原始字节，Git 规则跟随到新路径，SHA-256 仍为 `a08ed4a430c08b473405b5ebc9d081c2f3a14d5ea707cd3026cd7b44b0c4a3f2`。当前诊断脚本对实际实现计算摘要，历史证据与模型包可继续原样引用。后续训练的代码来源清单按包内相对路径记录实现和兼容模块。

| 验收 | 结果 |
| --- | --- |
| 双语发布构建 | 94 个发布文件逐字节一致，已刷新构建来源清单 |
| 本机 HTTP 与局域网 HTTP、HTTPS | 每个入口 12 个关键资源的字节和类型一致，WebSocket 会话正常启动、结束和停止 |
| CSL 固定诊断片 | 三个入口各确认 62 帧，返回 18 条词事件和 1 个最终词段，事件数量与迁移前一致 |
| Libras 36 帧固定窗口 | 三个入口均返回原模型的 Mais，标签为 `item:111` |
| 回环端口 8877 的 Libras 候选模型 | 迁移后同一窗口的完整响应与此前一致，包括分数 |
| Python 全量测试 | 1,889 项通过、39 项跳过、1 项失败。失败是迁移前已有的 WebSocket 测试客户端退出 `CancelledError`，已用迁移前快照复现 |
| Node 全量测试 | 239 项通过，15 项按可选资产条件跳过 |

正式入口为 [本机双语应用](http://127.0.0.1:8878/)、[局域网 HTTP](http://172.30.230.3:8880/) 和 [局域网 HTTPS](https://172.30.230.3:8881/)。HTTPS 验证使用原证书。本次从 Mac 访问局域网 IP，未另用一台设备接入，也未测试物理摄像头或部署远端 Linux 产品服务。本机样片回放用于目录迁移回归，范围限于固定输入。

本机验收数据和测试日志位于 `artifacts/structure-migration-d/`，运行进程记录位于 `artifacts/learning-runtime/processes.json`。变更保留在当前分支的工作区。
