# MarsAgent 方案：综合型智能体 + 能力绑定约束

> 背景：当前每个 agent 实例是单类型（db_agent / apaas_agent / rag_agent 等），但 UI 允许用户给任意类型绑定知识库、数据源等各种能力。执行层面单类型 agent 只干自己那一件事，导致用户配了知识库但 agent 根本不会去查——体验上是在误导用户。

---

## 一、短期方案：按 agent_type 限制可绑定的能力项

### 1.1 目标

- 前端配置页根据 `agent_type` 动态显示/隐藏绑定项，不让用户配置该类型 agent 无法使用的能力
- 后端创建/更新实例时做校验，拒绝不合法的绑定

### 1.2 能力白名单定义

在 `marsagent/config/agent_instance_store.py` 中新增常量：

```python
# 每种 agent_type 允许绑定的能力项白名单
# key = config 中的字段名, 如 "bound_datasources", "bound_knowledge" 等
AGENT_TYPE_ALLOWED_BINDINGS: dict[str, set[str]] = {
    "db_agent":              {"bound_datasources"},
    "apaas_agent":           {"bound_apaas", "bound_apaas_menus"},
    "rag_agent":             {"bound_knowledge"},
    "browser_agent":         {"bound_browser"},
    "mcp_agent":             {"bound_mcp"},
    "openclaw_agent":        {"bound_openclaw"},
    "file_agent":            set(),                    # 无需绑定外部能力
    "sandbox_agent":         set(),                    # 使用上下文数据，无需绑定
    "report_agent":          {"bound_datasources"},    # 报表需要数据源
    "data_clean_agent":      {"bound_datasources"},
    "notification_agent":    set(),
    "lowcode_builder_agent": set(),
    "image_gen_agent":       set(),
    "video_gen_agent":       set(),
    "api_agent":             set(),
    # 新增的综合型（Phase 2）
    "composite_agent":       {"bound_datasources", "bound_apaas", "bound_apaas_menus",
                              "bound_knowledge", "bound_browser", "bound_mcp", "bound_openclaw"},
}

# 所有绑定字段名
ALL_BINDING_FIELDS = {
    "bound_datasources", "bound_apaas", "bound_apaas_menus",
    "bound_knowledge", "bound_browser", "bound_mcp", "bound_openclaw",
}
```

### 1.3 后端校验逻辑

修改 `AgentInstanceStore.create()` 和 `AgentInstanceStore.update()` 方法：

```python
def _validate_bindings(agent_type: str, config: dict[str, Any]) -> None:
    """校验 config 中的绑定项是否在该 agent_type 的白名单内。"""
    allowed = AGENT_TYPE_ALLOWED_BINDINGS.get(agent_type, set())
    for field in ALL_BINDING_FIELDS:
        value = config.get(field)
        if value and field not in allowed:
            raise ValueError(
                f"智能体类型 {agent_type} 不支持绑定 {field}，"
                f"允许的绑定项: {', '.join(sorted(allowed)) or '无'}"
            )
```

在 `create()` 和 `update()` 中，合并 config 后、写入前调用 `_validate_bindings(agent_type, cfg)`。

### 1.4 前端 API 新增：获取允许绑定项

在 `marsagent/routers/agents.py` 新增接口：

```python
@router.get("/api/v1/agent-types/{agent_type}/allowed-bindings")
async def get_allowed_bindings(agent_type: str):
    """返回该 agent_type 允许绑定的能力字段列表，前端据此动态渲染配置表单。"""
    from marsagent.config.agent_instance_store import AGENT_TYPE_ALLOWED_BINDINGS
    allowed = AGENT_TYPE_ALLOWED_BINDINGS.get(agent_type)
    if allowed is None:
        raise HTTPException(status_code=404, detail=f"未知的 agent_type: {agent_type}")
    return {
        "agent_type": agent_type,
        "allowed_bindings": sorted(allowed),
        "supports_composite": agent_type == "composite_agent",
    }
```

### 1.5 涉及文件清单

| 文件 | 改动 |
|------|------|
| `marsagent/config/agent_instance_store.py` | 新增 `AGENT_TYPE_ALLOWED_BINDINGS`、`ALL_BINDING_FIELDS`、`_validate_bindings()`；在 `create()` 和 `update()` 中调用校验 |
| `marsagent/routers/agents.py` | 新增 `GET /api/v1/agent-types/{agent_type}/allowed-bindings` |
| 前端配置页 | 根据 `/allowed-bindings` 接口动态显示/隐藏绑定区块 |

---

## 二、中期方案：综合型智能体 (composite_agent)

### 2.1 目标

新增 `composite_agent` 类型，支持接入多种能力（数据源、aPaaS、知识库、浏览器、MCP 等），内部由 LLM + Tool-Use 动态决定调用哪个能力。

### 2.2 架构设计

```
用户提问
  │
  ▼
composite_agent._execute(task)
  │
  ├─ 1. 构建 system prompt（含所有已绑定能力的描述）
  ├─ 2. 将每种能力封装为 LangChain Tool
  ├─ 3. LLM tool-use 循环（最多 N 轮）
  │     ├─ LLM 决定调用哪个 tool（或直接回答）
  │     ├─ 执行 tool → 拿到结果
  │     └─ 将结果喂回 LLM，继续判断
  └─ 4. 输出最终回答
```

核心思路：**不走 orchestrator 的多 agent 调度，而是在单个 agent 内部做 tool-use 循环**。这样用户配置的"一个智能体"就真的是一个能干多件事的智能体。

### 2.3 能力 → Tool 映射

每种绑定能力对应一个内部 Tool：

| 绑定字段 | Tool 名称 | 实现方式 |
|----------|-----------|----------|
| `bound_datasources` | `query_database` | 复用 `db_agent` 的 Text-to-SQL + 执行逻辑 |
| `bound_apaas` | `query_apaas` | 复用 `apaas_agent` 的菜单查询逻辑 |
| `bound_knowledge` | `search_knowledge` | 复用 `rag_agent` 的向量检索 + QA 逻辑 |
| `bound_browser` | `browse_web` | 复用 `browser_agent` 的页面操作逻辑 |
| `bound_mcp` | `call_mcp_tool` | 复用 `mcp_agent` 的 MCP 调用逻辑 |
| `bound_openclaw` | `call_openclaw` | 复用 `openclaw_agent` 的调用逻辑 |

### 2.4 核心实现：`marsagent/agents/composite_agent.py`

```python
"""综合型智能体：LLM + Tool-Use 动态调度多种能力。"""

from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool as langchain_tool

from marsagent.agents.base import BaseAgent
from marsagent.config.llm_config import get_llm
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

MAX_TOOL_ROUNDS = 5  # 最多 tool-use 循环轮数


def _build_tools_from_config(instance_config: dict[str, Any]) -> list:
    """根据实例绑定的能力，动态构建 LangChain Tool 列表。"""
    tools = []

    # --- 知识库检索 ---
    bound_knowledge = instance_config.get("bound_knowledge") or []
    if bound_knowledge:
        @langchain_tool
        def search_knowledge(query: str, collection: str = "") -> str:
            """在知识库中检索与问题相关的文档内容。
            Args:
                query: 检索问题
                collection: 知识库名称（可选，不填则使用默认知识库）
            """
            from marsagent.agents.rag_agent import vector_store, MIN_RELEVANCE_SCORE
            target = collection.strip() if collection.strip() else bound_knowledge[0]
            if target not in bound_knowledge:
                target = bound_knowledge[0]
            try:
                docs = vector_store.query(target, query, n_results=8)
            except Exception as e:
                return f"知识库检索失败: {e}"
            filtered = [d for d in docs if d.get("score", 0) >= MIN_RELEVANCE_SCORE]
            if not filtered:
                return "知识库中未找到相关内容。"
            parts = []
            for i, d in enumerate(filtered[:6]):
                source = (d.get("metadata") or {}).get("source", f"文档{i+1}")
                parts.append(f"[{source}] (相关度: {d['score']:.0%})\n{d['content'][:500]}")
            return "\n\n---\n\n".join(parts)

        tools.append(search_knowledge)

    # --- 数据库查询 ---
    bound_datasources = instance_config.get("bound_datasources") or []
    if bound_datasources:
        @langchain_tool
        def query_database(question: str, datasource_id: str = "") -> str:
            """根据自然语言问题查询数据库，返回查询结果。
            Args:
                question: 用自然语言描述要查询的数据
                datasource_id: 数据源 ID（可选，不填则使用默认数据源）
            """
            # 实际实现中复用 db_agent 的 text-to-sql 逻辑
            # 这里给出调用骨架，具体实现需要从 db_agent 中提取公共方法
            return "（待实现：调用 db_agent 的 text-to-sql 核心逻辑）"

        tools.append(query_database)

    # --- aPaaS 查询 ---
    bound_apaas = instance_config.get("bound_apaas") or []
    if bound_apaas:
        @langchain_tool
        def query_apaas(question: str, menu_hint: str = "") -> str:
            """查询 aPaaS 低代码平台的业务数据（如表单、待办等）。
            Args:
                question: 用自然语言描述要查询的业务数据
                menu_hint: 菜单名称提示（可选，如"项目收入管理"）
            """
            return "（待实现：调用 apaas_agent 的核心查询逻辑）"

        tools.append(query_apaas)

    # --- 浏览器操作 ---
    bound_browser = instance_config.get("bound_browser") or []
    if bound_browser:
        @langchain_tool
        def browse_web(instruction: str) -> str:
            """通过浏览器访问网页并提取数据。
            Args:
                instruction: 浏览器操作指令（如"打开某页面并提取表格数据"）
            """
            return "（待实现：调用 browser_agent 的核心逻辑）"

        tools.append(browse_web)

    # --- MCP 工具调用 ---
    bound_mcp = instance_config.get("bound_mcp") or []
    if bound_mcp:
        @langchain_tool
        def call_mcp_tool(service_id: str, tool_name: str, arguments: str = "{}") -> str:
            """调用 MCP 外部服务的工具。
            Args:
                service_id: MCP 服务 ID
                tool_name: 工具名称
                arguments: JSON 格式的参数
            """
            return "（待实现：调用 mcp_agent 的核心逻辑）"

        tools.append(call_mcp_tool)

    return tools


COMPOSITE_SYSTEM_PROMPT = """你是一个综合型智能助手。你可以使用以下工具来回答用户的问题：

{tool_descriptions}

## 工作原则

1. 先理解用户意图，判断需要使用哪个工具
2. 如果问题涉及知识库/文档/规范/制度类内容，优先使用 search_knowledge
3. 如果问题涉及数据查询/统计/报表，使用 query_database 或 query_apaas
4. 如果一个工具的结果不够，可以组合使用多个工具
5. 如果所有工具都不适用，直接用你的知识回答
6. 回答要简洁、准确、有用

{custom_system_prompt}
"""


@agent_registry.register
class CompositeAgent(BaseAgent):
    """综合型智能体：LLM + Tool-Use 动态调度多种已绑定能力。"""

    name = "composite_agent"
    description = "综合型智能体：可同时接入数据库、知识库、aPaaS、浏览器、MCP 等多种能力，由 LLM 智能决定调用哪项能力"

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="综合能力调度",
                description="根据用户问题智能选择并调用已绑定的各项能力（知识库检索、数据库查询、aPaaS 查询、浏览器操作、MCP 工具等）",
                input_types=["text"],
                output_types=["text", "data", "references"],
                keywords=["综合", "智能", "知识库", "数据库", "查询", "检索", "分析"],
                priority=10,
            ),
        ]

    async def _execute(self, task: AgentTask) -> AgentResult:
        instruction = task.instruction
        params = task.parameters
        instance_config = params.get("instance_config") or {}

        # 1. 根据绑定配置构建 tools
        tools = _build_tools_from_config(instance_config)
        if not tools:
            return AgentResult(
                success=False,
                error="该综合型智能体未绑定任何能力，请在配置中至少绑定一项（知识库/数据源/aPaaS 等）",
            )

        # 2. 构建 system prompt
        tool_desc_parts = []
        for t in tools:
            tool_desc_parts.append(f"- {t.name}: {t.description}")
        tool_descriptions = "\n".join(tool_desc_parts)

        custom_prompt = (instance_config.get("system_prompt") or "").strip()
        persona = (instance_config.get("persona") or "").strip()
        custom_block = ""
        if custom_prompt:
            custom_block += f"\n{custom_prompt}"
        if persona:
            custom_block += f"\n人设与语气：{persona}"

        system_prompt = COMPOSITE_SYSTEM_PROMPT.format(
            tool_descriptions=tool_descriptions,
            custom_system_prompt=custom_block,
        )

        # 3. LLM tool-use 循环
        llm = get_llm()
        llm_with_tools = llm.bind_tools(tools)

        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=instruction),
        ]

        all_tool_results = []
        for round_idx in range(MAX_TOOL_ROUNDS):
            response = await llm_with_tools.ainvoke(messages)
            messages.append(response)

            # 如果 LLM 没有调用工具，说明已经得出最终答案
            if not response.tool_calls:
                break

            # 执行每个 tool call
            for tool_call in response.tool_calls:
                tool_name = tool_call["name"]
                tool_args = tool_call["args"]
                tool_fn = next((t for t in tools if t.name == tool_name), None)

                if tool_fn is None:
                    tool_result = f"工具 {tool_name} 不存在"
                else:
                    try:
                        tool_result = tool_fn.invoke(tool_args)
                    except Exception as e:
                        tool_result = f"工具执行失败: {e}"

                all_tool_results.append({
                    "tool": tool_name,
                    "args": tool_args,
                    "result": str(tool_result)[:2000],
                })

                messages.append(ToolMessage(
                    content=str(tool_result),
                    tool_call_id=tool_call["id"],
                ))

        # 4. 提取最终回答
        final_content = ""
        for msg in reversed(messages):
            if isinstance(msg, AIMessage) and msg.content and not msg.tool_calls:
                final_content = msg.content
                break

        if not final_content:
            # 所有轮次都在调工具没给出最终回答，强制让 LLM 总结
            messages.append(HumanMessage(content="请根据以上工具返回的结果，给出最终回答。"))
            summary_response = await llm.ainvoke(messages)
            final_content = summary_response.content or "未能生成有效回答"

        return AgentResult(
            success=True,
            summary=final_content,
            data={"tool_calls": all_tool_results} if all_tool_results else None,
            metadata={
                "tools_used": [r["tool"] for r in all_tool_results],
                "tool_rounds": len(all_tool_results),
            },
        )
```

### 2.5 需要从现有 agent 中提取的公共方法

为了让 composite_agent 的 tools 能真正工作，需要把以下逻辑从各 agent 中提取为可独立调用的函数：

| 来源 agent | 需提取的方法 | 提取到 |
|------------|-------------|--------|
| `rag_agent.py` | 向量检索 + 相关度过滤 | 已可直接用 `vector_store.query()` ✅ |
| `db_agent.py` | Text-to-SQL 生成 + SQL 执行 + 结果格式化 | 提取为 `marsagent/tools/db_tools.py` 中的 `text_to_sql_and_execute(question, datasource_id)` |
| `apaas/agent.py` | 菜单匹配 + API 查询 + 结果解析 | 提取为 `marsagent/tools/apaas_tools.py` 中的 `query_apaas_menu(question, system_id, menu_hint)` |
| `browser_agent.py` | 页面导航 + 数据提取 | 提取为 `marsagent/tools/browser_tools.py` 中的 `browse_and_extract(instruction, config)` |
| `mcp_agent.py` | MCP 工具调用 | 已可直接用 `mcp_client.call_tool()` ✅ |

### 2.6 注册与配置

1. 在 `VALID_AGENT_TYPES` 中新增 `"composite_agent"`
2. 在 `AGENT_TYPE_ALLOWED_BINDINGS` 中配置允许所有绑定项
3. 在 `agent_capabilities.py` 的 `_default_typical_queries` 和 `_default_required_context` 中新增 composite_agent 的条目
4. 前端智能体中心的"创建智能体"页面新增"综合型"选项

### 2.7 涉及文件清单

| 文件 | 改动 |
|------|------|
| `marsagent/agents/composite_agent.py` | **新建**，综合型智能体核心实现 |
| `marsagent/tools/db_tools.py` | 提取 `text_to_sql_and_execute()` 公共方法 |
| `marsagent/tools/apaas_tools.py` | **新建**，提取 aPaaS 查询公共方法 |
| `marsagent/config/agent_instance_store.py` | `VALID_AGENT_TYPES` 新增 `composite_agent` |
| `marsagent/core/agent_capabilities.py` | `_default_typical_queries` / `_default_required_context` 新增条目 |
| `marsagent/core/prompts/planner_prompts.py` | `PLANNER_AGENT_SELECTION_PROMPT` 中补充综合型智能体的路由说明 |
| `marsagent/agents/__init__.py` | 导入 `composite_agent` 确保注册 |

---

## 三、实施顺序与优先级

### Phase 1（短期，1-2 天）— 绑定约束

1. 定义 `AGENT_TYPE_ALLOWED_BINDINGS` 白名单
2. 后端 `create()` / `update()` 加校验
3. 新增 `/allowed-bindings` API
4. 前端根据 API 动态渲染配置表单

### Phase 2（中期，3-5 天）— 综合型智能体

1. 从 db_agent / apaas_agent 提取公共方法到 tools 层
2. 实现 `composite_agent.py` 核心 tool-use 循环
3. 注册新类型，更新能力卡片和 planner prompts
4. 前端新增"综合型"智能体创建入口
5. 端到端测试：创建综合型实例 → 绑定知识库+数据源 → 提问验证 LLM 能正确选择能力

### Phase 3（后续优化）

1. composite_agent 内部加 tool-use 缓存，避免重复调用
2. 支持 tool 执行结果的流式输出（SSE）
3. 支持 tool 执行过程的 tracer 可视化（前端展示"正在查知识库..."等步骤）
4. 综合型智能体的 Skills 配置：用户可以自定义"在什么条件下优先用哪个能力"

---

## 四、关键设计决策说明

### Q: 为什么不直接让 orchestrator 支持单实例多能力调度？

orchestrator 是多 agent 协同层，职责是跨实例调度。如果在 orchestrator 层面给单个实例加多能力支持，会导致：
- 规划器逻辑更复杂（需要理解"这个实例虽然是 apaas_agent 但也能查知识库"）
- 执行层面 apaas_agent 的 `_execute()` 里要硬塞知识库逻辑，破坏单一职责
- 不如新建一个专门的综合型 agent，内部用 tool-use 模式，架构更干净

### Q: composite_agent 和 orchestrator 的多 agent 调度有什么区别？

- **orchestrator 多 agent**：适合"明确需要多个不同类型 agent 协作"的场景（如先查数据库再生成报表）
- **composite_agent**：适合"用户不确定该用哪个能力，由 LLM 自己判断"的场景（如"帮我查一下项目管理规范"——可能在知识库里，也可能在 aPaaS 表单里）

两者互补，不冲突。

### Q: 现有的单类型 agent 还保留吗？

保留。单类型 agent 在明确场景下更高效（不需要 LLM 做 tool 选择的额外开销）。综合型是给"不确定该用哪个"的场景准备的。
