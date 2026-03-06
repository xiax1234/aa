# Task-34: Agent-Main 规则健康检查 UI

## 背景

后端已完成规则健康检查 API（`marsagent/core/agent_main_rules.py` 中新增 `check_agent_main_rules()`），需要前端配合展示。

## 已有后端 API

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/v1/system/agent-main-rules/check` | 规则健康检查 |

### 响应结构

```json
{
  "rule_count": 10,
  "enabled_count": 8,
  "warning_count": 5,
  "warnings": [
    {
      "level": "error",
      "type": "duplicate_id",
      "message": "规则ID重复：apaas_invoice_monthly_issued",
      "rule_indices": [0, 7]
    },
    {
      "level": "warning",
      "type": "keyword_subset",
      "message": "规则 A 的关键词是 B 的子集，优先级低的规则可能永远不会触发",
      "rule_indices": [2, 3]
    },
    {
      "level": "info",
      "type": "missing_examples",
      "message": "规则 xxx 缺少触发示例，建议补充以提升语义匹配准确度",
      "rule_indices": [1]
    }
  ]
}
```

### warning level 说明

| level | 含义 | 建议展示 |
|-------|------|----------|
| `error` | 会导致规则冲突或失效 | 红色标记，必须修复 |
| `warning` | 可能导致意外行为 | 黄色标记，建议修复 |
| `info` | 优化建议 | 灰色/蓝色提示 |

### warning type 说明

| type | 含义 |
|------|------|
| `duplicate_id` | 规则 ID 重复 |
| `duplicate_intent` | 意图字段重复 |
| `duplicate_keywords` | 同 agent_type 下关键词完全相同 |
| `keyword_subset` | 关键词子集包含，可能导致低优先级规则永远不触发 |
| `missing_keywords` | 缺少触发关键词 |
| `missing_examples` | 缺少触发示例 |

## 前端任务

### P0: 规则列表页健康检查入口

- [ ] 在 Agent-Main 编排规则页面顶部添加「健康检查」按钮
- [ ] 点击后调用 `GET /api/v1/system/agent-main-rules/check`
- [ ] 以弹窗或侧边栏展示检查结果
- [ ] 按 level 分组或排序：error 在最上面，info 在最下面
- [ ] 每条 warning 的 `rule_indices` 对应规则列表中的行号，点击可高亮/跳转到对应规则

### P1: 保存时自动检查

- [ ] 在 PUT `/api/v1/system/agent-main-rules` 保存规则后，自动调用 check 接口
- [ ] 如果有 error 级别的 warning，在保存成功提示旁显示红色警告徽标
- [ ] 如果只有 warning/info，显示黄色提示："保存成功，但有 N 条优化建议"

### P2: 规则编辑器内联提示

- [ ] 在单条规则的编辑表单中，如果该规则涉及 warning，在对应字段旁显示提示图标
- [ ] 例如：关键词字段旁提示"与规则 xxx 关键词完全相同"

## 注意事项

- check 接口不需要管理员权限（只读），但规则页面本身已经是管理员才能访问
- `rule_indices` 是 0-based 索引，对应 rules 数组的下标
- 检查是实时的，每次调用都基于当前已保存的规则文件
