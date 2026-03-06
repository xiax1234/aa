#!/bin/bash
# MarsAgent 一键启动脚本
# 用法: ./start.sh  或  bash start.sh

set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$PROJECT_DIR"

# 导出 .env，便于前端读取 NEXT_PUBLIC_* 与后端读取运行期变量
if [ -f ".env" ]; then
    set -a
    # shellcheck disable=SC1091
    source ".env"
    set +a
fi

echo "🚀 MarsAgent 启动中..."
echo "📁 项目目录: $PROJECT_DIR"
echo ""

# 自动检查并启动 MySQL（3306 无服务时尝试用 Docker 启动）
ensure_mysql() {
    if nc -z 127.0.0.1 3306 2>/dev/null; then
        echo "✅ 检测到 MySQL 已运行 (port 3306)"
        return 0
    fi
    DOCKER=""
    for d in docker /usr/local/bin/docker /opt/homebrew/bin/docker; do
        if command -v $d &>/dev/null; then DOCKER="$d"; break; fi
    done
    if [ -n "$DOCKER" ]; then
        echo "🐬 3306 未检测到 MySQL，正在用 Docker 启动..."
        if $DOCKER compose -f "$PROJECT_DIR/docker/docker-compose.yml" up -d mysql 2>/dev/null; then
            for i in $(seq 1 25); do
                if $DOCKER compose -f "$PROJECT_DIR/docker/docker-compose.yml" exec -T mysql mysqladmin ping -h localhost -u root -proot &>/dev/null 2>&1; then
                    echo "✅ MySQL 已就绪"
                    return 0
                fi
                sleep 1
            done
        fi
    fi
    echo "ℹ️  未检测到 MySQL（3306）。将使用无 MySQL 模式，可用 admin / admin123 登录。"
}
ensure_mysql
echo ""

# 检查 .venv
if [ ! -f ".venv/bin/python" ] && [ ! -L ".venv/bin/python" ]; then
    echo "❌ 未找到 .venv，请先运行: uv venv && uv pip install -r requirements.txt"
    exit 1
fi

# 检查 frontend/node_modules
if [ ! -d "frontend/node_modules" ]; then
    echo "❌ 未找到 frontend/node_modules，请先运行: cd frontend && npm install"
    exit 1
fi

# 杀掉已有的进程（如果有）
echo "🔄 清理旧进程..."
lsof -ti:8000 2>/dev/null | xargs kill -9 2>/dev/null || true
lsof -ti:3000 2>/dev/null | xargs kill -9 2>/dev/null || true
sleep 1

# 启动后端
echo "🐍 启动后端 (port 8000)..."
BACKEND_LOG="/tmp/marsagent-backend-start.log"
FRONTEND_LOG="/tmp/marsagent-frontend-start.log"
rm -f "$BACKEND_LOG" "$FRONTEND_LOG"
.venv/bin/python -m uvicorn marsagent.main:app --host 0.0.0.0 --port 8000 --ws-ping-interval 20 --ws-ping-timeout 30 >"$BACKEND_LOG" 2>&1 &
BACKEND_PID=$!
echo "   后端 PID: $BACKEND_PID"
echo "   后端日志: $BACKEND_LOG"

# 启动前端
echo "⚛️  启动前端 (port 3000)..."
cd frontend
PATH="$HOME/.local/node/bin:$PATH" npm run dev >"$FRONTEND_LOG" 2>&1 &
FRONTEND_PID=$!
echo "   前端 PID: $FRONTEND_PID"
echo "   前端日志: $FRONTEND_LOG"
cd "$PROJECT_DIR"

# 等待服务就绪
echo ""
echo "⏳ 等待服务就绪..."
BACKEND_READY=0
for i in $(seq 1 30); do
    if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
        echo "❌ 后端进程提前退出（PID=$BACKEND_PID）。"
        echo "   最近日志："
        tail -n 40 "$BACKEND_LOG" 2>/dev/null || true
        kill $FRONTEND_PID 2>/dev/null || true
        exit 1
    fi
    if curl -s http://localhost:8000/api/v1/system/health > /dev/null 2>&1; then
        echo "✅ 后端已就绪: http://localhost:8000"
        echo "   API 文档:    http://localhost:8000/docs"
        BACKEND_READY=1
        break
    fi
    sleep 1
done

FRONTEND_READY=0
for i in $(seq 1 30); do
    if ! kill -0 "$FRONTEND_PID" 2>/dev/null; then
        echo "❌ 前端进程提前退出（PID=$FRONTEND_PID）。"
        echo "   最近日志："
        tail -n 40 "$FRONTEND_LOG" 2>/dev/null || true
        kill $BACKEND_PID 2>/dev/null || true
        exit 1
    fi
    if curl -s http://localhost:3000 > /dev/null 2>&1; then
        echo "✅ 前端已就绪: http://localhost:3000"
        FRONTEND_READY=1
        break
    fi
    sleep 1
done

if [ "$BACKEND_READY" -ne 1 ]; then
    echo "❌ 后端未能在超时时间内就绪（port 8000）。"
    echo "   最近日志："
    tail -n 40 "$BACKEND_LOG" 2>/dev/null || true
    echo "   请检查后端日志输出，或手动运行：.venv/bin/python -m uvicorn marsagent.main:app --host 0.0.0.0 --port 8000 --ws-ping-interval 20 --ws-ping-timeout 30"
    kill $BACKEND_PID $FRONTEND_PID 2>/dev/null || true
    exit 1
fi

# 启动后自动确保“低代码CRM搭建助手”实例存在并发布（失败不阻断主流程）
BOOTSTRAP_LOWCODE="${MARS_BOOTSTRAP_LOWCODE:-1}"
if [ "$BOOTSTRAP_LOWCODE" = "1" ]; then
    echo "🧩 初始化低代码CRM搭建助手..."
    if .venv/bin/python scripts/bootstrap_lowcode_crm_agent.py >/tmp/marsagent-lowcode-bootstrap.log 2>&1; then
        echo "✅ 低代码CRM搭建助手已就绪"
    else
        echo "⚠️  低代码CRM助手初始化失败（不影响启动），日志: /tmp/marsagent-lowcode-bootstrap.log"
    fi
fi

if [ "$FRONTEND_READY" -ne 1 ]; then
    echo "❌ 前端未能在超时时间内就绪（port 3000）。"
    echo "   最近日志："
    tail -n 40 "$FRONTEND_LOG" 2>/dev/null || true
    echo "   请检查前端日志输出，或手动运行：cd frontend && npm run dev"
    kill $BACKEND_PID $FRONTEND_PID 2>/dev/null || true
    exit 1
fi

echo ""
echo "🎉 MarsAgent 启动完成！"
echo ""
echo "按 Ctrl+C 停止所有服务"

# 捕获退出信号，关闭所有子进程
trap "echo ''; echo '🛑 正在停止服务...'; kill $BACKEND_PID $FRONTEND_PID 2>/dev/null; echo '👋 已停止'; exit 0" INT TERM

# 保持前台运行
wait
