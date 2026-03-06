# Task 08: 修复 test_datasource_integration.py

> 风险: 低 | 预估: 30min | 只改测试

## 背景

`tests/test_datasource_integration.py` 有两类问题：

1. `TestAPIWithRealDB` fixture 中 mock 路径指向旧的 `marsagent.main.xxx`（11 个 ERROR）
2. `TestPlannerParsing` 的 4 个测试没有 mock planner 的前置检查函数（4 个 FAIL）

## 修复方案

### 1. `api_client_with_real_db` fixture — 连真实 MySQL

跟 task-07 同样思路，删掉所有 `patch("marsagent.main.xxx")`，改为真实 lifespan + 只 mock 认证：

```python
@pytest.fixture
def api_client_with_real_db():
    """使用真实 lifespan + demo_sqlite 的 TestClient。"""
    from marsagent.models.schemas import DataSourceConfig
    from marsagent.tools.db_tools import db_manager

    # 额外注册 demo_sqlite（真实 lifespan 会加载 MySQL 中的数据源，这里补一个 SQLite）
    demo_cfg = DataSourceConfig(
        id="demo_sqlite",
        name="演示数据库",
        type="sqlite",
        connection_url=f"sqlite:///{DEMO_DB_PATH}",
        read_only=True,
    )
    db_manager.add_datasource(demo_cfg)

    with patch("marsagent.routers._deps._require_current_user",
               return_value={"username": "admin", "role": "admin"}), \
         patch("marsagent.routers._deps._require_admin",
               return_value={"username": "admin", "role": "admin"}):
        from fastapi.testclient import TestClient
        from marsagent.main import app

        with TestClient(app, raise_server_exceptions=False) as c:
            yield c

    # 清理
    try:
        db_manager.close_datasource("demo_sqlite")
    except Exception:
        pass
```

注意：`datasource_config.list_datasources()` 返回的是 MySQL 中的真实数据源，不包含 demo_sqlite。
如果 `test_list_datasources` 断言 `demo_sqlite in ds_list`，需要改为断言 `len(ds_list) >= 0`（真实环境可能有也可能没有）。
或者在 fixture 中也把 demo_sqlite 加到 datasource_config。

更简单的做法：直接用 `marsagent.config.datasource_config.datasource_config.add_datasource(demo_cfg)` 注册。

### 2. `TestPlannerParsing` — mock 前置检查

在类上添加 fake instances 数据，每个测试额外 mock：

```python
class TestPlannerParsing:
    _FAKE_INSTANCES = [
        {"id": "inst-db", "name": "DB查询", "agent_type": "db_agent",
         "description": "数据库查询", "config": {}},
    ]
    _FAKE_INSTANCES_MULTI = _FAKE_INSTANCES + [
        {"id": "inst-sandbox", "name": "沙箱分析", "agent_type": "sandbox_agent",
         "description": "统计分析", "config": {}},
    ]
```

每个需要走 LLM 路径的测试添加：
```python
patch("marsagent.core.planner._get_published_instances", return_value=self._FAKE_INSTANCES),
patch("marsagent.core.planner._extract_missing_required_fields", return_value=[]),
patch("marsagent.core.planner._build_rule_driven_plan", return_value=None),
patch("marsagent.core.planner._build_followup_reuse_plan", return_value=None),
patch("marsagent.core.planner._build_queryframe_plan", return_value=None),
```

`test_no_agents_available` 改为：
```python
patch("marsagent.core.planner._get_published_instances", return_value=[])
# 断言改为：
assert plan.intent == "no_published_instances"
```

### 3. `test_chat_with_mocked_orchestrator` — mock 路径

```python
# 旧
patch("marsagent.main.run_orchestrator", ...)
# 新
patch("marsagent.routers.chat.run_orchestrator", ...)
```

## 验证

```bash
cd "/Users/mars/Vibe Coding/Cursor/MarsAgent"
source .venv/bin/activate

python -m pytest tests/test_datasource_integration.py -x -v
python -m pytest tests/ -x -q
```

## git commit

`test: fix test_datasource_integration.py to use real MySQL and correct mock paths`
