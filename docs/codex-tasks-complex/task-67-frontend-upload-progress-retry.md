# Task-67: 上传进度与失败重试 UI

## 目标

让用户清楚看到上传进度并可手动重试。

## 改动点

1. 上传过程展示分片进度与剩余时间估计。
2. 失败时提供“重试该分片/全部重试”。
3. 显示错误码与推荐操作。

## 涉及文件

- `frontend/src/app/knowledge/page.tsx`
- `frontend/src/app/chat/page.tsx`
- `frontend/src/lib/api.ts`

## 验收标准

- 上传中断后可继续或重试。
- 错误提示清晰且可定位。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
npm run test --prefix frontend
```
