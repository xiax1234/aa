# aPaaS 数据查询 - Cursor Agent Skill

让 Cursor AI 能够直接登录得帆云 aPaaS 低代码平台，进行表单数据的查询、新增、编辑、删除操作。

## 安装方法

将整个 `apaas-data-query` 文件夹复制到你的 Cursor skills 目录：

```bash
cp -r apaas-data-query ~/.cursor/skills/
```

安装 Python 依赖：

```bash
pip3 install requests pycryptodome
```

## 安装后效果

安装完成后，你可以直接在 Cursor 中用自然语言操作 aPaaS 平台：

- "登录 https://apaas-xxx.dfy.definesys.cn/app/xxx/xxx/ 账号 xxx 密码 xxx，查一下工程师数据"
- "帮我看看工单列表有多少条记录"
- "查询项目收入管理的数据并做分析"
- "新增一条工程师记录，姓名张三，评分 85"
- "删除编号 ENG-005 的记录"

## 支持的功能

| 功能 | 说明 |
|------|------|
| 登录认证 | RSA 加密密码，自动探测 API 路径 |
| 菜单发现 | v2 API 支持分组菜单递归搜索 |
| 数据查询 | 分页查询、全量查询、单条详情 |
| 字段映射 | 自动将 hash 字段名转为中文 |
| 新增/编辑 | 支持各种字段类型 |
| 删除 | 单条删除、批量删除 |

## aPaaS 能力发现（推荐先跑一遍）

用你的环境地址和账号**自动探测**当前系统开放了哪些 API，便于 agent 按能力路由（待办、审批、菜单、列表、表单 CRUD、导出等）。

```bash
# 在项目根目录执行（使用 venv）
APAAS_URL="https://apaas-dev8.dfy.definesys.cn/app/dragonfly/crm/" \
APAAS_ACCOUNT="17621440039" \
APAAS_PASSWORD="definesys2019" \
.venv/bin/python apaas-data-query/scripts/discover_apaas_capabilities.py
```

或传参：`python apaas-data-query/scripts/discover_apaas_capabilities.py --url URL --account ACCOUNT --password PASSWORD`  
加 `--json` 可输出 JSON 供后续接入 agent 能力表。

探测的能力包括：菜单(v2/旧)、列表视图、表单字段/组件、列表查询、详情、增删改、待办/任务、流程实例/定义、审批(同意/拒绝/转交)、已办、导出、消息、组织架构、用户列表、附件、流程发起/撤回、抄送等；接口不存在或无权限会标为 not_found/forbidden。

## 文件结构

```
apaas-data-query/
├── SKILL.md              # Cursor Agent 技能说明（核心）
├── README.md             # 本文件
└── scripts/
    ├── query_apaas.py    # 可复用的 Python 客户端类
    └── discover_apaas_capabilities.py  # 能力发现脚本（先跑一遍拿到 API 清单）
```
