# 核心后端与生产网页迁移

已批准设计见 [D 批](../specs/2026-12-02-project-structure-design.md#d-核心模块与生产静态资源分组)。在本机现有工作区实施，以保留已验证但未提交的 B/C 代码和本地运行资产。

- [x] HTTP 接口进入 `slbridge/transport/http/`。采集、媒体和会话进入 `slbridge/capture/`，桌面进入 `slbridge/clients/desktop/`，数据及训练进入 `slbridge/datasets/`。公共数据契约留在原包根。
- [x] 模型运行及适配进入 `slbridge/recognition/`。产品入口与网关归入 `slbridge/product/`，实时服务归入 `slbridge/realtime/`。动画和 SLRT 业务保留独立包。
- [x] 每个历史模块名继续解析到所属实现，测试旧导入和新导入对象身份、历史序列化类名和旧 CLI 执行路径。保留模型与运行配置的相对路径语义。记录源码哈希采集范围变化，保留历史实验与文件。
- [x] 生产网页迁到 `slbridge/web/{animation,communication}/`，保持资源字节与 HTTP URL。更新服务器路径、课程构建源和 wheel 包数据。检查实际安装后能返回与迁移前相同的页面及资源。
- [x] 重建双语发布目录并比对内容。新进程先用测试端口验证，正式入口在空闲时切换并重新验证 HTTP、HTTPS 与 WebSocket 及固定样片。用原地址保留本机候选对照服务。
