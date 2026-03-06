"""统一消息常量。"""

from __future__ import annotations


class ErrorMessages:
    RATE_LIMIT_EXCEEDED = "请求过于频繁，请稍后重试"
    INTERNAL_ERROR = "服务内部错误"
    AGENT_NOT_FOUND = "智能体未找到"
    DATASOURCE_NOT_FOUND = "数据源未注册"
    CREDENTIAL_INVALID = "凭证无效"
    PERMISSION_DENIED = "无权限访问"
    VALIDATION_FAILED = "参数校验失败"
    QUERY_FAILED = "查询失败"
    TASK_PLANNING_FAILED = "任务规划失败"
    MCP_FAILED = "MCP 调用失败"
    BROWSER_FAILED = "浏览器操作失败"
    FILE_PROCESS_FAILED = "文件处理失败"
    NOTIFICATION_FAILED = "通知发送失败"
    WS_RUNTIME_ERROR = "实时通道异常"
    UNKNOWN = "未知错误"


class ExecutionMessages:
    EXECUTION_SUCCESS = "执行成功"
    EXECUTION_FAILED = "执行失败"
    PRIMARY_PATH_DONE = "已完成主要路径查询："
    SUPPLEMENT_INFO = "补充信息："
    NEED_CONFIRM = "需要确认后才能执行"
    DATA_EMPTY = "未返回有效数据"
    PARTIAL_FAILURE = "部分步骤失败，已返回可用结果"


class Labels:
    ROLE_PRIMARY = "主路径"
    ROLE_SUPPLEMENT = "辅助"
    ROLE_FALLBACK = "降级"
    ROLE_SUPPLEMENT_DATA = "辅助数据"
    ROLE_FALLBACK_CANDIDATE = "降级备选"
    MENU_HINT = "菜单提示"
    CAPABILITY = "能力清单"
    SKILL = "技能"
    SUMMARY = "摘要"


class TodoLabels:
    MY_TODO = "我的待办"
    MY_PENDING_READ = "我的待阅"
    MY_DONE = "我的已办"
    MY_INITIATED = "我发起的"
    TODO_COUNT = "待办数量"
    TODO_STATS = "待办统计"


class SystemMessages:
    SERVICE_HEALTHY = "系统健康"
    SERVICE_DEGRADED = "系统降级"
    CONFIG_REPORT = "配置诊断报告"
    IMPORT_CHECK_FAILED = "导入检查失败"
    REGRESSION_FAILED = "回归执行失败"
