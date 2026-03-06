from __future__ import annotations

from unittest.mock import patch


def test_init_session_store_uses_global_singleton():
    from marsagent.config.settings import settings
    from marsagent.core import session_store as store_module

    with patch.object(store_module.session_store, "init") as mock_init:
        store_module.init_session_store()

    cfg = settings.mysql
    mock_init.assert_called_once_with(
        host=cfg.host,
        port=cfg.port,
        user=cfg.user,
        password=cfg.password,
        database=cfg.database,
        pool_size=cfg.pool_size,
        pool_recycle=cfg.pool_recycle,
    )
