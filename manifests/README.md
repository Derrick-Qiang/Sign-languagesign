# 清单说明

`transfer-map.csv` 是 SSH 上传的主清单。`state` 含义：

- `ready`：本地路径已经核验存在，可直接上传。
- `downloading`：作者资源尚未完整下载，不能上传为最终模型包。
- `partial`：只有部分组件，不能当作完整任务模型。
- `optional`：只在需要对应实验时上传。
- `missing`：当前没有确认可下载或可加载的本地副本。

`known-hashes.csv` 只记录已有来源身份或明确计算过的文件。目录级资产没有伪造单一哈希；大目录的文件数量和估算容量来自本地盘点。

`bundle-files.sha256` 覆盖本传输工作区的小文件，不包含 `06_local_links` 指向的大型原资产。

目录容量可能大于实际需要传输的字节。CSL-Daily 的关键点三别名和三组句级标注别名都是硬链接；清单按去重后的 11 个规范文件记录约 2.00 GiB，上传脚本会在远端重建兼容符号链接。Libras 的展开 PNG 目录与 `Libras-EQT-UECE-T.zip` 内容重复，默认只传 ZIP。

## 当前关键缺口

1. `3d-dictionary`：官方旧 SharePoint 链接返回 HTTP 404，作者替代 Google Drive 目录未看到可确认的 3D 词典文件。
2. `connector.pth`：上游推理直接读取它；GitHub Issue #104 有人请求但未见文件。
3. Text2Gloss 独立任务 checkpoint：作者 `mBart_zh_t2g.zip` 含 mBART 基础组件和嵌入，但上游 `prediction.py` 还会查找数据集对应的 `_best.ckpt`。缺失检查点不能被基础模型替代。
4. SMPL-X/MANO 模型包：需要从官方门户按许可获取，当前 `models` 定向盘点未找到完整可加载包；源码和测试配置不能替代模型。

这些缺口不影响上传当前源码、CSL-Daily 视频、标注、关键点和已有识别模型，但会影响原版 Spoken2Sign 的完整推理链。

本地另有已核验的 `mBart_de_t2g.zip`（德语，1.35 GiB）。它是可选上游对照资源，不参与当前 CSL 主流程。
