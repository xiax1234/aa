# Task-70: 多智能体结果复核与纠错

## 目标

对关键答案增加自动复核，减少幻觉与错误结论。

## 改动点

1. 为关键工具结果引入轻量复核 Agent（仅摘要与一致性检查）。
2. 复核失败时返回“需确认”并给出替代方案。
3. 复核结果与置信度写入执行时间线。

## 涉及文件

- `marsagent/agents/composite_agent.py`
- `marsagent/agents/validator_agent.py`
- `marsagent/core/orchestrator.py`
- `tests/test_multi_agent_verification.py`

## 验收标准

- 高风险回答会触发复核流程。
- 复核失败会在 UI 提示。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_multi_agent_verification.py
```
