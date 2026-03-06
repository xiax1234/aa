# Task-44: aPaaS 菜单命中与表单解析准确化

## 背景

用户反馈“打开了错误表单”“未命中目标菜单”“商机管理识别不稳定”。

## 目标

让 aPaaS 查询助手在菜单路由、表单定位、查询前验证上更稳定。

## 改动点

1. 菜单选择策略升级：
   - 系统绑定菜单 + 关键词相似度 + 历史上下文联合打分
2. 增加 `preflight_check`：
   - 执行前先校验目标菜单是否在绑定范围
3. 表单打开约束：
   - 优先打开“查询/列表页”
   - 仅在用户明确“新建/录入”时打开新增表单
4. 对 GROUP/MENU 混合场景增加解析器：
   - 防止命中上级分组而漏掉叶子菜单

## 涉及文件

- `marsagent/agents/apaas/agent.py`
- `marsagent/agents/apaas/menu_matcher.py`（新增）
- `marsagent/agents/apaas/api_client.py`
- `tests/test_apaas_menu_matcher.py`（新增）

## 验收标准

- “查客户是否存在，不存在再搜索公开信息并打开录入页”场景：先查再开页
- “商机管理”在绑定系统可稳定命中，不误跳其他菜单
- 错误菜单率下降（以回归集为准）

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_apaas*.py
```

