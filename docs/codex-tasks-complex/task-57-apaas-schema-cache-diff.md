# Task-57: aPaaS Schema 缓存与差异检测

## 目标

为 aPaaS 菜单与工具 schema 建立可版本化的缓存与差异检测，避免因 schema 变更导致误路由或参数失配，并为路由策略提供变更信号。

## 改动点

1. 建立 schema 缓存层，包含版本号/哈希、来源时间戳与命中率统计。
2. 刷新时执行结构化 diff（新增、删除、字段变更、约束变更），输出变更摘要。
3. 路由层感知 schema 变更：高风险变更触发保护策略（重询问或降级路由）。

## 涉及文件

- `marsagent/agents/apaas/schema_cache.py`
- `marsagent/routers/apaas.py`
- `marsagent/agents/apaas_agent.py`
- `marsagent/observability/events.py`
- `tests/test_apaas_schema_cache_diff.py`

## 验收标准

- 刷新 schema 时生成稳定的 `schema_version` 并记录 diff 摘要。
- 当 diff 涉及高风险字段变更时，路由执行触发保护策略。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_apaas_schema_cache_diff.py
```
