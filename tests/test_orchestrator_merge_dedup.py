from __future__ import annotations

from marsagent.core.orchestrator import _dedupe_chart_blocks


def test_dedupe_chart_blocks_by_title_and_data_signature() -> None:
    charts = [
        {"chart_type": "table", "title": "商机统计", "data": {"columns": ["a"], "rows": [[1], [2]]}},
        {"chart_type": "table", "title": "商机统计", "data": {"columns": ["a"], "rows": [[1], [2]]}},
        {"chart_type": "table", "title": "商机统计", "data": {"columns": ["a"], "rows": [[1], [3]]}},
    ]
    out = _dedupe_chart_blocks(charts)
    assert len(out) == 2
    assert out[0]["data"]["rows"] == [[1], [2]]
    assert out[1]["data"]["rows"] == [[1], [3]]

