#!/bin/bash
# 启动 MarsAgent 所需的 MySQL（Docker 方式）
# 用法: ./start-mysql.sh

set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$PROJECT_DIR"

if ! command -v docker &>/dev/null; then
    echo "❌ 未找到 docker。请先安装 Docker Desktop，或使用 Homebrew 安装 MySQL："
    echo "   brew install mysql && brew services start mysql"
    echo "   然后创建数据库和用户（见 README 或本脚本注释）。"
    exit 1
fi

echo "🐬 启动 MySQL 容器（端口 3306）..."
docker compose -f docker/docker-compose.yml up -d mysql

echo ""
echo "⏳ 等待 MySQL 就绪..."
for i in $(seq 1 30); do
    if docker compose -f docker/docker-compose.yml exec -T mysql mysqladmin ping -h localhost -u root -proot &>/dev/null; then
        echo "✅ MySQL 已就绪。"
        echo ""
        echo "   连接：host=localhost port=3306 user=marsagent password=marsagent2026 database=marsagent"
        echo "   重启 MarsAgent（./start.sh）后可用 admin / admin123 登录。"
        exit 0
    fi
    sleep 1
done

echo "⚠️ MySQL 启动超时，请检查： docker compose -f docker/docker-compose.yml logs mysql"
exit 1
