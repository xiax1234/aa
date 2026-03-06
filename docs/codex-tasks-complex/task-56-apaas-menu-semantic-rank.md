# Task-56: aPaaS 菜单语义匹配

## 目标

为 aPaaS 菜单选择建立语义检索与排序能力，基于任务意图、上下文与权限信息返回最合适的菜单入口，降低误选与跳转失败。

## 改动点

1. 构建菜单语义索引：菜单标题、描述、业务标签、常见意图模板的向量化与可解释特征。
2. 引入多信号排序：语义相似度 + 近期成功率 + 用户角色权限 + 置信度阈值与回退策略。
3. 输出可观测解释：返回命中菜单、候选列表、关键特征与置信度，支持后续评测与优化。

## 涉及文件

- `marsagent/agents/apaas/menu_ranker.py`
- `marsagent/agents/apaas/menu_index.py`
- `marsagent/routers/apaas.py`
- `marsagent/agents/apaas_agent.py`
- `marsagent/routers/feedback.py`
- `tests/test_apaas_menu_semantic_rank.py`

## 验收标准

- 同一意图在不同角色下返回可访问的菜单入口；无权限入口不得被选中。
- 低置信度时触发澄清或安全回退，且输出候选列表与解释信息。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_apaas_menu_semantic_rank.py
```
