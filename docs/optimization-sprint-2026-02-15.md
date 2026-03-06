# MarsAgent 5小时优化冲刺（2026-02-15）

## 目标
- 降低误路由与“无意义追问”。
- 保持查询准确性（先选对源，再执行）。
- 提升 aPaaS 菜单接入的可用范围（含待办类菜单）。

## 本轮范围
1. QueryFrame 轻量路由
- 高置信直接路由，不走额外确认。
- 低置信仅进行一次关键澄清（来源确认）。
- 对执行步骤增加“来源约束”提示，减少跑偏。

2. aPaaS 待办能力基础打通（v1）
- 白名单默认可包含 TODO/TO_CHECK/MY_SUBMIT/MY_PARTICIPATE/TODO_MANAGE。
- `apaas_agent` 增加待办菜单分支，尝试 TODO 专用接口查询（自动探测端点）。
- 待办菜单不再要求 `formId`。

3. Excel 导入修复
- 兼容数据源类型判断（enum/string），避免 MySQL 误判。

## 验收标准
- DB/aPaaS/Excel/RAG 四类问题可稳定命中正确来源。
- 模糊问题只问一次来源确认。
- 测试通过，无关键回归。

## 已完成
- 新增 `core/query_frame.py`（轻量意图-来源框架）。
- `core/planner.py` 接入 QueryFrame 路由。
- `main.py` 修复 Excel 导入目标类型判断。
- `main.py` 白名单默认选择逻辑支持待办类菜单。
- `apaas_agent.py` 新增 TODO 菜单查询分支。
- `apaas-data-query/scripts/query_apaas.py` 新增 `query_todo_data()`（多候选接口探测）。

## 测试结果
- 本轮回归：`87 passed`。
- 覆盖：`query_frame / orchestrator / api / auto_onboarding`。

## 风险与后续
1. 待办接口存在租户差异
- 当前采用候选接口探测；若目标租户接口命名不同，仍可能失败。
- 下一步：接入真实租户抓包确认 1~2 个稳定 endpoint 并固化。

2. 待办字段口径未完全统一
- 当前做了通用字段转换；后续应补“标准字段映射”（标题/状态/处理人/时间/链接）。

3. 规则治理
- 继续保持 Agent-Main 规则可视化配置，并增加版本快照与回滚入口。

## 下一步建议（按优先级）
1. 真实环境验证待办查询（3个问题样例）。
2. 补待办专项回归用例（成功/无权限/接口不可用降级）。
3. 增加结果自检器（来源一致性+关键字段覆盖率）。
