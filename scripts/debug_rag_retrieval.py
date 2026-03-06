#!/usr/bin/env python3
"""RAG 检索诊断脚本：检查知识库内容及关键词检索结果。

用法:
  cd /path/to/marsagent-runtime
  .venv/bin/python scripts/debug_rag_retrieval.py "如何删除数据字典"
  .venv/bin/python scripts/debug_rag_retrieval.py "如何删除数据字典" --collection my_collection
"""
import argparse
import sys
from pathlib import Path

# 添加项目根目录到 path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from marsagent.agents.rag_agent import (
    vector_store,
    _extract_keyword_for_search,
    _extract_keyword_candidates,
    MIN_RELEVANCE_SCORE,
)


def main():
    parser = argparse.ArgumentParser(description="RAG 检索诊断")
    parser.add_argument("query", help="用户问题，如：如何删除数据字典")
    parser.add_argument("--collection", default="default", help="知识库名称")
    args = parser.parse_args()

    query = args.query.strip()
    coll = args.collection

    print("=" * 60)
    print("RAG 检索诊断")
    print("=" * 60)
    print(f"问题: {query}")
    print(f"知识库: {coll}")
    print()

    # 1. 知识库概况
    try:
        info = vector_store.get_collection_info(coll)
        print("【知识库概况】")
        print(f"  总切片数: {info['total_chunks']}")
        print(f"  文档来源: {list(info.get('sources', {}).keys())[:20]}")
        if info.get("sources"):
            for src, cnt in list(info["sources"].items())[:10]:
                print(f"    - {src}: {cnt} 个切片")
        print()
    except Exception as e:
        print(f"【知识库概况】错误: {e}\n")
        return 1

    # 2. 关键词提取
    kw = _extract_keyword_for_search(query)
    candidates = _extract_keyword_candidates(query)
    print("【关键词提取】")
    print(f"  主关键词: {kw}")
    print(f"  候选列表: {candidates}")
    print()

    # 3. 向量检索
    try:
        vec_docs = vector_store.query(coll, query, n_results=15)
        print("【向量检索】")
        print(f"  返回数: {len(vec_docs)}")
        for i, d in enumerate(vec_docs[:5]):
            src = d.get("metadata", {}).get("source", "?")
            score = d.get("score", 0)
            snippet = (d.get("content", "") or "")[:60].replace("\n", " ")
            print(f"  [{i+1}] {src} (score={score:.3f}) {snippet}...")
        print()
    except Exception as e:
        print(f"【向量检索】错误: {e}\n")

    # 4. 关键词检索（get_by_keyword）
    for kw in candidates:
        try:
            kw_docs = vector_store.get_by_keyword(coll, kw, limit=10)
            print(f"【关键词检索 $contains '{kw}'】")
            print(f"  返回数: {len(kw_docs)}")
            for i, d in enumerate(kw_docs[:5]):
                src = d.get("metadata", {}).get("source", "?")
                snippet = (d.get("content", "") or "")[:80].replace("\n", " ")
                print(f"  [{i+1}] {src} {snippet}...")
            if kw_docs:
                print()
                break
        except Exception as e:
            print(f"  错误: {e}")
    print()

    print("【建议】")
    if not vec_docs and not kw_docs:
        print("  - 若关键词检索报错，可能是 ChromaDB FTS 未启用")
        print("  - 确认文档已上传到该知识库")
        print("  - 确认文档内容包含关键词（如「删除数据字典」）")
    elif "删除数据字典" in str(info.get("sources", {}).keys()):
        print("  - 文档已在知识库中，若仍检索不到请检查切片内容是否含关键词")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
