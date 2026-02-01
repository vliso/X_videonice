# Avdoulou - X/Twitter 媒体直链服务

一个简单的 HTTP API 服务，用于提取 X (Twitter) 视频/图片的直链，专为 iOS 快捷指令设计。

## 功能特性

- 🔗 **直链提取** - 返回视频/图片的直接下载链接
- 📹 **视频支持** - 自动选择最高画质
- 🖼️ **图片支持** - 批量提取推文中的图片（最多4张）
- 🔞 **18+内容** - 支持 Cookie 认证访问敏感内容
- 📱 **iOS快捷指令** - 完美配合 iOS 快捷指令使用
- 🐳 **Docker部署** - 一键容器化部署

## 架构概览

```
┌─────────────────┐      ┌─────────────────┐      ┌─────────────────┐
│  iOS 快捷指令   │ ───> │  API 服务       │ ───> │  X/Twitter API  │
│                 │ <─── │  (server.py)    │ <─── │                 │
└─────────────────┘      └─────────────────┘      └─────────────────┘
                                │
                                ▼
                        返回直链 JSON
```

## 快速开始

### 方式一：本地运行

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置环境变量（可选）
cp .env.example .env

# 3. 启动服务
python server.py --host 0.0.0.0 --port 8080
```

### 方式二：Docker 部署

```bash
# 1. 配置环境变量
cp .env.example .env
nano .env

# 2. 启动服务
docker compose up -d
```

## API 端点

### 1. 提取媒体内容（推荐）

```bash
GET /extract?url={推文链接}
```

**响应示例（视频）：**
```json
{
  "success": true,
  "type": "video",
  "video": {
    "title": "推文标题",
    "url": "https://video.twimg.com/...",
    "duration": 30,
    "width": 1280,
    "height": 720
  },
  "original_url": "https://x.com/user/status/123456"
}
```

**响应示例（图片）：**
```json
{
  "success": true,
  "type": "photos",
  "photos": [
    {"url": "https://pbs.twimg.com/...", "width": 1200, "height": 800},
    {"url": "https://pbs.twimg.com/...", "width": 1200, "height": 800}
  ],
  "original_url": "https://x.com/user/status/123456"
}
```

### 2. 解析视频（仅视频）

```bash
POST /parse
Content-Type: application/json

{"url": "https://x.com/user/status/123456"}
```

### 3. 健康检查

```bash
GET /health
```

## 环境变量

| 变量 | 说明 | 必填 | 默认值 |
|------|------|------|--------|
| `TWITTER_COOKIE` | Twitter/X Cookie，用于访问18+内容 | 否 | 空 |
| `LOG_LEVEL` | 日志级别 | 否 | INFO |

**获取 Cookie 方法：**

1. 浏览器登录 https://twitter.com
2. F12 打开开发者工具 → Network 标签
3. 刷新页面，查看任意请求的 Request Headers
4. 复制 Cookie 值，格式如：`auth_token=xxxx; ct0=xxxx; twid=xxxx`

## iOS 快捷指令配置

详细配置请查看 [ios_shortcut.md](ios_shortcut.md)

**简化配置：**

1. 创建快捷指令，添加「获取URL内容」操作
2. URL 设置为：`http://你的服务器IP:8080/extract?url=【剪贴板】`
3. 解析返回的 JSON，获取 `video.url` 或 `photos`
4. 使用「下载URL」保存到相册

## 本地开发

### 运行测试

```bash
# 运行所有测试
pytest

# 查看覆盖率
pytest --cov=. --cov-report=html
```

### 命令行工具

```bash
# 下载视频到本地
python scripts/download_x_video.py "https://x.com/user/status/123456"
python scripts/download_x_video.py "https://x.com/user/status/123456" --output ~/Downloads
```

## 项目结构

```
avdoulou/
├── server.py           # API 服务入口
├── config.py           # 配置管理
├── bot.py              # Telegram Bot（可选）
├── handlers/
│   ├── link_handler.py # 链接解析核心逻辑
│   └── message_handler.py
├── utils/
│   ├── validators.py   # URL 验证
│   └── formatter.py    # 格式化工具
├── scripts/
│   ├── download_x_video.py  # 命令行下载工具
│   ├── deploy.sh            # 自动部署脚本
│   └── get_x_cookie.sh      # Cookie 提取脚本
├── tests/              # 测试文件
└── requirements.txt
```

## 服务器部署

详见 [DEPLOY.md](DEPLOY.md)

## 依赖项

- python-telegram-bot - Telegram Bot 支持
- yt-dlp - 视频/链接提取核心
- pydantic - 配置验证
- aiohttp - HTTP 服务

## 许可证

MIT
