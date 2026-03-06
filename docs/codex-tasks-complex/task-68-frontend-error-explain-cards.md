# Task-68: 工具错误解释卡片

## 目标

将工具调用失败转为可理解的解释卡片，减少用户困惑。

## 改动点

1. 错误卡片展示失败原因、重试建议与替代路线。
2. 支持 MCP/aPaaS/DB 三类错误模板。
3. 错误卡片可复制 trace_id 便于排查。

## 涉及文件

- `frontend/src/components/ErrorExplainCard.tsx`
- `frontend/src/app/chat/page.tsx`
- `frontend/src/lib/api.ts`

## 验收标准

- 工具失败时可显示解释卡片。
- 不影响普通消息渲染。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
npm run test --prefix frontend
```
