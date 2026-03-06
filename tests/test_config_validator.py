from types import SimpleNamespace

from marsagent.config.config_validator import format_diagnostic_report, run_config_diagnostics


def _settings(debug: bool, secret_key: str, llm_api_key: str, provider: str = "openai", base_url: str = "https://api.openai.com/v1"):
    return SimpleNamespace(
        debug=debug,
        llm=SimpleNamespace(api_key=llm_api_key, provider=provider, base_url=base_url),
        security=SimpleNamespace(secret_key=secret_key),
        mysql=SimpleNamespace(host="127.0.0.1", port=3306),
        redis=SimpleNamespace(url="redis://localhost:6379/0"),
        chroma=SimpleNamespace(host="localhost", port=8001),
        smtp=SimpleNamespace(host="", port=465),
        embedding=SimpleNamespace(api_key=""),
    )


def test_required_errors_block_in_prod_mode():
    report = run_config_diagnostics(_settings(debug=False, secret_key="", llm_api_key=""))
    assert report["summary"]["required_errors"] >= 2
    assert report["summary"]["error"] >= 2


def test_required_missing_downgraded_to_warning_in_debug():
    report = run_config_diagnostics(_settings(debug=True, secret_key="", llm_api_key=""))
    assert report["summary"]["required_errors"] == 0
    keys = {row["key"]: row["status"] for row in report["results"]}
    assert keys["MARS_SECURITY_SECRET_KEY"] == "warning"
    assert keys["MARS_LLM_API_KEY"] == "warning"


def test_provider_compatibility_warning():
    report = run_config_diagnostics(
        _settings(
            debug=True,
            secret_key="debug-secret",
            llm_api_key="k",
            provider="anthropic",
            base_url="https://api.openai.com/v1",
        )
    )
    rows = [row for row in report["results"] if row["key"] == "MARS_LLM_BASE_URL"]
    assert rows
    assert rows[0]["status"] == "warning"


def test_weak_secret_key_rejected_in_prod():
    """弱默认值 dev-secret-key-change-in-production 在生产模式视为未配置并阻断。"""
    report = run_config_diagnostics(
        _settings(debug=False, secret_key="dev-secret-key-change-in-production", llm_api_key="k")
    )
    assert report["summary"]["required_errors"] >= 1
    keys = {row["key"]: row for row in report["results"]}
    assert keys["MARS_SECURITY_SECRET_KEY"]["status"] == "error"
    assert "默认弱值" in keys["MARS_SECURITY_SECRET_KEY"]["message"]


def test_format_report_contains_summary():
    report = run_config_diagnostics(_settings(debug=True, secret_key="debug-secret", llm_api_key="k"))
    text = format_diagnostic_report(report)
    assert "MarsAgent 配置诊断报告" in text
    assert "Summary:" in text
