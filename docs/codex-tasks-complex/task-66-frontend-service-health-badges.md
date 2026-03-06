# Task-66: MCP/aPaaS 服务健康徽标

## 目标

提升前端可观测性，让用户一眼看到接入服务是否健康。

## 改动点

1. 会话页顶部展示 MCP/aPaaS 绑定服务健康徽标。
2. 点击徽标可展开详情（成功率/延迟/最近失败）。
3. 健康状态从健康度 API 获取并缓存 60s。

## 涉及文件

- `frontend/src/components/ServiceHealthBadges.tsx`
- `frontend/src/app/chat/page.tsx`
- `frontend/src/lib/api.ts`

## 验收标准

- 健康徽标随服务状态变化。
- 详情卡片可展开查看指标。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
npm run test --prefix frontend
```
