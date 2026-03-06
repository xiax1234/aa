# Task-65: 前端执行时间线视图

## 目标

将后端执行时间线可视化，提供“分步耗时 + 错误定位”。

## 改动点

1. 新增时间线组件（支持折叠与筛选失败步骤）。
2. 在会话详情页接入 timeline API。
3. 支持复制 trace_id 与一键跳转错误详情。

## 涉及文件

- `frontend/src/components/ExecutionTimeline.tsx`
- `frontend/src/app/chat/page.tsx`
- `frontend/src/lib/api.ts`

## 验收标准

- 会话页可看到步骤耗时与失败位置。
- trace_id 复制与错误详情可用。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
npm run test --prefix frontend
```
