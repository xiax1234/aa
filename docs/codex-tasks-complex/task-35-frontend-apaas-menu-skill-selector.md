# Task-35: aPaaS 智能体实例级菜单绑定 & Skill 选择器 UI

## 背景

后端已完成 aPaaS 智能体的精准化改造：

1. 智能体实例 config 新增 `bound_apaas_menus` 和 `bound_skills` 字段
2. agent 执行时按实例绑定的菜单缩小搜索空间（从 22 个菜单缩到 2-3 个）
3. agent 执行时自动匹配 skill（form_query/form_create/form_update/form_delete/todo_list 等）
4. CUD 操作（新增/修改/删除）走确认流程，返回字段信息让用户补充数据

前端需要在智能体配置页面支持菜单和 skill 的选择。

## 已有后端 API

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/v1/apaas/{system_id}/menus` | 获取系统菜单树 |
| GET | `/api/v1/apaas/{system_id}/skills` | 获取系统 skills 列表 |
| PUT | `/api/v1/agents/instances/{id}` | 更新实例配置（含 config） |

### config 新增字段

```json
{
  "bound_apaas": ["apaas_business"],
  "bound_apaas_menus": {
    "apaas_business": ["项目收入管理", "合同管理"]
  },
  "bound_skills": ["apaas_apaas业务线_form_query", "apaas_apaas业务线_form_create"]
}
```

- `bound_apaas_menus`: `{system_id: [菜单名列表]}`，空对象或不传 = 不限制（使用系统级白名单）
- `bound_skills`: skill id 列表，空数组或不传 = 全部 skill 可用

## 前端任务

### P0: 智能体配置页 — 菜单选择器

- [ ] 在智能体配置详情页的「aPaaS 系统绑定」区域，绑定系统后展开菜单选择
- [ ] 调用 `GET /api/v1/apaas/{system_id}/menus` 获取该系统的菜单树
- [ ] 展示为可勾选的树形列表（menuName + menuType 标签）
- [ ] 勾选结果写入 `config.bound_apaas_menus[system_id]`
- [ ] 不勾选任何菜单 = 使用系统级白名单（allowed_menus），在 UI 上标注"使用系统默认"
- [ ] 保存时随 config 一起提交

### P1: 智能体配置页 — Skill 选择器

- [ ] 在菜单选择器下方，展示该系统可用的 skills 列表
- [ ] 调用 `GET /api/v1/apaas/{system_id}/skills` 获取
- [ ] 按 category 分组展示：表单CRUD、待办管理、流程操作、平台管理
- [ ] 每个 skill 显示：名称、描述、operations 标签、risk_level 标签
- [ ] 高风险 skill（risk_level=high）用红色标签标注
- [ ] 勾选结果写入 `config.bound_skills`
- [ ] 不勾选 = 全部可用

### P1: CUD 操作确认交互

- [ ] 当 agent 返回 `data.crud_intent` 为 create/update/delete 时，前端展示确认卡片
- [ ] 确认卡片包含：操作类型、目标菜单、字段列表
- [ ] create 时展示字段输入表单（基于 `data.fields` 动态生成）
- [ ] update 时展示"目标记录"输入 + "修改字段"输入
- [ ] delete 时展示确认按钮 + 警告文案
- [ ] 用户确认后，前端发送确认消息（带结构化数据）给 agent 继续执行

### P2: Skill 执行日志增强

- [ ] 在执行步骤面板中，展示 `metadata.matched_skill` 和 `metadata.crud_intent`
- [ ] 让用户能看到"这次查询走的是哪个 skill"

## 注意事项

- `bound_apaas_menus` 的 key 是 system_id（如 "apaas_business"），value 是菜单名字符串数组
- 菜单名必须精确匹配系统返回的 `menuName`，不要做模糊处理
- skills API 返回的 `scope_menus` 字段可用于展示"这个 skill 覆盖哪些菜单"
- 当前 CUD 操作只走到确认流程，实际写入执行会在后续迭代中补齐 api_client 方法
