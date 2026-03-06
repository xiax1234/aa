from marsagent.agents.browser_agent import BrowserAgent


def test_browser_agent_capabilities_non_empty():
    agent = BrowserAgent()
    caps = agent.get_capabilities()
    assert caps
    assert any(c.name for c in caps)


def test_normalize_login_url_works():
    assert BrowserAgent._normalize_login_url("http://a/b/login", "x") == "http://a/b/login"
    assert BrowserAgent._normalize_login_url("http://a/b/app/", "apaas-system").endswith("/app/account/login")


def test_placeholder_table_detection():
    assert BrowserAgent._is_placeholder_table(None) is True
    assert BrowserAgent._is_placeholder_table([]) is True
    assert BrowserAgent._is_placeholder_table([["加载中"]]) is True


def test_business_data_detection():
    data = {"tables": [{"rows": [{"id": 1}]}]}
    assert BrowserAgent._has_business_data(data) is True
    assert BrowserAgent._has_business_data({"tables": []}) is False


def test_retryable_browser_error_classifier():
    assert BrowserAgent._is_retryable_browser_error("timeout waiting for element")
    assert not BrowserAgent._is_retryable_browser_error("账号或密码错误")
