# MarsAgent 智能体挂载到其他系统 — 实现方案

> 目标：像 Dify 一样，让 MarsAgent 中的智能体可在**其他系统**里被访问与调用（API、嵌入、Webhook 等）。  
> 本文为方案设计，具体实现可由后续开发/Claude 按此落地。

---

## 一、现状与目标

### 1.1 当前已有能力

| 方式 | 入口 | 鉴权 | 适用场景 |
|------|------|------|----------|
| **HTTP 对话** | `POST /api/v1/chat` | Bearer JWT（需先 `POST /api/v1/auth/login`） | 前端、脚本、已登录用户 |
| **WebSocket 流式** | `WS /ws/v1/chat/{session_id}` | 同上 | 实时流式输出 |

即：**已有**「用户登录 + 调 chat」；**缺少**的是面向「第三方应用/未登录终端」的**开放 API（API Key）**、**嵌入到任意站点**的标准化方式，以及**通用 Webhook 入站**（任意外部系统 POST 消息拿回复）。

### 1.2 目标（对齐 Dify 的常见用法）

- **其他系统**可通过 **API Key** 调用 MarsAgent 对话，无需保管用户密码。
- 其他系统的**网页**可**嵌入** MarsAgent 对话界面（iframe 或聊天气泡）。
- 其他系统可通过 **Webhook** 向 MarsAgent 推送一条消息并拿到回复（通用入站端点 + 签名鉴权）。

---

## 二、方案概览

| 方案 | 说明 | 优先级 | 依赖 |
|------|------|--------|------|
| **A. 开放 API（API Key 鉴权）** | 为「应用/租户」发放 API Key，外部系统用 Key 调对话接口 | P0 | 新增 API Key 存储与校验中间件 |
| **B. 嵌入（iframe / 聊天气泡）** | 提供固定 URL 或 script 标签，在其他站点内嵌对话页或气泡 | P1 | 可选：CORS/域名白名单、postMessage 通信 |
| **C. 通用 Webhook 入站** | 提供入站端点：任意外部系统 POST 消息+签名，MarsAgent 执行后返回 | P1 | 通用 webhook 配置与路由 |

---

## 三、方案 A：开放 API（API Key 鉴权）

### 3.1 行为说明

- 在**配置端**（如「能力接入」或「系统设置」）支持**创建「集成应用」**，每个应用可生成 **API Key**（仅展示一次或支持轮换）。
- 外部系统请求时携带：`Authorization: Bearer <api_key>` 或 `X-API-Key: <api_key>`。
- 后端识别为「API Key 请求」时：不要求 JWT；可选携带「外部用户标识」用于审计与限流（如 `X-User-Id` / `user` 参数）。

### 3.2 接口约定（建议）

- **复用现有** `POST /api/v1/chat`：  
  - 若请求带 **API Key**（如 `X-API-Key` 或 `Authorization: Bearer <api_key>` 且该 token 解析为 API Key）：按「集成调用」处理，不再校验 JWT。  
  - 若请求带 **JWT**：保持现有「用户会话」逻辑不变。
- 请求体可扩展字段（与现有兼容）：
  - `agent_instance_id`：指定智能体实例（与现有一致）。
  - `user` / `mars_user_id` / `mars_user_login`：外部系统传入的用户标识，用于审计与后续 SSO/绑定扩展。
- 响应格式：与现有 `ChatResponse` 一致（`session_id`、`response`、`charts`、`execution_steps` 等）。

### 3.3 实现要点

- **存储**：API Key 需落库或落配置（加密存储），并支持与「应用名、租户、实例范围」等绑定。
- **鉴权中间件**：在 chat 路由前增加一层：先尝试 JWT → 再尝试 API Key；API Key 校验通过则注入「虚拟用户/应用身份」供后续编排与审计使用。
- **限流与审计**：建议按 API Key（或应用维度）做 QPS/每日调用量限制；审计日志中区分 `channel=http_integration` 与 `channel=http`。

---

## 四、方案 B：嵌入（iframe / 聊天气泡）

### 4.1 iframe 嵌入

- **对话页 URL** 已存在：例如 `https://<marsagent-domain>/chat` 或 `https://<marsagent-domain>/chat?instance_id=<id>`。
- 其他系统页面中直接使用：
  ```html
  <iframe src="https://<marsagent-domain>/chat?instance_id=xxx" width="100%" height="600" />
  ```
- **登录**：若 MarsAgent 侧要求登录，可考虑：
  - 为「嵌入场景」单独开一个**免登 URL**（通过 query 传入一次性 token 或由父站与 MarsAgent 约定 SSO），或
  - 父站先调 MarsAgent 登录接口拿 JWT，再通过 postMessage 把 token 传给 iframe 内页（需前端配合）。

### 4.2 聊天气泡（类似 Dify script 嵌入）

- 提供一段 **script 标签**，其他站点引入后，在页面角落展示「聊天气泡」按钮；点击后弹出小窗或侧边栏，加载 MarsAgent 对话页（或专用「嵌入对话」精简页）。
- 实现方式：MarsAgent 提供 `https://<marsagent-domain>/embed.js`，脚本内动态插入 iframe 或浮层，并通过 **postMessage** 与父页通信（如传递 token、主题、语言等）。
- **安全**：建议配置「允许嵌入的域名白名单」（如 CSP frame-ancestors 或后端校验 Referer），避免被任意站点嵌套滥用。

### 4.3 实现要点

- 前端：新增或复用「嵌入用」对话页/组件；可选 `embed.js` 与白名单配置。
- 后端：若做免登或 token 注入，需增加一次性的「嵌入用 token」签发与校验（可选，与方案 A 的 API Key 或 JWT 结合）。

### 4.4 已实现（aPaaS 嵌入）

- **聊天气泡**：`frontend/public/embed.js`，第三方页引入后右下角显示按钮，点击打开浮层 iframe 对话；支持 `data-instance-id` 指定智能体实例（如项目管理智能体）。
- **允许被嵌入**：`frontend/next.config.mjs` 中配置 `Content-Security-Policy: frame-ancestors`，已包含 aPaaS 业务线域名（如 `apaas-prod.definesys.cn:30679`）。
- **操作说明**：见 [aPaaS 嵌入项目管理智能体](../runbook/apaas-嵌入项目管理智能体.md)。

---

## 五、方案 C：通用 Webhook 入站

### 5.1 行为说明

- MarsAgent 提供**通用 Webhook 入站**：任意外部系统（不限于某一产品）均可配置一个「集成应用」，获得独立 URL 与密钥。
- 外部系统向该 URL **POST** 请求体：`message`、可选 `conversation_id` / `user`、可选 `agent_instance_id`。
- 鉴权：请求头携带签名（如 `X-Webhook-Signature: HMAC(message_body, secret)`），MarsAgent 校验通过后执行编排，将 `response` 等写回响应；多轮对话可通过 `conversation_id` 映射到内部 `session_id`。

### 5.2 实现要点

- 新增路由：如 `POST /api/v1/integration/webhook` 或 `/api/v1/integration/webhook/{app_id}`。
- 配置存储：Webhook 应用 id、密钥（或密钥引用）、允许的 instance 范围等。
- 会话映射：按 `conversation_id`（或类似字段）映射到 MarsAgent 的 `session_id`，便于多轮对话。

---

## 六、与 Dify 的简要对比

| 能力 | Dify | MarsAgent 现状 | 本方案后 |
|------|------|----------------|----------|
| API 调用（API Key） | ✅ 应用级 API Key，/v1/chat-messages 等 | ❌ 仅 JWT | ✅ 方案 A |
| iframe 嵌入 | ✅ | ✅ 可直接用现有 /chat URL | 可选免登/白名单 |
| 聊天气泡 / script 嵌入 | ✅ | ❌ | ✅ 方案 B |
| Webhook 入站 | 部分（HTTP 节点等） | ❌ 无通用入口 | ✅ 方案 C |

---

## 七、推荐实施顺序

1. **方案 A（API Key 鉴权）**：先做「集成应用 + API Key」与 chat 接口的双鉴权（JWT 或 API Key），这样任意系统都能用 Key 调对话，无需用户密码。
2. **方案 C（通用 Webhook）**：新增通用 webhook 配置与路由，供任意外部系统「POST 一条消息并拿回复」。
3. **方案 B（嵌入）**：再做 iframe 白名单/免登与聊天气泡 script，提升在「其他站点内嵌」的体验。

---

## 八、涉及模块与文档

- **后端**：`marsagent/routers/chat.py`（鉴权分支）、新增或扩展「集成/API Key」配置与存储、可选 `marsagent/routers/integration.py`（webhook 路由）。
- **前端**：能力接入或系统设置中「集成应用 / API Key」管理；可选嵌入页与 `embed.js`。
- **配置**：API Key、Webhook 密钥的存储与轮换策略；嵌入域名白名单。
- **文档**：对外提供「开放 API 说明」（接口、鉴权、限流、示例），以及「嵌入指南」（iframe / script 用法）。

---

*文档创建于 2026-02-22，供项目经理与后续开发（含 Claude）落地参考。*
