# 开发说明

涉及提交、推送、镜像更新或发版时，先读 [项目推送流程](PUSH.md)，逐阶段执行。第 4 阶段必须停下出示确认卡。换设备或更换候选提交后重新确认。

当前项目以 `v1.0.0` 为初始基线版本。用户功能、启动和 API 以 [README](README.md) 为入口，版本变更记录在 [CHANGELOG.md](CHANGELOG.md)，部署维护在 [DEPLOY.md](DEPLOY.md)，Apple 快捷指令维护在 [ios_shortcut.md](ios_shortcut.md)。

## 修改位置

- [server.py](server.py) 的 `create_app` 注册路由，`VideoAPI` 处理缓存、响应组装、文件流式回传（下发 `X-Accel-Buffering: no`）、首页静态资源内容哈希注入（`?v={{ASSET_V}}`）以及 SEO 路由（`/robots.txt`、`/sitemap.xml`）。修改接口时同步检查网页、快捷指令、README 和接口测试，保留已发布的兼容字段。
- [config.py](config.py) 定义配置及默认值，新增字段时同步更新 [.env.example](.env.example)。真实 `.env` 仅供本地使用。
- [链接校验](utils/validators.py) 与 [网页输入校验](static/app.js) 应接受相同的平台链接。解析和下载分别见 [X 处理器](handlers/link_handler.py) 与 [YouTube 处理器](handlers/youtube_handler.py)。
- [Bot](bot.py) 通过 [消息处理器](handlers/message_handler.py) 和 [文本格式化](utils/formatter.py) 发送结果。[命令行工具](scripts/download_x_video.py) 只处理 X 视频。
- 宿主机与容器统一使用冷门端口 `4202`。文件或部署端口变动时检查 [Dockerfile](Dockerfile)、[构建上下文](.dockerignore)、[Compose](docker-compose.yml)、[Docker 工作流](.github/workflows/docker.yml)、[Nginx](nginx.conf)、[快捷指令指南](ios_shortcut.md) 和 [远程部署脚本](scripts/deploy.sh)。

## 本地验证

在仓库根目录运行 `python -m pip install -r requirements-dev.txt` 和 `python -m pytest -q`。测试会校验 README 的路由表、配置示例、部署端口和本地文档链接。修改静态文件后运行 `node --check static/app.js` 和 `node --check static/effects.js`，再检查 X 混合媒体与 YouTube 格式选择。部署脚本可用 `bash -n scripts/deploy.sh` 检查语法。
