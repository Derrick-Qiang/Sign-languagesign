# 部署入口与双语应用首批迁移记录

日期：2026-12-02（America/Sao_Paulo）。依据：[已批准设计](../superpowers/specs/2026-12-02-project-structure-design.md)、[实施计划](../superpowers/plans/2026-12-02-project-structure-bc.md)。

本批已完成产品部署入口与当前双语学习应用迁移，正式本机及局域网入口已切换到新实现。核心包的进一步拆分、工具与合作包归位、旧 2.5D/Multilingual 原型归档留待后续批次；原入口继续可用。没有更改权重、模型协议、词表、冻结实验或 API URL。工作保留为未提交改动，未自动发布或推送。

## 1. 目录与责任

| 维护位置 | 职责 | 原位置与兼容方式 |
| --- | --- | --- |
| `slbridge/product/app.py`、`cli.py` | 产品应用工厂与命令行 | 原 `artifacts/linux-runtime/server.py` 为薄转发；默认 8879、已有参数与 `--pr` 缩写保留 |
| `scripts/runtime/manage_linux.py` | Linux 进程身份检查与服务管理 | 原 `manage.py` 为薄转发；profile、PID、日志继续在本机运行目录；Mac 在变更前拒绝 Linux 操作 |
| `prototypes/learning/paths.py` | 明确项目根、输入、输出、模型与解释器路径 | 不再由发布目录层级推断这些资源位置；不解析虚拟环境 Python 的符号链接为基解释器 |
| `prototypes/learning/{prepare,serve,libras_live}.py` | 双语构建、页面/API 服务、独立 Libras worker | 旧三个 Python 入口转发；旧 `uvicorn serve:app` 也兼容 |
| `prototypes/learning/frontend/` | 六份手写 JS/CSS、Libras 配置、三张场景图 | 旧路径为相对链接；开发态共享采集模块链接到主维护源，发布时复制 |
| `prototypes/learning/sources/csl-eight-chapters/` | 八章源 HTML 与素材 | 原“集成交付副本”目录为相对链接；构建直接读取新源位置 |
| `artifacts/learning-preview/` | 可重建的完整双语发布目录 | 94 个发布文件与迁移前逐字节相同；另有 `build-sources.json` 记录来源及摘要 |
| `scripts/runtime/lan_proxy.py` | 单一 loopback 服务的 LAN HTTP/HTTPS 转发 | 替换 `/tmp/signbridge-lan/proxy.py`；保留原 Host/Origin、上传与 WS 字节流 |
| `artifacts/learning-runtime/` | 本机证书、进程记录、迁移备份和验收日志 | Git 忽略；原证书与私钥逐字节保留，私钥权限为 0600 |

旧预览目录中的 `index.html`、`assets/`、`animation/` 已链接到新发布输出。README/HANDOFF 导向新文档。旧浏览器源别名均链接到 `frontend/`，不再有第二份手写实现。旧发布文件与原五个部署／预览 Python 入口备份于本机 `artifacts/learning-runtime/`。

## 2. 功能与局域网验收

| 检查 | 结果 |
| --- | --- |
| `http://127.0.0.1:8878/` | 12 项关键资源/API 均成功，CSL 与原 12 类 Libras ready |
| `http://172.30.230.3:8880/` | 同样的页面、资源与 API 成功，WS 正常 |
| `https://172.30.230.3:8881/` | 原证书校验通过，资源/API 成功，WSS 同源启停与片段排空正常 |
| 三入口 CSL 同一诊断片 | 各处理 62/62 帧，18 条 word、1 个 word_segment、1 个 summary，正常 finished，与迁移前一致 |
| 三入口 Libras 同一 36 帧窗口 | 均为原 RF `libras-rf-pilot-20261009`，返回 `item:111` / Mais，与迁移前一致 |
| 原本机候选预览 8877 | 保持 opt-in 候选、原候选目录与端口；同一窗口的完整 JSON 与迁移前相同，包括未校准分数 |
| 浏览器交互 | 新入口可打开 CSL 48 关地图、进入“你好”课程并显示 Godette 3D／视角／时间轴；可切换 Libras 3 场景、12 关、36 词 |
| Python 安装分发 | wheel 含新 product 包和原 communication HTML/MJS，200 项；模型/课程资源仍需显式 checkout 根 |

页面、视频、MediaPipe MJS/WASM、人物 GLB、课程脚本与采集模块均包含在关键资源检查中。两门课仍采用独立专用服务，不用只换一个 HTML 的方式冒充完整应用挂载。

证书 SHA256：`7f9b1cd51d02caff5c815a9addbeb98de372075e5f171696bb0810987cad3170`。SLRT 配置仍为 `d4b1972d2b1e8e556f054b16cf0b4b1270d1ec450f64a04e6fd9eb5c770d0cba`，检查点仍为 `e9fdd3a66d9667e7685c2b1437c67b8cbc9e45d2562730f04c0226717b7cbd4d`，CPU FP32、window16/stride4/vote3/blank0.25。此次比对是固定样片的目录迁移回归，不是新准确率评测。

## 3. 自动检查与审阅

最终 Python 定向组 **134 项通过**（产品入口、学习目录、Libras、LAN 转发、通信、实时协议/路由/服务、核对、生成与组合路由）；Starlette/anyio 有一项既有弃用警告。完整 Node **239 项通过、15 项按可选资产条件跳过**。

产品提取的更广 Python 定向组有 183 通过、1 失败；失败是迁移前已复现的 WebSocket TestClient 关闭 `CancelledError`。学习环境全量 Python 仍受到 PySide6、PyYAML、Transformers、MediaPipe 等可选依赖缺失影响，不能据此宣称整仓全绿。没有为目录迁移安装这些无关依赖。

执行命令：

```sh
.venv-learning-demo/bin/python -m pytest -q \
  tests/test_product_entrypoints.py tests/test_learning_layout.py \
  tests/test_bilingual_libras_live.py tests/test_lan_proxy.py \
  tests/test_communication.py tests/test_communication_demos.py \
  tests/test_realtime_protocol.py tests/test_realtime_routes.py \
  tests/test_realtime_service.py tests/test_review_routes.py \
  tests/test_text_generation_routes.py tests/test_word_composition_routes.py
ANIMATION_THREE_MODULE="$PWD/artifacts/learning-preview/animation/vendor/three.module.js" \
  node --import ./tests/animation-test-loader.mjs --test tests/*.test.mjs
```

两批实现与整批变更已通过独立规格和代码审查。审查发现并修复：产品 `--pr` 缩写歧义、候选相对路径从调用 cwd 被误改为项目根。候选环境变量和 worker `--candidate` 继续沿用原 cwd 语义；文档以绝对候选路径启动，主仓库导入位置另由 `--project-root` 明确指定。

最终整批审查还发现并修复了 LAN 代理的 HTTPS 连接复用与上传半关闭边界，回归先失败后通过（代理组 6 项通过）。普通 HTTP 明确采用每连接一个请求，上游首响应后关闭；WebSocket Upgrade 继续双向长连接。客户端正常关闭上传写方向后仍能接收延迟响应。隔离 TLS 和正式证书均验证；正式 HTTPS 顺序两次请求均为 200，客户端按关闭头建立新连接。刻意一次发送两个流水线 GET 时，正式 Uvicorn 观察到单个 200 或 400 后断开，不能保证该场景首个 GET 成功；没有宣称支持 HTTP pipelining，也不将 400 归因于未经定位的某个请求。三入口普通访问与真实识别回放在该修复上线后再次通过。

## 4. 启动与本机运行

从仓库根运行：

```sh
.venv-learning-demo/bin/python -m prototypes.learning.prepare
.venv-learning-demo/bin/python -m prototypes.learning.serve --host 127.0.0.1 --port 8878
```

另一个终端运行 [LAN 转发命令](../../scripts/runtime/README.md)。候选对照仍在 8877，只绑定回环，候选环境配置见[学习应用交接](../../prototypes/learning/HANDOFF.md)。Linux 产品使用 [新产品入口](../../slbridge/product/README.md)；本轮没有部署或重启远端 Linux 服务。

切换采用先临时端口验证、再更新 LAN 上游、再切正式 8878 的顺序，旧进程在核对命令行身份且空闲后才停止。候选 8877 也在核对模型身份与空闲后按原配置迁移。临时测试端口 8882、8883、8884 已关闭。修复后当前进程的命令与 PID 记录在本机 `artifacts/learning-runtime/processes.json`，PID 仅是当次快照。

## 5. 验收范围与回退资料

已从本机通过 LAN IP 验证 HTTP/HTTPS/WS/WSS；没有从另一台实体设备重新连接，不能代替网络隔离／防火墙检查。没有重新验收物理摄像头、陌生签者准确率、动作语义或真实 Linux 生命周期。浏览器摄像头仍要求 HTTPS 和可信证书。服务未配置开机自启，重启后按新命令启动；换网或证书到期需更新本机配置。

本机 `artifacts/learning-runtime/` 保存迁移前后功能 JSON、最终 Python/Node 日志、证书、原入口源码与旧发布目录；原始快照不覆盖历史 manifest。若新发布内容有问题，可用 `--output-dir artifacts/learning-runtime/legacy-preview-before-cleanup` 启动新服务读取迁移前发布文件；更底层的源码回退应依据备份逐项恢复，不使用全仓覆盖或 `reset --hard`。
