# SignBridge 产品入口

在源码仓库根目录运行产品服务，默认监听 `127.0.0.1:8879`，首页跳转到 `/communicate/`。

```sh
python -m slbridge.product.cli --help
python -m slbridge.product.cli --host 127.0.0.1 --port 8879
```

已安装项目包时，可从其他目录运行，并用 `--project-root /path/to/sign-bridge` 指定含动作归档、配置和本地资源的检出目录。依赖的动作归档为 `assets/action_archive/signbridge-chrome-extension-motion-demo-20261022.zip`，应用启动时会校验其摘要。

使用 `--recognition-url` 接入已有回环 HTTP 识别网关。网关令牌从 `SLBRIDGE_API_TOKEN` 读取。使用 `--presentation`、`--corpus` 和评审路径参数指定本机资源。通过 HTTPS 启动时同时传入 `--ssl-certfile` 和 `--ssl-keyfile`。

应用工厂是 `slbridge.product.app.build_app`。它支持 `project_root`、`generation_config` 和 `composition_config` 等配置参数。已有本地 `artifacts/linux-runtime/server.py` 转发到相同入口。
