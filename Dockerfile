FROM node:24-bookworm-slim AS node
FROM python:3.12-slim-bookworm

COPY --from=node /usr/local/bin/node /usr/local/bin/node

WORKDIR /app

# 安装系统依赖（yt-dlp 可能需要 ffmpeg）
RUN apt-get update && apt-get install -y --no-install-recommends \
    libstdc++6 \
    ffmpeg \
    curl \
    && rm -rf /var/lib/apt/lists/*

# 创建非 root 用户
RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app

# 复制依赖文件
COPY requirements.txt .

# 安装 Python 依赖
RUN pip install --no-cache-dir -r requirements.txt

# .dockerignore 限制构建上下文，运行时配置由 Compose 注入。
COPY --chown=appuser:appuser server.py config.py bot.py ./
COPY --chown=appuser:appuser handlers/ handlers/
COPY --chown=appuser:appuser utils/ utils/
COPY --chown=appuser:appuser static/ static/

# 切换到非 root 用户
USER appuser

# 暴露端口
EXPOSE 8080

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8080/health || exit 1

# 运行 API 服务器
CMD ["python", "server.py", "--host", "0.0.0.0", "--port", "8080"]
