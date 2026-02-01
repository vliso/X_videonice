# XVideo - iOS 快捷指令配置

本文档介绍如何配置 iOS 快捷指令来使用 XVideo 服务下载 X/Twitter 视频。

## 快捷指令配置

### 方式一：手动创建（推荐）

#### 步骤 1: 创建新快捷指令

1. 打开"快捷指令"App
2. 点击右上角 "+" 创建新快捷指令
3. 命名为 "X 视频下载"

#### 步骤 2: 添加操作

按顺序添加以下操作：

**1. 获取剪贴板内容**
- 操作：`获取剪贴板`
- 或：`从输入中获取`

**2. 调用下载 API**
- 操作：`获取 URL 内容`
- URL: `http://你的服务器地址:8080/download?url=剪贴板内容`
- 方法: `GET`
- 请求头: 可留空

**3. 保存到相册**
- 操作：`存储到相册`
- 选择：`输入`（获取 URL 内容的输出）

**4. 显示通知**
- 操作：`显示通知`
- 内容：`视频已保存到相册`

### 方式二：导入配置

将以下配置保存为 `.shortcut` 文件，通过 AirDrop 或 iCloud 链接导入。

**注意：使用前需修改服务器地址**

```json
{
  "WFWorkflowActions": [
    {
      "WFWorkflowActionIdentifier": "WFGetClipboardContentAction",
      "WFWorkflowActionParameters": {}
    },
    {
      "WFWorkflowActionIdentifier": "WFHTTPAction",
      "WFWorkflowActionParameters": {
        "WFHTTPMethod": "GET",
        "WFURL": "http://你的服务器IP:8080/download?url="
      }
    },
    {
      "WFWorkflowActionIdentifier": "WFSavePhotoAssetAction",
      "WFWorkflowActionParameters": {}
    },
    {
      "WFWorkflowActionIdentifier": "WFShowNotificationAction",
      "WFWorkflowActionParameters": {
        "WFNotificationActionTitle": "视频已保存"
      }
    }
  ],
  "WFWorkflowMinimumClientVersion": 900,
  "WFWorkflowMinimumClientVersionString": "900"
}
```

## 使用方法

### 本地测试（Mac + iPhone 同 Wi-Fi）

1. **在 Mac 上运行服务**：
   ```bash
   cd /Users/duola/projects/xvideo
   python3 server.py --host 0.0.0.0 --port 8080
   ```

2. **确保 Mac 和 iPhone 在同一 Wi-Fi**

3. **获取 Mac 的 IP 地址**：
   ```bash
   ipconfig getifaddr en0
   # 示例输出: 192.168.1.100
   ```

4. **配置快捷指令 URL**：
   ```
   http://192.168.1.100:8080/download?url=
   ```

5. **使用方法**：
   - 在 X/Twitter App 中复制推文链接
   - 运行"X 视频下载"快捷指令
   - 视频自动保存到相册

### Docker 服务器运行（推荐，随时可用）

1. **部署到云服务器**（阿里云、腾讯云等）
2. **配置 HTTPS**（快捷指令要求，见 DEPLOY.md）
3. **快捷指令 URL**：
   ```
   https://your-domain.com/download?url=
   ```

## API 说明

### /download 端点

**请求：**
```
GET /download?url={推文链接}
```

**响应：**
- 成功：返回视频文件（MP4 格式）
- 失败：返回错误文本

**特点：**
- 使用 yt-dlp 下载，自动处理认证
- 返回完整视频文件，适合快捷指令
- 支持 Cookie 认证访问 18+ 内容

### /extract 端点（供 Web 使用）

**请求：**
```
GET /extract?url={推文链接}
```

**响应：**
```json
{
  "success": true,
  "type": "video",
  "video": {
    "title": "标题",
    "url": "视频直链",
    "duration": 时长,
    "width": 宽度,
    "height": 高度
  }
}
```

## 故障排除

### 快捷指令返回空白或失败

1. **检查服务器是否运行**
   ```bash
   curl http://服务器IP:8080/health
   ```

2. **检查 URL 配置**
   - 确保包含 `?url=` 参数
   - 确保服务器 IP 地址正确

3. **检查网络**
   - iPhone 和服务器在同一网络（本地测试）
   - 或服务器有公网 IP（云部署）

4. **检查推文链接**
   - 确保链接格式正确：`https://x.com/user/status/123`
   - 确保推文包含视频或图片

### 视频保存失败

1. **检查相册权限**
   - 设置 > 快捷指令 > 相册权限

2. **尝试手动下载测试**
   ```bash
   curl "http://服务器IP:8080/download?url=https://x.com/NASA/status/1914681199680749990" -o test.mp4
   ```

## API 响应格式

### 视频响应
```json
{
  "success": true,
  "type": "video",
  "video": {
    "title": "推文标题",
    "url": "https://video.twimg.com/...",
    "duration": 83,
    "width": 1920,
    "height": 1080
  },
  "original_url": "https://x.com/user/status/123456"
}
```

### 图片响应
```json
{
  "success": true,
  "type": "photos",
  "photos": [
    {"url": "https://pbs.twimg.com/...", "width": 1200, "height": 800}
  ],
  "original_url": "https://x.com/user/status/123456"
}
```
