# 智能体矩阵设计说明

## 1. 实例命名与标记

每个类型维护 1 个“标准实例”，使用固定名称并附带自动维护标记：

- 描述字段包含 `AUTO_MATRIX::<agent_type>`

用途：

1. 便于脚本幂等更新（重复执行不重复创建）。
2. 便于 UI/API 自动化快速定位目标实例。

## 2. 默认配置策略

所有实例统一包含：

1. 人设 (`persona`)
2. 系统提示词 (`system_prompt`)
3. 开场白 (`opening_message`)
4. 开场问题 (`opening_questions`)

按类型自动绑定能力：

1. `db_agent` -> 首个数据源
2. `apaas_agent` -> 首个 aPaaS 系统
3. `mcp_agent` -> 首个 MCP 服务
4. `browser_agent` -> 首个老系统
5. `rag_agent` -> `aPaaS` 知识库（不存在则首个）

## 3. 自动化测试分层

### 3.1 API 层（硬校验）

1. 11 类型实例均存在
2. 实例均 `enabled/published`
3. `/api/v1/agents/{type}/health` 成功

### 3.2 API 层（对话烟测）

对可快速返回的类型进行 chat probe，输出警告不阻塞硬校验结果。

### 3.3 pytest 层（执行入口覆盖）

新增 `tests/test_agent_type_coverage.py`，对 11 类型执行入口做可重复、可离线验证：

1. 能执行
2. 返回结果结构正确
3. 异常路径可控

### 3.4 UI 层（自检）

Playwright 自动化验证：

1. “我的智能体”页可见 11 个标准实例
2. 每个实例可进入 `chat?instance_id=...`
3. 核心 3 类执行 UI 对话烟测并截图留存

## 4. 产物目录

统一输出到 `reports/agent-matrix`：

1. `bootstrap-*.json`
2. `api-suite-*.json`
3. `ui-suite-*.json`
4. `ui-shots-*/`（截图）
