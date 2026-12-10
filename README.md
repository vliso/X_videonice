# XVideo — X / Twitter 全媒体解析与下载工具

一个简洁高效的 X (Twitter) 媒体解析与下载服务，支持 **Web 端液态玻璃界面**、**iOS / macOS Apple 快捷指令**、**HTTP API**、**命令行工具** 与 **Telegram Bot**，支持单条推文内的**多视频、实况动图（Animated GIF）、多张高清原图（PNG/WebP/JPG）混排全量提取**以及**推文原格式正文一键复制**。

---

## 一、项目简介

### 核心特性
- **双引擎全量解析**：
  - 主引擎调用 `FxTwitter JSON API`，毫秒级返回完整推文原格式正文（保留段落、换行、Emoji、标签）、作者信息与全部媒体（支持图文混排、多视频、实况动图 GIF 与 `?name=orig` 高清原图）。
  - 兜底引擎使用 `yt-dlp`（支持多视频 `entries` 展开与 Cookie 认证访问 18+ / 受限内容）。
- **流式代理下载与页内进度**：
  - 优先识别渐进式 MP4 直链并通过 `aiohttp.web.StreamResponse` 流式透传，浏览器秒级开始下载，支持按索引下载任意单项媒体或一键顺序批量保存。
  - 前端在当前页通过 `ReadableStream` + **Status Mark** 实时显示下载进度与完成对勾，无需弹出新窗口。
- **封面与图片稳定代理**：
  - 内置白名单保护的 `/media-proxy` 接口（仅放行 Twitter 官方媒体域名、禁止重定向、限制单文件体积上限），彻底解决浏览器直连 `pbs.twimg.com` 封面裂图问题。
- **极简液态玻璃 UI（Liquid Glass）**：
  - 支持自动跟随系统浅色（纯白 `#FFFFFF`）/ 深色（纯黑 `#000000`）主题及手动切换；
  - 集成 Canvas 淡紫色 Electric Border、360° 边缘 Star Border、全屏自适应 Swarm Cursor 粒子群、不旋转磁吸 Target Cursor 与抽屉式缓慢展开一屏紧凑布局。
- **生产级安全与工程规范**：
  - 共享 `aiohttp.ClientSession` 连接池、滑动窗口 IP 限流（默认防 `X-Forwarded-For` 伪造）、SSRF 白名单、Docker Compose v2 日志轮转与 34 项自动化单元测试。

### 项目结构
```text
xvideo/
├── server.py                  # Web / API 主服务（aiohttp）
├── config.py                  # Pydantic Settings 配置管理
├── bot.py                     # Telegram Bot 入口（可选）
├── handlers/
│   ├── link_handler.py        # FxTwitter + yt-dlp 双引擎解析核心
│   └── message_handler.py     # Telegram Bot 消息处理
├── utils/
│   ├── validators.py          # X/Twitter 域名与推文 ID 校验
│   └── formatter.py           # 消息格式化工具
├── static/
│   ├── index.html             # 液态玻璃前端页面
│   ├── style.css              # 纯白/纯黑液态玻璃样式与动效
│   ├── effects.js             # Electric Border / Swarm Cursor / Target Cursor 引擎
│   └── app.js                 # 全媒体画廊、页内流式下载与复制原格式逻辑
├── scripts/
│   ├── download_x_video.py    # 命令行下载工具
│   ├── deploy.sh              # 服务器一键部署脚本
│   └── get_x_cookie.sh        # Cookie 提取辅助脚本
├── tests/                     # pytest 自动化测试套件（34 项用例）
├── twitter-proxy-worker.js    # Cloudflare Worker 代理脚本（带域名白名单）
├── nginx.conf                 # Nginx HTTPS 反向代理示例（含 /download 禁缓冲）
├── Dockerfile                 # Python 3.12 容器构建文件
├── docker-compose.yml         # Docker Compose v2 编排与日志轮转
└── requirements.txt           # Python 依赖清单
```

---

## 二、环境依赖与安装步骤

### 环境要求
- **Python**：推荐 **Python 3.12**（与 `Dockerfile` 一致，避免高版本编译轮子问题）
- **FFmpeg**：用于回退 HLS 分片流时的音视频合并（建议加入系统 `PATH`）
- **网络环境**：运行机器需可访问 `x.com` / `api.fxtwitter.com`（程序会自动继承系统代理及 `HTTP_PROXY` / `HTTPS_PROXY` 环境变量）
- **Docker**（可选）：Docker 24+ 与 Docker Compose v2（容器化部署时使用）

### 方式一：本地运行（推荐开发/个人使用）

#### macOS / Linux
```bash
# 1. 克隆项目
git clone https://github.com/xc9973/xvideo.git
cd xvideo

# 2. 创建并激活 Python 3.12 虚拟环境
python3.12 -m venv .venv
source .venv/bin/activate

# 3. 安装依赖
pip install -r requirements.txt

# 4. 复制环境变量配置
cp .env.example .env
```

#### Windows (PowerShell)
```powershell
# 1. 克隆项目
git clone https://github.com/xc9973/xvideo.git
Set-Location xvideo

# 2. 创建虚拟环境并安装依赖（推荐使用 uv 或 Python 3.12）
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt

# 3. 复制环境变量配置
Copy-Item .env.example .env
```

### 方式二：Docker Compose 部署（推荐服务器部署）
```bash
git clone https://github.com/xc9973/xvideo.git
cd xvideo
cp .env.example .env
# 按需编辑 .env 后一键构建并后台启动（映射宿主机 58080 -> 容器 8080）
docker compose up -d --build
```

---

## 三、配置说明（`.env`）

配置文件位于项目根目录 `.env`（可从 `.env.example` 复制），所有字段大小写不敏感：

| 环境变量 | 必填 | 默认值 | 说明 |
| :--- | :---: | :--- | :--- |
| `LOG_LEVEL` | 否 | `INFO` | 日志级别：`DEBUG` / `INFO` / `WARNING` / `ERROR` / `CRITICAL` |
| `TWITTER_COOKIE` | 否 | 空 | X/Twitter 登录 Cookie，用于访问 18+ 或登录可见内容。格式：`auth_token=xxx; ct0=xxx; twid=xxx` |
| `IOS_SHORTCUT_URL` | 否 | 空 | Apple 快捷指令 iCloud 分享链接（`https://www.icloud.com/shortcuts/...`）。配置后前端「添加到 Apple 快捷指令」按钮点击直接跳转一键安装 |
| `RATE_LIMIT_PER_MINUTE` | 否 | `5` | 单 IP 每分钟允许调用 `/extract` 与 `/parse` 的最大次数（`>= 1`） |
| `TRUST_PROXY` | 否 | `false` | 是否信任 `X-Real-IP` / `X-Forwarded-For` 请求头。**仅在部署于 Nginx 等可信反向代理之后时设为 `true`**，直连公网时保持 `false` 防伪造绕过限流 |
| `BOT_TOKEN` | 仅 Bot | 空 | Telegram Bot Token（纯 Web/API 模式无需配置） |
| `ALLOWED_USER_IDS` | 仅 Bot | 空 | 允许使用 Telegram Bot 的用户 ID，英文逗号分隔，如 `123456,789012` |

### 获取 `TWITTER_COOKIE` 步骤
1. 在浏览器登录 `https://x.com`。
2. 按 `F12` 打开开发者工具 → 切换到 **Network** 标签页。
3. 刷新页面，任选一条发往 `x.com` 的请求，在 **Request Headers** 中复制 `Cookie` 值，至少保留 `auth_token=...; ct0=...`。
4. 填入 `.env` 中的 `TWITTER_COOKIE=` 并重启服务。

---

## 四、启动、运行与调用示例

### 1. 启动 Web / API 服务
```bash
# 默认监听 0.0.0.0:8080
python server.py --host 0.0.0.0 --port 8080
```
启动后浏览器访问：**`http://localhost:8080/`**。

### 2. 启动 Telegram Bot（可选）
在 `.env` 配置好 `BOT_TOKEN` 和 `ALLOWED_USER_IDS` 后：
```bash
python bot.py
```

### 3. 命令行直接下载视频
```bash
python scripts/download_x_video.py "https://x.com/user/status/123456789"
python scripts/download_x_video.py "https://x.com/user/status/123456789" --output ~/Downloads
```

### 4. HTTP API 调用示例

#### ① 全量提取推文与媒体（推荐）
```bash
curl "http://localhost:8080/extract?url=https%3A%2F%2Fx.com%2Fuser%2Fstatus%2F123456789"
```
返回示例：
```json
{
  "success": true,
  "type": "mixed",
  "original_url": "https://x.com/user/status/123456789",
  "tweet": {
    "id": "123456789",
    "author_name": "作者昵称",
    "author_handle": "username",
    "author_avatar": "/media-proxy?url=...",
    "created_at": "Thu Dec 10 12:00:00 +0000 2026",
    "raw_text": "保留原始换行的推文正文\n\n#标签",
    "original_url": "https://x.com/user/status/123456789"
  },
  "media": [
    {
      "index": 0,
      "kind": "video",
      "url": "https://video.twimg.com/.../1280x720.mp4",
      "thumbnail": "/media-proxy?url=...",
      "download_url": "/download?url=...&index=0",
      "width": 1280,
      "height": 720,
      "duration": 30.5,
      "ext": "mp4"
    },
    {
      "index": 1,
      "kind": "photo",
      "url": "https://pbs.twimg.com/media/xxx?format=png&name=orig",
      "thumbnail": "/media-proxy?url=...",
      "download_url": "/download?url=...&index=1",
      "width": 1600,
      "height": 837,
      "duration": 0,
      "ext": "png"
    }
  ]
}
```

#### ② 按索引流式代理下载单项媒体
```bash
# 下载第 1 项媒体（index 默认 0）
curl -OJ "http://localhost:8080/download?url=https%3A%2F%2Fx.com%2Fuser%2Fstatus%2F123456789&index=0"

# 下载第 2 项媒体（例如该帖的第 2 张原图或实况动图）
curl -OJ "http://localhost:8080/download?url=https%3A%2F%2Fx.com%2Fuser%2Fstatus%2F123456789&index=1"
```

#### ③ 仅解析视频直链（POST）
```bash
curl -X POST http://localhost:8080/parse \
  -H "Content-Type: application/json" \
  -d '{"url": "https://x.com/user/status/123456789"}'
```

#### ④ 其他内置端点
- `GET /health` — 健康检查，返回 `{"status": "ok"}`
- `GET /media-proxy?url=<encoded_twimg_url>` — 白名单保护的封面/头像代理
- `GET /api/config` — 返回前端公开配置（如 `ios_shortcut_url`）
- `GET /shortcut` — 动态生成预填当前服务地址的 `XVideo.shortcut` 模板文件

### 5. 运行自动化测试
```bash
pytest -v
```

---

## 五、常见问题（FAQ）

1. **解析提示“未找到推文或媒体内容”或超时？**
   - 请确认本机已开启可访问 X/Twitter 的系统代理或配置了 `HTTP_PROXY` / `HTTPS_PROXY` 环境变量。
   - 若推文为 18+ / 敏感内容或仅登录可见，请在 `.env` 中填入有效的 `TWITTER_COOKIE` 并重启服务。
   - 私密账号（锁推）或已被删除的推文无法解析。

2. **为什么点击「添加到 Apple 快捷指令」会弹出引导弹窗而不是直接安装？**
   - 苹果 iOS 15+ 禁止直接导入未签名的 `.shortcut` 文件，一键直跳必须使用 iCloud 分享链接。
   - 你可以在 iPhone/Mac「快捷指令」App 中创建好指令后点击 **共享 → 拷贝 iCloud 链接**，将链接填入 `.env` 的 `IOS_SHORTCUT_URL` 并重启，即可实现点击按钮直接跳转安装。

3. **Nginx 反向代理部署后大视频下载中断或卡顿？**
   - 请参考根目录 [nginx.conf](nginx.conf)，为 `/download` 单独配置 `proxy_buffering off;` 与 `proxy_read_timeout 300s;`，并在 `.env` 中设置 `TRUST_PROXY=true`。

4. **触发 `429 请求过于频繁` 怎么办？**
   - 调大 `.env` 中的 `RATE_LIMIT_PER_MINUTE`（例如改为 `30`）后重启服务即可。

5. **Windows 下运行 `python server.py` 报编码错误或虚拟环境异常？**
   - 推荐使用 Python 3.12 环境，并在 PowerShell 启动前设置 `$env:PYTHONUTF8 = "1"`。

---

## 六、项目鸣谢

- **原项目与原作者**：本项目基于开源项目 **[xc9973/xvideo](https://github.com/xc9973/xvideo)**（作者：[@xc9973](https://github.com/xc9973)）进行二次增强、安全加固与前端重构，衷心感谢原作者的开源贡献！
- **核心开源依赖与灵感参考**：
  - [yt-dlp](https://github.com/yt-dlp/yt-dlp) — 强大的多媒体解析与下载引擎
  - [FxTwitter / FixTweet](https://github.com/FixTweet/FxTwitter) — 推文全量元数据与多图/实况动图 JSON 解析接口
  - [aiohttp](https://github.com/aio-libs/aiohttp) — Python 异步 HTTP 服务端与流式客户端框架
  - [ReactBits](https://reactbits.dev) — Electric Border、Star Border、Swarm Cursor、Target Cursor、Status Mark 等前端交互动效设计灵感

## 许可证
MIT License
