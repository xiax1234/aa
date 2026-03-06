from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from marsagent.utils.json_store import SafeJsonStore


def test_safe_json_store_basic_read_write(tmp_path: Path):
    fp = tmp_path / "sample.json"
    store = SafeJsonStore(fp)
    assert store.read(default={}) == {}
    payload = {"a": 1, "b": {"c": 2}}
    store.write(payload)
    assert store.read(default={}) == payload


def test_safe_json_store_concurrent_updates(tmp_path: Path):
    fp = tmp_path / "counter.json"
    store = SafeJsonStore(fp)
    store.write({"counter": 0})

    def _inc():
        store.update(lambda data: {"counter": int((data or {}).get("counter", 0)) + 1}, default={"counter": 0})

    with ThreadPoolExecutor(max_workers=10) as ex:
        for _ in range(50):
            ex.submit(_inc)

    data = store.read(default={})
    assert int(data.get("counter", 0)) == 50


def test_safe_json_store_recover_from_backup(tmp_path: Path):
    fp = tmp_path / "recover.json"
    store = SafeJsonStore(fp)
    store.write({"ok": True})

    # 构造损坏主文件 + 可用 bak
    fp.write_text("{invalid-json", encoding="utf-8")
    bak = fp.with_suffix(".json.bak")
    bak.write_text(json.dumps({"ok": "from-bak"}), encoding="utf-8")

    restored = store.read(default={})
    assert restored == {"ok": "from-bak"}
    assert store.read(default={}) == {"ok": "from-bak"}
