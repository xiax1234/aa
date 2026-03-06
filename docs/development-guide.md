# MarsAgent 开发规范

> 版本: v1.0 | 最后更新: 2026-02-11

---

## 一、项目概述

MarsAgent 是一个企业级多智能体数据分析平台，通过 Agent-Main 编排调度多个专业子智能体，实现多数据源接入、智能分析、可视化输出和自动化报告。

---

## 二、技术栈规范

### 2.1 核心技术选型

| 分类 | 技术 | 版本要求 | 说明 |
|------|------|---------|------|
| 编程语言 | Python | >= 3.11 | 主力开发语言 |
| 编排框架 | LangGraph | latest | 智能体编排与状态管理 |
| LLM SDK | LangChain | latest | LLM 调用抽象层 |
| Web 框架 | FastAPI | latest | 后端 API 服务 |
| 前端框架 | Next.js + React | 15.x | Web UI |
| 数据库 ORM | SQLAlchemy | 2.x | 多数据源连接 |
| 浏览器自动化 | Playwright | latest | Browser Agent 核心 |
| 向量数据库 | ChromaDB / Milvus | latest | RAG 知识库 |
| 消息队列 | Redis | 7.x | 异步任务与缓存 |
| 容器化 | Docker + Compose | latest | 部署与沙箱隔离 |

### 2.2 MCP & A2A 协议

| 协议 | 用途 | 说明 |
|------|------|------|
| MCP (Model Context Protocol) | 工具调用 | 标准化 LLM 与外部工具/数据源的连接 |
| A2A (Agent-to-Agent) | 智能体通信 | 智能体间的协作、任务委派与结果回传 |

---

## 三、项目结构规范

完整工程目录与各子目录职责见 **[项目结构](项目结构.md)**，以下为精简示意。

```
MarsAgent/
├── .cursor/
│   └── rules/                    # Cursor AI 辅助规则
│       └── project-rules.mdc
├── docs/                         # 项目文档
│   ├── architecture.md           # 架构设计文档
│   ├── development-guide.md      # 开发规范（本文档）
│   └── task-plan.md              # 开发任务计划
├── marsagent/                    # 主代码包
│   ├── __init__.py
│   ├── main.py                   # 应用入口
│   ├── core/                     # 核心编排层
│   │   ├── __init__.py
│   │   ├── orchestrator.py       # Agent-Main 主控编排器
│   │   ├── planner.py            # 任务规划器
│   │   ├── state.py              # 全局状态管理
│   │   ├── memory.py             # 记忆管理（短期+长期）
│   │   └── registry.py           # 智能体注册中心
│   ├── agents/                   # 子智能体
│   │   ├── __init__.py
│   │   ├── base.py               # 基础智能体抽象类
│   │   ├── db_agent.py           # 数据库智能体
│   │   ├── browser_agent.py      # 浏览器操作智能体
│   │   ├── mcp_agent.py          # MCP 调用智能体
│   │   ├── rag_agent.py          # RAG 知识库智能体
│   │   ├── file_agent.py         # 文件处理智能体
│   │   ├── api_agent.py          # API 调用智能体
│   │   ├── sandbox_agent.py      # 代码沙箱智能体
│   │   ├── report_agent.py       # 报告生成智能体
│   │   ├── data_clean_agent.py   # 数据清洗智能体
│   │   └── notification_agent.py # 通知告警智能体
│   ├── tools/                    # 工具实现
│   │   ├── __init__.py
│   │   ├── db_tools.py           # 数据库工具
│   │   ├── browser_tools.py      # 浏览器工具
│   │   ├── file_tools.py         # 文件处理工具
│   │   ├── chart_tools.py        # 图表生成工具
│   │   ├── mcp_client.py         # MCP 客户端
│   │   └── notification_tools.py # 通知工具
│   ├── models/                   # 数据模型
│   │   ├── __init__.py
│   │   ├── schemas.py            # Pydantic 数据模型
│   │   ├── agent_models.py       # 智能体相关模型
│   │   └── task_models.py        # 任务相关模型
│   ├── config/                   # 配置管理
│   │   ├── __init__.py
│   │   ├── settings.py           # 全局配置
│   │   ├── llm_config.py         # LLM 配置
│   │   ├── datasource_config.py  # 数据源配置
│   │   └── vault.py              # 凭证管理
│   └── utils/                    # 通用工具
│       ├── __init__.py
│       ├── logger.py             # 统一日志
│       ├── exceptions.py         # 自定义异常
│       ├── validators.py         # 数据校验
│       └── helpers.py            # 辅助函数
├── frontend/                     # 前端 Web UI
│   ├── package.json
│   ├── src/
│   │   ├── app/                  # Next.js App Router
│   │   ├── components/           # UI 组件
│   │   │   ├── chat/             # 对话组件
│   │   │   ├── charts/           # 图表组件
│   │   │   ├── datasource/       # 数据源管理组件
│   │   │   └── report/           # 报告组件
│   │   ├── hooks/                # 自定义 Hooks
│   │   ├── lib/                  # 工具函数
│   │   └── styles/               # 样式
│   └── public/
├── tests/                        # 测试
│   ├── __init__.py
│   ├── unit/                     # 单元测试
│   │   ├── test_orchestrator.py
│   │   ├── test_agents/
│   │   └── test_tools/
│   ├── integration/              # 集成测试
│   │   ├── test_db_agent.py
│   │   ├── test_browser_agent.py
│   │   └── test_mcp_agent.py
│   └── e2e/                      # 端到端测试
├── docker/                       # Docker 配置
│   ├── Dockerfile.backend
│   ├── Dockerfile.frontend
│   ├── Dockerfile.sandbox        # 沙箱容器
│   └── docker-compose.yml
├── scripts/                      # 脚本工具
│   ├── init_db.py                # 数据库初始化
│   └── seed_knowledge.py         # 知识库初始数据
├── .env.example                  # 环境变量示例
├── .gitignore
├── pyproject.toml                # Python 项目配置
├── requirements.txt              # Python 依赖
└── README.md
```

---

## 四、编码规范

### 4.1 Python 编码规范

#### 基本规则
- 遵循 **PEP 8** 编码风格
- 使用 **Ruff** 作为 Linter 和 Formatter
- 行宽限制: **120** 字符
- 使用 **类型注解（Type Hints）** ——所有函数签名必须带类型
- 使用 **Pydantic v2** 定义数据模型
- 使用 **async/await** 异步编程模式

#### 命名规范

| 类型 | 规则 | 示例 |
|------|------|------|
| 模块/文件 | snake_case | `db_agent.py` |
| 类 | PascalCase | `DBAgent`, `BrowserAgent` |
| 函数/方法 | snake_case | `execute_query()` |
| 常量 | UPPER_SNAKE_CASE | `MAX_RETRY_COUNT` |
| 私有方法 | _前缀 | `_parse_result()` |
| 智能体类 | XxxAgent | `DBAgent`, `RAGAgent` |
| 工具函数 | 动词开头 | `fetch_data()`, `generate_chart()` |

#### 文档字符串（Docstring）

所有公共类和函数必须有 Google 风格的 docstring：

```python
class DBAgent(BaseAgent):
    """数据库智能体，负责多数据源的查询和分析。

    支持 MySQL、PostgreSQL、Oracle、SQL Server 等数据库，
    能够根据自然语言生成 SQL 并执行查询。

    Attributes:
        datasources: 已注册的数据源配置列表。
        max_query_timeout: 查询超时时间（秒）。
    """

    async def execute_query(
        self,
        datasource_id: str,
        query: str,
        params: dict[str, Any] | None = None,
    ) -> QueryResult:
        """执行 SQL 查询并返回结构化结果。

        Args:
            datasource_id: 数据源标识符。
            query: SQL 查询语句。
            params: 可选的查询参数。

        Returns:
            QueryResult: 包含列名、数据行和元信息的查询结果。

        Raises:
            DataSourceNotFoundError: 数据源未注册。
            QueryExecutionError: SQL 执行失败。
        """
```

### 4.2 智能体开发规范

#### 基础智能体接口

所有子智能体必须继承 `BaseAgent` 并实现以下接口：

```python
from abc import ABC, abstractmethod
from pydantic import BaseModel

class AgentCapability(BaseModel):
    """智能体能力描述，用于 Agent-Main 路由决策。"""
    name: str                     # 智能体名称
    description: str              # 能力描述（供 LLM 理解）
    input_types: list[str]        # 支持的输入类型
    output_types: list[str]       # 输出类型
    priority: int = 0             # 优先级（相同能力时的选择依据）

class AgentResult(BaseModel):
    """智能体执行结果的统一格式。"""
    success: bool
    data: Any | None = None       # 结构化数据
    summary: str | None = None    # 文字摘要
    charts: list[dict] | None = None  # 图表数据
    error: str | None = None
    metadata: dict = {}           # 元信息（耗时、数据源等）

class BaseAgent(ABC):
    """所有智能体的基类。"""

    @abstractmethod
    def get_capabilities(self) -> list[AgentCapability]:
        """声明该智能体的能力清单。"""
        ...

    @abstractmethod
    async def execute(self, task: AgentTask) -> AgentResult:
        """执行任务并返回结果。"""
        ...

    async def health_check(self) -> bool:
        """健康检查，默认返回 True。"""
        return True
```

#### 智能体注册机制

```python
# 智能体必须通过注册中心注册后才能被 Agent-Main 调度
from marsagent.core.registry import agent_registry

@agent_registry.register
class DBAgent(BaseAgent):
    ...
```

#### 智能体通信规范

- 智能体之间 **不能直接调用**，必须通过 Agent-Main 编排
- 使用统一的 `AgentTask` 输入和 `AgentResult` 输出
- 中间结果通过 `SharedMemory` 传递，避免大数据在智能体间直接传输
- 所有智能体操作必须是 **幂等的**（相同输入产出相同结果）

### 4.3 错误处理规范

```python
# 自定义异常层次结构
class MarsAgentError(Exception):
    """基础异常类"""

class AgentExecutionError(MarsAgentError):
    """智能体执行错误"""

class DataSourceError(MarsAgentError):
    """数据源相关错误"""

class CredentialError(MarsAgentError):
    """凭证相关错误"""

class TaskPlanningError(MarsAgentError):
    """任务规划错误"""
```

规则：
- 所有异常必须继承自 `MarsAgentError`
- 禁止裸 `except:` 捕获
- 智能体执行失败必须返回 `AgentResult(success=False, error=...)` 而非抛异常
- 关键操作必须有重试机制（使用 `tenacity` 库）
- 所有异常必须记录日志

### 4.4 日志规范

```python
import structlog

logger = structlog.get_logger(__name__)

# 日志必须包含上下文信息
logger.info(
    "agent_execution_started",
    agent_name="db_agent",
    task_id="task_123",
    datasource="mysql_prod",
)
```

- 使用 **structlog** 结构化日志
- 日志级别：DEBUG / INFO / WARNING / ERROR / CRITICAL
- 智能体执行的每个关键步骤都必须有日志
- 敏感信息（密码、Token）禁止出现在日志中

### 4.5 安全规范

| 规则 | 说明 |
|------|------|
| 凭证管理 | 所有密码/Token 通过 Vault 管理，禁止硬编码 |
| 环境变量 | 敏感配置使用 `.env`，禁止提交到 Git |
| SQL 注入 | 所有 SQL 必须使用参数化查询 |
| 数据脱敏 | 输出中的敏感字段（身份证、手机号等）自动脱敏 |
| 审计日志 | 所有数据访问操作记录完整审计日志 |
| 沙箱隔离 | 代码执行智能体运行在 Docker 沙箱中 |
| 最小权限 | 每个智能体只获取完成任务所需的最小权限 |

### 4.6 配置管理规范

```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    """全局配置，支持 .env 文件和环境变量。"""

    # 应用配置
    app_name: str = "MarsAgent"
    debug: bool = False

    # LLM 配置
    llm_provider: str = "openai"      # openai / anthropic / local
    llm_model: str = "gpt-4o"
    llm_temperature: float = 0.1
    llm_max_tokens: int = 4096

    # 数据库配置
    db_connections: dict = {}

    # Redis 配置
    redis_url: str = "redis://localhost:6379"

    # 安全配置
    vault_url: str = ""
    vault_token: str = ""

    model_config = {"env_prefix": "MARS_", "env_file": ".env"}
```

**规划器相关环境变量**（见 [系统功能说明 - 规划模式](系统功能说明.md#22-规划模式)）：

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `MARS_PLANNER_RULE_MODE` | `shortcut` | 规划模式：`shortcut` 为先规则/QueryFrame 再 LLM；`llm_first` 为跳过规则与 QueryFrame，全部由 LLM 选型。若需更强「智能感」可设为 `llm_first`，需权衡延迟与稳定性。 |

#### 口径守卫（查询语义偏移）

强约束口径词典用于避免「已开票」被误执行成「预计开票」等语义偏移。配置位于 `config_data/semantic_guard_terms.json`：

- **enabled**：是否启用口径守卫（默认 `true`）。
- **reject_on_drift**：发现规划与执行口径不一致时是否拒绝执行（默认 `false`，仅告警）。
- **terms**：词条列表。每项含 `label`、`aliases`（规划/用户表述）、`forbidden_in_execution`（执行层禁止出现的口径）、`description`。

规划/路由阶段会从步骤指令中识别命中的口径并注入到步骤参数；db_agent 执行前校验 SQL，apaas_agent 执行前校验指令，不一致时按配置告警或拒绝执行。详见 `marsagent/core/semantic_guard.py` 与 `marsagent/config/semantic_guard_store.py`。

---

## 五、API 规范

### 5.1 RESTful API 设计

```
# 对话接口
POST   /api/v1/chat                    # 发送用户消息
GET    /api/v1/chat/{session_id}       # 获取对话历史
DELETE /api/v1/chat/{session_id}       # 删除对话

# 数据源管理
GET    /api/v1/datasources             # 获取数据源列表
POST   /api/v1/datasources             # 添加数据源
PUT    /api/v1/datasources/{id}        # 更新数据源
DELETE /api/v1/datasources/{id}        # 删除数据源
POST   /api/v1/datasources/{id}/test   # 测试连接

# 知识库管理
GET    /api/v1/knowledge               # 获取知识库列表
POST   /api/v1/knowledge               # 创建知识库
POST   /api/v1/knowledge/{id}/upload   # 上传文档
DELETE /api/v1/knowledge/{id}          # 删除知识库

# 报告
GET    /api/v1/reports                  # 报告列表
GET    /api/v1/reports/{id}            # 获取报告详情
POST   /api/v1/reports/{id}/export     # 导出报告

# 系统管理
GET    /api/v1/agents                   # 获取智能体列表及状态
GET    /api/v1/agents/{name}/health     # 智能体健康检查
GET    /api/v1/system/health            # 系统健康检查
```

### 5.2 WebSocket 接口

```
# 实时对话流（流式输出）
WS /ws/v1/chat/{session_id}

# 消息格式
{
    "type": "user_message" | "agent_thinking" | "agent_result" | "chart_data" | "error",
    "agent": "db_agent",          // 当前执行的智能体
    "content": "...",             // 文本内容
    "data": {},                   // 结构化数据
    "progress": 0.6               // 执行进度 0~1
}
```

---

## 六、测试规范

### 6.1 测试分层

| 层级 | 目录 | 覆盖率要求 | 说明 |
|------|------|-----------|------|
| 单元测试 | `tests/unit/` | >= 80% | 工具函数、数据模型、纯逻辑 |
| 集成测试 | `tests/integration/` | >= 60% | 智能体与外部服务的交互 |
| E2E 测试 | `tests/e2e/` | 关键路径 | 完整用户场景 |

### 6.2 测试工具

- **pytest** + **pytest-asyncio**：测试框架
- **pytest-cov**：覆盖率统计
- **respx**：HTTP Mock
- **fakeredis**：Redis Mock
- **testcontainers**：数据库集成测试

### 6.3 测试命名规范

```python
# 文件命名: test_{模块名}.py
# 函数命名: test_{功能}_{场景}_{预期结果}

async def test_execute_query_valid_sql_returns_result():
    ...

async def test_execute_query_invalid_datasource_raises_error():
    ...
```

### 6.4 关键链路 Smoke 与发布门禁

- **Smoke 套件**：位于 `tests/smoke/`，覆盖核心能力端到端路径（对话入口→规划→单 agent 执行→结果返回；系统健康与能力发现；DB/MCP/aPaaS 能力路径）。用于 CI 与本地一键校验关键链路是否可用。
- **运行方式**：
  - 本地：`pytest tests/smoke -m smoke -v`
  - CI：Push/PR 时自动执行 `smoke` job，未通过则后续 `import-check`、`test` 不运行，合并被门禁。
- **如何添加新 Smoke**：
  1. 在 `tests/smoke/` 下新增或修改 `test_*.py`，用例使用 `@pytest.mark.smoke` 标记。
  2. 保持用例可无真实外部依赖运行（Mock LLM/DB/MCP/aPaaS 等），以便 CI 稳定通过。
  3. 运行 `pytest tests/smoke -m smoke -v` 确认通过后提 PR。
- **发布门禁规则**：新增或变更核心能力后，需通过 Smoke 套件或指定的回归用例后再合并/发布。详见 [Runbook：发布门禁](runbook/release-gate.md)。

### 6.5 回归用例库与看板

- **回归用例库**：`tests/regression_cases_50.json`，约 50 条典型场景，覆盖能力询问、澄清、DB/aPaaS/RAG/MCP/浏览器等路由与契约。
- **执行方式**：
  - 对真实后端：`./scripts/run_regression_50.sh`，报告与看板写入 `reports/regression/`（含 `regression-latest.md`）。
  - Pytest 契约（CI/本地，Mock）：`pytest tests/regression -m regression -v`，校验对话响应结构与 agent_results 契约；全量 `pytest tests` 已包含。
- **看板**：最近一次指标见 `reports/regression/regression-latest.md`；历史趋势运行 `python scripts/analyze_regression_trend.py` 后查看 `regression-trend-latest.md`。
- **与门禁关系**：Smoke 为回归子集；发布前可引用回归通过率或用例库执行结果。详见 [Runbook：回归用例库与看板](runbook/regression-dashboard.md)。

---

## 七、Git 规范

### 7.1 分支策略

```
main              # 生产分支，保护分支
├── develop       # 开发主分支
│   ├── feature/db-agent          # 功能分支
│   ├── feature/browser-agent
│   ├── feature/agent-main
│   └── ...
├── hotfix/xxx    # 紧急修复
└── release/x.x   # 发布分支
```

### 7.2 Commit 规范

采用 **Conventional Commits** 格式：

```
<type>(<scope>): <description>

[optional body]
[optional footer]
```

| Type | 说明 |
|------|------|
| feat | 新功能 |
| fix | Bug 修复 |
| refactor | 重构（不改变功能） |
| docs | 文档变更 |
| test | 测试相关 |
| chore | 构建/工具变更 |
| perf | 性能优化 |

示例：
```
feat(db-agent): 支持 Oracle 数据源连接
fix(browser-agent): 修复登录超时未重试的问题
docs(architecture): 更新智能体通信流程图
```

---

## 八、部署规范

### 8.1 环境划分

| 环境 | 用途 | LLM |
|------|------|-----|
| local | 本地开发 | Mock / 本地模型 |
| dev | 开发联调 | 低成本模型 |
| staging | 预发布 | 生产同配置 |
| production | 生产环境 | 生产模型 |

### 8.2 Docker Compose 服务

```yaml
services:
  backend:       # FastAPI 后端
  frontend:      # Next.js 前端
  redis:         # 缓存 + 消息队列
  chromadb:      # 向量数据库
  sandbox:       # 代码执行沙箱
  playwright:    # 浏览器自动化服务
```

---

## 九、Code Review 规范

每次 PR 必须检查：

- [ ] 类型注解完整
- [ ] 有对应的单元测试
- [ ] 无硬编码的敏感信息
- [ ] 异常处理完善
- [ ] 日志记录充分
- [ ] 文档字符串完整
- [ ] 无性能问题（如 N+1 查询）
- [ ] 智能体输入输出符合统一格式
