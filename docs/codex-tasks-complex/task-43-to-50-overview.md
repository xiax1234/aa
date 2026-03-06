# Phase 3 扩展任务清单（Task 43 ~ 50）

> 基于当前完成情况（已到 042）与现网问题反馈，聚焦：MCP 可用性、aPaaS 菜单/Skill 语义准确率、结果稳定性、上传可靠性、可观测性。

## 任务总览

| 序号 | 任务文件 | 目标 | 优先级 | 预估 |
|------|----------|------|--------|------|
| 43 | `task-43-mcp-diagnostics-and-test-center.md` | MCP 接入测试中心与结构化诊断 | P0 | 1-2d |
| 44 | `task-44-apaas-menu-form-resolution.md` | aPaaS 菜单命中与表单打开准确化 | P0 | 1d |
| 45 | `task-45-skill-routing-precedence.md` | Prompt / Skill / 系统能力路由优先级统一 | P0 | 1d |
| 46 | `task-46-result-dedup-and-chart-guard.md` | 重复报表去重与图表空渲染兜底 | P1 | 0.5-1d |
| 47 | `task-47-knowledge-upload-reliability.md` | 知识库上传链路稳定性与错误可读性 | P1 | 1d |
| 48 | `task-48-openclaw-model-selfcheck.md` | OpenClaw 模型配置与余额健康自检 | P1 | 0.5d |
| 49 | `task-49-mcp-runtime-observability.md` | MCP 运行时指标与追踪落库 | P1 | 1d |
| 50 | `task-50-agent-execution-explainability.md` | Agent 执行解释面板（为何这样做） | P2 | 1d |

## 执行顺序建议

1. `43 -> 44 -> 45`（先修核心可用性和准确率）
2. `46 -> 47`（修用户直观体验问题）
3. `48 -> 49 -> 50`（补可观测性和运维能力）

## 统一验收门槛

- 每个任务至少包含：
  - 单元测试或集成测试（按任务粒度）
  - 手动验证脚本（curl 或 UI 操作步骤）
  - 失败场景可读错误提示
- 回归命令至少执行：

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q
```

