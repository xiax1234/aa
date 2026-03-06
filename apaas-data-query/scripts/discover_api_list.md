# aPaaS 能力发现 - API 列表

> 由 `run_discover.py` / `discover_apaas_capabilities.py` 自动生成。  
> 环境: https://apaas-dev8.dfy.definesys.cn/app/dragonfly/crm/

| 能力 key | 中文名 | 状态 | 说明 |
|----------|--------|------|------|
| menu_v2 | 菜单目录查询(v2) | ok | 返回 25 项 |
| menu_legacy | 菜单目录查询(旧) | ok | 返回 18 项 |
| list_view_tab | 列表视图TabId | ok | tabId=697087ada9df5a15873d142d |
| form_components | 表单字段/组件列表 | ok | 字段数=17 |
| form_list_query | 表单列表分页查询 | ok | total=0 |
| form_detail | 表单单条详情 | ok | 无数据可查详情 |
| form_save | 表单新增/编辑 | skip | 写操作仅探测接口存在，不真实执行 |
| form_delete | 表单单条删除 | skip | 写操作仅探测接口存在，不真实执行 |
| form_batch_delete | 表单批量删除 | skip | 写操作仅探测接口存在，不真实执行 |
| todo_list | 待办/任务列表 | error | HTTP 500 Request method 'POST' not supported |
| todo_count | 待办数量 | error | HTTP 200 返回 HTML |
| process_instance_list | 流程实例列表 | error | HTTP 500 POST not supported |
| process_definition_list | 流程定义列表 | error | HTTP 500 POST not supported |
| approve | 流程审批-同意 | error | HTTP 500 POST not supported |
| reject | 流程审批-拒绝 | error | HTTP 500 POST not supported |
| transfer | 流程审批-转交 | error | HTTP 500 POST not supported |
| my_pending | 我的待办 | error | HTTP 500 POST not supported |
| my_done | 已办查询 | error | HTTP 500 POST not supported |
| export_excel | 导出Excel | error | HTTP 500 POST not supported |
| message_list | 消息/通知列表 | error | HTTP 200 返回 HTML |
| org_tree | 组织架构/部门树 | error | HTTP 200 返回 HTML |
| user_list | 用户列表 | error | HTTP 200 返回 HTML |
| form_config_detail | 表单配置详情 | error | HTTP 200 返回 HTML |
| print_preview | 打印/预览 | error | HTTP 200 返回 HTML |
| attachment_upload | 附件上传 | error | HTTP 500 POST not supported |
| attachment_download | 附件下载 | error | HTTP 200 返回 HTML |
| process_start | 流程发起 | error | HTTP 500 POST not supported |
| process_withdraw | 流程撤回 | error | HTTP 200 code=warning 没有权限 |
| process_cc | 抄送 | error | HTTP 500 POST not supported |

**状态说明**: `ok`=可用 `skip`=未执行(如写操作) `error`=请求失败或路径/方法不对

**已实现路径**（见 `query_apaas.py`）:
- 菜单: POST `/xdap-app/menu/v2/query/appMenu`、`/xdap-app/menu/query/allAppMenu`
- 列表视图: GET `/xdap-app/form/query/listPageViewIdsByFormId`
- 表单组件: GET `/xdap-app/formConfig/query/listAllComponents`
- 列表数据: POST `/xdap-app/business/v2/query/listPageBusinessData`
- 详情: GET `/xdap-app/business/v2/query/detailBusinessData`
- 保存: POST `/xdap-app/v2/form/save`
- 删除: GET `/xdap-app/v2/form/delete`、POST `/xdap-app/v2/form/batch/delete`
