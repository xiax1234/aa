# Task 36: 前端 CUD 操作结果卡片升级

## 背景

后端 CUD 拦截逻辑已从"打开 iframe 让用户手填"升级为"直接通过 API 执行 CRUD 操作"。
现在 `agent_results.data` 中会返回新的字段结构，前端需要适配。

## 当前问题

`chat/page.tsx` 中的 `extractCrudConfirmation()` 和 CUD 渲染块仍然是旧逻辑：
- 只展示预填字段提示卡 + iframe 嵌入
- 没有处理 `crud_result: "success" | "failed" | "not_found"` 等新状态
- 没有展示操作成功/失败的结果卡片

## 需要做的

### 1. 更新 `CrudConfirmationPayload` 类型

```typescript
type CrudResultPayload = {
  crud_intent: "create" | "update" | "delete";
  crud_result?: "success" | "failed" | "not_found";  // 新增
  menu_name: string;
  fields?: string[];
  page_url?: string;
  detail_url?: string;           // 新增：成功后的详情页链接
  prefill_fields?: Record<string, string>;
  created_fields?: Record<string, string>;  // 新增：create 成功后的字段
  updated_fields?: Record<string, string>;  // 新增：update 成功后的字段
  deleted_count?: number;         // 新增：delete 成功的条数
  needs_more_info?: boolean;      // 新增：需要用户补充信息
  needs_confirm?: boolean;        // 新增：多条匹配需确认
  matches_preview?: string[];     // 新增：匹配记录预览
  error_detail?: string;          // 新增：失败原因
  document_id?: string;           // 新增
};
```

### 2. 渲染逻辑分支

根据 `crud_result` 渲染不同卡片：

#### `crud_result === "success"`
- 绿色成功卡片，显示 ✅ 图标
- 展示已创建/更新/删除的字段信息
- 如果有 `detail_url`，显示「查看详情」按钮（打开 iframe 或新窗口）
- delete 场景显示删除条数 + ⚠️ 不可恢复提示

#### `crud_result === "failed"`
- 红色失败卡片，显示 ❌ 图标
- 展示 `error_detail`
- 如果有 `page_url`，显示「手动操作」按钮（回退到 iframe）

#### `needs_more_info === true`
- 黄色提示卡片
- 展示可用字段列表
- 提示用户补充信息的示例格式
- 如果有 `page_url`，显示「手动填写」按钮

#### `needs_confirm === true`（update 多条匹配）
- 蓝色确认卡片
- 列出 `matches_preview` 中的匹配记录
- 每条记录旁边有「选择此条」按钮，点击后发送「更新第N条」

#### 无 `crud_result`（兼容旧逻辑）
- 保持现有 iframe 嵌入行为不变

### 3. 移除旧的 iframe 预填提示

当 `crud_result` 存在时，不再显示"请在下方页面中点击新增按钮"的蓝色提示卡。
iframe 只在以下场景展示：
- `needs_more_info === true` 且有 `page_url`（作为回退）
- `crud_result === "success"` 且有 `detail_url`（查看详情）
- 无 `crud_result`（旧逻辑兼容）

## 文件

- `frontend/src/app/chat/page.tsx` — 主要修改文件
  - `CrudConfirmationPayload` 类型（约 L104）
  - `extractCrudConfirmation()` 函数（约 L112）
  - CUD 渲染块（约 L1108-1155）

## 验证

- 后端返回 `crud_result: "success"` 时显示绿色成功卡
- 后端返回 `crud_result: "failed"` 时显示红色失败卡 + 手动操作按钮
- 后端返回 `needs_more_info: true` 时显示黄色提示 + 字段列表
- 后端返回 `needs_confirm: true` 时显示匹配列表 + 选择按钮
- 无 `crud_result` 时保持旧 iframe 行为（向后兼容）
