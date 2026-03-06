# Task 21: Agent 执行超时分级

> 优先级: P1 | 类型: 可靠性 | 预计改动: 1 个文件

## 目标

根据 agent 类型设置差异化超时，快查询不让用户等太久，重分析不被误杀。Planner 的 step parameters 可覆盖默认值。

## 改动清单

### 修改 `marsagent/core/orchestrator.py` — `execute_node`

**1) 新增超时映射表**（在文件顶部常量区）：

```python
_AGENT_TIMEOUT: dict[str, int] = {
    "db_agent": 60,
    "apaas_agent": 90,
    "browser_agent": 120,
    "sandbox_agent": 90,
    "rag_agent": 30,
    "report_agent": 120,
    "data_clean_agent": 90,
    "file_agent": 60,
    "mcp_agent": 60,
    "openclaw_agent": 60,
    "notification_agent": 30,
    "lowcode_builder_agent": 30,
    "image_gen_agent": 90,
}
_DEFAULT_TIMEOUT = 60
```

**2) 在 `execute_node` 构建 AgentTask 时使用**：

找到构建 `AgentTask` 的位置，当前 timeout 写死 300：

```python
# 当前
task = AgentTask(..., timeout=300)
```

改为：

```python
# step parameters 可覆盖
step_timeout = step.parameters.get("timeout") if step.parameters else None
if step_timeout and isinstance(step_timeout, (int, float)) and 5 <= step_timeout <= 600:
    timeout = int(step_timeout)
else:
    timeout = _AGENT_TIMEOUT.get(agent_type, _DEFAULT_TIMEOUT)

task = AgentTask(..., timeout=timeout)
```

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

## 注意事项

- step parameters 中的 timeout 范围限制 5~600 秒，防止恶意值
- 不改变 `AgentTask` 模型定义，只改赋值逻辑
