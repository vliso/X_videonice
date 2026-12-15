FROM node:24-bookworm-slim AS node
FROM python:3.12-slim-bookworm

ARG VERSION=dev
LABEL org.opencontainers.image.source="https://github.com/vliso/X_videonice" \
      org.opencontainers.image.version="${VERSION}"

WORKDIR /app

# 安装系统依赖（yt-dlp 音视频合并需要 ffmpeg）
RUN apt-get update && apt-get install -y --no-install-recommends \
    libstdc++6 \
    ffmpeg \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 1000 appuser \
    && useradd -m -u 1000 -g 1000 appuser \
    && chown -R 1000:1000 /app

# --link 独立层复制 Node.js，应用代码更新时客户端无需重复下载 Node 层
COPY --link --from=node /usr/local/bin/node /usr/local/bin/node

# 复制并安装 Python 依赖（与代码分层缓存）
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# .dockerignore 限制构建上下文，运行时配置通过环境变量或 .env 注入
COPY --link --chown=1000:1000 server.py config.py bot.py ./
COPY --link --chown=1000:1000 handlers/ handlers/
COPY --link --chown=1000:1000 utils/ utils/
COPY --link --chown=1000:1000 static/ static/
COPY --link --chown=1000:1000 extension/ extension/

# 切换到非 root 用户
USER appuser

# 暴露端口
EXPOSE 8080

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8080/health || exit 1

# 运行 API 服务器
CMD ["python", "server.py", "--host", "0.0.0.0", "--port", "8080"]
