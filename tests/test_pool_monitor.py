from sqlalchemy import create_engine, text

from marsagent.utils.pool_monitor import pool_monitor


def test_pool_monitor_snapshot_and_prometheus():
    engine = create_engine("sqlite:///:memory:")
    pool_monitor.attach_engine("test_ds", engine)
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    snap = pool_monitor.snapshot("test_ds")
    assert snap["status"] == "ok"
    lines = pool_monitor.to_prometheus_lines()
    assert any("marsagent_db_pool_size" in x for x in lines)
