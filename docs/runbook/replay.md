# 一键 Replay 使用说明

## 概述

一键 Replay 用于按**会话**或**单次 Trace** 复现当次请求上下文，便于排障与回归。与现有 Trace/telemetry 打通：Trace 列表与详情均提供 `replay_url`，可从 Trace 直接跳转回放。

## 持久化内容

每次对话（HTTP 或 WebSocket）结束后会落库/落盘：

- **完整请求**：用户输入（message）、附件（attachments）、智能体实例 ID、规划结果（intent、route_explanation）。
- **完整响应**：整份 `result`（含 execution_steps、agent_results、charts 等）。
- **响应摘要**：`response_summary`（step_count、error_code、response_preview），便于列表展示与检索。

存储与现有 Trace 一致：MySQL 优先，失败回退 JSON（`trace_records.json`）。

## API

### 按 Trace 回放

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/v1/traces/{trace_id}/replay` | 查看该 trace 的完整记录；`?rerun=true` 时执行一次重放并返回新旧对比。 |
| GET | `/api/v1/traces` | 列出最近 trace；每条带 `replay_url`，便于跳转回放。 |

### 按会话回放

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/v1/chat/{session_id}/replay` | 列出该会话下所有可回放的 trace（含 `replay_url`）。 |
| POST | `/api/v1/chat/{session_id}/replay` | 一键回放：body 可选 `{"trace_id": "xxx"}`；不传则回放该会话**最近一次** trace。返回与 `GET /api/v1/traces/{trace_id}/replay?rerun=true` 相同结构。 |

### 响应结构（rerun 时）

- `trace`：原始 trace 记录（request + result + response_summary）。
- `replay`：本次重放得到的编排结果。
- `compare`：新旧 trace_id、error_code、intent、response_preview、step_count、failed_steps 等对比，便于回归判断。

## 典型用法

1. **从 Trace 列表重放某次请求**  
   `GET /api/v1/traces` 取到 `replay_url` → `GET {replay_url}?rerun=true` 执行重放并看 compare。

2. **按会话排查**  
   `GET /api/v1/chat/{session_id}/replay` 看该会话下所有 trace → 选一条 `replay_url` 或对该会话 `POST /api/v1/chat/{session_id}/replay`（不传 trace_id 则重放最近一次）。

3. **脚本/回归**  
   用 `POST /api/v1/chat/{session_id}/replay` 或 `GET /api/v1/traces/{trace_id}/replay?rerun=true` 在 CI/脚本中复现请求，根据 `compare.same_error_code`、`compare.new_error_code` 等做断言。

## 注意事项

- 回放使用保存的 **message + attachments** 重新跑编排器，不还原当时的智能体实例绑定（即按当前 Main 选型再跑一遍）。
- 若 trace 中未保存 message（老数据或异常），回放接口会返回 400。

---

*关联任务：task-020 一键 Replay。*
