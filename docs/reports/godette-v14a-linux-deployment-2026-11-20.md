# v14A Linux 接入与当前源码重启（2026-11-20）

本轮使用用户重新上传的当前源码，将本机网页默认人物切换为 v14A，并重新启动网页与识别服务。原始数据集和模型权重不改写。

## 模型与接入方式

- 用户指定的母版：`assets/godette-v14-preview/godette-v14a-hem-cuff.blend.gz`。解压后 SHA256：`46398198b758afbb012ea2e9cad5b0e9236eec2ec2de36a9eb62124daedac6c9`，与备份清单一致。
- 本次上传已包含配套 GLB：`docs/godette-v14a-windows-test-kit/assets/godette-reference-v14a.glb`，17,381,928 字节，SHA256：`535fc9ab96ec3d837e2568817abc41d593fac1c4fcad8565b45b29c5f4472f5e`。该身份与既有 v14A 骨架、口型和避让代码完全匹配，因此直接使用该 GLB，没有重新导出或修改既定摘要。
- 通过当前 `build_godette_v14a_presentation` 和真实 `MotionRegistry.catalog()` 构建独立人物包：`artifacts/linux-runtime/presentation-v14a/`。保留 100 段原动作、六个 pilot 的源摘要与 cap-0067 的时序配置，保留 CC BY 4.0 署名。
- 本机启动命令显式传入 `--presentation`，`PresentationBundle` 校验文件后提供给网页。`stage.js` 通过 `/v1/animation/presentation` 选择 v14A，原始人物继续用于动作对照。
- 独立动作 ZIP 从同机 `../beifen/assets/action_archive/` 恢复，原 SHA256 `4d98380ac0fe08db90b042df63528ae9be5c96b93f492625ec27a015ea5edae5` 未改。

## 新进程与环境

旧 PID 2166252/2166253 按完整命令行核验后停止。新识别服务 PID 2600720，网页服务 PID 2600721。两者都使用 Anaconda 的 `signlanguage-bridge` 环境；网页监听 `0.0.0.0:8879`，识别服务使用 `127.0.0.1:8765`。

启动配置、进程所有权及人物包在 `artifacts/linux-runtime/`；更新源码时应保留该本机目录。管理器支持只重启 product，以免单独更换人物时重复加载识别模型。

## 已完成的验证

- 定向 Python：49 passed，0 skipped；Node：16 passed，0 skipped。
- 实际 GLTFLoader 与 CPU 蒙皮：227 骨骼、101 档手动嘴形及复位通过。纹理解码被替换为空纹理，不能据此认定 WebGL 画面通过。
- 生产 `MotionStage` 加载六段真实原动作，共 1,138 源帧、2,270 个整数/半帧样本；检查骨骼矩阵有限、源输入未修改、播放/暂停/定位/倒退和 Stop 复位。六段复位分量误差均为 0；cap-0067 保留来源时序，并检查 4.08/4.12/4.16 秒与倒退。
- 新网页服务的 presentation 已通过局域网返回 v14A 身份。完整运行检查由 `artifacts/linux-runtime/check_v14a_runtime.py` 执行，结果写入 `v14a-runtime-verification.json`，包含 HTTP 模型字节、页面、Conda/PID 与真实视频上传。以该文件实际结果为准。
- 运行检查已完成：局域网提供的 17,381,928 字节 GLB 摘要与 v14A 完全一致；新 PID 与 Conda 环境匹配、旧 PID 均不存在；100 段动作仍在；固定视频 `S005202_P0003_T00.mp4` 上传返回 200 且 `recognized=true`，耗时约 3.89 秒。该样本是链路回归，不是识别语言质量评测。

构建证据：`v14a-inputs.json`、`v14a-build.json`。动作证据：`v14a-six-motion.json`。测试：`python-tests.log`、`node-tests.log`、`v14a-tests/mouth-skin-three-170.json`。

## 验收范围

本轮是本机配置、模型身份和动作驱动的工程接入。当前没有可连接的浏览器控制界面，未进行浏览器/WebGL 视觉验收；六段动作检查使用真实生产舞台逻辑、空渲染器和空纹理。手语语义、自然度、任意姿态碰撞、自动语义口型、移动端性能和完整连续摄像头链路仍待验收。v14A 保留有界手动口型，不能沿用原始人物的自动下颌校准。

完整 SOKE 场景库、词组合与 SignSparK 生成外部资源仍未安装；相应能力没有用占位资产替代。
