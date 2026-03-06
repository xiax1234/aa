#!/bin/bash
# 使用项目虚拟环境启动后端，避免系统 Python 缺少 uvicorn
set -e
cd "$(dirname "$0")/.."
if [ ! -d ".venv" ]; then
  echo "错误: 未找到 .venv 虚拟环境，请先运行: python -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi
exec .venv/bin/python -m uvicorn marsagent.main:app --host 0.0.0.0 --port 8000
