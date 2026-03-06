# Task-48: OpenClaw 模型与额度自检

## 背景

OpenClaw 对话“无响应”常见根因是模型不可用、余额不足、Key 路由错误。

## 目标

在配置阶段提前暴露风险，避免运行时静默失败。

## 改动点

1. 新增 OpenClaw 健康检查 API：
   - 模型连通性
   - token/余额可用性
   - 基础消息回包测试
2. 在前端显示健康状态与最近一次检查时间
3. 失败时给出快速修复建议（切模型、检查套餐、更新 key）

## 涉及文件

- `marsagent/routers/openclaw.py`
- `marsagent/services/openclaw_service.py`
- `frontend/src/components/OpenClawConfigPanel.tsx`

## 验收标准

- 可在配置页看到健康状态（OK/Warning/Error）
- 余额不足时提示明确，不再表现为“对话无响应”

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_openclaw*.py
```

