"""数据库连接池监控。"""

from __future__ import annotations

from collections import defaultdict
from threading import Lock
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Engine

from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


class PoolMonitor:
    def __init__(self) -> None:
        self._lock = Lock()
        self._engines: dict[str, Engine] = {}
        self._stats: dict[str, dict[str, int]] = defaultdict(
            lambda: {
                "connect": 0,
                "checkout": 0,
                "checkin": 0,
                "close": 0,
                "invalidate": 0,
                "overflow_events": 0,
            }
        )

    def attach_engine(self, datasource_id: str, engine: Engine) -> None:
        with self._lock:
            if datasource_id in self._engines:
                return
            self._engines[datasource_id] = engine
        pool = engine.pool

        @event.listens_for(pool, "connect")
        def _on_connect(dbapi_conn, connection_record):  # noqa: ANN001
            with self._lock:
                self._stats[datasource_id]["connect"] += 1

        @event.listens_for(pool, "checkout")
        def _on_checkout(dbapi_conn, connection_record, connection_proxy):  # noqa: ANN001
            with self._lock:
                self._stats[datasource_id]["checkout"] += 1

        @event.listens_for(pool, "checkin")
        def _on_checkin(dbapi_conn, connection_record):  # noqa: ANN001
            with self._lock:
                self._stats[datasource_id]["checkin"] += 1

        @event.listens_for(pool, "close")
        def _on_close(dbapi_conn, connection_record):  # noqa: ANN001
            with self._lock:
                self._stats[datasource_id]["close"] += 1

        @event.listens_for(pool, "invalidate")
        def _on_invalidate(dbapi_conn, connection_record, exception):  # noqa: ANN001
            with self._lock:
                self._stats[datasource_id]["invalidate"] += 1

        logger.info("db_pool_monitor_attached", datasource_id=datasource_id)

    def snapshot(self, datasource_id: str) -> dict[str, Any]:
        with self._lock:
            engine = self._engines.get(datasource_id)
            stats = dict(self._stats.get(datasource_id, {}))
        if not engine:
            return {"datasource": datasource_id, "status": "not_found"}
        pool = engine.pool
        size = self._read_pool_metric(pool, "size")
        checked_out = self._read_pool_metric(pool, "checkedout")
        checked_in = self._read_pool_metric(pool, "checkedin")
        overflow = self._read_pool_metric(pool, "overflow")
        saturation = (checked_out / size) if size > 0 else 0.0
        level = "ok"
        if saturation > 0.8 or overflow > 0:
            level = "warning"
        return {
            "datasource": datasource_id,
            "status": "ok",
            "size": size,
            "checked_out": checked_out,
            "checked_in": checked_in,
            "overflow": overflow,
            "saturation": round(saturation, 3),
            "level": level,
            "events": stats,
        }

    @staticmethod
    def _read_pool_metric(pool: Any, attr: str) -> int:
        """兼容 SQLAlchemy 不同版本的池指标访问方式（属性或方法）。"""
        if not hasattr(pool, attr):
            return 0
        value = getattr(pool, attr)
        try:
            value = value() if callable(value) else value
            return int(value)
        except Exception:
            return 0

    def snapshot_all(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            keys = list(self._engines.keys())
        return {k: self.snapshot(k) for k in keys}

    def to_prometheus_lines(self) -> list[str]:
        lines: list[str] = []
        for ds_id, item in self.snapshot_all().items():
            lines.append(f'marsagent_db_pool_size{{datasource="{ds_id}"}} {item.get("size", 0)}')
            lines.append(f'marsagent_db_pool_checked_out{{datasource="{ds_id}"}} {item.get("checked_out", 0)}')
            lines.append(f'marsagent_db_pool_checked_in{{datasource="{ds_id}"}} {item.get("checked_in", 0)}')
            lines.append(f'marsagent_db_pool_overflow{{datasource="{ds_id}"}} {item.get("overflow", 0)}')
            lines.append(f'marsagent_db_pool_saturation_ratio{{datasource="{ds_id}"}} {item.get("saturation", 0)}')
            events = item.get("events", {}) or {}
            for evt, cnt in events.items():
                lines.append(f'marsagent_db_pool_events_total{{datasource="{ds_id}",event="{evt}"}} {int(cnt)}')
        return lines


pool_monitor = PoolMonitor()
