#!/bin/bash
# 在「已运行的本地 MySQL」上初始化 MarsAgent 所需库与表（认证 + 会话）
# 用法：
#   用 root 连接：  MYSQL_ROOT_PASSWORD=你的root密码  ./scripts/init_mysql_local.sh
#   或先 mysql -u root -p 能登录后，直接：  mysql -u root -p < docker/mysql-init/01-init.sql

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
INIT_SQL="$PROJECT_DIR/docker/mysql-init/01-init.sql"

if [[ ! -f "$INIT_SQL" ]]; then
  echo "❌ 未找到 $INIT_SQL"
  exit 1
fi

# 可选：从环境变量读取 root 密码（无密码留空）
ROOT_PASS="${MYSQL_ROOT_PASSWORD:-}"
HOST="${MYSQL_HOST:-localhost}"
PORT="${MYSQL_PORT:-3306}"

if [[ -n "$ROOT_PASS" ]]; then
  export MYSQL_PWD="$ROOT_PASS"
fi

echo "🐬 使用 MySQL ($HOST:$PORT) 执行初始化 SQL..."
mysql -h "$HOST" -P "$PORT" -u root < "$INIT_SQL"

if [[ -n "$ROOT_PASS" ]]; then
  unset MYSQL_PWD
fi

echo "✅ 初始化完成。连接信息："
echo "   host=$HOST port=$PORT user=marsagent password=marsagent2026 database=marsagent"
echo "   重启 MarsAgent 后可用 admin / admin123 登录。"
