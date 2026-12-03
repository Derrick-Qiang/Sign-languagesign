# 历史原型

- [多语言旅程](SignBridge_Journey_Multilingual.html)是 V0.3 视觉演示的原始 HTML。
- [2.5D 旅程](SignBridge_Journey_2.5D.html)是 V0.5 交互规范对应的旧演示。它内嵌咖啡馆页面素材，原有场景文件也保留在[咖啡馆素材](signbridge-cafe-assets/)。

在仓库根目录运行旧预览命令，随后访问 [127.0.0.1:8794/learning-demo/](http://127.0.0.1:8794/learning-demo/)。

```bash
.venv-learning-demo/bin/python -m slbridge.learning_demo
```

本地静态预览可在仓库根目录启动 `python3 -m http.server 8791 --bind 127.0.0.1 -d prototypes/archive`，再访问对应 HTML 文件。旧的 `-d docs/product-prototype` 命令和 HTML 链接仍可使用。归档中的 MediaPipe 路径指向 `docs/product-prototype/vendor/mediapipe/`。浏览器关键点需准备该本机依赖，仓库检出需启用符号链接以保留旧文件路径。[当前双语应用](../learning/README.md)
