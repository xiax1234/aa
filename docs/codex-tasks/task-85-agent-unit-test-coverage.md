# Task 85: 质量 — Agent 单元测试覆盖补充

## 方向
测试覆盖

## 优先级
P1

## 预估
1-2d

## 目标
为测试覆盖不足的 Agent（特别是 apaas_agent、browser_agent、data_clean_agent）补充单元测试，确保各 Agent 核心路径有独立测试。

## 背景
当前测试主要集中在 orchestrator（51KB）和 API（30KB）层，各 Agent 的独立单元测试稀缺：
- `apaas_agent.py`（2370 行）— 项目最大文件，无专门测试
- `browser_agent.py`（596 行）— 仅在 orchestrator 集成测试中间接覆盖
- `data_clean_agent.py`（19.2KB）— 复杂的数据清洗逻辑缺少测试
- `report_agent.py`（17.7KB）— PDF/HTML 生成无测试

## 改动范围
- `tests/test_apaas_agent.py`（新建）
- `tests/test_browser_agent.py`（新建或补充）
- `tests/test_data_clean_agent.py`（新建）
- `tests/test_report_agent.py`（新建）
- `tests/test_rag_agent.py`（新建）
- `tests/conftest.py`（补充 fixtures）

## 实现要点

### 1. 测试策略
每个 Agent 至少覆盖：
- **Happy path**: 正常输入 → 正确结果
- **Error path**: 异常输入 → 优雅失败（AgentResult.success=False）
- **Edge cases**: 空输入、超大输入、无效参数
- **Mock 外部依赖**: LLM 调用、数据库连接、HTTP 请求

### 2. apaas_agent 测试重点
```python
class TestAPaaSAgent:
    async def test_todo_query_happy_path(self):
        """待办查询 — 正常返回"""
    async def test_todo_query_no_system_configured(self):
        """无 aPaaS 系统配置时的错误处理"""
    async def test_data_query_menu_matching(self):
        """菜单语义匹配逻辑"""
    async def test_data_query_empty_result(self):
        """查询结果为空的处理"""
    async def test_workflow_trigger(self):
        """流程触发逻辑"""
```

### 3. Mock 策略
- LLM 调用 → 使用 `respx` 或直接 mock `get_llm()`
- 数据库查询 → 使用 `aiosqlite` 内存数据库或 mock
- HTTP 外部调用 → 使用 `respx` mock
- 文件系统 → 使用 `tmp_path` fixture

### 4. 覆盖率目标
| Agent | 当前覆盖率 | 目标覆盖率 |
|-------|-----------|-----------|
| apaas_agent | ~5% | >= 50% |
| browser_agent | ~10% | >= 40% |
| data_clean_agent | ~0% | >= 50% |
| report_agent | ~0% | >= 40% |
| rag_agent | ~15% | >= 50% |

## 验收标准
- [ ] 每个 Agent 至少 5 个独立测试用例
- [ ] 核心业务路径（happy path + error path）有覆盖
- [ ] 所有新测试可独立运行（不依赖外部服务）
- [ ] `pytest --cov=marsagent/agents` 覆盖率提升 >= 20%
- [ ] 新测试总体通过率 100%
