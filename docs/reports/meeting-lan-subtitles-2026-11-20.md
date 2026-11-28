# 局域网 HTTP 会议字幕不显示：排查与修复

日期：2026-11-20。范围：当前工作区、运行中的 8879 产品服务及 8765 识别服务。

## 触发与原因

访问 `http://10.45.25.55:8879/communicate/`，选择
`data/csl-daily/raw-video/S000001_P0004_T00.mp4`，使用完整画面并开始字幕。
视频结束后显示“回放已结束”，字幕记录为 0，未显示错误。

在隔离的真实 Chrome 中按上述步骤复现。该页面的 `isSecureContext=false`，
`crypto.randomUUID` 为 `undefined`，`crypto.getRandomValues` 可用。
`CaptionSession.enqueue()` 生成片段编号时抛出
`TypeError: crypto.randomUUID is not a function`；异常发生在
MediaRecorder 的异步结束回调中，页面未显示该错误。
整个操作没有发出视频识别 POST 请求。顶部“识别已连接”仅证明能力查询成功。

## 修复

- 新增共享的 `request-id.mjs`：优先使用原生 UUID，否则用
  `crypto.getRandomValues` 生成 UUID v4；保留随机性，不使用 `Math.random`。
- 会议字幕、上传识别、文字回复及对话交接统一使用该编号函数。
- 编号生成错误纳入识别控制器的错误处理；片段提交回调异常显示明确错误，
  不再静默停留在“回放已结束”。
- 产品静态资源白名单增加新模块。仅重启产品服务，识别服务继续运行。

## 验证与证据

同一 HTTP 地址、同一视频、完整选区、实际 Canvas/MediaRecorder 录制，
实际调用当前 Uni-Sign 后端，未替换识别响应。修复后字幕记录为 **2**，
两次视频 POST 均为 **HTTP 200**，无未捕获 JavaScript 异常，已查看最终页面截图。

- 修复前：[浏览器记录](../../artifacts/linux-runtime/meeting-lan-before.json)、
  [页面截图](../../artifacts/linux-runtime/meeting-lan-before.png)。
- 修复后：[浏览器记录](../../artifacts/linux-runtime/meeting-lan-after.json)、
  [页面截图](../../artifacts/linux-runtime/meeting-lan-after.png)。
- 验证脚本：`artifacts/linux-runtime/check_meeting_lan.py`；在
  `signlanguage-bridge` Conda 环境运行 `python artifacts/linux-runtime/check_meeting_lan.py after`。
- 前端相关测试共 **43 passed**：会议采集、会话排队、页面、HTTP 编号兼容、
  上传识别、对话交接及其页面；后端 `tests/test_communication.py` **17 passed**。
  Node 18 的浏览器全局对象与 `.js` ESM 兼容辅助文件位于
  `artifacts/linux-runtime/node-browser-env.mjs`、`node-esm-loader.mjs`。

本轮验证的是片段提交、真实推理响应和字幕显示，不是识别准确率评测，
不改变停顿分段策略，不证明截断的手语片段语义完整。
本轮没有新增摄像头、屏幕共享权限或手语语义验收。

## 用户操作

在原页面按 Ctrl+F5 刷新，重新选择视频，点击“开始字幕”。
字幕在片段提交并识别完成后显示。
