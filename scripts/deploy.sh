#!/usr/bin/env bash
# 同步项目到远端并通过 Docker Compose 启动 Web/API。
set -euo pipefail

if [[ $# -ne 1 || -z $1 || $1 == -* ]]; then
    echo "用法为 $0 user@server" >&2
    exit 1
fi
server=$1
remote_dir=/opt/xvideo
cd "$(dirname "$0")/.."

if [[ ! -f .env ]]; then
    echo '缺少 .env，请先参考 .env.example 创建配置。' >&2
    exit 1
fi

ssh "$server" "docker compose version && sudo mkdir -p '$remote_dir' && sudo chown \"\$USER:\$USER\" '$remote_dir'"
# 只同步运行文件和部署配置，保留远端其他文件。
rsync -av --exclude '__pycache__' --exclude '.DS_Store' --exclude '*.pyc' \
    .dockerignore .env Dockerfile docker-compose.yml requirements.txt nginx.conf \
    server.py bot.py config.py handlers utils static extension "$server:$remote_dir/"
ssh "$server" "cd '$remote_dir' && docker compose up -d --build && docker compose ps"

echo "远端目录为 $server:$remote_dir"
echo '请在服务器上运行 curl -f http://127.0.0.1:58080/health 检查服务。'
echo "查看日志请运行 ssh $server 'cd $remote_dir && docker compose logs -f api'"
