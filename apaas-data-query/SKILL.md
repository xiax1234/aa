---
name: apaas-data-query
description: Query and manage business data from aPaaS low-code platforms (DefinesYS/得帆云). Handles login authentication (RSA encryption), menu discovery, form CRUD operations via REST APIs. Use when the user asks to open an aPaaS system, query data, count records, list any business data, create/edit/delete records, or interact with a low-code platform at apaas-*.dfy.definesys.cn or apaas-prod.definesys.cn.
---

# aPaaS 低代码平台数据查询与管理

## 概述

通过 REST API 对得帆云 (aPaaS) 低代码平台进行登录认证和业务数据 CRUD。流程：**环境探测 → 登录认证 → 菜单发现 → 表单定位 → 数据操作**。

## 前置依赖

```bash
pip3 install requests pycryptodome --trusted-host pypi.org --trusted-host files.pythonhosted.org
```

## 步骤 1：环境探测

从前端配置文件获取关键环境变量。

### 1.1 URL 格式

aPaaS 系统有两种 URL 格式，与环境无关，取决于部署配置：

| 格式 | 示例 |
|------|------|
| 含 tenant/app 路径 | `https://apaas-dev8.dfy.definesys.cn/app/dragonfly/smart-dispatch/` |
| 仅 `/app/` | `http://apaas-prod.definesys.cn:30679/app/`（env.tmpl.js 中 tenant_code/app_code 为空） |

### 1.2 解析环境配置

```python
import requests, urllib3, re
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

session = requests.Session()
session.verify = False

# 根据 URL 格式确定配置路径
# 格式1: {base_url}/app/{tenant_code}/{app_code}/config/env.tmpl.js
# 格式2: {base_url}/app/config/env.tmpl.js
env_resp = session.get(f"{base_url}/app/{tenant_code}/{app_code}/config/env.tmpl.js")
```

从 `env.tmpl.js` 提取关键变量：

| 变量 | 用途 |
|------|------|
| `VUE_APP_BASE_DOMAIN` | API 基础域名 |
| `VUE_APP_TENANT_ID` | 租户 ID |
| `VUE_APP_APP_ID` | 应用 ID |
| `VUE_APP_TENANT_CODE` | 租户代码（可能为空） |
| `VUE_APP_APP_CODE` | 应用代码（可能为空） |
| `VUE_APP_ENCRYPT_CODE` | `DO_ENCRYPT` 时密码需 RSA 加密 |

### 1.3 API 基础路径探测

⚠️ **关键**：不同环境的 API 路径不同，需自动探测：

```python
# 候选路径（按优先级）
candidates = [
    f"{base_url}/apaas/backend/{tenant_code}/{app_code}",  # 有 tenant/app 时
    f"{base_url}/apaas/backend",                             # 无 tenant/app 时
    base_url,                                                 # 直接根路径
]

# 用登录接口探测哪个路径可用
for api_base in candidates:
    resp = session.post(f"{api_base}/xdap-app/app/login", json=login_data)
    if resp.json().get('code') == 'ok':
        break  # 找到可用路径
```

## 步骤 2：登录认证

### 2.1 RSA 加密密码

当 `VUE_APP_ENCRYPT_CODE == "DO_ENCRYPT"` 时：

```python
import base64
from Crypto.PublicKey import RSA
from Crypto.Cipher import PKCS1_v1_5

pub_resp = session.get(f"{base_url}/app/{tenant_code}/{app_code}/apaasRsa.pub")
pub_key_b64 = pub_resp.text.strip()
pem_key = f"-----BEGIN PUBLIC KEY-----\n{pub_key_b64}\n-----END PUBLIC KEY-----"

rsa_key = RSA.import_key(pem_key)
cipher = PKCS1_v1_5.new(rsa_key)
encrypted = cipher.encrypt(password.encode('utf-8'))
encrypted_b64 = base64.b64encode(encrypted).decode('utf-8')
```

### 2.2 调用登录接口

```python
login_url = f"{api_base}/xdap-app/app/login"
login_data = {
    "account": username,
    "password": encrypted_b64,  # RSA 加密后
    "type": "account",          # 固定值
    "appId": app_id,
    "tenantId": tenant_id
}
resp = session.post(login_url, json=login_data)
token = resp.json()['data']['token']
```

### 2.3 构造请求头

后续所有 API 必须携带：

```python
import time
headers = {
    "xdaptoken": token,
    "xdaptenantid": tenant_id,
    "xdaptimestamp": str(int(time.time() * 1000)),
    "Content-Type": "application/json",
    "Accept-Language": "zh-CN",
}
```

## 步骤 3：菜单发现

### 3.1 获取完整菜单树（推荐，v2 API）

**务必优先使用 v2 API**，返回包含 `GROUP` 分组的完整菜单树：

```python
menu_url = f"{api_base}/xdap-app/menu/v2/query/appMenu"
resp = session.post(menu_url, headers=headers, json={"appId": app_id})
menus = resp.json()['data']
```

> ⚠️ 旧 API `/xdap-app/menu/query/allAppMenu` **只返回顶层菜单**，会丢失 GROUP 分组内的子菜单。如果找不到目标菜单，一定改用 v2 API。

### 3.2 菜单字段说明

| 字段 | 说明 |
|------|------|
| `id` | menuId，查询数据时需要 |
| `menuName` | 菜单名称 |
| `menuType` | `GROUP`=分组, `MODEL`=数据表单, `QUOTE`=引用表单, `MENU`=自定义, `REPORT`=报表, `TODO`=待办 |
| `formId` | 关联的表单 ID |
| `submenus` | 子菜单列表（GROUP 的子菜单在此） |

**匹配策略**：根据关键词在 `menuName` 中模糊匹配，需**递归遍历** `submenus`。

## 步骤 4：获取表单视图 ID (tabId)

```python
view_url = f"{api_base}/xdap-app/form/query/listPageViewIdsByFormId"
resp = session.get(view_url, headers=headers, params={"formId": form_id, "appId": app_id})
tab_id = resp.json()['data'][0]['tabId']
```

## 步骤 5：查询业务数据

```python
data_url = f"{api_base}/xdap-app/business/v2/query/listPageBusinessData"
payload = {
    "appId": app_id, "formId": form_id, "menuId": menu_id,
    "tabId": tab_id, "page": 1, "pageSize": 200,
    "searchConditions": {}
}
resp = session.post(data_url, headers=headers, json=payload)
total = resp.json()['total']
records = resp.json()['table']
```

### 字段名映射

返回的字段名是 hash，需获取映射：

```python
config_url = f"{api_base}/xdap-app/formConfig/query/listAllComponents"
resp = session.get(config_url, headers=headers, params={"formId": form_id, "appId": app_id})
field_map = {c['uuid']: c['label'] for c in resp.json()['data'] if c.get('uuid') and c.get('label')}
```

### 数据值类型

- 字符串 → 文本字段
- `{id, label, color}` 对象 → 下拉选项（显示 `label`）
- `[{id, account, username}]` 数组 → 人员选择
- 数字 → 数值字段
- `documentId` → 记录唯一标识

### 分页查询

```python
import math
total_pages = math.ceil(total / page_size)
all_records = []
for page in range(1, total_pages + 1):
    payload['page'] = page
    resp = session.post(data_url, headers=headers, json=payload)
    all_records.extend(resp.json()['table'])
```

### 查询单条详情（GET）

```python
detail_url = f"{api_base}/xdap-app/business/v2/query/detailBusinessData"
resp = session.get(detail_url, headers=headers, params={
    "formId": form_id, "documentId": document_id, "appId": app_id
})
```

## 步骤 6：新增/编辑数据

```python
save_url = f"{api_base}/xdap-app/v2/form/save"
payload = {
    "formId": form_id,
    "documentId": "",       # 新增为空，编辑传已有值
    "rowId": "",            # 新增为空，编辑传已有值
    "data": {
        "uuid_1": "文本值",
        "uuid_2": "option_id",      # 下拉选项传 id
        "uuid_3": "2027-12-31",     # 日期传 YYYY-MM-DD
        "uuid_4": 95.0,             # 数字直接传
    },
    "tableData": {}
}
resp = session.post(save_url, headers=headers, json=payload, timeout=30)
```

### 字段值格式

| 组件类型 | 传值格式 | 示例 |
|---------|---------|------|
| 文本 `FORM_TEXT_INPUT` | 字符串 | `"ENG-003"` |
| 下拉单选 `FORM_SELECT_INPUT_SINGLE` | 选项 id | `"normal_sjdh"` |
| 日期 `FORM_DATEPICK_INPUT` | `YYYY-MM-DD` | `"2027-12-31"` |
| 数字 `FORM_NUMBER_INPUT` | 数字 | `95.0` |
| 自动编号 `FORM_DOCUMENT_NUMBER` | 不传 | — |
| 数据选择器 `FORM_DATA_SELECTOR_SINGLE` | 结构化对象 | `{id, name, extra}` |

### 数据选择器格式

```python
data_selector_value = {
    "id": target_row['id'],
    "name": "显示文本",
    "extra": {**target_row, "formId": target_form_id}
}
```

## 步骤 7：删除数据

```python
# 单条删除（GET）
resp = session.get(f"{api_base}/xdap-app/v2/form/delete", headers=headers,
    params={"formId": form_id, "documentId": document_id})

# 批量删除（POST）
resp = session.post(f"{api_base}/xdap-app/v2/form/batch/delete", headers=headers,
    json={"formId": form_id, "documentIds": ["id1", "id2"]})
```

## 完整工具类

可复用的 Python 客户端：[scripts/query_apaas.py](scripts/query_apaas.py)

## 常见问题

| 错误 | 原因 | 解决 |
|------|------|------|
| `APPID_EMPTY` | 未传 appId/tenantId | 确保从 env.tmpl.js 获取 |
| `参数错误` | type 值不对 | type 应为 `"account"` |
| `Full authentication is required` | API 基础路径不对 | 尝试其他候选路径 |
| `tabId不合法` | 缺少 tabId | 先调用 listPageViewIdsByFormId |
| `Illegal request` | 缺少 headers | 确保携带 xdaptoken + xdaptenantid + xdaptimestamp |
| `Request method 'X' not supported` | HTTP 方法错 | 菜单/数据查询用 POST，视图/详情用 GET |
| 菜单搜索找不到 | 使用了旧 API | 改用 v2 API `/menu/v2/query/appMenu` |
