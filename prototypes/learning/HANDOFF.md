# SignBridge 课程预览交接

在项目根目录按 [课程说明](README.md) 构建并启动 <http://127.0.0.1:8878/>。受限人物、权重及参考视频按来源许可单独准备。

## 跟练路径

- CSL 在摄像头就绪后使用 `csl-realtime-v1` 准备起势前上下文。取景、自动起录与识别使用同一个中心方框。姿态确认后收起预览方框，重新取景时提示恢复。实际收到的 JPEG 进入原 SLRT 词引擎，课程额外接收 RTMPose 63 点。收势发送 `finish`，同一会话的原始 Gloss 与关键点进入回看。
- 短暂的观测间隔或追踪缺口保留现有录像，恢复后重新确认动作与静息。持续中断时保留足够长的动作片段供回看，界面区分姿态数据缺失、无窗口、无候选及连接中断。已确认的完整词列可在有双手静息证据时略缩短收势等待。
- Libras 在录后分析区分别呈现实际的 SLRT 与随机森林结果。未配置模型时，课程保留可用的数字人示范，扩展课程保留关键点回看。手动录制、选片与重录支持现有入口。

## 接口

| 路径 | 内容 |
| --- | --- |
| `GET /` | 生成的课程首页 |
| `GET /v3/realtime` | CSL 状态、模型信息和传输统计 |
| `WS /local/practice/csl/live` | 实时 Gloss 与课程关键点事件 |
| `POST /local/practice/csl` | 中文选片分析 |
| `GET /local/libras-live` | Libras 模型与受支持词状态 |
| `POST /local/practice/libras` | Libras 录后分析和关键点 |

## 维护入口

- [prepare.py](prepare.py) 和 [paths.py](paths.py) 整理源课件、生成目录和本机资源。
- [followalong.js](frontend/followalong.js)、[followalong-capture.mjs](frontend/followalong-capture.mjs) 和 [followalong-analysis.mjs](frontend/followalong-analysis.mjs) 管理练习、动作检测及回看。
- [csl-practice-live.mjs](frontend/csl-practice-live.mjs) 使用共用采集和 WebSocket，在返回的候选与录像之间保留时间对齐。
- [csl_practice.py](csl_practice.py)、[libras_live.py](libras_live.py) 和 [libras_slrt.py](libras_slrt.py) 管理本机分析入口。

## 核验

Mac M4 Pro 上的 16 FPS 实验和 Chrome 跟练复验见 [方形取景与采样记录](../../docs/reports/csl-square-camera-2026-12-03.md)。样片链路验证与跨签者识别应分别评价。涉及模型、摄像头或数据评测时，先阅读 [项目坑点记忆](../../docs/agents/model-evaluation-pitfalls.md)。
