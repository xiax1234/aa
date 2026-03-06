# Task 16: rag_agent 低相关度检索反馈与改进建议

> 优先级: P0 | 类型: Agent 闭环增强 | 预计改动: 1 个文件

## 目标

rag_agent 检索结果相关度低时，不再只说"暂无相关信息"，而是返回最接近的文档标题 + 建议用户换关键词或上传文档。中等相关度时标注"仅供参考"。

## 问题现状

`rag_agent._execute` 中，当所有检索结果 score < `MIN_RELEVANCE_SCORE`(0.35) 时，直接返回"知识库中暂无相关信息"。用户不知道知识库里到底有什么、该怎么改问题。

## 改动清单

### 修改 `marsagent/agents/rag_agent.py`

找到检索结果过滤和返回逻辑，做以下改动：

**1) 低相关度时返回最接近的文档标题 + 建议**

当所有结果 score < `MIN_RELEVANCE_SCORE` 时，不直接返回空，而是：

```python
# 所有结果都低于阈值
if not relevant_results and all_results:
    # 取 score 最高的 3 个作为"最接近"的参考
    top_near = sorted(all_results, key=lambda x: x.get("score", 0), reverse=True)[:3]
    near_titles = []
    for r in top_near:
        title = r.get("metadata", {}).get("source", "") or r.get("metadata", {}).get("filename", "")
        score = r.get("score", 0)
        snippet = (r.get("content", "") or "")[:80]
        if title:
            near_titles.append(f"- {title}（相关度: {score:.0%}）: {snippet}...")

    suggestion_lines = [
        "知识库中未找到高度相关的内容，以下是最接近的文档片段：",
        "",
    ]
    if near_titles:
        suggestion_lines.extend(near_titles)
    suggestion_lines.extend([
        "",
        "建议：",
        "1. 尝试换一种表述或使用更具体的关键词",
        "2. 如果相关文档尚未上传，可在「知识库管理」中添加",
    ])

    return AgentResult(
        success=True,
        summary="\n".join(suggestion_lines),
        data={
            "query": instruction,
            "near_matches": [
                {
                    "source": r.get("metadata", {}).get("source", ""),
                    "score": r.get("score", 0),
                    "snippet": (r.get("content", "") or "")[:120],
                }
                for r in top_near
            ],
            "relevance": "low",
        },
        metadata={"mode": "low_relevance_feedback", "max_score": top_near[0].get("score", 0) if top_near else 0},
    )
```

**2) 中等相关度（0.35~0.55）时标注"仅供参考"**

在构建 RAG QA prompt 之前，检查最高 score：

```python
max_score = max(r.get("score", 0) for r in relevant_results) if relevant_results else 0
relevance_note = ""
if max_score < 0.55:
    relevance_note = (
        "\n\n> ⚠️ 以上内容与您的问题相关度中等，仅供参考。"
        "如需更精确的答案，建议补充关键词或上传更相关的文档。"
    )
```

在最终 summary 后追加 `relevance_note`：

```python
summary = response.content
if relevance_note:
    summary += relevance_note
```

**3) 在 citations 中包含相关度分数**

当前 citations 格式中增加 score 字段：

```python
citations.append({
    "source": source,
    "content": content[:200],
    "score": round(result.get("score", 0), 3),
})
```

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

手动验证：
1. 问一个知识库中肯定没有的问题（如"量子计算原理"），应返回最接近的文档标题 + 建议
2. 问一个知识库中有但不太精确的问题，应返回结果但带"仅供参考"标注

## 注意事项

- 不改变 `MIN_RELEVANCE_SCORE` 和 `MAX_RESULTS` 的值
- 低相关度反馈仍然返回 `success=True`（不是错误，是有用的反馈）
- 中等相关度阈值 0.55 可以后续调整，先用这个值
- citations 增加 score 字段是向后兼容的（新增字段）
