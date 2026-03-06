# Task-47: 知识库上传可靠性增强

## 背景

用户上传本地文档时频繁出现 `Failed to fetch`，错误不可定位。

## 目标

提升上传稳定性，并把错误分层为可修复提示。

## 改动点

1. 上传接口增加 request id 与分段日志
2. 错误分类：网络中断/超时/大小超限/格式不支持/索引失败
3. 支持批量上传进度与失败重试
4. 前端上传弹窗展示失败文件清单和原因

## 涉及文件

- `marsagent/routers/knowledge.py`
- `marsagent/services/knowledge_service.py`
- `frontend/src/components/KnowledgeUploadModal.tsx`

## 验收标准

- 上传失败时可看到具体文件和失败原因
- 批量上传中单文件失败不影响整体
- 常见错误可按提示修复

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_knowledge*.py
```

