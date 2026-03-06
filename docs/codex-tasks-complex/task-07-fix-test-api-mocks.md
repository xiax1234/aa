# Task 07: 修复 test_api.py — 连真实 MySQL，不 mock 基础设施

> 风险: 中 | 预估: 1.5h | 只改测试

## 背景

`tests/test_api.py` 中所有 `patch("marsagent.main.xxx")` 的 mock 路径指向旧的巨型 `main.py`，
路由拆分到 `marsagent/routers/` 后全部失效。

与其逐个修 mock 路径，不如改为**连真实本地 MySQL + 真实 lifespan**，只 mock 认证。
这样测试更真实，也不会再因为模块拆分而反复断裂。

## 本地环境

```
MySQL: localhost:3306, user=marsagent, password=marsagent2026, database=marsagent
Redis: 可选（连不上会自动降级内存模式）
```

已验证：真实 lifespan 启动正常，13 个 agent 注册，所有端点返回 200。

## 修复方案

### 1. 替换 `client` fixture

删掉所有 `patch("marsagent.main.xxx")` 的 mock，改为：

```python
@pytest.fixture
def client():
    """使用真实 lifespan 的 TestClient，只 mock 认证。"""
    from fastapi.testclient import TestClient

    with patch("marsagent.routers._deps._require_current_user",
               return_value={"username": "admin", "role": "admin"}), \
         patch("marsagent.routers._deps._require_admin",
               return_value={"username": "admin", "role": "admin"}):
        from marsagent.main import app
        with TestClient(app, raise_server_exceptions=False) as c:
            yield c
```

### 2. 删除 fixture 中的 mock 对象引用

旧代码中 `c._mock_ds_config`、`c._mock_mem` 等不再需要。
测试中如果有 `client._mock_xxx.assert_called()` 之类的断言，删除或改为验证 API 返回值。

### 3. 修复独立函数测试的 import 路径

```python
# 旧
from marsagent.main import _normalize_datasource_type
from marsagent.main import _pick_default_allowed_menus
from marsagent.main import _extract_ui_actions

# 新
from marsagent.routers.datasources import _normalize_datasource_type
from marsagent.routers.apaas import _pick_default_allowed_menus
from marsagent.routers.chat import _extract_ui_actions
```

### 4. 修复需要 mock 外部调用的测试

以下测试仍需 mock，但 mock 路径改为 router 模块：

| 测试 | mock 路径 |
|------|-----------|
| `test_models` | `marsagent.routers.system.list_models`, `marsagent.routers.system.get_active_model_id` |
| `test_set_active_model` | `marsagent.routers.system.set_active_model_id`, `marsagent.routers.system.get_active_model_id` |
| `test_get/update_agent_main_rules` | `marsagent.routers.system.load_agent_main_rules`, `marsagent.routers.system.save_agent_main_rules`, `marsagent.routers.system.rules_file_path` |
| `test_run_regression` | `marsagent.routers.system.subprocess.run` |
| `test_chat_success` | `marsagent.routers.chat.run_orchestrator` |
| `test_chat_with_attachments` | `marsagent.routers.chat.run_orchestrator` |
| `test_ws_chat_*` | `marsagent.routers.chat.run_orchestrator`, `marsagent.routers.chat.WS_HEARTBEAT_SEC` |
| `test_openclaw_callback_*` | `marsagent.routers.openclaw.run_orchestrator`, `marsagent.routers.openclaw.openclaw_bridge_store`, `marsagent.routers.openclaw.datasource_config` |
| `test_replay_trace_rerun` | `marsagent.routers.system.run_orchestrator` |
| `test_preview_apaas_onboarding` | `marsagent.routers.apaas.create_apaas_onboarding_confirmation` |
| `test_apply_apaas_onboarding_*` | `marsagent.routers.apaas.get_apaas_onboarding_confirmation`, `marsagent.routers.apaas.mark_apaas_onboarding_confirmation_applied`, `marsagent.routers.apaas.datasource_config` |

### 5. 可以直接验证真实数据的测试

以下测试不再需要 mock，直接验证真实返回：

- `test_root` — 验证 `name == "MarsAgent"`
- `test_health` — 验证 `status == "healthy"`
- `test_capabilities` — 验证返回包含 `datasources`, `mcp_services` 等
- `test_list_agents` — 验证 `agents` 列表非空
- `test_list_datasources` — 验证返回真实数据源
- `test_list_sessions` — 验证返回 sessions 列表
- `test_list_mcp_services` — 验证返回 MCP 服务列表
- `test_list_openclaw_systems` — 验证返回 OpenClaw 系统列表

### 6. trace_store 相关测试

`trace_store` 现在是真实的（MySQL 或 JSON 后端），测试中：
- `test_list_traces` — 直接调 API，验证返回格式
- `test_replay_trace` — 如果 trace 不存在返回 404 是正常的，调整断言

## 执行步骤

1. 重写 `client` fixture（只 mock 认证）
2. 修复 3 个独立函数测试的 import
3. 逐个修复需要 mock 的测试（替换 mock 路径）
4. 删除不再需要的 mock 断言（`assert_called` 等）
5. 运行 `python -m pytest tests/test_api.py -x -v` 逐步验证

## 验证

```bash
cd "/Users/mars/Vibe Coding/Cursor/MarsAgent"
source .venv/bin/activate

# 确认 MySQL 可连
python3 -c "import pymysql; c=pymysql.connect(host='localhost',port=3306,user='marsagent',password='marsagent2026',database='marsagent'); print('MySQL OK'); c.close()"

# 跑测试
python -m pytest tests/test_api.py -x -v
python -m pytest tests/ -x -q
```

## git commit

`test: rewrite test_api.py to use real MySQL lifespan instead of mocking main.py`
