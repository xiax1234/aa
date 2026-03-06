"""启动配置诊断：分级校验 .env 关键配置。"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
import socket
from typing import Any
from urllib.parse import urlparse


class ConfigLevel(str, Enum):
    REQUIRED = "required"
    RECOMMENDED = "recommended"
    OPTIONAL = "optional"


@dataclass
class ConfigCheckResult:
    key: str
    level: ConfigLevel
    status: str  # ok | warning | error
    message: str


def _non_empty(value: Any) -> bool:
    return bool(str(value or "").strip())


def _valid_url(url: str) -> bool:
    raw = str(url or "").strip()
    if not raw:
        return False
    parsed = urlparse(raw)
    return bool(parsed.scheme and parsed.netloc)


def _tcp_probe(host: str, port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except Exception:
        return False


def run_config_diagnostics(app_settings: Any) -> dict[str, Any]:
    results: list[ConfigCheckResult] = []
    debug = bool(getattr(app_settings, "debug", False))

    # REQUIRED: LLM API key
    if _non_empty(getattr(app_settings.llm, "api_key", "")):
        results.append(ConfigCheckResult("MARS_LLM_API_KEY", ConfigLevel.REQUIRED, "ok", "已配置"))
    else:
        status = "warning" if debug else "error"
        results.append(ConfigCheckResult("MARS_LLM_API_KEY", ConfigLevel.REQUIRED, status, "未配置"))

    # REQUIRED(prod): Security secret key
    secret_key = str(getattr(app_settings.security, "secret_key", "") or "").strip()
    if secret_key and secret_key != "dev-secret-key-change-in-production":
        results.append(ConfigCheckResult("MARS_SECURITY_SECRET_KEY", ConfigLevel.REQUIRED, "ok", "已配置"))
    else:
        status = "warning" if debug else "error"
        results.append(
            ConfigCheckResult(
                "MARS_SECURITY_SECRET_KEY",
                ConfigLevel.REQUIRED,
                status,
                "未配置或仍为默认弱值",
            )
        )

    # RECOMMENDED: MySQL host reachability
    mysql_host = str(getattr(app_settings.mysql, "host", "") or "").strip()
    mysql_port = int(getattr(app_settings.mysql, "port", 3306) or 3306)
    if mysql_host and _tcp_probe(mysql_host, mysql_port):
        results.append(ConfigCheckResult("MARS_MYSQL_HOST", ConfigLevel.RECOMMENDED, "ok", f"可达({mysql_host}:{mysql_port})"))
    else:
        results.append(
            ConfigCheckResult(
                "MARS_MYSQL_HOST",
                ConfigLevel.RECOMMENDED,
                "warning",
                f"不可达({mysql_host}:{mysql_port})，将尝试降级到本地配置",
            )
        )

    # RECOMMENDED: Redis URL format
    redis_url = str(getattr(app_settings.redis, "url", "") or "").strip()
    if _valid_url(redis_url):
        results.append(ConfigCheckResult("MARS_REDIS_URL", ConfigLevel.RECOMMENDED, "ok", "格式合法"))
    else:
        results.append(ConfigCheckResult("MARS_REDIS_URL", ConfigLevel.RECOMMENDED, "warning", "URL 格式非法"))

    # OPTIONAL: Chroma host basic format
    chroma_host = str(getattr(app_settings.chroma, "host", "") or "").strip()
    chroma_port = int(getattr(app_settings.chroma, "port", 8001) or 8001)
    if not chroma_host:
        results.append(ConfigCheckResult("MARS_CHROMA_HOST", ConfigLevel.OPTIONAL, "warning", "未配置"))
    elif " " in chroma_host:
        results.append(ConfigCheckResult("MARS_CHROMA_HOST", ConfigLevel.OPTIONAL, "warning", "host 包含空格"))
    else:
        msg = "格式合法"
        if chroma_port == 8001:
            msg += "（端口为默认 8001，请确认部署配置）"
        results.append(ConfigCheckResult("MARS_CHROMA_HOST", ConfigLevel.OPTIONAL, "ok", msg))

    # OPTIONAL: SMTP host/port consistency
    smtp_host = str(getattr(app_settings.smtp, "host", "") or "").strip()
    smtp_port = int(getattr(app_settings.smtp, "port", 0) or 0)
    if not smtp_host:
        results.append(ConfigCheckResult("MARS_SMTP_HOST", ConfigLevel.OPTIONAL, "warning", "未配置（邮件通知不可用）"))
    elif 1 <= smtp_port <= 65535:
        results.append(ConfigCheckResult("MARS_SMTP_PORT", ConfigLevel.OPTIONAL, "ok", "端口合法"))
    else:
        results.append(ConfigCheckResult("MARS_SMTP_PORT", ConfigLevel.OPTIONAL, "warning", "端口非法"))

    # Compatibility: provider/base_url pair
    provider = str(getattr(app_settings.llm, "provider", "") or "").strip().lower()
    base_url = str(getattr(app_settings.llm, "base_url", "") or "").strip().lower()
    if provider == "anthropic" and "anthropic" not in base_url:
        results.append(ConfigCheckResult("MARS_LLM_BASE_URL", ConfigLevel.RECOMMENDED, "warning", "provider=anthropic 但 base_url 非 Anthropic 域名"))
    elif base_url:
        results.append(ConfigCheckResult("MARS_LLM_BASE_URL", ConfigLevel.OPTIONAL, "ok", "已配置"))

    required_errors = [
        x for x in results
        if x.level == ConfigLevel.REQUIRED and x.status == "error"
    ]

    return {
        "results": [asdict(x) for x in results],
        "summary": {
            "ok": sum(1 for x in results if x.status == "ok"),
            "warning": sum(1 for x in results if x.status == "warning"),
            "error": sum(1 for x in results if x.status == "error"),
            "required_errors": len(required_errors),
        },
    }


def format_diagnostic_report(report: dict[str, Any]) -> str:
    lines = [
        "MarsAgent 配置诊断报告",
        "----------------------------------------",
    ]
    icon = {"ok": "OK", "warning": "WARN", "error": "ERR"}
    for row in report.get("results", []):
        key = str(row.get("key") or "")
        status = str(row.get("status") or "warning")
        msg = str(row.get("message") or "")
        lines.append(f"[{icon.get(status, 'WARN')}] {key}: {msg}")
    summary = report.get("summary", {})
    lines.append("----------------------------------------")
    lines.append(
        f"Summary: ok={summary.get('ok', 0)} warning={summary.get('warning', 0)} error={summary.get('error', 0)}"
    )
    return "\n".join(lines)
