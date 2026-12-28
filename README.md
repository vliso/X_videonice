# XVideo (`v1.0.1`)

**开发与发布** · 在任何设备上推送前，先读 [项目推送流程](PUSH.md)。提交候选通过检查后，出示确认卡，等用户选定 A、B 或 C，再执行远端操作。服务器默认使用 `latest`，普通推送只更新 `edge`。

XVideo 提供 X / Twitter 推文和 YouTube 单视频的解析与下载。网页和 HTTP API 共用 [server.py](server.py)（默认统一监听 `4202` 端口），支持自动化静态资源防缓存与主流搜索引擎 SEO 适配。另有独立的 X 视频命令行工具和 Telegram Bot。版本记录见 [CHANGELOG.md](CHANGELOG.md)。

- **X / Twitter** 支持带 `/status/数字ID` 的 HTTP 或 HTTPS 链接，可提取正文、作者、视频、动图和图片。网页支持按项下载或依次保存多项媒体。动图通常以 MP4 返回。
- **YouTube** 可提取标题、简介摘要和可用格式。网页支持选择视频画质或音频格式。实际选项取决于来源和 FFmpeg，格式不可用时可能回退。
- **Apple 快捷指令** 可直接请求下载接口，设置方法见 [快捷指令指南](ios_shortcut.md)。

## 快速部署（Docker 一行命令）

服务器或本机安装 Docker 后，无需克隆源码或现场构建，直接拉取 GHCR 预构建多架构镜像（`amd64` / `arm64`）即可运行：

```bash
docker run -d --name xvideo --restart unless-stopped -p 4202:4202 ghcr.io/vliso/x_videonice:latest
```

Compose 一键升级、私有镜像登录与 Nginx 反向代理配置见 [部署指南](DEPLOY.md)。

## 本地运行

在当前仓库根目录执行。项目使用 Python 3.11 及以上版本，推荐与 [Dockerfile](Dockerfile) 一致的 Python 3.12。YouTube 解析请准备 Node.js 24 或受 yt-dlp 支持的 Deno，并确保运行服务时可从 PATH 找到。容器部署见 [部署指南](DEPLOY.md)。

**macOS / Linux**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python server.py --host 127.0.0.1
```

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe server.py --host 127.0.0.1
```

打开 `http://127.0.0.1:4202/`。省略 `--host` 时监听 `0.0.0.0`，可用 `--port` 修改端口。纯 Web 模式使用默认配置即可启动。运行机器需要能访问相关平台和媒体源。音视频合并与 MP3 转换优先使用系统 FFmpeg，找不到时尝试 `imageio-ffmpeg`。

## 配置

[.env.example](.env.example) 列出了全部字段和默认值。首次配置时可复制为 `.env`，已有文件请直接编辑。环境变量优先于 `.env`，字段名忽略大小写。修改后重启本地进程。容器配置更新方式见 [部署指南](DEPLOY.md)。

| 用途 | 字段与行为 |
| --- | --- |
| 日志 | `LOG_LEVEL` 控制服务和 Bot 的日志级别。 |
| 限流 | `RATE_LIMIT_PER_MINUTE` 是每个客户端 IP 的 60 秒滑动窗口额度，最小为 1。`/extract`、`/parse` 和 `/api/ytb/download` 共享额度，超限返回 429。`/download` 与 `/api/ytb/cancel/{task_id}` 不计入该额度。 |
| 反向代理 | `TRUST_PROXY` 控制限流是否读取转发的客户端 IP。只有可信反向代理能连接应用时才开启。 |
| 下载保护 | `MAX_VIDEO_DURATION_SECONDS`（默认 3600 秒）与 `MAX_DOWNLOAD_SIZE_MB`（默认 500 MB）用于限制单次下载的视频时长与体积，超限返回 413 并中止下载；填 `0` 关闭限制。 |
| 出站代理 | `PROXY_URL` 供解析、封面和下载请求共用。留空时查找环境变量或系统静态代理。容器中的回环地址指向容器自身。 |
| 可选凭证 | X 使用 `TWITTER_COOKIE`。YouTube 相关字段为 `YOUTUBE_COOKIE_FILE`、`YOUTUBE_COOKIE` 和 `YOUTUBE_COOKIES_FROM_BROWSER`。请勿提交凭证、发布含凭证的日志或向不可信用户开放已配置凭证的服务。 |
| Apple 快捷指令 | `IOS_SHORTCUT_URL` 会公开给网页。留空时显示手动设置引导。 |
| Telegram | `BOT_TOKEN` 和 `ALLOWED_USER_IDS` 仅启动 Bot 时必需。用户 ID 以英文逗号分隔，空白名单不允许启动。 |

## YouTube 解析和下载排查

使用 macOS 规则代理时，浏览器能打开 YouTube 并不能保证后端也能连接。服务不会执行系统 PAC 脚本。请在本地 `.env` 中填写代理客户端的实际 HTTP 监听地址，例如 `PROXY_URL=http://127.0.0.1:1087`，端口以客户端设置为准。重启后查看启动日志中的代理来源。日志仅说明已读取配置，`/health` 也只检查本地服务，实际连通性需用视频链接验证。

YouTube 的 `/extract` 和 `/parse` 请求最多等待解析结果 35 秒，超时返回 504，连接被重置返回 502。网页等待 YouTube 解析响应的上限为 45 秒。文件下载不受上述解析时限影响。

若出现 HTTP 403，先在启动服务的虚拟环境内运行 `python -m yt_dlp --version`，并用 `python -m pip install -U -r requirements.txt` 更新依赖后重启。Python 3.9 的旧环境需用 Python 3.12 新建虚拟环境。

已开始传输的媒体遇到 403 时，服务会重新解析一次并尝试续传。若仍失败，服务会清理残片并保留错误信息。HTTP 429 表示请求过于频繁，请稍后再试。

## 其他入口

在已激活的虚拟环境中运行。命令行工具只下载 X 视频，默认目录为 `~/Downloads`，可通过 `-o` 或 `--output` 修改。示例链接请换为可访问的真实推文。

```bash
python scripts/download_x_video.py 'https://x.com/user/status/123456789' -o ./downloads
```

配置 Telegram 后运行 `python bot.py`。Bot 通过轮询接收白名单用户发来的单条链接，返回文字摘要与 X 媒体链接或 YouTube 观看页链接。选择 YouTube 格式和下载文件请使用网页或 API。

## HTTP API

以下路径相对于服务根地址。GET 的 `url` 参数需整体做 URL 编码，POST 使用 JSON 对象。网页入口为 `GET /`，静态资源由 `/static/` 提供。

| 方法与路径 | 请求与响应 |
| --- | --- |
| `GET /extract` | 传入 `url`，返回正文、作者、媒体数组及可用格式。 |
| `POST /parse` | 传入 `url`，返回 `success`、`platform` 和单视频 `data`。YouTube 的 `data.url` 为观看页，`data.formats` 为格式列表。 |
| `GET /download` | 传入 `url`，返回文件。X 可加 `index`，从 0 开始。YouTube 可加 `format_id`，默认为 `best`。 |
| `POST /api/ytb/download` | 传入 YouTube `url` 和可选的 `format_id`，返回 `success`、`task_id`；超限时返回 413。 |
| `POST /api/ytb/cancel/{task_id}` | 主动取消进行中或排队中的 YouTube 下载任务并立即清理临时目录。 |
| `GET /api/ytb/status/{task_id}` | 查询 `status`、`phase`、`percent`、`speed`、字节数和 `error` 等。 |
| `GET /api/ytb/file/{task_id}` | 领取已完成的文件，尚未完成返回 409，找不到任务或文件返回 404。 |
| `GET /media-proxy` | 传入 `url`，代理允许域名中的图片或封面，单个响应上限 15 MiB。 |
| `GET /api/config` | 返回公开的 `ios_shortcut_url`。 |
| `GET /shortcut` | 返回预填服务下载地址的 `XVideo.shortcut` 模板。 |
| `GET /robots.txt` | 返回搜索引擎爬虫抓取规则与 Sitemap 地址。 |
| `GET /sitemap.xml` | 返回适配主流搜索引擎的动态站点地图 XML。 |
| `GET /health` | 返回 `{"status":"ok"}`，仅表示 HTTP 服务可响应。 |

### 解析与下载

```bash
base='http://127.0.0.1:4202'
url='https://x.com/user/status/123456789'
curl -fsSG "$base/extract" --data-urlencode "url=$url"
curl -fG -OJ "$base/download" --data-urlencode "url=$url" --data-urlencode 'index=0'
curl -fsS "$base/parse" -H 'Content-Type: application/json' -d '{"url":"https://youtu.be/dQw4w9WgXcQ"}'
```

`/extract` 成功时包含 `success`、`platform`、`type`、`original_url`、`tweet` 和 `media`。`platform` 为 `x` 或 `youtube`。`type` 为 `video`、`photos`、`mixed` 或 `text`。纯文字推文的 `media` 为空。

- `tweet` 包含 `id`、`author_name`、`author_handle`、`author_avatar`、`created_at`、`raw_text` 和 `original_url`。YouTube 也使用这个对象，可能附带 `title`、`view_count`。
- `media[]` 包含 `index`、`kind`、`platform`、`url`、`thumbnail`、`download_url`、`width`、`height`、`duration` 和 `ext`。`kind` 为 `video`、`gif` 或 `photo`。请用 `download_url` 获取文件，YouTube 的 `url` 指向观看页。
- YouTube 在顶层和媒体项提供 `formats`，可将其中的 `id` 作为 `format_id`，例如 `720p`、`audio_m4a` 或 `audio_mp3`。`filesize` 可能为估算值。旧客户端的 `video` 和 `photos` 字段按内容保留，新代码使用 `media`。

X 直链可直接转发，HLS 回退和 YouTube 下载会先在服务端生成临时文件。网页收到完整文件后才触发浏览器保存，大文件需要相应的浏览器内存和服务端磁盘空间。

### YouTube 异步下载

1. 用 `/extract` 查看可用格式，向 `/api/ytb/download` 提交相同的原始链接和所选 `format_id`。
2. 用返回的 `task_id` 查询状态。`pending`、`downloading`、`processing` 表示仍在处理。进度按阶段计算，只有 `completed` 才能领取文件。`error` 表示失败。
3. 领取文件的请求结束后会清理临时目录和任务记录，中断后可能需要重新创建任务。任务仅保存在当前进程中。创建任务或查询状态时会清理超过 10 分钟未更新的已完成或失败任务。

## 开发与测试

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

测试使用本机临时端口和模拟数据，无需真实平台凭证。代码入口、文档维护和前端检查见 [开发说明](CLAUDE.md)。

## 致谢

项目基于 [xc9973/xvideo](https://github.com/xc9973/xvideo)，YouTube 处理逻辑参考 [thsrite/ytb-dl](https://github.com/thsrite/ytb-dl)。感谢 [yt-dlp](https://github.com/yt-dlp/yt-dlp)、[FxTwitter](https://github.com/FixTweet/FxTwitter)、[aiohttp](https://github.com/aio-libs/aiohttp) 和 [ReactBits](https://reactbits.dev)。

## 许可证

MIT License
