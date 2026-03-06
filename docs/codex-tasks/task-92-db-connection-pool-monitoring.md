# Task 92: 性能 — 数据库连接池监控与自适应调整

## 方向
性能优化 / 可观测性

## 优先级
P3

## 预估
0.5-1d

## 目标
为 SQLAlchemy 连接池增加运行时监控（活跃连接、等待数、溢出次数），并支持基于负载的自适应调整。

## 背景
当前 `db_tools.py` 中的数据库连接池使用静态配置：
- `pool_size=5`、`pool_recycle=3600` 固定值
- 无法观测连接池使用情况（是否饱和、等待队列长度）
- 高并发场景可能耗尽连接但无告警
- 多数据源场景下不同数据源的池大小不应相同

## 改动范围
- `marsagent/tools/db_tools.py` — 增加连接池事件监听
- `marsagent/utils/pool_monitor.py`（新建）— 连接池监控
- `marsagent/routers/metrics.py` — 导出连接池指标

## 实现要点

### 1. SQLAlchemy 连接池事件监听
```python
from sqlalchemy import event

def setup_pool_monitoring(engine, datasource_name: str):
    pool = engine.pool

    @event.listens_for(pool, "checkout")
    def on_checkout(dbapi_conn, connection_record, connection_proxy):
        pool_metrics.record_checkout(datasource_name)

    @event.listens_for(pool, "checkin")
    def on_checkin(dbapi_conn, connection_record):
        pool_metrics.record_checkin(datasource_name)

    @event.listens_for(pool, "overflow")
    def on_overflow(dbapi_conn, connection_record):
        pool_metrics.record_overflow(datasource_name)
```

### 2. 监控指标
```python
class PoolMetrics:
    def snapshot(self, datasource_name: str) -> dict:
        pool = engines[datasource_name].pool
        return {
            "size": pool.size(),
            "checked_in": pool.checkedin(),
            "checked_out": pool.checkedout(),
            "overflow": pool.overflow(),
            "queue_size": pool._pool.qsize() if hasattr(pool, '_pool') else 0,
        }
```

### 3. Prometheus 指标导出
```
marsagent_db_pool_size{datasource="crm"} 5
marsagent_db_pool_checked_out{datasource="crm"} 3
marsagent_db_pool_overflow{datasource="crm"} 0
marsagent_db_pool_wait_time_seconds{datasource="crm"} 0.012
```

### 4. 告警阈值
- `checked_out / size > 0.8` → warning
- `overflow > 0` → warning
- `wait_time > 5s` → critical

## 验收标准
- [ ] 每个数据源的连接池状态可通过 API 查询
- [ ] Prometheus 指标包含连接池数据
- [ ] 连接池饱和时日志输出 warning
- [ ] 不影响现有数据库操作性能
