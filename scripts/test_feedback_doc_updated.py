#!/usr/bin/env python3
"""验证差评 doc_updated 标记：加载 store、标记一条、再列表检查。"""
import sys
from pathlib import Path

# 让 marsagent 可被导入
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from marsagent.config.feedback_store import feedback_store, FEEDBACK_JSON

def main():
    # 无 MySQL，使用 JSON
    feedback_store.init(pool=None)
    print("FEEDBACK_JSON path:", FEEDBACK_JSON.resolve())
    print("JSON exists:", FEEDBACK_JSON.exists())
    print("Memory keys (ids):", list(feedback_store._memory.keys())[:3], "...")

    # 取一条差评（会话 sess_mm2w7jzp 的 id 从 feedback_records.json 可知为 b8265f2b510e4492）
    items = feedback_store.list_feedback(rating=-1, limit=10)
    print("List feedback (rating=-1) count:", len(items))
    if not items:
        print("No negative feedback found. Skip test.")
        return
    fb = items[0]
    fid = fb.get("id")
    session_id = fb.get("session_id")
    doc_updated_before = fb.get("doc_updated")
    print(f"First item: id={fid}, session_id={session_id}, doc_updated={doc_updated_before}")

    # 标记为已更新
    ok = feedback_store.set_doc_updated(fid, True)
    print("set_doc_updated(True) returned:", ok)

    # 再查列表
    items2 = feedback_store.list_feedback(rating=-1, limit=10)
    found = next((x for x in items2 if x.get("id") == fid), None)
    print("After update, same item doc_updated:", found.get("doc_updated") if found else "NOT FOUND")

    # 读文件看是否持久化
    if FEEDBACK_JSON.exists():
        import json
        data = json.loads(FEEDBACK_JSON.read_text(encoding="utf-8"))
        rec = data.get(fid) if isinstance(data, dict) else None
        print("In file, record doc_updated:", rec.get("doc_updated") if rec else "N/A")

    print("Done.")

if __name__ == "__main__":
    main()
