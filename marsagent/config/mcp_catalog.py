"""MCP 服务市场目录 — 预置各大开放平台 MCP 服务模板。"""

from __future__ import annotations

from typing import Any


# 配置字段定义
def _field(key: str, label: str, placeholder: str = "", required: bool = True, field_type: str = "text",
           options: list[dict[str, str]] | None = None) -> dict:
    """创建配置字段。

    Args:
        key: 字段标识符，用于 URL 模板替换。
        label: 显示标签。
        placeholder: 占位提示文字。
        required: 是否必填。
        field_type: 字段类型 — text / password / select。
        options: select 类型的选项列表，每项 {"value": "...", "label": "..."}。
    """
    field = {"key": key, "label": label, "placeholder": placeholder, "required": required, "type": field_type}
    if options:
        field["options"] = options
    return field


# ============================================================
# 服务目录
# ============================================================

MCP_CATALOG: list[dict[str, Any]] = [
    # ---- 地图服务 ----
    {
        "id": "amap-maps",
        "name": "高德地图",
        "provider": "高德",
        "category": "地图服务",
        "description": "提供地点搜索、路线规划、地理编码/逆编码、实时天气、IP 定位等地理信息服务",
        "logo_color": "#1677FF",
        "logo_text": "高德",
        "url_template": "https://mcp.amap.com/sse?key={api_key}",
        "transport": "http",
        "config_fields": [
            _field("api_key", "API Key", "请输入高德开放平台 Key", field_type="password"),
        ],
        "docs_url": "https://lbs.amap.com/api/mcp-server/gettingstarted",
        "apply_url": "https://console.amap.com/",
    },
    {
        "id": "baidu-maps",
        "name": "百度地图",
        "provider": "百度",
        "category": "地图服务",
        "description": "提供地点检索、路线规划、地理编码、天气查询、实时交通等地图开放能力",
        "logo_color": "#3388FF",
        "logo_text": "百度",
        "url_template": "https://mcp.map.baidu.com/sse?ak={api_key}",
        "transport": "http",
        "config_fields": [
            _field("api_key", "AK (Access Key)", "请输入百度地图开放平台 AK", field_type="password"),
        ],
        "docs_url": "https://lbsyun.baidu.com/faq/api?title=mcpserver/quickstart",
        "apply_url": "https://lbsyun.baidu.com/apiconsole/key",
    },
    {
        "id": "tencent-maps",
        "name": "腾讯地图",
        "provider": "腾讯",
        "category": "地图服务",
        "description": "提供地点搜索、路线规划、地理编码、逆地址解析、距离计算等时空智能服务",
        "logo_color": "#07C160",
        "logo_text": "腾讯",
        "url_template": "https://mcp.map.qq.com/sse?key={api_key}&format=0",
        "transport": "http",
        "config_fields": [
            _field("api_key", "Key", "请输入腾讯位置服务 WebService API Key", field_type="password"),
        ],
        "docs_url": "https://lbs.qq.com/service/webService/webServiceGuide/webServiceOverview",
        "apply_url": "https://lbs.qq.com/dev/console/application/mine",
    },
    # ---- 企业协作 ----
    {
        "id": "dingtalk",
        "name": "钉钉",
        "provider": "阿里巴巴",
        "category": "企业协作",
        "description": "访问钉钉通讯录、日历、消息、审批等企业协作 API，实现组织数据查询与流程自动化",
        "logo_color": "#0089FF",
        "logo_text": "钉钉",
        "url_template": "https://mcp.dingtalk.com/sse?client_id={client_id}&client_secret={client_secret}",
        "transport": "http",
        "config_fields": [
            _field("client_id", "Client ID", "钉钉开放平台应用 Client ID"),
            _field("client_secret", "Client Secret", "钉钉开放平台应用 Client Secret", field_type="password"),
        ],
        "docs_url": "https://open.dingtalk.com/document/orgapp/mcp-server-overview",
        "apply_url": "https://open-dev.dingtalk.com/",
    },
    {
        "id": "feishu",
        "name": "飞书",
        "provider": "字节跳动",
        "category": "企业协作",
        "description": "访问飞书多维表格、文档、日历、通讯录等开放 API，实现办公数据查询与自动化",
        "logo_color": "#3370FF",
        "logo_text": "飞书",
        "url_template": "https://mcp.feishu.cn/sse?app_id={app_id}&app_secret={app_secret}",
        "transport": "http",
        "config_fields": [
            _field("app_id", "App ID", "飞书开放平台应用 App ID"),
            _field("app_secret", "App Secret", "飞书开放平台应用 App Secret", field_type="password"),
        ],
        "docs_url": "https://open.feishu.cn/document/home/index",
        "apply_url": "https://open.feishu.cn/app",
    },
    # ---- 支付金融 ----
    {
        "id": "alipay",
        "name": "支付宝",
        "provider": "蚂蚁集团",
        "category": "支付金融",
        "description": "提供支付下单、订单查询、退款、对账等支付宝开放平台交易能力",
        "logo_color": "#1677FF",
        "logo_text": "支付宝",
        "url_template": "https://mcp.alipay.com/sse?app_id={app_id}&private_key={private_key}",
        "transport": "http",
        "config_fields": [
            _field("app_id", "应用 APPID", "支付宝开放平台应用 APPID"),
            _field("private_key", "应用私钥", "RSA2 应用私钥", field_type="password"),
        ],
        "docs_url": "https://open.alipay.com/develop/manage",
        "apply_url": "https://open.alipay.com/",
    },
    # ---- AI 服务 ----
    {
        "id": "baidu-ai",
        "name": "百度智能云 AI",
        "provider": "百度",
        "category": "AI 服务",
        "description": "提供 OCR 文字识别、图像识别、图像增强/特效、人脸识别、语音技术等 11 大类 68 个 AI 工具",
        "logo_color": "#2932E1",
        "logo_text": "百度AI",
        "url_template": "https://aip.baidubce.com/mcp/{service}/sse?Authorization=Bearer%20{api_key}",
        "transport": "http",
        "config_fields": [
            _field(
                "service", "AI 能力", "选择要接入的 AI 能力", field_type="select",
                options=[
                    {"value": "ocr_general", "label": "通用文字识别（11 个工具）"},
                    {"value": "ocr_receipt", "label": "财务医疗票据识别（5 个工具）"},
                    {"value": "ocr_personal_card", "label": "个人证照识别（12 个工具）"},
                    {"value": "ocr_company_card", "label": "企业证照识别（4 个工具）"},
                    {"value": "ocr_car_card", "label": "车辆证照识别（6 个工具）"},
                    {"value": "ocr_edu", "label": "教育文字识别（1 个工具）"},
                    {"value": "image_recognition", "label": "图像识别（11 个工具）"},
                    {"value": "image_enhance", "label": "图像增强（12 个工具）"},
                    {"value": "image_effects", "label": "图像特效（3 个工具）"},
                    {"value": "face", "label": "人脸识别（1 个工具）"},
                    {"value": "speech", "label": "语音技术（1 个工具）"},
                    {"value": "image_understanding", "label": "看图识万物（1 个工具）"},
                ],
            ),
            _field("api_key", "API Key", "百度智能云 AI 开放能力 API Key（千帆控制台获取）", field_type="password"),
        ],
        "docs_url": "https://cloud.baidu.com/doc/AI_REFERENCE/s/Dm9qfl477",
        "apply_url": "https://console.bce.baidu.com/qianfan/ais/console/apiKey",
    },
    # ---- 搜索服务 ----
    {
        "id": "google-cse",
        "name": "Google 可编程搜索",
        "provider": "Google",
        "category": "搜索服务",
        "description": "通过 Google Custom Search JSON API 检索网页/图片结果，适合做通用互联网检索。",
        "logo_color": "#4285F4",
        "logo_text": "Google",
        "url_template": "https://customsearch.googleapis.com/customsearch/v1?key={api_key}&cx={cx}",
        "transport": "google_cse",
        "config_fields": [
            _field("api_key", "API Key", "Google API Key（需启用 Custom Search API）", field_type="password"),
            _field("cx", "Search Engine ID (cx)", "例如 a15f1928474cf4e78"),
        ],
        "docs_url": "https://developers.google.com/custom-search/v1/overview",
        "apply_url": "https://programmablesearchengine.google.com/controlpanel/all",
    },
    # ---- 自定义 ----
    {
        "id": "__custom__",
        "name": "自定义服务",
        "provider": "",
        "category": "其他",
        "description": "手动配置任意 MCP 兼容服务，填写服务地址和认证信息即可接入",
        "logo_color": "#6B7280",
        "logo_text": "MCP",
        "url_template": "",
        "transport": "http",
        "config_fields": [],
        "docs_url": "",
        "apply_url": "",
    },
]

# 分类列表
MCP_CATEGORIES: list[str] = ["全部", "地图服务", "企业协作", "支付金融", "AI 服务", "搜索服务", "其他"]


def get_catalog() -> list[dict[str, Any]]:
    """获取 MCP 服务市场目录。"""
    return MCP_CATALOG


def get_categories() -> list[str]:
    """获取分类列表。"""
    return MCP_CATEGORIES


def get_catalog_item(catalog_id: str) -> dict[str, Any] | None:
    """按 ID 获取目录条目。"""
    for item in MCP_CATALOG:
        if item["id"] == catalog_id:
            return item
    return None
