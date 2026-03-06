"""
aPaaS 低代码平台数据查询工具
支持得帆云 (DefinesYS) aPaaS 平台的登录认证和表单 CRUD 操作。

用法:
    client = APaaSClient("https://apaas-dev8.dfy.definesys.cn/app/dragonfly/smart-dispatch/")
    client.login("account", "password")
    menus = client.get_menus()
    data = client.query_form_data(form_id, menu_id)

依赖: pip3 install requests pycryptodome
"""

import requests
import urllib3
import base64
import time
import math
import json
import re

from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class APaaSClient:
    """得帆云 aPaaS 平台 API 客户端"""

    def __init__(self, system_url: str):
        """
        初始化客户端。

        Args:
            system_url: 系统访问地址，支持两种格式:
                - https://host/app/tenant_code/app_code/  (含租户/应用路径)
                - http://host:port/app/                    (无租户/应用路径)
        """
        self.session = requests.Session()
        self.session.verify = False
        self.token = None

        # 统一重试策略：aPaaS 侧偶发会主动断开连接（RemoteDisconnected），这里做轻量自动重试
        # 注意：本脚本主要用于“查询类接口”，因此允许 POST 重试以提升稳定性。
        retry = Retry(
            total=3,
            connect=3,
            read=3,
            status=3,
            backoff_factor=0.6,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=None,  # allow retry for POST
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=10, pool_maxsize=10)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)

        # (connect timeout, read timeout)
        self.timeout = (10, 60)

        # 解析 URL
        parsed = self._parse_url(system_url)
        self.base_url = parsed['base_url']
        self.tenant_code = parsed['tenant_code']
        self.app_code = parsed['app_code']
        self.app_path = parsed['app_path']

        # 从 env.tmpl.js 获取环境变量
        env = self._load_env()
        self.app_id = env.get('VUE_APP_APP_ID', '')
        self.tenant_id = env.get('VUE_APP_TENANT_ID', '')
        self.encrypt_code = env.get('VUE_APP_ENCRYPT_CODE', '')

        # API 基础路径（登录时自动探测）
        self.api_base = None

    def _parse_url(self, url: str) -> dict:
        """从系统 URL 解析出 base_url, tenant_code, app_code"""
        url = url.rstrip('/')

        # 格式1: https://host/app/tenant_code/app_code
        match = re.match(r'(https?://[^/]+)/app/([^/]+)/([^/]+)', url)
        if match:
            return {
                'base_url': match.group(1),
                'tenant_code': match.group(2),
                'app_code': match.group(3),
                'app_path': f"/app/{match.group(2)}/{match.group(3)}",
            }

        # 格式2: http://host:port/app/ (无 tenant/app)
        match = re.match(r'(https?://[^/]+)/app/?', url)
        if match:
            return {
                'base_url': match.group(1),
                'tenant_code': '',
                'app_code': '',
                'app_path': '/app',
            }

        raise ValueError(
            f"无法解析 URL: {url}\n"
            f"期望格式: https://host/app/tenant_code/app_code/ 或 http://host/app/"
        )

    def _load_env(self) -> dict:
        """从 env.tmpl.js 解析环境变量"""
        resp = self.session.get(
            f"{self.base_url}{self.app_path}/config/env.tmpl.js", timeout=self.timeout
        )
        env = {}
        for match in re.finditer(r"(\w+):\s*'([^']*)'", resp.text):
            env[match.group(1)] = match.group(2)
        return env

    def _detect_api_base(self, login_data: dict) -> str:
        """自动探测可用的 API 基础路径"""
        candidates = []

        # 有 tenant/app 路径时，优先尝试完整路径
        if self.tenant_code and self.app_code:
            candidates.append(
                f"{self.base_url}/apaas/backend/{self.tenant_code}/{self.app_code}"
            )

        # 通用候选路径
        candidates.extend([
            f"{self.base_url}/apaas/backend",
            self.base_url,
        ])

        for api_base in candidates:
            try:
                resp = self.session.post(
                    f"{api_base}/xdap-app/app/login",
                    json=login_data,
                    timeout=self.timeout,
                )
                result = resp.json()
                if result.get('code') == 'ok':
                    return api_base
                # "error" 但不是认证问题 = 路径正确但账号密码错
                if result.get('code') == 'error' and 'authentication' not in result.get('message', '').lower():
                    return api_base
            except Exception:
                continue

        raise RuntimeError(
            f"无法探测 API 路径，尝试了: {candidates}"
        )

    def _get_headers(self) -> dict:
        """构造认证请求头"""
        if not self.token:
            raise RuntimeError("请先调用 login() 方法登录")
        return {
            "xdaptoken": self.token,
            "xdaptenantid": self.tenant_id,
            "xdaptimestamp": str(int(time.time() * 1000)),
            "Content-Type": "application/json",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN",
        }

    def _get_open_headers(self) -> dict:
        """构造 OpenAPI 风格请求头（7.7.x 流程接口优先使用）。"""
        if not self.token:
            raise RuntimeError("请先调用 login() 方法登录")
        headers = self._get_headers()
        headers["Authorization"] = f"Bearer {self.token}"
        headers["Content-Type"] = "application/json; charset=utf-8"
        return headers

    def _encrypt_password(self, password: str) -> str:
        """RSA 加密密码"""
        from Crypto.PublicKey import RSA
        from Crypto.Cipher import PKCS1_v1_5

        pub_resp = self.session.get(
            f"{self.base_url}{self.app_path}/apaasRsa.pub", timeout=self.timeout
        )
        pub_key_b64 = pub_resp.text.strip()
        pem_key = f"-----BEGIN PUBLIC KEY-----\n{pub_key_b64}\n-----END PUBLIC KEY-----"

        rsa_key = RSA.import_key(pem_key)
        cipher = PKCS1_v1_5.new(rsa_key)
        encrypted = cipher.encrypt(password.encode('utf-8'))
        return base64.b64encode(encrypted).decode('utf-8')

    # ========================
    # 认证
    # ========================

    def login(self, account: str, password: str) -> dict:
        """
        登录系统，获取 token。

        Args:
            account: 登录账号（手机号/邮箱）
            password: 登录密码（明文，会自动加密）

        Returns:
            登录响应的 data 字段（包含 token、user 信息等）
        """
        encrypted_pwd = password
        if self.encrypt_code == "DO_ENCRYPT":
            encrypted_pwd = self._encrypt_password(password)

        login_data = {
            "account": account,
            "password": encrypted_pwd,
            "type": "account",
            "appId": self.app_id,
            "tenantId": self.tenant_id,
        }

        # 自动探测 API 基础路径
        if self.api_base is None:
            self.api_base = self._detect_api_base(login_data)

        resp = self.session.post(
            f"{self.api_base}/xdap-app/app/login",
            json=login_data,
            timeout=self.timeout,
        )
        result = resp.json()

        if result.get('code') != 'ok':
            raise RuntimeError(f"登录失败: {result.get('message', '未知错误')}")

        self.token = result['data']['token']
        return result['data']

    # ========================
    # 菜单
    # ========================

    def get_menus(self, use_v2: bool = True) -> list:
        """
        获取应用菜单列表。

        Args:
            use_v2: True 使用 v2 API（含 GROUP 分组，推荐），False 使用旧 API

        Returns:
            菜单列表
        """
        if use_v2:
            endpoint = "/xdap-app/menu/v2/query/appMenu"
        else:
            endpoint = "/xdap-app/menu/query/allAppMenu"

        resp = self.session.post(
            f"{self.api_base}{endpoint}",
            headers=self._get_headers(),
            json={"appId": self.app_id},
            timeout=self.timeout,
        )
        result = resp.json()
        if result.get('code') != 'ok':
            raise RuntimeError(f"获取菜单失败: {result.get('message')}")
        return result['data']

    def find_menu(self, keyword: str, use_v2: bool = True) -> dict:
        """
        通过关键词模糊匹配菜单项，递归搜索所有层级。

        Args:
            keyword: 菜单名关键词
            use_v2: 是否使用 v2 API

        Returns:
            匹配到的第一个菜单项

        Raises:
            ValueError: 未找到匹配的菜单
        """
        menus = self.get_menus(use_v2=use_v2)
        result = self._search_menus(menus, keyword)
        if result:
            return result
        raise ValueError(f"未找到包含 '{keyword}' 的菜单项")

    def _search_menus(self, menus: list, keyword: str) -> dict:
        """递归搜索菜单树"""
        for menu in menus:
            if keyword in menu.get('menuName', ''):
                return menu
            for key in ('submenus', 'children'):
                children = menu.get(key, [])
                if children:
                    found = self._search_menus(children, keyword)
                    if found:
                        return found
        return None

    def find_all_menus(self, keyword: str, use_v2: bool = True) -> list:
        """查找所有匹配的菜单项"""
        menus = self.get_menus(use_v2=use_v2)
        results = []
        self._collect_menus(menus, keyword, results)
        return results

    def _collect_menus(self, menus: list, keyword: str, results: list):
        """递归收集匹配的菜单"""
        for menu in menus:
            if keyword in menu.get('menuName', ''):
                results.append(menu)
            for key in ('submenus', 'children'):
                children = menu.get(key, [])
                if children:
                    self._collect_menus(children, keyword, results)

    # ========================
    # 查询
    # ========================

    def query_todo_data(
        self,
        menu_id: str,
        page: int = 1,
        page_size: int = 100,
        search_conditions: dict | None = None,
    ) -> dict:
        """查询待办类菜单数据（TODO/TO_CHECK/MY_SUBMIT/MY_PARTICIPATE）。

        由于不同租户版本接口路径可能不同，这里按候选路径自动探测。
        返回统一结构: {"total": int, "table": list}
        """
        payload = {
            "appId": self.app_id,
            "menuId": menu_id,
            "page": page,
            "pageSize": page_size,
            "searchConditions": search_conditions or {},
        }
        # 优先使用文档 7.7.13 接口（GET /xdap-open/open/process/v1/query/appTodoList）
        # 该接口对“流程待办”语义最稳定；失败后再回落旧路径探测。
        try:
            openapi_result = self.query_process_todo_list(
                menu_id=menu_id,
                page=page,
                page_size=page_size,
                status=(search_conditions or {}).get("status"),
                order_type=(search_conditions or {}).get("orderType") or "DEAC",
                keyword=(search_conditions or {}).get("keyWord"),
            )
            if isinstance(openapi_result, dict):
                return openapi_result
        except Exception:
            # 兼容旧租户：继续走历史候选路径探测
            pass

        # 部分租户 xdap-open 未开放，前端实际使用 GET /xdap-app/process/menu/query/appTodoList（与浏览器一致）
        if self.api_base and self.app_id:
            try:
                params = {
                    "appId": self.app_id,
                    "page": page,
                    "pageSize": page_size,
                    "menuId": menu_id,
                    "application": "currentApp",
                    "reqType": "app",
                }
                resp = self.session.get(
                    f"{self.api_base}/xdap-app/process/menu/query/appTodoList",
                    headers=self._get_headers(),
                    params=params,
                    timeout=(6, 15),
                )
                ctype = (resp.headers.get("content-type") or "").lower()
                if "application/json" in ctype or "json" in ctype:
                    result = resp.json()
                    if result.get("code") == "ok":
                        data = result.get("data")
                        table = result.get("table")
                        total = result.get("total")
                        if isinstance(data, dict):
                            if total is None:
                                total = (
                                    data.get("total")
                                    or data.get("totalCount")
                                    or data.get("recordCount")
                                    or (data.get("result") or {}).get("total")
                                )
                            if table is None:
                                table = (
                                    data.get("table")
                                    or data.get("list")
                                    or data.get("rows")
                                    or data.get("records")
                                )
                        if table is None and isinstance(data, list):
                            table = data
                        if table is None:
                            table = []
                        if total is None:
                            total = len(table) if isinstance(table, list) else 0
                        return {"total": int(total or 0), "table": table if isinstance(table, list) else []}
            except Exception:
                pass

        candidates = [
            "/xdap-app/todo/v2/query/listPageTodoData",
            "/xdap-app/todo/query/listPageTodoData",
            "/xdap-app/todo/v2/query/listTodoData",
            "/xdap-app/process/v2/query/listTodoData",
            "/xdap-app/business/v2/query/listTodoData",
        ]

        last_err = ""
        post_not_supported_seen = False
        # 待办接口探测使用“无重试短超时”会话，避免在接口未开放时被重试放大为 30~60s。
        todo_timeout = (4, 8)
        fast_session = getattr(self, "_todo_session_override", None)
        if fast_session is None:
            fast_session = requests.Session()
            fast_session.verify = False
            fast_session.cookies.update(self.session.cookies)
        for path in candidates:
            try:
                result = None
                # 优先 POST，再回退 GET（部分租户仅支持 GET）
                for method in ("POST", "GET"):
                    if method == "POST":
                        resp = fast_session.post(
                            f"{self.api_base}{path}",
                            headers=self._get_headers(),
                            json=payload,
                            timeout=todo_timeout,
                        )
                    else:
                        resp = fast_session.get(
                            f"{self.api_base}{path}",
                            headers=self._get_headers(),
                            params={
                                "appId": self.app_id,
                                "menuId": menu_id,
                                "page": page,
                                "pageSize": page_size,
                            },
                            timeout=todo_timeout,
                        )
                    ctype = (resp.headers.get("content-type") or "").lower()
                    if "text/html" in ctype:
                        # 常见于接口不存在时回落到前端 index.html
                        get_html_fallback = True
                        last_err = f"html_fallback:{method}:{path}"
                        continue

                    try:
                        result = resp.json()
                    except Exception:
                        txt = (resp.text or "")[:120].replace("\n", " ")
                        last_err = f"invalid_json:{method}:{path}:{txt}"
                        continue

                    if result.get("code") == "ok":
                        break
                    msg = str(result.get("message") or f"code={result.get('code')} method={method}")
                    last_err = msg
                    if method == "POST" and "not supported" in msg.lower():
                        post_not_supported_seen = True
                        # 该路径 POST 明确不支持；继续探测其它路径的 POST，避免被慢 GET 拖住。
                        break

                if not result or result.get("code") != "ok":
                    continue

                # 兼容不同字段名
                table = result.get("table")
                if table is None:
                    data = result.get("data")
                    if isinstance(data, dict):
                        table = data.get("table") or data.get("list") or data.get("rows")
                    elif isinstance(data, list):
                        table = data
                if table is None:
                    table = []
                total = result.get("total")
                if total is None:
                    total = len(table) if isinstance(table, list) else 0
                return {"total": int(total or 0), "table": table if isinstance(table, list) else []}
            except Exception as e:
                last_err = str(e)
                continue

        if post_not_supported_seen:
            raise RuntimeError("TODO_API_UNAVAILABLE: 待办接口未开放（POST not supported）")
        if "TODO_API_UNAVAILABLE" in str(last_err):
            raise RuntimeError(str(last_err))
        raise RuntimeError(f"待办查询失败（未探测到可用接口）: {last_err}")

    def query_process_todo_list(
        self,
        menu_id: str,
        page: int = 1,
        page_size: int = 20,
        status: str | None = None,
        order_type: str | None = "DEAC",
        keyword: str | None = None,
    ) -> dict:
        """7.7.13 获取流程待办（单应用当前用户）。"""
        params = {
            "page": page,
            "pageSize": page_size,
            "menuId": menu_id,
        }
        if status:
            params["status"] = status
        if order_type:
            params["orderType"] = order_type
        if keyword:
            params["keyWord"] = keyword

        resp = self.session.get(
            f"{self.api_base}/xdap-open/open/process/v1/query/appTodoList",
            headers=self._get_open_headers(),
            params=params,
            timeout=(6, 15),
        )
        ctype = (resp.headers.get("content-type") or "").lower()
        if "text/html" in ctype:
            raise RuntimeError("TODO_API_UNAVAILABLE: appTodoList 返回 HTML，可能命中错误域名或网关")
        try:
            result = resp.json()
        except Exception:
            snippet = (resp.text or "")[:120].replace("\n", " ")
            raise RuntimeError(f"TODO_API_UNAVAILABLE: appTodoList 非 JSON 响应: {snippet}")

        if result.get("code") != "ok":
            msg = str(result.get("message") or "unknown_error")
            raise RuntimeError(f"TODO_API_UNAVAILABLE: appTodoList 调用失败: {msg}")

        data = result.get("data")
        table = result.get("table")
        total = result.get("total")
        if table is None and isinstance(data, dict):
            table = data.get("table") or data.get("list") or data.get("rows")
            if total is None:
                total = data.get("total")
        if table is None and isinstance(data, list):
            table = data
        if table is None:
            table = []
        if total is None:
            total = len(table) if isinstance(table, list) else 0
        return {
            "total": int(total or 0),
            "table": table if isinstance(table, list) else [],
        }

    def _post_open_process(self, path: str, payload: dict) -> dict:
        """调用流程 OpenAPI（7.7.x）并返回 JSON。"""
        resp = self.session.post(
            f"{self.api_base}{path}",
            headers=self._get_open_headers(),
            json=payload,
            timeout=(6, 20),
        )
        ctype = (resp.headers.get("content-type") or "").lower()
        if "text/html" in ctype:
            raise RuntimeError(f"{path} 返回 HTML，可能接口不可用或网关未放通")
        try:
            result = resp.json()
        except Exception:
            snippet = (resp.text or "")[:200].replace("\n", " ")
            raise RuntimeError(f"{path} 非 JSON 响应: {snippet}")
        if result.get("code") != "ok":
            raise RuntimeError(f"{path} 调用失败: {result.get('message') or result.get('code')}")
        return result

    def approve_process_task(
        self,
        *,
        process_id: str = "",
        task_id: str = "",
        node_id: str = "",
        document_id: str = "",
        form_id: str = "",
        comment: str = "同意",
    ) -> dict:
        """审批同意（7.7.3 /xdap-open/open/process/v1/approve）。"""
        payload = {
            "processId": process_id,
            "taskId": task_id,
            "nodeId": node_id,
            "documentId": document_id,
            "formId": form_id,
            "comment": comment or "同意",
            "remark": comment or "同意",
            "opinion": comment or "同意",
        }
        payload = {k: v for k, v in payload.items() if v not in (None, "")}
        if not payload.get("taskId") and not payload.get("processId"):
            raise RuntimeError("审批缺少 taskId/processId，无法执行")
        return self._post_open_process("/xdap-open/open/process/v1/approve", payload)

    def reject_process_task(
        self,
        *,
        process_id: str = "",
        task_id: str = "",
        node_id: str = "",
        document_id: str = "",
        form_id: str = "",
        reason: str = "驳回",
    ) -> dict:
        """审批驳回（7.7.4 /xdap-open/open/process/v1/reject）。"""
        payload = {
            "processId": process_id,
            "taskId": task_id,
            "nodeId": node_id,
            "documentId": document_id,
            "formId": form_id,
            "comment": reason or "驳回",
            "remark": reason or "驳回",
            "opinion": reason or "驳回",
        }
        payload = {k: v for k, v in payload.items() if v not in (None, "")}
        if not payload.get("taskId") and not payload.get("processId"):
            raise RuntimeError("驳回缺少 taskId/processId，无法执行")
        return self._post_open_process("/xdap-open/open/process/v1/reject", payload)

    def get_tab_views(self, form_id: str) -> list[dict]:
        """获取表单列表视图信息。"""
        resp = self.session.get(
            f"{self.api_base}/xdap-app/form/query/listPageViewIdsByFormId",
            headers=self._get_headers(),
            params={"formId": form_id, "appId": self.app_id},
            timeout=self.timeout,
        )
        result = resp.json()
        if result.get('code') != 'ok' or not result.get('data'):
            raise RuntimeError(f"获取视图 ID 失败: {result.get('message')}")
        views = []
        for item in result.get("data") or []:
            if not isinstance(item, dict):
                continue
            tab_id = str(item.get("tabId") or "").strip()
            if not tab_id:
                continue
            tab_name = str(
                item.get("tabName")
                or item.get("name")
                or item.get("viewName")
                or item.get("title")
                or ""
            ).strip()
            views.append({"tabId": tab_id, "tabName": tab_name})
        if not views:
            raise RuntimeError("获取视图 ID 失败: 未返回有效 tabId")
        return views

    def get_tab_id(self, form_id: str, tab_hint: str | None = None) -> str:
        """获取表单列表视图的 tabId；可按视图名提示词命中。"""
        views = self.get_tab_views(form_id)
        if tab_hint:
            hint = str(tab_hint).strip().lower()
            if hint:
                # 1) 精确匹配优先，避免“工单”误命中“问题工单/支持工单”
                for v in views:
                    name = str(v.get("tabName") or "").strip().lower()
                    if name == hint:
                        return v["tabId"]

                # 2) “总量/全部”语义优先命中全量视图
                if hint in {"工单", "全部", "全部数据", "all"}:
                    preferred = ("工单", "全部数据", "全部", "所有")
                    for p in preferred:
                        for v in views:
                            name = str(v.get("tabName") or "").strip()
                            if name == p:
                                return v["tabId"]

                # 3) 再走包含匹配
                for v in views:
                    name = str(v.get("tabName") or "").lower()
                    if name and hint in name:
                        return v["tabId"]
                for v in views:
                    name = str(v.get("tabName") or "").lower()
                    if name and any(tok for tok in hint.split() if tok and tok in name):
                        return v["tabId"]
        return views[0]["tabId"]

    def get_field_mapping(self, form_id: str) -> dict:
        """
        获取表单字段 uuid → 中文名映射。

        Returns:
            {uuid: label} 字典
        """
        resp = self.session.get(
            f"{self.api_base}/xdap-app/formConfig/query/listAllComponents",
            headers=self._get_headers(),
            params={"formId": form_id, "appId": self.app_id},
            timeout=self.timeout,
        )
        result = resp.json()
        if result.get('code') != 'ok':
            raise RuntimeError(f"获取字段配置失败: {result.get('message')}")
        return {
            comp['uuid']: comp['label']
            for comp in result['data']
            if comp.get('uuid') and comp.get('label')
        }

    def query_form_data(
        self,
        form_id: str,
        menu_id: str,
        tab_id: str = None,
        page: int = 1,
        page_size: int = 200,
        search_conditions: dict = None,
    ) -> dict:
        """
        查询表单业务数据（单页）。

        Returns:
            {"total": int, "table": list}
        """
        if tab_id is None:
            tab_id = self.get_tab_id(form_id)

        payload = {
            "appId": self.app_id,
            "formId": form_id,
            "menuId": menu_id,
            "tabId": tab_id,
            "page": page,
            "pageSize": page_size,
            "searchConditions": search_conditions or {},
        }

        resp = self.session.post(
            f"{self.api_base}/xdap-app/business/v2/query/listPageBusinessData",
            headers=self._get_headers(),
            json=payload,
            timeout=self.timeout,
        )
        result = resp.json()
        if result.get('code') != 'ok':
            raise RuntimeError(f"查询数据失败: {result.get('message')}")
        return {"total": result.get('total', 0), "table": result.get('table', [])}

    def query_all_form_data(
        self,
        form_id: str,
        menu_id: str,
        tab_id: str = None,
        page_size: int = 200,
        search_conditions: dict = None,
    ) -> list:
        """
        查询表单全部业务数据（自动分页）。

        Returns:
            所有记录的列表
        """
        if tab_id is None:
            tab_id = self.get_tab_id(form_id)

        first_page = self.query_form_data(
            form_id, menu_id, tab_id, 1, page_size, search_conditions
        )
        total = first_page['total']
        all_records = list(first_page['table'])

        if total > page_size:
            total_pages = math.ceil(total / page_size)
            for page in range(2, total_pages + 1):
                page_data = self.query_form_data(
                    form_id, menu_id, tab_id, page, page_size, search_conditions
                )
                all_records.extend(page_data['table'])

        return all_records

    def get_record_detail(self, form_id: str, document_id: str) -> dict:
        """获取单条记录详情（GET）"""
        resp = self.session.get(
            f"{self.api_base}/xdap-app/business/v2/query/detailBusinessData",
            headers=self._get_headers(),
            params={
                "formId": form_id,
                "documentId": document_id,
                "appId": self.app_id,
            },
            timeout=self.timeout,
        )
        result = resp.json()
        if result.get('code') != 'ok':
            raise RuntimeError(f"查询详情失败: {result.get('message')}")
        return result['data']

    # ========================
    # 新增/编辑
    # ========================

    def save_form_data(
        self,
        form_id: str,
        data: dict,
        document_id: str = "",
        row_id: str = "",
        table_data: dict = None,
    ) -> dict:
        """
        新增或编辑表单数据。

        Args:
            form_id: 表单 ID
            data: 字段数据 {field_uuid: value}
            document_id: 新增为空，编辑传已有值
            row_id: 新增为空，编辑传已有值
            table_data: 子表数据

        Returns:
            保存后的记录数据
        """
        payload = {
            "formId": form_id,
            "documentId": document_id,
            "rowId": row_id,
            "data": data,
            "tableData": table_data or {},
        }
        resp = self.session.post(
            f"{self.api_base}/xdap-app/v2/form/save",
            headers=self._get_headers(),
            json=payload,
            timeout=30,
        )
        result = resp.json()
        if result.get('code') != 'ok':
            raise RuntimeError(f"保存失败: {result.get('message')}")
        return result['data']

    # ========================
    # 删除
    # ========================

    def delete_record(self, form_id: str, document_id: str) -> dict:
        """删除单条记录（GET）"""
        resp = self.session.get(
            f"{self.api_base}/xdap-app/v2/form/delete",
            headers=self._get_headers(),
            params={"formId": form_id, "documentId": document_id},
            timeout=15,
        )
        result = resp.json()
        if result.get('code') != 'ok':
            raise RuntimeError(f"删除失败: {result.get('message')}")
        return result

    def batch_delete_records(self, form_id: str, document_ids: list) -> dict:
        """批量删除记录（POST）"""
        resp = self.session.post(
            f"{self.api_base}/xdap-app/v2/form/batch/delete",
            headers=self._get_headers(),
            json={"formId": form_id, "documentIds": document_ids},
            timeout=30,
        )
        result = resp.json()
        if result.get('code') != 'ok':
            raise RuntimeError(f"批量删除失败: {result.get('message')}")
        return result


# ============ 使用示例 ============
if __name__ == "__main__":
    # 示例1: 含 tenant/app 路径的环境
    # client = APaaSClient("https://apaas-dev8.dfy.definesys.cn/app/dragonfly/smart-dispatch/")

    # 示例2: 无 tenant/app 路径的生产环境
    # client = APaaSClient("http://apaas-prod.definesys.cn:30679/app/")

    # 登录
    # client.login("your_account", "your_password")

    # 获取菜单（v2 API，包含分组）
    # menus = client.get_menus(use_v2=True)

    # 查找目标菜单（递归搜索）
    # menu = client.find_menu("工程师基本信息")
    # print(f"找到: {menu['menuName']} (formId={menu['formId']}, menuId={menu['id']})")

    # 查询数据
    # result = client.query_form_data(menu['formId'], menu['id'])
    # print(f"共 {result['total']} 条记录")

    # 获取字段映射
    # field_map = client.get_field_mapping(menu['formId'])
    # print(f"字段映射: {field_map}")

    # 查询全部数据（自动分页）
    # all_data = client.query_all_form_data(menu['formId'], menu['id'])
    # print(f"共获取 {len(all_data)} 条记录")

    print("aPaaS Client 可用。请取消注释上方示例代码运行。")
