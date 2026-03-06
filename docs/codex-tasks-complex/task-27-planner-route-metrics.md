# Task 27: telemetry 增加 Planner 路径分布指标

> 优先级: P2 | 类型: 可观测性 | 预计改动: 3 个文件

## 目标

在 telemetry 中新增 Planner 路径分布指标，在 `/api/v1/system/metrics` 中暴露，用于量化 Task 09-12 的优化效果。

## 依赖

- Task 26（Planner 决策链路日志）— 提供 route name

## 改动清单

### 1. 修改 `marsagent/utils/telemetry.py`

在 `_metrics` 字典中增加：

```python
_metrics: dict[str, Any] = {
    # ... 现有字段 ...
    "planner_routes": {},          # route_name -> count
    "planner_route_latency_sum": {},  # route_name -> total_seconds
}
```

新增函数：

```python
def record_planner_route(route_name: str, elapsed: float) -> None:
    """记录 Planner 路由路径。"""
    _metrics["planner_routes"][route_name] = _metrics["planner_routes"].get(route_name, 0) + 1
    _metrics["planner_route_latency_sum"][route_name] = (
        _metrics["planner_route_latency_sum"].get(route_name, 0.0) + elapsed
    )
```

### 2. 修改 `marsagent/core/planner.py`

在 Task 26 增加的每个 `logger.info("planner_route_selected", ...)` 之后，调用：

```python
from marsagent.utils.telemetry import record_planner_route
record_planner_route(route, time.time() - t0)
```

### 3. 修改 `marsagent/routers/system.py` — metrics 端点

在 `/api/v1/system/metrics` 的返回值中增加 planner 部分：

```python
from marsagent.utils.telemetry import get_metrics

metrics = get_metrics()
# 在返回的 dict 中增加：
result["planner"] = {
    "routes": metrics.get("planner_routes", {}),
    "route_avg_latency": {
        k: round(metrics["planner_route_latency_sum"].get(k, 0) / max(v, 1), 3)
        for k, v in metrics.get("planner_routes", {}).items()
    },
}
```

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

## 注意事项

- `record_planner_route` 是线程安全的（dict 操作在 CPython 下是原子的，且只有 orchestrator 单线程调用）
- 如果需要更严格的线程安全，可以加 threading.Lock，但当前场景不需要
