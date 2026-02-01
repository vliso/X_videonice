# Avdoulou 使用报告

## 概述

Avdoulou 是一个专为 iOS 快捷指令设计的 X/Twitter 媒体直链提取服务。通过部署此服务，用户可以在 iPhone 上使用快捷指令快速获取 X 平台视频和图片的直接下载链接。

---

## 1. 部署方式

### 1.1 本地运行（开发测试）

**适用场景：** 在同网络环境下测试，Mac 和 iPhone 连接同一 Wi-Fi

```bash
# 1. 进入项目目录
cd /Users/duola/projects/avdoulou

# 2. 安装依赖
pip install -r requirements.txt

# 3. 启动服务（默认端口 8080）
python server.py --host 0.0.0.0 --port 8080

# 4. 获取 Mac 的 IP 地址
ipconfig getifaddr en0
# 输出示例：192.168.1.100
```

**服务地址：** `http://192.168.1.100:8080`

### 1.2 Docker 部署（推荐）

**适用场景：** 生产环境、云服务器部署

```bash
# 1. 配置环境变量
cp .env.example .env
nano .env  # 编辑 TWITTER_COOKIE 等配置

# 2. 构建并启动
docker compose up -d

# 3. 查看日志
docker compose logs -f

# 4. 停止服务
docker compose down
```

**服务地址：** `http://服务器IP:58080`（Docker 默认映射端口）

### 1.3 云服务器部署

**服务器要求：**
- 1核1G 及以上配置
- 开放对应端口（如 58080）
- 建议配置 HTTPS（iOS 快捷指令要求）

```bash
# 使用自动部署脚本
./scripts/deploy.sh root@your-server.com
```

---

## 2. API 使用指南

### 2.1 提取媒体内容（推荐）

**端点：** `GET /extract?url={推文链接}`

**请求示例：**
```bash
curl "http://localhost:8080/extract?url=https://x.com/user/status/123456"
```

**响应（视频）：**
```json
{
  "success": true,
  "type": "video",
  "video": {
    "title": "推文标题",
    "url": "https://video.twimg.com/ext_tw_video/...",
    "duration": 30,
    "width": 1280,
    "height": 720
  },
  "original_url": "https://x.com/user/status/123456"
}
```

**响应（图片）：**
```json
{
  "success": true,
  "type": "photos",
  "photos": [
    {"url": "https://pbs.twimg.com/media/...", "width": 1200, "height": 800},
    {"url": "https://pbs.twimg.com/media/...", "width": 1200, "height": 800}
  ],
  "original_url": "https://x.com/user/status/123456"
}
```

### 2.2 解析视频（仅视频）

**端点：** `POST /parse`

**请求示例：**
```bash
curl -X POST http://localhost:8080/parse \
  -H "Content-Type: application/json" \
  -d '{"url": "https://x.com/user/status/123456"}'
```

### 2.3 健康检查

**端点：** `GET /health`

**响应：**
```json
{"status": "ok"}
```

---

## 3. iOS 快捷指令配置

### 3.1 快捷指令创建步骤

1. **打开快捷指令 App** → 点击右上角 `+`
2. **添加操作**：`从输入中获取` 或 `获取剪贴板`
3. **添加 URL 获取**：`获取 URL 内容`
   - URL: `http://你的服务器IP:8080/extract?url=` + 剪贴板内容
4. **解析 JSON**：`获取字典值` → 获取 `video` 或 `photos`
5. **下载媒体**：`下载 URL`
6. **保存到相册**：`存储到相册`
7. **添加通知**：`显示通知` → "视频已保存"

### 3.2 完整快捷指令 JSON

```json
{
  "WFWorkflowActions": [
    {"WFWorkflowActionIdentifier": "WFGetClipboardContentAction"},
    {
      "WFWorkflowActionIdentifier": "WFHTTPRequestAction",
      "WFWorkflowActionParameters": {
        "WFHTTPMethod": "GET",
        "WFURL": "http://你的IP:8080/extract?url="
      }
    },
    {"WFWorkflowActionIdentifier": "WFGetDictionaryValueAction"},
    {"WFWorkflowActionIdentifier": "WFDownloadURLAction"},
    {"WFWorkflowActionIdentifier": "WFSavePhotoAssetAction"}
  ]
}
```

### 3.3 HTTPS 要求

iOS 快捷指令在非局域网环境下要求 HTTPS。建议：
- 使用 Nginx 反向代理配置 SSL
- 或使用 Cloudflare Tunnel

---

## 4. 环境变量配置

### 4.1 必填配置

**.env 文件：**
```bash
# API 服务不需要 BOT_TOKEN 和 ALLOWED_USER_IDS
# 只需配置以下可选项
```

### 4.2 可选配置

| 变量 | 说明 | 示例 |
|------|------|------|
| `TWITTER_COOKIE` | 访问 18+ 内容的认证 Cookie | `auth_token=xxx; ct0=xxx` |
| `LOG_LEVEL` | 日志级别 | `INFO` / `DEBUG` |

### 4.3 获取 Cookie 步骤

1. 浏览器登录 https://twitter.com
2. F12 → Network 标签 → 刷新页面
3. 点击任意请求 → Request Headers → Cookie
4. 复制完整 Cookie 值

---

## 5. 故障排查

### 5.1 服务无法启动

**问题：** 端口已被占用
```bash
# 查看端口占用
lsof -i :8080
# 或更换端口
python server.py --port 8081
```

### 5.2 提取失败

**可能原因：**
1. 推文链接格式错误
2. 推文不包含媒体内容
3. 18+ 内容未配置 Cookie

**解决方案：**
```bash
# 查看日志
docker compose logs -f

# 开启调试模式
LOG_LEVEL=DEBUG python server.py
```

### 5.3 iOS 快捷指令无法连接

**检查项：**
1. iPhone 和服务器在同一网络
2. 服务器防火墙开放端口
3. URL 格式正确（包含 `http://`）

### 5.4 Cookie 过期

**现象：** 18+ 内容无法提取

**解决方案：** 重新获取 Cookie 并更新 .env 文件

---

## 6. 性能指标

| 指标 | 值 |
|------|-----|
| 典型响应时间 | 1-3 秒 |
| 内存占用 | ~50 MB |
| CPU 占用 | 低 |
| 并发支持 | 取决于服务器配置 |

---

## 7. 安全建议

1. **生产环境使用 HTTPS**
2. **限制访问来源**（配置防火墙）
3. **定期更新依赖**：`pip install -U -r requirements.txt`
4. **不要公开服务地址**（避免被滥用）

---

## 8. 常见问题

**Q: 支持哪些链接格式？**
A: 支持 `x.com` 和 `twitter.com` 的推文链接

**Q: 可以提取 GIF 吗？**
A: 可以，GIF 会作为视频返回

**Q: 链接有效期多久？**
A: Twitter 直链通常有效几小时到几天

**Q: 能否批量处理？**
A: 当前版本不支持，需要逐个处理

---

## 9. 更新日志

### v1.0 (2026-01-31)
- 初始版本
- 支持视频/图片直链提取
- iOS 快捷指令集成
- Docker 部署支持
