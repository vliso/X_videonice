# 更新日志

本文件记录 XVideo 的正式版本变更。

## v1.0.1

- **下载可随时中断**：支持在下载进行中再次点击原按钮一键取消（X 直链即时 `AbortController` 断流，YouTube 新增 `POST /api/ytb/cancel/{task_id}` 秒级中止 `yt-dlp` 并立即清理临时目录）；重新解析新链接或关闭/刷新网页（`pagehide`）时也会自动通知后端中止任务。
- **后台定时清盘**：服务启动时自动清理异常重启遗留的旧 `xvideo_ytb_*` 目录，并新增每 60 秒巡检一次的后台清理协程，超时未领取的终态任务不再依赖下次请求触发清盘。
- **单任务时长与体积保护**：新增可配置环境变量 `MAX_VIDEO_DURATION_SECONDS`（默认 `3600` 秒）与 `MAX_DOWNLOAD_SIZE_MB`（默认 `500` MB，填 `0` 不限制），在下载前与下载中双重拦截超限任务并返回 `413`。

## v1.0.0（初始正式版）

- **双平台媒体解析与下载**：支持 X / Twitter 推文（视频、动图、多图混合、纯文本）与 YouTube 单视频（多画质 MP4 / 音频 M4A・MP3）解析及服务端流式下载。
- **Liquid Glass 交互界面**：提供深浅主题自适应网页、YouTube 画质/音频紧凑选择器、异步下载进度反馈与自动静态资源内容哈希防缓存机制（`?v=<hash>` + `Cache-Control: no-cache`）。
- **多端与自动化接入**：提供统一 HTTP API、Apple 快捷指令模板（`GET /shortcut`）、X 视频 CLI 工具与 Telegram Bot。
- **主流搜索引擎 SEO 适配**：完善 Meta / Open Graph / Twitter Card、动态 `canonical`、Schema.org `WebApplication` JSON-LD、内联 SVG Favicon、`/robots.txt` 与 `/sitemap.xml`。
- **容器化与反代部署**：提供 GHCR 多架构镜像（`linux/amd64` / `linux/arm64`）、统一冷门端口 `4202`、默认本地监听 + `TRUST_PROXY=true` + 流式响应 `X-Accel-Buffering: no`，以及 Nginx 与宝塔面板部署实战指南。
