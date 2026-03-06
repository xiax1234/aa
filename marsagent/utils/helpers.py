"""通用辅助函数。"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timezone


def generate_task_id() -> str:
    """生成全局唯一的任务 ID。"""
    return f"task_{uuid.uuid4().hex[:12]}"


def generate_session_id() -> str:
    """生成全局唯一的会话 ID。"""
    return f"sess_{uuid.uuid4().hex[:12]}"


def now_iso() -> str:
    """返回当前 UTC 时间的 ISO 格式字符串。"""
    return datetime.now(timezone.utc).isoformat()


def truncate(text: str, max_length: int = 500) -> str:
    """截断文本，超过长度加省略号。"""
    if len(text) <= max_length:
        return text
    return text[:max_length] + "..."


def mask_sensitive(value: str, visible_chars: int = 4) -> str:
    """脱敏处理：只保留末尾几位可见字符。"""
    if len(value) <= visible_chars:
        return "****"
    return "*" * (len(value) - visible_chars) + value[-visible_chars:]


def mask_phone(phone: str) -> str:
    """手机号脱敏：138****5678。"""
    if len(phone) == 11:
        return phone[:3] + "****" + phone[7:]
    return mask_sensitive(phone)


def mask_id_card(id_card: str) -> str:
    """身份证号脱敏。"""
    if len(id_card) >= 15:
        return id_card[:3] + "*" * (len(id_card) - 7) + id_card[-4:]
    return mask_sensitive(id_card)


def is_dangerous_sql(sql: str) -> bool:
    """检测是否包含危险 SQL 操作。"""
    if not sql or not sql.strip():
        return False
    normalized = sql.upper().strip()
    normalized = re.sub(r"--.*$", "", normalized, flags=re.MULTILINE)
    normalized = re.sub(r"/\*.*?\*/", "", normalized, flags=re.DOTALL).strip()

    dangerous_prefixes = (
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "TRUNCATE",
        "ALTER",
        "CREATE",
        "RENAME",
        "GRANT",
        "REVOKE",
        "CALL",
        "EXEC",
        "EXECUTE",
        "SET",
        "LOAD",
        "REPLACE",
    )
    statements = [s.strip() for s in normalized.split(";") if s.strip()]
    for stmt in statements:
        first_word = stmt.split()[0] if stmt.split() else ""
        if first_word in dangerous_prefixes:
            return True

    dangerous_substrings = (
        "INTO OUTFILE",
        "INTO DUMPFILE",
        "LOAD DATA",
        "LOAD_FILE(",
        "BENCHMARK(",
        "SLEEP(",
        "@@GLOBAL",
        "INFORMATION_SCHEMA.USER_PRIVILEGES",
    )
    if any(sub in normalized for sub in dangerous_substrings):
        return True

    # 多语句执行统一拒绝，防止 SELECT; DROP ...
    if len(statements) > 1:
        return True
    return False


def hash_content(content: str) -> str:
    """计算内容的 SHA256 哈希。"""
    return hashlib.sha256(content.encode()).hexdigest()[:16]
