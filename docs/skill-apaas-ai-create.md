# Skill: 得帆云 aPaaS AI 功能创建

## 概述

通过 API 调用得帆云 aPaaS 平台的"AI 功能创建"能力，实现从自然语言需求描述到低代码应用功能的自动生成。整个流程分为两步：

1. **设计文档生成**（design）：用户输入需求描述 → AI 生成设计文档（表单字段、流程、权限、字典等）
2. **功能生成**（generate）：将设计文档提交 → 平台自动创建表单、流程、角色、字典等资源

## 前置条件

- 已登录 aPaaS 平台，持有有效 JWT token
- 已创建目标应用（需要 appId）
- 已知租户 ID（tenantId）

## 认证方式

所有请求需携带 Cookie 中的登录态（JWT），或在请求体中传入 `token` 字段。

---

## API 1: 获取可用模型列表

```
POST {baseUrl}/apaas/aigc/api/model-providers/active
Content-Type: application/json
```

**请求体：**
```json
{
  "modelCategories": ["LLM"],
  "modelFeatures": []
}
```

**响应（关键字段）：**
```json
{
  "code": "ok",
  "data": [
    {
      "id": 5,
      "name": "阿里通义千问",
      "code": "PR_8E418C0C92",
      "baseUrl": "https://dashscope.aliyuncs.com/compatible-mode",
      "aiModels": [
        {
          "modelName": "qwen3-max",
          "modelCode": "qwen3-max",
          "modelCategories": ["LLM"],
          "modelFeatures": ["FEATURE_FUNCTION_CALL"],
          "maxTokens": 65536,
          "stream": true
        }
      ]
    }
  ]
}
```

**用途：** 获取 `providerCode` 和 `modelCode`，供后续接口使用。

---

## API 2: 第一步 — 生成设计文档（design）

```
POST {baseUrl}/apaas/aigc/api/apaas/chat/stream/system/design
Content-Type: application/json
```

**请求体：**
```json
{
  "chatId": "<uuid，前端生成的会话ID>",
  "userContext": "创建一个员工请假管理功能，包含请假申请表单和请假记录列表",
  "fileNameList": [],
  "providerCode": "PR_8E418C0C92",
  "modelCode": "qwen3-max"
}
```

**响应：** SSE 流式返回，格式为 `data:{json}\n\n`，最终拼接出完整的设计文档（Markdown 格式），包含：
- 主表设计（字段名称、字段类型、组件类型、字段设置、业务规则、默认值、字典值等）
- 子表设计（如有）
- 流程设计（审批节点、审批人、流转规则、按钮等）
- 权限设计（功能权限、数据权限）
- 业务事件（触发类型、触发方式、事件功能）
- 角色 & 字典配置

**SSE 事件类型：**
- `status: "START"` — 开始
- `status: "RUNNING"` — 进行中，content 为设计文档片段
- `status: "COMPLETE"` — 完成

---

## API 3: 第二步 — 执行功能生成（generate）

```
POST {baseUrl}/apaas/aigc/api/apaas/chat/stream/system/generate
Content-Type: application/json
```

**请求体：**
```json
{
  "requireDocument": "<第一步生成的完整设计文档，Markdown格式>",
  "generateId": "<uuid，本次生成的唯一标识>",
  "token": "<JWT token>",
  "providerCode": "PR_8E418C0C92",
  "modelCode": "qwen3-max",
  "appId": "813038885461295104",
  "tenantId": "768512414927814657",
  "dataSetQueryDto": {
    "createSourceId": "<appId>",
    "createSourceType": "app",
    "folder": false
  }
}
```

**响应：** SSE 流式返回，包含多个步骤的执行结果：

1. `resourceType: "PLAN_DESIGN"` — 解析设计文档，生成执行计划
2. `resourceType: "PUBLIC_ROLE_DICTIONARY"` — 创建角色和字典
3. `resourceType: "MAIN_SUB_TABLE_DESIGN"` — 创建表单（主表/子表）
4. `resourceType: "PROCESS_DESIGN"` — 创建流程
5. `resourceType: "PERMISSION_DESIGN"` — 配置权限
6. `resourceType: "BUSINESS_EVENT_DESIGN"` — 配置业务事件

每个步骤返回 `taskId`，可用于后续查询。

---

## API 4: 查询生成历史

```
GET {baseUrl}/apaas/aigc/api/apaas/chat/generateFormConfigHistoryList?generateId={generateId}
```

**响应：**
```json
[
  {
    "id": 1272,
    "formId": "699979bff080a4577eca5798",
    "formName": "员工请假申请表单",
    "menuId": "813098778063011840",
    "processId": "699979c7f080a4577eca57ba",
    "generateId": "0b3a64631c8b159a65d658cc3a15cbbb",
    "taskId": "a872e569-da63-44b7-b748-5bb50a613913"
  }
]
```

---

## 完整调用流程

```
1. POST /model-providers/active          → 获取 providerCode + modelCode
2. POST /chat/stream/system/design       → 输入需求，获取设计文档
3. [可选] 用户审核/修改设计文档
4. POST /chat/stream/system/generate     → 提交设计文档，自动创建功能
5. GET  /generateFormConfigHistoryList   → 查询创建结果（formId, menuId 等）
```

---

## 在 MarsAgent 中的使用

低代码搭建 Agent（Lowcode Builder Agent）可以：

1. 接收用户的自然语言需求（如"帮我创建一个员工请假管理功能"）
2. 调用 API 2 生成设计文档
3. 将设计文档展示给用户确认
4. 调用 API 3 执行生成
5. 返回生成结果（表单链接、菜单ID等）

---

## 环境信息

| 项目 | 值 |
|------|-----|
| 基础 URL | `https://apaas-dev8.dfy.definesys.cn` |
| 租户 ID | `768512414927814657` |
| 推荐模型 | `qwen3-max`（providerCode: `PR_8E418C0C92`） |
| 备选模型 | `qwen-max-latest`, `qwen3-max-preview`, `deepseek-v3.1` |
