# XVideo - X/Twitter 视频下载网站

一个简洁的 X (Twitter) 视频下载网站，支持 Web 浏览器和 iOS 快捷指令双端使用。

## 功能特性

- 🌐 **Web界面** - 直接在浏览器中粘贴链接下载视频
- 📱 **iOS快捷指令** - 一键调用快捷指令快速保存视频
- 📹 **视频支持** - 自动选择最高画质视频下载
- 🖼️ **图片支持** - 批量下载推文中的图片（最多4张）
- 🔞 **18+内容** - 支持 Cookie 认证访问敏感内容
- 🐳 **Docker部署** - 一键容器化部署
- ⚡ **无需登录** - 无需注册登录即可使用

## 架构概览

```
┌─────────────────────────────────────────────────────────────────────┐
│                          XVideo 下载网站                            │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│   ┌─────────────────┐      ┌─────────────────┐                      │
│   │  Web 浏览器     │ ───> │                 │                      │
│   │  (粘贴链接下载) │      │                 │                      │
│   └─────────────────┘      │                 │                      │
│                             │   API 服务      │                      │
│   ┌─────────────────┐      │  (server.py)    │ ───>  X/Twitter API │
│   │  iOS 快捷指令   │ ───> │                 │ <───                 │
│   │  (一键保存视频) │      │                 │                      │
│   └─────────────────┘      └─────────────────┘                      │
│                                      │                              │
│                                      ▼                              │
│                              返回直链/视频                           │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
```

## 访问方式

### 方式一：Web 网站使用
1. 访问部署的网站地址
2. 粘贴 X/Twitter 推文链接
3. 点击下载按钮

### 方式二：iOS 快捷指令
1. 安装快捷指令（见下方配置）
2. 复制推文链接
3. 运行快捷指令自动保存

## 快速开始

### Docker 服务器部署（推荐）

```bash
# 1. 克隆项目
git clone <repo_url>
cd xvideo

# 2. 配置环境变量（可选）
cp .env.example .env
# 编辑 .env 添加 TWITTER_COOKIE 以支持18+内容

# 3. 上传到服务器
scp -r . root@your-server.com:/opt/xvideo/

# 4. SSH 登录服务器并启动
ssh root@your-server.com
cd /opt/xvideo
docker compose up -d

# 5. 访问网站
# 浏览器打开: http://your-server-ip:58080
```

### 本地开发

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置环境变量（可选）
cp .env.example .env

# 3. 启动服务
python server.py --host 0.0.0.0 --port 8080

# 4. 访问网站
# 浏览器打开: http://localhost:8080
```

## 使用说明

### Web 端使用

1. **打开网站** - 访问部署的网站地址
2. **粘贴链接** - 粘贴 X/Twitter 推文链接到输入框
3. **获取视频** - 点击「获取视频」按钮
4. **下载保存** - 点击下载按钮保存视频到本地

### API 端点（供快捷指令调用）

#### 1. 提取媒体内容（推荐）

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

### 快速配置

1. **创建快捷指令**：打开「快捷指令」App → 点击「+」创建新快捷指令
2. **添加操作**：
   - 获取剪贴板内容
   - 获取 URL 内容：`http://你的服务器地址:58080/extract?url=【剪贴板】`
   - 获取字典值：`video` → `url`
   - 下载 URL
   - 存储到相册

详细配置说明请查看 [ios_shortcut.md](ios_shortcut.md)

**快捷指令 API 地址：**
```
# Docker 部署
http://你的服务器IP:58080/extract?url=

# 本地运行
http://你的本地IP:8080/extract?url=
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

## 命令行工具

```bash
# 下载视频到本地
python scripts/download_x_video.py "https://x.com/user/status/123456"
python scripts/download_x_video.py "https://x.com/user/status/123456" --output ~/Downloads
```

## 运行测试

```bash
# 运行所有测试
pytest

# 查看覆盖率
pytest --cov=. --cov-report=html
```

## 项目结构

```
xvideo/
├── server.py              # API 服务入口
├── config.py              # 配置管理
├── bot.py                 # Telegram Bot（可选）
├── handlers/
│   ├── link_handler.py    # 链接解析核心逻辑
│   └── message_handler.py
├── utils/
│   ├── validators.py      # URL 验证
│   └── formatter.py       # 格式化工具
├── scripts/
│   ├── download_x_video.py # 命令行下载工具
│   ├── deploy.sh           # 自动部署脚本
│   └── get_x_cookie.sh     # Cookie 提取脚本
├── static/                # Web 静态资源（待添加）
│   ├── index.html         # 前端页面
│   ├── style.css
│   └── app.js
├── tests/                 # 测试文件
├── Dockerfile             # Docker 镜像配置
├── docker-compose.yml     # Docker Compose 配置
├── requirements.txt       # Python 依赖
├── README.md              # 本文档
├── ios_shortcut.md        # iOS 快捷指令配置
└── DEPLOY.md              # 部署指南
```

## 部署指南

详见 [DEPLOY.md](DEPLOY.md)

**快速部署：**

```bash
# 上传到服务器
scp -r . root@your-server.com:/opt/xvideo/

# SSH 登录并启动
ssh root@your-server.com
cd /opt/xvideo
docker compose up -d
```

## 技术栈

- **后端**: Python + aiohttp
- **视频解析**: yt-dlp
- **容器**: Docker + Docker Compose
- **前端**: 纯 HTML/CSS/JS（待实现）

## 许可证

MIT

---

## 待实现功能

- [ ] Web 前端界面（静态页面）
- [ ] HTTPS 支持（快捷指令要求）
- [ ] 视频预览功能
- [ ] 批量下载支持
- [ ] 下载历史记录
