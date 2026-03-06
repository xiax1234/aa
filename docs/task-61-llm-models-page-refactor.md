# Task-61: 大模型管理页面重构优化

## 目标文件

`frontend/src/app/llm-models/page.tsx`

## 背景

当前大模型管理页面（`/llm-models`）功能可用，但代码全堆在一个 300+ 行的组件里，UX 也有几个明显短板。需要重构代码结构并优化交互体验。

## 改动清单

### 1. 拆分组件

把 `page.tsx` 拆成以下子组件（放在 `frontend/src/app/llm-models/` 或 `frontend/src/components/llm-models/` 目录下）：

- `ModelList.tsx` — 模型列表展示（含分组逻辑）
- `ModelFormModal.tsx` — 添加/编辑模型的 Modal 弹窗（替代当前内联表单）
- `UsageAudit.tsx` — 调用记录面板（表格 + 筛选 + 分页）

`page.tsx` 只做数据加载和状态协调。

### 2. 模型按类型分组展示

当前 8 个模型平铺，chat/vision/video/image/coding 混在一起。改为：

- 按 `model_type` 字段分组（如 chat、vision、video、image、coding）
- 每组一个小标题，标题旁显示该类型当前活动模型名
- 组内模型卡片保持现有样式

### 3. 修复类型定义

当前代码到处用 `(m as ModelRow & { max_tokens?: number })` 这种强转。改为：

- 在 `SystemModel` 类型（`@/lib/api` 中）补全 `base_url`、`api_key_masked`、`provider`、`model`、`max_tokens`、`temperature`、`supports_multimodal`、`status`、`model_type` 等字段
- 删掉页面里所有 `as` 强转

### 4. 表单改为 Modal

- 添加/编辑都用 Modal 弹窗，不再内联展开
- Modal 中补全所有可配置字段：`provider`、`max_tokens`、`temperature`、`supports_multimodal`、`model_type`
- 编辑时 `model_id` 只读

### 5. 调用记录加分页和时间范围

当前硬编码 `limit: 80`，无分页，时间写死 24h。改为：

- 加分页控件（每页 20 条，上一页/下一页）
- 加时间范围选择器（1h / 6h / 24h / 7d）
- 移动端表格改为卡片视图（`@media` 或 tailwind `md:` 断点）

### 6. 错误处理

- `load()` 里 `.catch(() => {})` 改为设置 error 状态并在 UI 上显示重试提示
- 首次加载失败要有明确的错误提示

### 7. useEffect 依赖修复

- `loadUsage` 的 useEffect 去掉 eslint-disable，正确声明依赖
- 筛选条件变化时加 300ms debounce，避免快速切换时重复请求

## 不要改的

- 后端 API 接口不动
- 现有功能不删减，只重构和增强
- 保持现有 CSS 变量体系（`var(--bg)` / `var(--primary)` 等）

## 验收标准

- `npm run build` 无报错
- 页面功能与现有一致，模型 CRUD / 测试联通 / 设为活动 / 调用记录 全部正常
- 模型按类型分组显示
- 表单为 Modal 弹窗
- 调用记录有分页和时间范围筛选
