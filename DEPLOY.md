# Web 与 API 部署

[Compose 配置](docker-compose.yml) 默认拉取由 [GitHub Actions](.github/workflows/docker.yml) 预构建的多架构镜像（`linux/amd64` 与 `linux/arm64`，内置 Python 3.12、Node.js 24、FFmpeg 与 `yt-dlp`），宿主机端口为 `58080`，容器内部为 `8080`。本地 Python 运行、配置字段和接口见 [README](README.md)。

## 方式一：一行命令免源码部署（推荐）

只需服务器已安装 Docker，**无需克隆仓库或现场构建镜像**：

```bash
docker run -d \
  --name xvideo \
  --restart unless-stopped \
  -p 58080:8080 \
  ghcr.io/vliso/x_videonice:latest
```

如需传入代理或 Cookie，直接追加 `-e PROXY_URL=http://代理地址:端口` 或 `--env-file .env`。启动后验证：

```bash
curl -f http://127.0.0.1:58080/health
```

### 使用 Docker Compose 统一管理与一键升级

在服务器新建任意目录，仅放入仓库中的 [docker-compose.yml](docker-compose.yml)（`.env` 为可选，按需创建即可）：

```bash
docker compose pull && docker compose up -d
docker compose ps
curl -f http://127.0.0.1:58080/health
```

- **镜像标签规则**：推送 `v*` 正式标签自动发布 `:latest` 与具体版本号（如 `:1.1.0`）；推送 `main` 分支自动发布 `:edge`（可用 `XVIDEO_IMAGE=ghcr.io/vliso/x_videonice:edge` 切换测试版）。
- **私有仓库镜像拉取**：若镜像包为私有，首次在服务器执行一次 `echo <GitHub_PAT> | docker login ghcr.io -u vliso --password-stdin` 即可；或在 GitHub Packages 设置中将镜像可见性改为 Public 实现免登录拉取。
- **日常维护**：
  - 查看日志：`docker compose logs -f api`
  - 一键升级：`docker compose pull && docker compose up -d`
  - 修改 `.env` 后重载：`docker compose up -d --force-recreate api`
  - 停止并删除容器：`docker compose down`（重建或停止前请等待下载结束，任务不跨进程保存）

通过反向代理访问你的域名，或在本机通过 `http://127.0.0.1:58080/` 访问。`docker-compose.yml` 默认仅监听 `127.0.0.1:58080` 并开启 `TRUST_PROXY=true`（供反代透传真实客户端 IP），同时服务端在流式下载响应中自动下发 `X-Accel-Buffering: no`。若需直接通过服务器 IP 访问，将端口改为 `"58080:8080"` 并将 `TRUST_PROXY` 设为 `false`。容器健康检查由 [Dockerfile](Dockerfile) 定义，健康检查不会访问 X 或 YouTube。

## 方式二：源码本地构建或 SSH 同步部署

如果需要基于本地修改的源码自行构建镜像，在仓库根目录执行：

```bash
test -f .env || cp .env.example .env
docker compose config --quiet
docker compose up -d --build
```

可选的 [部署脚本](scripts/deploy.sh) 需要本地有 SSH 和 rsync，远端已安装 rsync、Docker 及 Compose，登录用户可使用 Docker 和 sudo。运行 `./scripts/deploy.sh user@server` 会创建或更新 `/opt/xvideo`，上传应用和部署文件，并执行构建与启动。

**脚本会把本地 `.env` 同步到服务器，覆盖远端同名文件。** 如果服务器应保留独立配置，请优先使用方式一的 GHCR 预构建镜像部署。

## 同机 Nginx 反向代理

[nginx.conf](nginx.conf) 假设 Nginx 在宿主机运行并连接 `127.0.0.1:58080`。若上游是直接运行的 Python 服务，将两个 `proxy_pass` 改为实际监听地址。替换域名、证书和私钥路径，将示例放在 Nginx 的 `http {}` 上下文中。使用 `nginx -t` 验证后再加载。

`/download` 和 `/api/ytb/file/` 的响应关闭代理缓冲，读取超时为 300 秒。同步请求可能需要等待服务端合并文件，大文件可使用 [异步任务接口](README.md)。

如果只通过同机 Nginx 提供访问，将 Compose 的端口映射改为 `127.0.0.1:58080:8080` 并重新创建容器。确认只有可信代理可以连接应用且代理覆盖客户端 IP 头后，才可开启 `TRUST_PROXY`。此选项只影响限流使用的客户端 IP。
