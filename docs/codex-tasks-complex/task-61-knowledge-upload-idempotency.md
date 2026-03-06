# Task-61: 知识库上传幂等与去重

## 目标

避免同一内容重复入库，减少成本与噪声。

## 改动点

1. 上传内容生成指纹（hash + 元数据）。
2. 发现重复内容时返回“已存在”并复用索引。
3. 在 response 中返回去重标记与原始条目。

## 涉及文件

- `marsagent/routers/knowledge.py`
- `marsagent/agents/rag_agent.py`
- `marsagent/models/knowledge_models.py`
- `tests/test_knowledge.py`

## 验收标准

- 同文件/同文本二次上传不会重复入库。
- response 中包含去重状态与引用 ID。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_knowledge.py
```
