# Task-33: 数据源 Schema 浏览 UI

## 背景

后端已完成数据源 Schema 自动发现 API（`marsagent/routers/datasources.py` 中新增），需要前端配合展示。

## 已有后端 API

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/v1/datasources/{ds_id}/schema` | 获取完整 Schema |

### 响应结构

```json
{
  "datasource_id": "xxx",
  "datasource_name": "数字员工数据库",
  "database": "mars_db",
  "table_count": 12,
  "tables": [
    {
      "name": "employees",
      "comment": "员工表",
      "display_name": "员工",
      "business_comment": "员工基础信息表",
      "columns": [
        {
          "name": "id",
          "type": "int(11)",
          "nullable": false,
          "comment": "主键"
        }
      ],
      "primary_keys": ["id"]
    }
  ]
}
```

## 前端任务

### P0: 数据源详情页 Schema 面板

- [ ] 在「数据源管理」的数据源详情页中，新增「Schema 浏览」Tab 或折叠面板
- [ ] 调用 `GET /api/v1/datasources/{ds_id}/schema` 获取数据
- [ ] 左侧展示表列表（表名 + display_name + 字段数），支持搜索过滤
- [ ] 点击某张表，右侧展示字段详情：字段名、类型、是否可空、注释、是否主键
- [ ] 加载中显示 loading 状态（大库可能需要几秒）

### P1: 智能体配置页数据源绑定增强

- [ ] 在智能体配置的「数据源绑定」区域，绑定数据源后可展开查看该数据源的表结构
- [ ] 复用 Schema API，帮助配置者了解数据源里有什么表和字段
- [ ] 当前绑定区域有截断 bug（之前已发现），一并修复

### P2: Schema 信息复制

- [ ] 支持一键复制某张表的 Schema 为文本格式（方便粘贴到 Skills 操作手册或 prompt 中）
- [ ] 格式参考 `db_tools.py` 中 `get_schema_text()` 的输出风格

## 注意事项

- Schema API 需要管理员权限（Authorization header）
- `display_name` 和 `business_comment` 来自 catalog 配置，可能为空字符串
- 响应中 `columns` 数组已按数据库字段顺序排列，前端无需重排
