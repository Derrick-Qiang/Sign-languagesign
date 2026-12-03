# SignBridge 中巴课程整合预览

打开 <http://127.0.0.1:8878/>，通过「课程与示范」切换中国手语或 Libras。两门课程共用旅程地图、看示范、跟练和对照回看，完成记录由学习者确认。

- **CSL** 有八章 48 关。Godette 可播放整句、循环一个词或连练相邻两段。跟练以中心正方形采集实时画面，姿态确认后收起方框。回看并排列出课程参考词与模型 Gloss，点词可以查看示范片段或跳到录像时间。
- **Libras** 有三个场景、12 关和 36 个词。Ícaro 联网播放 [VLibras 词典](https://dicionario2.vlibras.gov.br/static/TREES/2018.3.1.json) 动作。配置相应模型后，12 个课程词的录后对照可展示 44 类 SLRT 和 12 类随机森林的各自结果。扩展词可通过检测关键点进行回看。
- **相机与录像** CSL 相机逐帧向同源 WebSocket 发送画面，整段录像留在浏览器。Libras 录后分析及手动选片由同源服务临时解码。关键点取得、SLRT 窗口和候选分别显示状态。模型候选用于辅助对照，课程完成仍由学习者确认。

## 本机资源

仓库包含课程词表、源程序和测试。运行模型或使用受限语料时，按供应方条款在本机提供相应资源。

| 用途 | 默认位置或选项 |
| --- | --- |
| CSL 数字人动作及播放器 | `external/SignSparK_Retrieval/word-library-v1/` 中的现有动作词库，以及 `artifacts/linux-runtime/presentation-v14a/` 和相邻 `vendor/` 中的已获授权角色、清单与渲染依赖。路径见 [paths.py](paths.py)。 |
| CSL 实时识别 | [SLRT CPU 配置](../../configs/learning-demo/slrt/manifest.json) 指定权重、词表与 RTMPose 缓存。Mac 配置以 16 FPS 采集、8 个 CPU 线程、32 帧队列运行。 |
| Libras 运行时 | 用 `--libras-bundle`、`--libras-python` 指定已获授权的随机森林包和解释器；EQT 双流另外用 `--libras-slrt-bundle` 指定。 |
| Libras 真人参考 | 可选的本机参考媒体来自 [LIBRAS-EQT-UECE](https://zenodo.org/records/21398895)。依照采用版本的许可和署名要求，将原课包元数据 `build_data.local.json` 与 `Libras_训练视频_216段.zip` 放入 `libras-course/` 后重新构建。参考视频默认关闭。 |
| 浏览器姿态 | 优先读取本机的 `docs/product-prototype/vendor/mediapipe/`，也可使用固定版本的 CDN 文件及官方模型。 |

动作、词义搭配和跨签者识别仍需独立核验。预览条件见 [交接说明](HANDOFF.md)。

## 构建与启动

在项目根目录使用已安装本项目依赖的 Python 环境运行。默认预览目录为 `artifacts/learning-preview/`，其中 `build-sources.json` 记录构建输入。

```bash
python -m prototypes.learning.prepare
python -m prototypes.learning.serve
```

用于测试不同构建时，可给两个命令传同一个 `--output-dir`。服务支持 `--host`、`--port` 和成对的 TLS 证书与密钥参数。局域网入口见 [运行说明](../../scripts/runtime/README.md)。旧预览 Python 入口转发到当前实现。
