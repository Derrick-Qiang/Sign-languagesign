# 早期桌面与训练工具

`collect_data.py` 收集序列样本，`train_model.py` 和 `train_hand_model.py` 训练旧格式分类器，`legacy_desktop_app.py` 打开旧 Tk 界面。它们沿用仓库根目录下的 `data/`。两条训练命令继续写入同一个旧模型文件 `data/gestures/gesture_model.pkl`，运行前应确认要覆盖的模型。

原 `python app/<文件名>.py` 和对应的模块导入继续可用。现行桌面应用可用 `python app/desktop_app.py --help` 查看入口参数。
