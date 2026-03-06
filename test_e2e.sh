#!/bin/bash
# ============================================================
# MarsAgent 数据源对话场景 E2E 测试
# 用法: ./test_e2e.sh
# ============================================================

set -euo pipefail

BASE_URL="http://localhost:8000"
PASS=0
FAIL=0
TOTAL=0

# 颜色
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

# ── 工具函数 ──────────────────────────────────────────────────

assert_ok() {
    local name="$1"
    local http_code="$2"
    local body="$3"
    TOTAL=$((TOTAL + 1))
    if [[ "$http_code" -ge 200 && "$http_code" -lt 300 ]]; then
        PASS=$((PASS + 1))
        echo -e "  ${GREEN}✅ PASS${NC} — $name  (HTTP $http_code)"
    else
        FAIL=$((FAIL + 1))
        echo -e "  ${RED}❌ FAIL${NC} — $name  (HTTP $http_code)"
        echo -e "     响应: $(echo "$body" | head -c 300)"
    fi
}

assert_contains() {
    local name="$1"
    local body="$2"
    local keyword="$3"
    TOTAL=$((TOTAL + 1))
    if echo "$body" | grep -q "$keyword"; then
        PASS=$((PASS + 1))
        echo -e "  ${GREEN}✅ PASS${NC} — $name  (包含 \"$keyword\")"
    else
        FAIL=$((FAIL + 1))
        echo -e "  ${RED}❌ FAIL${NC} — $name  (未找到 \"$keyword\")"
        echo -e "     响应: $(echo "$body" | head -c 300)"
    fi
}

section() {
    echo ""
    echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo -e "${YELLOW}▸ $1${NC}"
    echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
}

# ============================================================
echo ""
echo -e "${CYAN}🧪 MarsAgent 数据源对话场景 E2E 测试${NC}"
echo -e "${CYAN}   目标: $BASE_URL${NC}"
echo ""

# ── 1. 系统健康检查 ──────────────────────────────────────────

section "1. 系统健康检查"

RESP=$(curl -s -w "\n%{http_code}" "$BASE_URL/api/v1/system/health" 2>&1)
HTTP_CODE=$(echo "$RESP" | tail -1)
BODY=$(echo "$RESP" | sed '$d')
assert_ok "GET /system/health" "$HTTP_CODE" "$BODY"

RESP=$(curl -s -w "\n%{http_code}" "$BASE_URL/api/v1/system/metrics" 2>&1)
HTTP_CODE=$(echo "$RESP" | tail -1)
BODY=$(echo "$RESP" | sed '$d')
assert_ok "GET /system/metrics" "$HTTP_CODE" "$BODY"

RESP=$(curl -s -w "\n%{http_code}" "$BASE_URL/api/v1/agents" 2>&1)
HTTP_CODE=$(echo "$RESP" | tail -1)
BODY=$(echo "$RESP" | sed '$d')
assert_ok "GET /agents 列出所有智能体" "$HTTP_CODE" "$BODY"
assert_contains "智能体列表包含 db_agent" "$BODY" "db_agent"

# ── 2. 数据源管理 ──────────────────────────────────────────

section "2. 数据源管理"

RESP=$(curl -s -w "\n%{http_code}" "$BASE_URL/api/v1/datasources" 2>&1)
HTTP_CODE=$(echo "$RESP" | tail -1)
BODY=$(echo "$RESP" | sed '$d')
assert_ok "GET /datasources 列出数据源" "$HTTP_CODE" "$BODY"
assert_contains "数据源包含 demo_sqlite" "$BODY" "demo_sqlite"

# ── 3. 测试数据源连接 ─────────────────────────────────────

section "3. 测试数据源连接"

RESP=$(curl -s -w "\n%{http_code}" -X POST "$BASE_URL/api/v1/datasources/demo_sqlite/test" 2>&1)
HTTP_CODE=$(echo "$RESP" | tail -1)
BODY=$(echo "$RESP" | sed '$d')
assert_ok "POST /datasources/demo_sqlite/test" "$HTTP_CODE" "$BODY"
assert_contains "demo_sqlite 连接成功" "$BODY" '"connected":true'

# ── 4. 获取表结构 ────────────────────────────────────────

section "4. 获取表结构（demo_sqlite）"

RESP=$(curl -s -w "\n%{http_code}" "$BASE_URL/api/v1/datasources/demo_sqlite/tables" 2>&1)
HTTP_CODE=$(echo "$RESP" | tail -1)
BODY=$(echo "$RESP" | sed '$d')
assert_ok "GET /datasources/demo_sqlite/tables" "$HTTP_CODE" "$BODY"
assert_contains "表列表包含 sales" "$BODY" "sales"

echo ""
echo -e "  ${CYAN}📋 表结构:${NC}"
echo "$BODY" | python3 -c "
import sys, json
data = json.load(sys.stdin)
for t in data.get('tables', []):
    print(f\"     • {t['name']} ({t['columns']} 列)\")
" 2>/dev/null || echo "     (解析失败)"

# ── 5. 直接 SQL 查询 ────────────────────────────────────

section "5. 直接 SQL 查询"

RESP=$(curl -s -w "\n%{http_code}" -X POST "$BASE_URL/api/v1/datasources/demo_sqlite/query" \
    -H "Content-Type: application/json" \
    -d '{"sql": "SELECT * FROM sales LIMIT 5", "max_rows": 5}' 2>&1)
HTTP_CODE=$(echo "$RESP" | tail -1)
BODY=$(echo "$RESP" | sed '$d')
assert_ok "POST /query SELECT * FROM sales LIMIT 5" "$HTTP_CODE" "$BODY"
assert_contains "查询返回了数据行" "$BODY" '"row_count"'

echo ""
echo -e "  ${CYAN}📊 查询结果:${NC}"
echo "$BODY" | python3 -c "
import sys, json
data = json.load(sys.stdin)
cols = data.get('columns', [])
rows = data.get('rows', [])
print(f'     列: {cols}')
print(f'     行数: {data.get(\"row_count\", 0)}')
for i, row in enumerate(rows[:3]):
    print(f'     [{i}] {row}')
if len(rows) > 3:
    print(f'     ... 共 {len(rows)} 行')
" 2>/dev/null || echo "     (解析失败)"

# ── 6. 聚合 SQL 查询 ────────────────────────────────────

section "6. 聚合 SQL 查询"

RESP=$(curl -s -w "\n%{http_code}" -X POST "$BASE_URL/api/v1/datasources/demo_sqlite/query" \
    -H "Content-Type: application/json" \
    -d '{"sql": "SELECT product, SUM(quantity) as total_qty, ROUND(SUM(amount),2) as total_amount FROM sales GROUP BY product ORDER BY total_amount DESC LIMIT 5"}' 2>&1)
HTTP_CODE=$(echo "$RESP" | tail -1)
BODY=$(echo "$RESP" | sed '$d')
assert_ok "POST /query 产品销售额聚合" "$HTTP_CODE" "$BODY"

echo ""
echo -e "  ${CYAN}📊 销售额 TOP 5:${NC}"
echo "$BODY" | python3 -c "
import sys, json
data = json.load(sys.stdin)
for row in data.get('rows', []):
    print(f'     • {row[0]}: 数量={row[1]}, 金额={row[2]}')
" 2>/dev/null || echo "     (解析失败)"

# ── 7. 自然语言对话（核心场景） ──────────────────────────

section "7. 自然语言对话 → 数据查询（核心闭环）"

echo -e "  ${YELLOW}⏳ 发送: \"查询演示数据库中销售额最高的前5个产品\"${NC}"
echo -e "  ${YELLOW}   (等待 LLM 推理 + Agent 执行，可能需要 10-30 秒...)${NC}"

RESP=$(curl -s -w "\n%{http_code}" --max-time 120 -X POST "$BASE_URL/api/v1/chat" \
    -H "Content-Type: application/json" \
    -d '{"message": "查询演示数据库中销售额最高的前5个产品"}' 2>&1)
HTTP_CODE=$(echo "$RESP" | tail -1)
BODY=$(echo "$RESP" | sed '$d')
assert_ok "POST /chat 自然语言数据查询" "$HTTP_CODE" "$BODY"
assert_contains "回复中包含 response 字段" "$BODY" '"response"'

echo ""
echo -e "  ${CYAN}💬 Agent 回复:${NC}"
echo "$BODY" | python3 -c "
import sys, json
data = json.load(sys.stdin)
resp = data.get('response', '(空)')
intent = data.get('intent', '(未识别)')
steps = data.get('execution_steps', [])
charts = data.get('charts', [])
print(f'     意图: {intent}')
print(f'     执行步骤: {len(steps)} 步')
if steps:
    for s in steps:
        print(f'       → {s}')
print(f'     图表: {len(charts)} 个')
print(f'     回复:')
# 打印回复（截断到500字）
for line in resp[:500].split('\n'):
    print(f'     {line}')
if len(resp) > 500:
    print(f'     ... (共 {len(resp)} 字)')
" 2>/dev/null || echo "     (解析失败，原始响应:)"
[ $? -ne 0 ] && echo "$BODY" | head -c 500

# ── 8. 第二轮对话（验证会话记忆） ──────────────────────

section "8. 第二轮对话 — 验证会话上下文"

SESSION_ID=$(echo "$BODY" | python3 -c "import sys,json; print(json.load(sys.stdin).get('session_id',''))" 2>/dev/null)

if [ -n "$SESSION_ID" ]; then
    echo -e "  ${CYAN}📌 使用 session_id: $SESSION_ID${NC}"

    echo -e "  ${YELLOW}⏳ 发送: \"帮我画个柱状图\"${NC}"

    RESP2=$(curl -s -w "\n%{http_code}" --max-time 120 -X POST "$BASE_URL/api/v1/chat" \
        -H "Content-Type: application/json" \
        -d "{\"message\": \"帮我用柱状图展示一下\", \"session_id\": \"$SESSION_ID\"}" 2>&1)
    HTTP_CODE2=$(echo "$RESP2" | tail -1)
    BODY2=$(echo "$RESP2" | sed '$d')
    assert_ok "POST /chat 第二轮对话（同 session）" "$HTTP_CODE2" "$BODY2"

    echo ""
    echo -e "  ${CYAN}💬 第二轮回复:${NC}"
    echo "$BODY2" | python3 -c "
import sys, json
data = json.load(sys.stdin)
resp = data.get('response', '(空)')
charts = data.get('charts', [])
print(f'     图表: {len(charts)} 个')
if charts:
    for c in charts:
        print(f'       → 类型: {c.get(\"type\", \"?\")}')
print(f'     回复: {resp[:300]}')
" 2>/dev/null || echo "     (解析失败)"
else
    echo -e "  ${YELLOW}⚠️  跳过：未获取到 session_id${NC}"
fi

# ── 9. 会话历史 ─────────────────────────────────────────

section "9. 查看会话历史"

if [ -n "$SESSION_ID" ]; then
    RESP=$(curl -s -w "\n%{http_code}" "$BASE_URL/api/v1/chat/$SESSION_ID" 2>&1)
    HTTP_CODE=$(echo "$RESP" | tail -1)
    BODY=$(echo "$RESP" | sed '$d')
    assert_ok "GET /chat/$SESSION_ID 获取历史" "$HTTP_CODE" "$BODY"

    echo ""
    echo "$BODY" | python3 -c "
import sys, json
data = json.load(sys.stdin)
msgs = data.get('messages', [])
print(f'  📜 共 {len(msgs)} 条消息')
for m in msgs[-4:]:
    role = m.get('role', '?')
    content = m.get('content', '')[:100]
    print(f'     [{role}] {content}')
" 2>/dev/null || echo "     (解析失败)"
else
    echo -e "  ${YELLOW}⚠️  跳过：无 session_id${NC}"
fi

# ── 10. 会话列表 ────────────────────────────────────────

section "10. 会话列表"

RESP=$(curl -s -w "\n%{http_code}" "$BASE_URL/api/v1/chat/sessions?limit=5" 2>&1)
HTTP_CODE=$(echo "$RESP" | tail -1)
BODY=$(echo "$RESP" | sed '$d')
assert_ok "GET /chat/sessions" "$HTTP_CODE" "$BODY"

# ============================================================
# 汇总
# ============================================================

echo ""
echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${YELLOW}📊 测试汇总${NC}"
echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "  总计: $TOTAL"
echo -e "  ${GREEN}通过: $PASS${NC}"
echo -e "  ${RED}失败: $FAIL${NC}"

if [ "$FAIL" -eq 0 ]; then
    echo ""
    echo -e "  ${GREEN}🎉 全部通过！数据源对话场景闭环验证成功！${NC}"
else
    echo ""
    echo -e "  ${RED}⚠️  有 $FAIL 项未通过，请检查上面的错误信息。${NC}"
fi
echo ""
