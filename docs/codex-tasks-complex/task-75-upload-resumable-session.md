# Task-75: 上传可恢复会话与后台重试

## 目标

在网络中断或前端刷新后继续上传，提升大文件成功率。

## 改动点

1. 引入上传会话与续传 token（含租约与过期机制）。
2. 服务器端支持断点续传与分片校验复用。
3. 失败分片进入后台重试队列并输出进度事件。

## 涉及文件

- `marsagent/upload/session_manager.py`
- `marsagent/api/upload.py`
- `marsagent/upload/queue.py`
- `tests/test_upload_resume.py`

## 验收标准

- 页面刷新后可继续上传剩余分片。
- 断网重连后自动恢复。
- 重试队列可观测且不重复上传。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_upload_resume.py
```
