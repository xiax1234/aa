# Task-54: aPaaS Skill 执行策略（读写分离 + 确认门）

## 目标

将 aPaaS Skill 执行策略标准化，避免“统计/查询”误命中“新增记录”。

## 策略

优先级：
1. 用户显式意图（查询/新增/更新/删除）
2. 绑定菜单与权限约束
3. Skill intent_scope 命中
4. 人设 prompt 兜底

## 改动点

- Skill 模型新增字段：
  - `intent_scope`（query/create/update/delete/mixed）
  - `requires_confirmation`（bool）
- 读写隔离：
  - query 请求禁止落到 create/update/delete skill
- 写操作确认门：
  - 必须结构化确认后执行

## 涉及文件

- `marsagent/core/routing_policy.py`
- `marsagent/agents/apaas/agent.py`
- `marsagent/models/skill_models.py`
- `frontend/src/components/SkillConfigPanel.tsx`

## 验收

- “近三个月工单统计”只命中 query skill
- 所有写操作都经过确认卡片
