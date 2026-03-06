# Task-60: 上传错误分类与提示

## 目标

统一上传失败的错误码与提示文案，便于前端展示与可观测性归因。

## 改动点

1. 定义上传错误码枚举与分层分类（网络、鉴权、配额、格式、服务端）。
2. 服务端统一错误响应结构（code、message、retryable、detail）。
3. 前端映射错误码到可读提示与可操作建议（重试/联系客服/改格式）。

## 涉及文件

- `marsagent/routers/upload.py`
- `marsagent/services/upload_service.py`
- `marsagent/errors/upload_errors.py`
- `marsagent/utils/telemetry.py`
- `frontend/src/lib/upload.ts`
- `frontend/src/components/upload/UploadErrorCard.tsx`

## 验收标准

- 所有上传失败路径返回统一错误结构。
- 前端可根据错误码展示差异化提示与动作。
- 监控可按错误分类聚合统计。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_upload.py
npm run test --prefix frontend
```
