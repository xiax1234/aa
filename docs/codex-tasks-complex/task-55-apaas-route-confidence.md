# Task-55: aPaaS 路由置信度与回退

## 目标

为 aPaaS 路由增加可量化的置信度评分，并在低置信度时触发安全回退，降低误路由与错误操作。

## 改动点

1. 为路由决策输出置信度与关键特征解释（命中源、候选差距、历史成功率）。
2. 增加低置信度阈值策略：自动回退到“询问澄清”或“保守默认路由”。
3. 记录路由结果与反馈，形成可持续优化的样本数据。

## 涉及文件

- `marsagent/routers/apaas.py`
- `marsagent/agents/apaas_agent.py`
- `marsagent/agents/apaas/route_scorer.py`
- `marsagent/routers/feedback.py`
- `tests/test_apaas_routing_confidence.py`

## 验收标准

- 每次路由输出包含 `confidence` 与 `fallback_reason`（如触发）。
- 低置信度时不会直接执行高风险动作，需用户确认或安全回退。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_apaas_routing_confidence.py
```
