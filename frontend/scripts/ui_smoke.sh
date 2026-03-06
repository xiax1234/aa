#!/usr/bin/env bash
set -euo pipefail

MODE="${1:-all}"
FRONTEND_URL="${FRONTEND_URL:-http://localhost:3000}"
BACKEND_URL="${BACKEND_URL:-http://127.0.0.1:8000}"
MARS_USERNAME="${MARS_USERNAME:-admin}"
MARS_PASSWORD="${MARS_PASSWORD:-admin123}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${ROOT_DIR}"

info() {
  printf '[ui-smoke] %s\n' "$1"
}

fail() {
  printf '[ui-smoke] FAIL: %s\n' "$1" >&2
  exit 1
}

assert_source_contains() {
  local file="$1"
  local pattern="$2"
  local hint="$3"
  if ! rg -q --fixed-strings "$pattern" "$file"; then
    fail "${hint} (${file})"
  fi
  info "PASS source: ${hint}"
}

check_json() {
  local payload="$1"
  node -e 'JSON.parse(process.argv[1]);' "$payload" >/dev/null 2>&1 || fail "返回内容不是合法 JSON"
}

run_static_guards() {
  info "Running static UI guards"
  assert_source_contains "src/components/Sidebar.tsx" "data-testid=\"global-sidebar-toggle\"" "移动端全局菜单按钮存在"
  assert_source_contains "src/components/Sidebar.tsx" "lg:hidden fixed top-3 left-3" "移动端侧栏悬浮入口存在"
  assert_source_contains "src/components/Sidebar.tsx" "translate-x-0" "侧栏抽屉动画状态存在"
  assert_source_contains "src/app/chat/page.tsx" "sessionPanelOpen" "聊天页会话抽屉状态存在"
  assert_source_contains "src/app/chat/page.tsx" "md:hidden fixed inset-0" "聊天页移动端遮罩存在"
  assert_source_contains "src/lib/api.ts" "getApiBase" "API 基址解析函数存在"
  assert_source_contains "src/lib/api.ts" "hostname === \"localhost\" || hostname === \"127.0.0.1\"" "API 基址会跟随 localhost/127.0.0.1"
  assert_source_contains "src/components/AgentConfigForm.tsx" "绑定老系统（不选则无此能力）" "智能体配置页包含老系统绑定区"
  assert_source_contains "src/components/AgentConfigForm.tsx" "toggleBound(\"bound_browser\"" "老系统绑定区会写入 bound_browser"
  assert_source_contains "src/app/page.tsx" "查看该类型实例" "工作台卡片支持跳转该类型实例列表"
  assert_source_contains "src/app/my-agents/page.tsx" "当前仅显示类型：" "智能体中心支持按类型筛选提示"
  assert_source_contains "src/app/chat/page.tsx" "chat-no-published-cta" "智能对话页包含无已发布实例引导卡片"
  assert_source_contains "src/app/chat/page.tsx" "listAgentInstances(\"published\")" "欢迎提问支持从已发布实例动态读取"
  assert_source_contains "src/app/chat/page.tsx" "opening_questions" "欢迎提问优先使用实例配置的开场问题"
}

require_live_service() {
  local name="$1"
  local url="$2"
  if ! curl -fsS -m 8 "$url" >/dev/null; then
    fail "${name} 不可访问：${url}"
  fi
}

get_token() {
  local response
  response="$(curl -fsS -m 10 -X POST "${BACKEND_URL}/api/v1/auth/login" \
    -H "Content-Type: application/json" \
    -d "{\"username\":\"${MARS_USERNAME}\",\"password\":\"${MARS_PASSWORD}\"}")" || fail "登录接口不可用"
  check_json "$response"
  node -e '
const data = JSON.parse(process.argv[1]);
if (!data.access_token) process.exit(1);
process.stdout.write(data.access_token);
' "$response" || fail "登录响应中无 access_token"
}

assert_api_ok() {
  local token="$1"
  local path="$2"
  local payload
  payload="$(curl -fsS -m 10 "${BACKEND_URL}${path}" -H "Authorization: Bearer ${token}")" || fail "接口失败：${path}"
  check_json "$payload"
  info "PASS api: ${path}"
}

assert_page_ok() {
  local path="$1"
  local marker="$2"
  local html
  html="$(curl -fsS -m 10 "${FRONTEND_URL}${path}")" || fail "页面失败：${path}"
  if ! printf '%s' "$html" | rg -q "$marker"; then
    fail "页面未命中标记：${path} (marker=${marker})"
  fi
  info "PASS page: ${path}"
}

run_runtime_smoke() {
  info "Running runtime smoke checks"
  require_live_service "Frontend" "${FRONTEND_URL}/login"
  require_live_service "Backend" "${BACKEND_URL}/api/v1/system/health"

  local token
  token="$(get_token)"

  assert_api_ok "$token" "/api/v1/system/health"
  assert_api_ok "$token" "/api/v1/datasources"
  assert_api_ok "$token" "/api/v1/mcp-services"
  assert_api_ok "$token" "/api/v1/knowledge"
  assert_api_ok "$token" "/api/v1/agent-instances?scope=my"

  # Browser systems should not leak plaintext passwords
  local bs
  bs="$(curl -fsS -m 10 "${BACKEND_URL}/api/v1/browser-systems" -H "Authorization: Bearer ${token}")" || fail "接口失败：/api/v1/browser-systems"
  check_json "$bs"
  node -e '
const data = JSON.parse(process.argv[1]);
for (const s of (data.systems || [])) {
  if (typeof s.password === "string" && s.password.length > 0) process.exit(2);
  if (!("has_password" in s)) process.exit(3);
}
' "$bs" || fail "browser-systems 返回了密码明文或缺少 has_password"
  info "PASS api: /api/v1/browser-systems (no plaintext password)"

  assert_page_ok "/login" "MarsAgent"
  assert_page_ok "/" "MarsAgent"
  assert_page_ok "/chat" "MarsAgent"
  assert_page_ok "/config" "MarsAgent"
  assert_page_ok "/my-agents" "MarsAgent"
}

case "$MODE" in
  --static-only)
    run_static_guards
    ;;
  --runtime-only)
    run_runtime_smoke
    ;;
  all|"")
    run_static_guards
    run_runtime_smoke
    ;;
  *)
    fail "未知参数：${MODE}（支持: --static-only | --runtime-only）"
    ;;
esac

info "All checks passed"
