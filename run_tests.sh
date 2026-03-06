#!/bin/bash
# ============================================================
# MarsAgent 完整自动化测试
# 运行全部 pytest 测试 + 可选的 E2E 集成测试
# 用法: ./run_tests.sh [--e2e]
# ============================================================

set -uo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$PROJECT_DIR"

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

echo ""
echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${CYAN}🧪 MarsAgent 自动化测试套件${NC}"
echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""

RUN_E2E=false
for arg in "$@"; do
    if [ "$arg" == "--e2e" ]; then
        RUN_E2E=true
    fi
done

TOTAL_EXIT=0

# ── Step 1: Pytest 单元 + 集成测试 ──────────────────────────

echo -e "${YELLOW}▸ 阶段 1: Pytest 测试 (单元 + 集成)${NC}"
echo ""

.venv/bin/python -m pytest tests/ \
    -v \
    --tb=short \
    --cov=marsagent \
    --cov-report=term-missing:skip-covered \
    --cov-report=html:reports/coverage_html \
    -x \
    2>&1

PYTEST_EXIT=$?

if [ $PYTEST_EXIT -eq 0 ]; then
    echo ""
    echo -e "  ${GREEN}✅ Pytest 全部通过${NC}"
else
    echo ""
    echo -e "  ${RED}❌ Pytest 有失败 (exit code: $PYTEST_EXIT)${NC}"
    TOTAL_EXIT=1
fi

# ── Step 2: 可选 E2E 测试（需要服务运行中） ──────────────────

if [ "$RUN_E2E" = true ]; then
    echo ""
    echo -e "${YELLOW}▸ 阶段 2: E2E 集成测试 (HTTP API)${NC}"
    echo ""

    # 检查后端是否在运行
    if curl -s http://localhost:8000/api/v1/system/health > /dev/null 2>&1; then
        echo -e "  ${GREEN}后端服务运行中，开始 E2E 测试...${NC}"
        echo ""
        bash "$PROJECT_DIR/test_e2e.sh"
        E2E_EXIT=$?
        if [ $E2E_EXIT -ne 0 ]; then
            TOTAL_EXIT=1
        fi
    else
        echo -e "  ${YELLOW}⚠️  后端服务未运行，跳过 E2E 测试${NC}"
        echo -e "  ${YELLOW}   先运行 ./start.sh 启动服务，再用 --e2e 参数${NC}"
    fi
fi

# ── 汇总 ────────────────────────────────────────────────────

echo ""
echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
if [ $TOTAL_EXIT -eq 0 ]; then
    echo -e "${GREEN}🎉 全部测试通过！${NC}"
    echo -e "${CYAN}   覆盖率报告: reports/coverage_html/index.html${NC}"
else
    echo -e "${RED}⚠️  部分测试失败，请查看上方日志${NC}"
fi
echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""

exit $TOTAL_EXIT
