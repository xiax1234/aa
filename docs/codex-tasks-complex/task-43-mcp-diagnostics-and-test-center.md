# Task-43: MCP 诊断与测试中心

## 背景

当前 MCP “测试”按钮只能返回简单失败信息，无法快速判断是：
- 鉴权失败
- 配额/权限失败
- URL 配置错误
- SSE 连接失败
- 工具调用参数不合法

## 目标

构建统一的 MCP 测试与诊断中心，输出可执行修复建议。

## 改动点

1. 后端新增统一诊断模型：
   - `status` / `error_code` / `stage` / `message` / `suggestion` / `raw`
2. MCP 测试流程拆阶段：
   - connect -> discover_tools -> invoke_smoke
3. 针对 Google / DingTalk 适配明确错误码映射：
   - Google 403(Custom Search API 未启用)
   - DingTalk TaskGroup 异常展开子错误
4. 前端 MCP 管理页展示“诊断卡片”：
   - 失败阶段
   - 修复建议
   - 一键复制调试信息

## 涉及文件

- `marsagent/routers/mcp.py`
- `marsagent/services/mcp_service.py`
- `marsagent/models/mcp_models.py`
- `frontend/src/lib/api.ts`
- `frontend/src/components/MCPManager.tsx`

## 验收标准

- Google 403 场景可明确提示“该 GCP Project 未启用 Custom Search JSON API”
- DingTalk 异常可展示根因子错误，不再只显示 `TaskGroup`
- 前端测试结果可直接看到修复建议

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_mcp*.py
```

