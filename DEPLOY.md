# Web 与 API 部署

[Compose 配置](docker-compose.yml) 只启动 `api` 服务。宿主机端口为 `58080`，容器内部为 `8080`。本地 Python 运行、配置字段和接口见 [README](README.md)。

## 在服务器上启动

准备 Docker 和 `docker compose`。在项目根目录执行以下命令。首次部署时按需编辑 `.env`，已有配置会保留。

```bash
test -f .env || cp .env.example .env
docker compose config --quiet
docker compose up -d --build
docker compose ps
curl -f http://127.0.0.1:58080/health
```

通过 `http://服务器地址:58080/` 打开网页。默认端口映射允许从其他主机连接。服务没有内置用户认证，请根据使用范围限制访问。容器从 `.env` 注入环境变量，不会自动挂载宿主机文件或浏览器配置。使用文件路径时需确保容器内的运行用户能够访问。

- 查看日志用 `docker compose logs -f api`。
- 修改 `.env` 后用 `docker compose up -d --force-recreate api` 重新加载。更新代码或依赖后用 `docker compose up -d --build`。
- 停止并删除容器用 `docker compose down`。重建或停止前请等待下载结束，任务不跨进程保存。
- 容器健康检查由 [Dockerfile](Dockerfile) 定义。健康检查不会访问 X 或 YouTube。

## 通过 SSH 部署

可选的 [部署脚本](scripts/deploy.sh) 需要本地有 SSH 和 rsync，远端已安装 rsync、Docker 及 Compose，登录用户可使用 Docker 和 sudo。运行 `./scripts/deploy.sh user@server` 会创建或更新 `/opt/xvideo`，上传应用和部署文件，并执行构建与启动。

**脚本会把本地 `.env` 同步到服务器，覆盖远端同名文件。** 如果服务器应保留独立配置，请使用上面的服务器本地部署方式。脚本不删除远端多余文件，也不会启用 Nginx。启动后按上面的健康检查命令验证。

## 同机 Nginx 反向代理

[nginx.conf](nginx.conf) 假设 Nginx 在宿主机运行并连接 `127.0.0.1:58080`。若上游是直接运行的 Python 服务，将两个 `proxy_pass` 改为实际监听地址。替换域名、证书和私钥路径，将示例放在 Nginx 的 `http {}` 上下文中。使用 `nginx -t` 验证后再加载。

`/download` 和 `/api/ytb/file/` 的响应关闭代理缓冲，读取超时为 300 秒。同步请求可能需要等待服务端合并文件，大文件可使用 [异步任务接口](README.md)。

如果只通过同机 Nginx 提供访问，将 Compose 的端口映射改为 `127.0.0.1:58080:8080` 并重新创建容器。确认只有可信代理可以连接应用且代理覆盖客户端 IP 头后，才可开启 `TRUST_PROXY`。此选项只影响限流使用的客户端 IP。
