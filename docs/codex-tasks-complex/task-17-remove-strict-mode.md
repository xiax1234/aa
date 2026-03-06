# Task 17: Planner 删除 strict 模式，QueryFrame 降级为 LLM 辅助信号

> 优先级: P1 | 类型: 架构优化 | 预计改动: 1 个文件

## 目标

删除 `plan_task` 中 `strict` 模式的 QueryFrame 优先分支，QueryFrame 结果改为传入 LLM selection 的 context 作为辅助参考，不再独立决策路由。

## 问题现状

`_planner_rule_mode()` 支持 strict/shortcut/llm_first 三种模式。strict 模式下 QueryFrame 的正则匹配优先于 LLM 选择，但 QueryFrame 是纯关键词/正则，误判率高（如"查一下合同"被 QueryFrame 路由到 db_agent，但实际应该去 apaas_agent）。生产环境已经用 shortcut 模式，strict 是死代码。

## 改动清单

### 修改 `marsagent/core/planner.py`

**1) 删除 strict 模式分支**

找到 `plan_task` 中类似以下结构的代码：

```python
if rule_mode == "strict":
    qf = build_query_frame(user_message, ...)
    if qf.confidence >= some_threshold:
        return _build_queryframe_plan(qf, ...)
```

删除整个 `if rule_mode == "strict"` 分支。

**2) 修改 `_planner_rule_mode` 函数**

```python
# 当前
def _planner_rule_mode() -> str:
    return os.getenv("MARS_PLANNER_RULE_MODE", "shortcut")

# 改为：只保留 shortcut 和 llm_first
def _planner_rule_mode() -> str:
    mode = os.getenv("MARS_PLANNER_RULE_MODE", "shortcut")
    if mode not in ("shortcut", "llm_first"):
        mode = "shortcut"
    return mode
```

**3) 将 QueryFrame 结果注入 LLM selection 的 context**

在 `_select_agent_with_llm` 调用之前，如果 QueryFrame 有结果（confidence > 0），把它作为辅助信息传入：

```python
# 在调用 _select_agent_with_llm 之前
qf = build_query_frame(user_message, ...)
qf_hint = ""
if qf and qf.confidence > 0.3:
    qf_hint = (
        f"\n[规则预判参考] 规则引擎认为数据源={qf.source}, "
        f"置信度={qf.confidence:.0%}, 理由={qf.rationale}"
    )
    if qf.datasource_hint:
        qf_hint += f", 数据源提示={qf.datasource_hint}"
    if qf.table_hint:
        qf_hint += f", 表提示={qf.table_hint}"
    if qf.menu_hint:
        qf_hint += f", 菜单提示={qf.menu_hint}"
```

然后把 `qf_hint` 追加到传给 LLM 的 context 字符串中。LLM 可以参考也可以忽略。

**4) 删除 `_build_queryframe_plan` 中的独立路由逻辑（如果只在 strict 模式中使用）**

如果 `_build_queryframe_plan` 只在 strict 分支中被调用，可以删除整个函数。如果在 shortcut 模式中也有使用（作为 fallback），则保留。

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

额外验证：
```bash
# 确认 strict 模式不再生效
MARS_PLANNER_RULE_MODE=strict python3 -c "
from marsagent.core.planner import _planner_rule_mode
assert _planner_rule_mode() == 'shortcut', 'strict should fallback to shortcut'
print('OK: strict mode correctly removed')
"
```

## 注意事项

- 不删除 `build_query_frame` 函数本身，它仍然作为辅助信号使用
- 不删除 shortcut 模式中的规则路由（`_build_rule_driven_plan`），那是高置信度的快捷通道
- 环境变量 `MARS_PLANNER_RULE_MODE=strict` 自动降级为 shortcut
- 如果有测试依赖 strict 模式，需要同步修改
