# Linux 运行管理

在源码仓库根目录运行管理器，或用脚本的绝对路径从其他目录运行。

```sh
python scripts/runtime/manage_linux.py --help
python scripts/runtime/manage_linux.py status
python scripts/runtime/manage_linux.py restart --service product
```

管理器使用 Linux `/proc` 核验记录的 PID 与进程命令行。macOS 可查看帮助。运行数据默认位于本机 `artifacts/linux-runtime/`，包含 `profile.json`、`runtime-state.json` 和服务日志。通过 Python 调用时可用 `main(argv, runtime_dir=...)` 指定其他运行目录。进程的工作目录为源码仓库根目录。

新的产品进程命令可使用配置中的 Python 解释器执行 `-m slbridge.product.cli`，并传入现有的产品参数。本地 `artifacts/linux-runtime/manage.py` 保留相同的命令行用法。

## Mac 双语应用的局域网入口

先构建并启动 `prototypes/learning/serve.py`，再复用同一个本机识别进程提供 LAN HTTP 与 HTTPS。这里的 IP、证书和私钥路径属于本机配置，换网络后应使用当前 IP；不把私钥纳入 Git。

```sh
.venv-learning-demo/bin/python scripts/runtime/lan_proxy.py \
  --host 172.30.230.3 --upstream-port 8878 \
  --http-port 8880 --https-port 8881 \
  --ssl-certfile artifacts/learning-runtime/tls/cert.pem \
  --ssl-keyfile artifacts/learning-runtime/tls/key.pem
```

普通 HTTP 每连接只处理一个请求，客户端收到关闭头后需为下一请求建立新连接，不支持流水线请求。WebSocket Upgrade 保持双向长连接。该入口保留 Host、Origin 与上传／WebSocket 字节流，向回环 Uvicorn 标注实际 HTTP/HTTPS 协议。浏览器摄像头使用 HTTPS，并信任对应证书。仅从本机对 LAN 地址测试通过，仍需另一台设备实际连网访问才能确认网络隔离或防火墙状态。
