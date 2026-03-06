# Task 88: 可观测性 — 深度健康检查与依赖连通性检测

## 方向
可观测性 / 运维

## 优先级
P2

## 预估
0.5-1d

## 目标
增强 `/api/v1/system/health` 端点，支持深度健康检查（检测 MySQL、Redis、ChromaDB、LLM API 的连通性），暴露 Prometheus 格式 metrics 端点。

## 背景
当前健康检查仅返回 `{"status": "ok"}`，不检测下游依赖连通性：
- MySQL 连接池可能耗尽但 health 仍返回 ok
- Redis 不可用时发现延迟
- ChromaDB 不可达不会主动告警
- LLM API Key 失效无感知

## 改动范围
- `marsagent/routers/system.py` — 增强 health 端点
- `marsagent/utils/health_checker.py`（新建）— 依赖检测逻辑
- `marsagent/routers/metrics.py`（新建）— Prometheus 端点

## 实现要点

### 1. 分级健康检查
```python
# GET /api/v1/system/health           — 快速检查（进程存活）
# GET /api/v1/system/health?deep=true — 深度检查（含依赖）

@router.get("/health")
async def health_check(deep: bool = False):
    result = {"status": "ok", "timestamp": datetime.utcnow().isoformat()}
    if deep:
        checks = await run_deep_checks()
        result["dependencies"] = checks
        if any(c["status"] == "error" for c in checks.values()):
            result["status"] = "degraded"
    return result
```

### 2. 依赖检测项
```python
async def run_deep_checks() -> dict:
    return {
        "mysql": await check_mysql(),       # SELECT 1
        "redis": await check_redis(),       # PING
        "chromadb": await check_chromadb(), # heartbeat API
        "llm_api": await check_llm_api(),  # models.list
    }

async def check_mysql() -> dict:
    try:
        start = time.time()
        async with engine.begin() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok", "latency_ms": round((time.time()-start)*1000)}
    except Exception as e:
        return {"status": "error", "error": str(e)}
```

### 3. Prometheus Metrics 端点
```python
# GET /metrics
@router.get("/metrics")
async def prometheus_metrics():
    lines = [
        f"marsagent_agent_executions_total{{agent=\"{name}\"}} {info.total_executions}",
        f"marsagent_agent_success_rate{{agent=\"{name}\"}} {info.success_rate}",
        f"marsagent_agent_avg_execution_time{{agent=\"{name}\"}} {info.avg_execution_time}",
        # ... HTTP 请求计数、错误率、延迟分位数
    ]
    return Response(content="\n".join(lines), media_type="text/plain")
```

### 4. K8s 就绪探针适配
- `/health` 作为 liveness probe（快速）
- `/health?deep=true` 作为 readiness probe（深度）

## 验收标准
- [ ] `GET /api/v1/system/health` 快速响应 < 50ms
- [ ] `GET /api/v1/system/health?deep=true` 检测所有依赖
- [ ] 依赖不可用时返回 `"status": "degraded"` 而非 500
- [ ] `/metrics` 返回 Prometheus 格式数据
- [ ] 新增端点有单元测试
