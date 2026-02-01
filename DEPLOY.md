# XVideo 服务器部署指南

## 服务架构

XVideo 基于 Docker 容器化部署，提供：
- Web 网站界面
- API 服务（供 iOS 快捷指令调用）

## 快速部署

### 1. 准备 .env 文件

```bash
# .env 文件配置示例
TWITTER_COOKIE=auth_token=xxx; ct0=xxx; twid=xxx
LOG_LEVEL=INFO
```

### 2. 部署方式一：自动部署脚本

```bash
# 使用自动部署脚本
./scripts/deploy.sh root@your-server.com
```

### 3. 部署方式二：手动部署

```bash
# 1. 上传文件到服务器
scp -r . root@your-server.com:/opt/xvideo/

# 2. SSH 登录服务器
ssh root@your-server.com

# 3. 进入项目目录
cd /opt/xvideo

# 4. 启动服务
docker compose up -d
```

## 服务管理

```bash
# 查看日志
docker compose logs -f

# 重启服务
docker compose restart

# 停止服务
docker compose down

# 查看状态
docker compose ps
```

## 访问地址

服务启动后，可通过以下方式访问：

| 类型 | 地址 |
|------|------|
| Web 网站 | `http://你的服务器IP:58080/` |
| API 接口 | `http://你的服务器IP:58080/extract?url=链接` |
| 健康检查 | `http://你的服务器IP:58080/health` |

## API 端点

| 端点 | 说明 |
|------|------|
| `GET /` | Web 网站首页（待实现） |
| `GET /health` | 健康检查 |
| `GET /extract?url=链接` | 提取视频/图片 |
| `POST /parse` | 解析视频 (JSON Body) |

## iOS 快捷指令配置

快捷指令 API 地址：
```
http://你的服务器IP:58080/extract?url=
```

## 防火墙配置

```bash
# 开放 58080 端口
ufw allow 58080/tcp
```

## HTTPS 配置（iOS 快捷指令必需）

iOS 快捷指令要求使用 HTTPS，推荐使用 Nginx 反向代理 + Let's Encrypt 证书。

### 使用 Nginx 反向代理

1. 安装 Nginx 和 Certbot：
```bash
apt update
apt install nginx certbot python3-certbot-nginx
```

2. 配置 Nginx（`/etc/nginx/sites-available/xvideo`）：
```nginx
server {
    listen 80;
    server_name your-domain.com;

    location / {
        proxy_pass http://localhost:58080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

3. 启用配置并获取 SSL 证书：
```bash
ln -s /etc/nginx/sites-available/xvideo /etc/nginx/sites-enabled/
nginx -t
systemctl reload nginx
certbot --nginx -d your-domain.com
```

4. 更新快捷指令 URL 为：
```
https://your-domain.com/extract?url=
```
