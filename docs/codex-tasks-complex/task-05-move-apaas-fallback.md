# Task 05: aPaaS 降级逻辑从 orchestrator 移出

> 风险: 中 | 预估: 30min | 纯重构
> 注意: 如果 Task 02 已经完成了 `core/apaas_fallback.py` 的提取，本任务可跳过

## 目标

确认 `_detect_todo_navigate_to` 和 `_build_apaas_todo_browser_fallback_plan` 已从 `orchestrator.py` 移到独立文件。如果 Task 02 中已包含此步骤，本任务仅做验证。

## 背景

这两个函数是 aPaaS 待办场景的特有业务逻辑，不应放在通用编排器中。Task 02 的方案已将它们移到 `core/apaas_fallback.py`。

## 验证清单

```bash
cd "/Users/mars/Vibe Coding/Cursor/MarsAgent"

# 确认文件存在
test -f marsagent/core/apaas_fallback.py && echo "exists" || echo "MISSING"

# 确认 orchestrator.py 中不再有这两个函数的定义
grep -n "_detect_todo_navigate_to\|_build_apaas_todo_browser_fallback_plan" marsagent/core/orchestrator.py

# 应该只看到 import 行，不应看到 def 行

# 确认 import 正确
python3 -c "from marsagent.core.apaas_fallback import _build_apaas_todo_browser_fallback_plan; print('ok')"

# 全量测试
python -m pytest tests/ -x -q
```

## 如果 Task 02 未包含此步骤

按 Task 02 中 `core/apaas_fallback.py` 的方案执行：

1. 创建 `marsagent/core/apaas_fallback.py`
2. 移入 `_detect_todo_navigate_to` (L121-133) 和 `_build_apaas_todo_browser_fallback_plan` (L134-183)
3. orchestrator.py 中改为 `from marsagent.core.apaas_fallback import _build_apaas_todo_browser_fallback_plan`
4. 删除 orchestrator.py 中的原定义

## git commit

`refactor: move apaas todo fallback logic out of orchestrator`
