# 更新日志

本文件记录 XVideo 的正式版本变更。

## v1.0.0（初始正式版）

- **双平台媒体解析与下载**：支持 X / Twitter 推文（视频、动图、多图混合、纯文本）与 YouTube 单视频（多画质 MP4 / 音频 M4A・MP3）解析及服务端流式下载。
- **Liquid Glass 交互界面**：提供深浅主题自适应网页、YouTube 画质/音频紧凑选择器、异步下载进度反馈与自动静态资源内容哈希防缓存机制（`?v=<hash>` + `Cache-Control: no-cache`）。
- **多端与自动化接入**：提供统一 HTTP API、Apple 快捷指令模板（`GET /shortcut`）、X 视频 CLI 工具与 Telegram Bot。
- **主流搜索引擎 SEO 适配**：完善 Meta / Open Graph / Twitter Card、动态 `canonical`、Schema.org `WebApplication` JSON-LD、内联 SVG Favicon、`/robots.txt` 与 `/sitemap.xml`。
- **容器化与反代部署**：提供 GHCR 多架构镜像（`linux/amd64` / `linux/arm64`）、统一冷门端口 `4202`、默认本地监听 + `TRUST_PROXY=true` + 流式响应 `X-Accel-Buffering: no`，以及 Nginx 与宝塔面板部署实战指南。
