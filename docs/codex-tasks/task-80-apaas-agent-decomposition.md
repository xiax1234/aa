# Task 80: 架构 — apaas_agent.py 巨型文件拆分

## 方向
代码架构 / 可维护性

## 优先级
P0

## 预估
1-2d

## 目标
将 2370 行的 `apaas_agent.py` 按职责拆分为多个子模块，降低认知负荷，便于独立测试和维护。

## 背景
`marsagent/agents/apaas_agent.py` 是整个项目最大的单文件（2370 行），包含：
- TODO 待办管理（查询、统计、分类）
- 数据查询（菜单匹配、行数据获取、分页）
- 流程操作（工作流触发、审批）
- aPaaS 系统认证与会话管理
- 图表生成逻辑
- 通过 `sys.path.insert` 引入 `apaas-data-query/scripts`，耦合度高

## 改动范围
- `marsagent/agents/apaas_agent.py` → 重构为入口
- `marsagent/agents/apaas/` （新建子包）
  - `__init__.py`
  - `todo_handler.py` — 待办查询与统计
  - `data_query_handler.py` — 菜单匹配与数据查询
  - `workflow_handler.py` — 流程操作
  - `auth.py` — 认证与会话管理
  - `chart_builder.py` — 图表生成逻辑
- `marsagent/agents/apaas_agent.py` — 保留为薄入口，委托给子模块

## 实现要点

### 1. 建立子包结构
```
marsagent/agents/apaas/
├── __init__.py          # 导出 APaaSAgent
├── todo_handler.py      # class TodoHandler
├── data_query_handler.py # class DataQueryHandler
├── workflow_handler.py  # class WorkflowHandler
├── auth.py              # aPaaS 认证、系统注册、会话
├── chart_builder.py     # aPaaS 特有的图表构建
└── constants.py         # 菜单类型、错误码等常量
```

### 2. 委托模式
```python
class APaaSAgent(BaseAgent):
    def __init__(self):
        super().__init__()
        self._todo = TodoHandler()
        self._query = DataQueryHandler()
        self._workflow = WorkflowHandler()

    async def _execute(self, task: AgentTask) -> AgentResult:
        intent = self._classify_intent(task)
        if intent == "todo":
            return await self._todo.handle(task)
        elif intent == "query":
            return await self._query.handle(task)
        elif intent == "workflow":
            return await self._workflow.handle(task)
```

### 3. 消除 sys.path hack
- 将 `apaas-data-query/scripts` 中实际使用的函数提取为 `marsagent/tools/apaas_sdk.py`
- 或将其打包为可 import 的 Python 包

### 4. 保持向后兼容
- `apaas_agent.py` 保留原位，重新导出 `APaaSAgent` 类
- `agent_registry.register` 装饰器位置不变
- 所有外部 import `from marsagent.agents.apaas_agent import ...` 保持可用

## 验收标准
- [ ] `apaas_agent.py` 缩减至 < 200 行（薄入口）
- [ ] 各子模块单独文件 < 600 行
- [ ] 无 `sys.path.insert` hack
- [ ] 所有现有测试通过
- [ ] 新增子模块的基本单元测试
- [ ] `import marsagent.main` 无错误
