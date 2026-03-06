# Task-32: 对话反馈 👍/👎 前端 UI

## 背景

后端已完成对话反馈 API（`marsagent/config/feedback_store.py` + `marsagent/routers/feedback.py`），需要前端配合展示。

## 已有后端 API

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/feedback` | 提交反馈 |
| GET | `/api/v1/feedback/session/{session_id}` | 查询会话反馈 |
| GET | `/api/v1/feedback/stats` | 全局反馈统计 |

### POST /api/v1/feedback 请求体

```json
{
  "session_id": "xxx",
  "trace_id": "xxx",
  "message_index": 0,
  "rating": 1,
  "comment": ""
}
```

- `rating`: `1` = 👍, `-1` = 👎
- `message_index`: 该消息在会话中的序号（-1 表示不指定）
- `trace_id`: 可选，关联到具体的 trace 记录
- `comment`: 可选，用户补充说明

## 前端任务

### P0: 消息气泡反馈按钮

- [ ] 在每条 assistant 消息气泡底部添加 👍 / 👎 两个图标按钮
- [ ] 点击后调用 `POST /api/v1/feedback`，传入当前 `session_id`、`trace_id`（从 WebSocket final 消息的 data 中获取）、`message_index`
- [ ] 点击后按钮高亮，表示已反馈；再次点击同一个按钮取消反馈（rating=0）
- [ ] 点击 👎 时弹出可选的文本输入框，让用户填写 `comment`（可跳过）
- [ ] 已有反馈状态需持久化：进入会话时调用 `GET /api/v1/feedback/session/{session_id}` 回填按钮状态

### P1: 反馈统计面板

- [ ] 在「工作台」或「系统管理」页面添加反馈统计卡片
- [ ] 调用 `GET /api/v1/feedback/stats` 展示：总反馈数、好评数、差评数、好评率
- [ ] 可选：按时间段筛选

### P2: 反馈详情列表（管理员）

- [ ] 管理员可查看所有差评反馈列表（筛选 rating=-1 的记录）
- [ ] 展示：用户消息、助手回复摘要、用户 comment、时间
- [ ] 点击可跳转到对应会话

## 注意事项

- 反馈按钮不要影响消息气泡的布局，建议用小图标 + hover 显示
- WebSocket 流式消息的 `final` 类型中已包含 `trace_id`，前端需要缓存这个值
- 需要 Authorization header（Bearer token），接口要求登录
