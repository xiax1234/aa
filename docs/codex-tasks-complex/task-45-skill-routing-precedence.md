# Task-45: Prompt / Skill / 能力路由优先级统一

## 背景

当前存在“上传 Skill 后反而路由错误”的问题，说明执行层对 Prompt、Skill、系统能力的优先关系不稳定。

## 目标

建立确定性优先级，避免 Skill 抢路由导致误执行。

## 优先级策略

1. 安全与写操作保护（最高）
2. 用户显式指令（本轮）
3. 绑定能力白名单约束
4. Skill 命中
5. 人设 Prompt 默认规则

## 改动点

1. 新增 `routing_policy.py`：统一路由打分与优先级
2. Skill 增加 `intent_scope` 与 `operation_mode`（read/write）约束
3. 对写操作 Skill 默认加二次确认门
4. 调试面板输出命中链路：
   - 为什么命中该 Skill
   - 为什么忽略其他候选

## 涉及文件

- `marsagent/core/planner.py`
- `marsagent/core/routing_policy.py`（新增）
- `marsagent/models/skill_models.py`
- `frontend/src/components/ExecutionStepsPanel.tsx`

## 验收标准

- “统计近三个月工单”不再误命中“新增记录”技能
- 有冲突 Skill 时结果稳定且可解释
- 写操作无确认不执行

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_planner_routing*.py tests/test_skill*.py
```

