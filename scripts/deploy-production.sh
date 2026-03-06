#!/usr/bin/env bash
# MarsAgent 生产环境一键部署
# 用法: 在项目根目录执行 ./scripts/deploy-production.sh
# 部署前请按 docs/生产环境部署.md 准备 .env、docker/.env.docker 和 NEXT_PUBLIC_API_URL

set -e

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT_DIR"

COMPOSE_FILE="docker/docker-compose.prod.yml"
ENV_FILE=".env"
DOCKER_ENV="docker/.env.docker"

echo "=============================================="
echo "  MarsAgent 生产环境一键部署"
echo "=============================================="
echo "  项目目录: $PROJECT_DIR"
echo ""

# 1. 检查 Docker
if ! command -v docker &>/dev/null; then
  echo "❌ 未检测到 docker，请先安装 Docker。"
  exit 1
fi
if docker compose version &>/dev/null; then
  COMPOSE_CMD="docker compose"
elif docker-compose --version &>/dev/null; then
  COMPOSE_CMD="docker-compose"
else
  echo "❌ 未检测到 docker compose，请先安装 Docker Compose。"
  exit 1
fi
echo "✅ Docker: $(docker --version)"
echo "✅ Compose: $COMPOSE_CMD"
echo ""

# 2. 检查 .env（后端 + 前端 NEXT_PUBLIC_API_URL）
if [ ! -f "$ENV_FILE" ]; then
  echo "❌ 未找到 $ENV_FILE"
  echo "   请复制 .env.example 为 .env 并填写："
  echo "   - MARS_SECURITY_SECRET_KEY（至少 32 字符强随机）"
  echo "   - NEXT_PUBLIC_API_URL（生产环境后端 API 地址，如 https://api.yourdomain.com）"
  echo "   - 生产环境请设置 MARS_DEBUG=false"
  echo "   （大模型等在装好后于页面「大模型管理」中配置）"
  exit 1
fi

if ! grep -q "NEXT_PUBLIC_API_URL=" "$ENV_FILE" 2>/dev/null || [ -z "$(grep '^NEXT_PUBLIC_API_URL=' "$ENV_FILE" 2>/dev/null | cut -d= -f2)" ]; then
  echo "⚠️  建议在 .env 中设置 NEXT_PUBLIC_API_URL 为生产环境后端地址，否则前端将按当前主机推断。"
  read -p "   是否继续? [y/N] " -n 1 -r; echo
  if [[ ! $REPLY =~ ^[yY]$ ]]; then
    exit 1
  fi
fi
echo "✅ 已找到 $ENV_FILE"
echo ""

# 3. 检查 docker/.env.docker（MySQL 等）
if [ ! -f "$DOCKER_ENV" ]; then
  echo "❌ 未找到 $DOCKER_ENV"
  echo "   请复制 docker/.env.docker.example 为 docker/.env.docker，并修改为强密码。"
  exit 1
fi
echo "✅ 已找到 $DOCKER_ENV"
echo ""

# 4. 导出 .env 供 compose 变量替换（含 NEXT_PUBLIC_API_URL 用于前端 build）
set -a
# shellcheck disable=SC1090
source "$ENV_FILE" 2>/dev/null || true
set +a

# 5. 构建并启动
echo "🔨 构建并启动服务（MySQL / Redis / ChromaDB / 后端 / 前端）..."
$COMPOSE_CMD -f "$COMPOSE_FILE" --env-file "$ENV_FILE" up -d --build

echo ""
echo "=============================================="
echo "  部署已启动"
echo "=============================================="
echo "  前端: http://localhost:3000"
echo "  后端: http://localhost:8000"
echo "  API 文档: http://localhost:8000/docs"
echo ""
echo "  查看日志: $COMPOSE_CMD -f $COMPOSE_FILE logs -f"
echo "  停止:     $COMPOSE_CMD -f $COMPOSE_FILE down"
echo ""
