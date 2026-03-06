# 提示词位置与回答风格调优说明

本文档说明项目问答功能中与「回答风格」（如精简、抓重点）相关的提示词所在位置，以及如何调整使 AI 回答更简洁、少废话。

---

## 1. 知识库 RAG 问答

**文件**: `marsagent/agents/rag_agent.py`  
**变量**: `RAG_QA_PROMPT`（文件顶部字符串）

- **作用**: 根据检索到的文档生成回答。
- **调整建议**: 在「回答要求」中保留或加强：
  - 先给结论/要点，再简短展开
  - 控制篇幅、抓住重点、少说废话
  - 避免冗长铺垫和重复表述

---

## 2. 多智能体结果整合（Merge）

**文件**: `marsagent/core/orchestrator.py`  
**位置**: `merge_node` 内（约 957–1016 行）

- **单路径**: `merge_guidance` 为一句「请综合以上结果…抓住重点」类说明。
- **多路径（PARALLEL_EXPLORE）**: `merge_guidance` 为多路协同整合规则（主路径/辅助路径/失败时的表述）。
- **有成功结果**: `merge_prompt` 中已强调「先给结论或关键数据」「控制篇幅、少说废话」。
- **全部失败**: `merge_prompt` 中已要求「简短告知」「用一两句给出建议」。

**调整建议**: 若仍嫌啰嗦，可在上述 `merge_guidance` 或「重要原则」中再加一句「回复控制在 X 句以内」或「仅输出结论与关键数字」。

---

## 3. 综合型 / 低代码智能体最终回答

**文件**:
- `marsagent/agents/composite_agent.py` → **`FINAL_PROMPT`**
- `marsagent/agents/lowcode_builder_agent.py` → **`FINAL_PROMPT`**

- **作用**: 根据工具执行记录生成面向用户的最终中文回答。
- **调整建议**: 已加入「先给结论或关键结果」「精简、抓住重点、少说废话」；可再加「不要编造数据」等约束（composite 已保留，lowcode 已保留）。

---

## 4. 数据库查询结果分析

**文件**: `marsagent/agents/db_agent.py`  
**变量**: `ANALYSIS_PROMPT`

- **作用**: 对 SQL 查询结果生成简洁中文总结。
- **调整建议**: 已要求「先给关键数字和结论」「避免冗长铺垫，少说废话」；可酌情加「总结控制在 X 句内」。

---

## 5. Agent-Main 规则（可配置）

**文件**:
- **代码默认**: `marsagent/core/agent_main_rules.py` → `_default_rules()` 中每条规则的 **`summary_instruction`**
- **持久化**: `config_data/agent_main_rules.json`（若存在则覆盖代码默认）

- **作用**: 规划器会把这些规则的 `summary_instruction` 带入 merge 的「特别要求」中，从而影响最终回复风格。
- **调整建议**: 在需要精简的场景下，在对应规则的 `summary_instruction` 中加入「回复精简、突出数据和结论、少铺垫」等表述。

---

## 6. 门控 / 闲聊直接回复

**文件**: `marsagent/i18n/prompts.py` → **`GATE_SYSTEM_PROMPT`**  
**使用**: `marsagent/core/llm_gate.py`

- **作用**: 判断是否需要调用智能体，或直接回复用户（如简单问候）。
- **对回答风格影响**: 主要影响是否走智能体，对「精简」影响较小；若希望门控直接回复也更简洁，可在 `GATE_SYSTEM_PROMPT` 中加一句「若直接回复用户，请简短、抓住重点」。

---

## 7. 规划器

**文件**: `marsagent/core/prompts/planner_prompts.py`、`marsagent/core/planner.py`

- **作用**: 生成执行计划与 `summary_instruction`；不直接生成用户可见的最终话术。
- **建议**: 「回答要简洁」的约束更适合放在 **merge 的 merge_prompt** 和各 agent 的 **FINAL / ANALYSIS / RAG 提示词** 中，规划器可保持现状。

---

## 调优优先级建议

1. **RAG 知识库问答** → `rag_agent.py` 的 `RAG_QA_PROMPT`
2. **多智能体整合** → `orchestrator.py` 的 `merge_guidance` 与 `merge_prompt`
3. **Agent-Main 规则** → `agent_main_rules.py` 或 `config_data/agent_main_rules.json` 的 `summary_instruction`
4. **数据库分析** → `db_agent.py` 的 `ANALYSIS_PROMPT`
5. **综合型/低代码最终回答** → `composite_agent.py` / `lowcode_builder_agent.py` 的 `FINAL_PROMPT`

如需统一「简洁 / 详细」风格，可考虑在配置中增加一项「回答风格」（如简洁 / 详细），在 merge 与 RAG 的 prompt 构建时读取该配置并注入相应说明，以便后续只改配置而不改代码。
