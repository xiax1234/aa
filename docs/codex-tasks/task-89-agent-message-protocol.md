# Task 89: 架构 — Agent 间类型安全消息协议

## 方向
架构改进 / 可靠性

## 优先级
P2

## 预估
1d

## 目标
为 Agent 间数据传递建立类型安全的消息协议，替代当前基于字符串 `result_key` 和 `dict` 的松散传递方式。

## 背景
当前 Agent 间数据传递存在问题：
- `memory.py` 的共享内存使用 `dict[str, Any]`，无类型约束
- `result_key` 是硬编码字符串（如 `"step1_result"`），拼写错误不会被发现
- Agent 输出的 `data` 字段结构不统一（有的是 dict、有的是 list、有的是 str）
- 下游 Agent 需要猜测上游输出结构，容易出错

## 改动范围
- `marsagent/models/agent_messages.py`（新建）— 类型安全消息定义
- `marsagent/core/memory.py` — 增加类型化共享内存接口
- `marsagent/core/state.py` — State 中增加类型化 result 存储
- `marsagent/agents/base.py` — 输出契约声明

## 实现要点

### 1. 类型化消息定义
```python
from pydantic import BaseModel

class QueryResultPayload(BaseModel):
    """数据库查询结果"""
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    sql: str | None = None
    datasource: str | None = None

class ChartPayload(BaseModel):
    """图表数据"""
    chart_type: str  # bar, line, pie, table
    image_path: str | None = None
    image_base64: str | None = None

class DocumentPayload(BaseModel):
    """RAG 检索结果"""
    chunks: list[dict[str, Any]]
    sources: list[str]
    relevance_scores: list[float]

class AgentMessage(BaseModel):
    """Agent 间传递的类型化消息"""
    source_agent: str
    target_agent: str | None = None  # None = 广播
    payload_type: str  # 用于动态反序列化
    payload: QueryResultPayload | ChartPayload | DocumentPayload | dict
    metadata: dict[str, Any] = {}
```

### 2. 类型化共享内存
```python
class TypedMemory:
    def put(self, key: str, message: AgentMessage) -> None: ...
    def get(self, key: str, payload_type: type[T]) -> T | None: ...
    def get_all_by_source(self, agent_name: str) -> list[AgentMessage]: ...
```

### 3. Agent 输出契约
```python
class BaseAgent(ABC):
    # 声明此 Agent 输出的 payload 类型
    output_schema: type[BaseModel] | None = None
```

### 4. 向后兼容
- 现有的 `result_key` + `dict` 模式继续可用
- 新模式为 opt-in，逐步迁移
- `AgentMessage.payload` 支持 `dict` 作为 fallback

## 验收标准
- [ ] `AgentMessage` 和各 Payload 类型定义完成
- [ ] `TypedMemory` 接口实现并有单元测试
- [ ] 至少 2 个 Agent（如 db_agent → sandbox_agent）使用类型化传递
- [ ] 类型不匹配时有明确错误信息
- [ ] 向后兼容，不影响现有 Agent
