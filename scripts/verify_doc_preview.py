#!/usr/bin/env python3
"""验证文档预览 API：通过 HTTP 请求后端，检查能否返回含图片的 HTML。"""
from __future__ import annotations

import json
import re
import sys
import urllib.parse
from pathlib import Path

# 添加项目根到 path
_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_root))


def main() -> None:
    base_url = "http://localhost:8000"
    test_source = "替换域名ssl证书-rancher界面操作.docx"
    test_collection = "apaas"

    print("=== 验证文档预览流程 ===\n")
    print(f"测试: collection={test_collection}, source={test_source}")
    print(f"API: {base_url}/api/v1/knowledge/...\n")

    # 1. 检查 knowledge_files
    kb_dir = _root / "knowledge_files"
    if kb_dir.exists():
        print("1. knowledge_files 内容:")
        for coll_dir in sorted(kb_dir.iterdir()):
            if coll_dir.is_dir():
                for f in sorted(coll_dir.iterdir()):
                    if f.suffix == ".meta":
                        try:
                            m = json.loads(f.read_text(encoding="utf-8"))
                            orig = m.get("original_filename", "")
                            print(f"   {coll_dir.name}: {orig}")
                        except Exception:
                            print(f"   {coll_dir.name}/{f.name}: (解析失败)")
    else:
        print("1. knowledge_files 目录不存在")

    # 2. HTTP 请求测试
    print("\n2. 请求 preview API...")
    try:
        import urllib.request

        path = f"/api/v1/knowledge/{urllib.parse.quote(test_collection)}/source/{urllib.parse.quote(test_source)}?preview=1"
        url = base_url + path
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=15) as resp:
            html = resp.read().decode("utf-8")
            status = resp.status
    except urllib.error.HTTPError as e:
        print(f"   HTTP 错误: {e.code} {e.reason}")
        try:
            body = e.read().decode("utf-8")
            err = json.loads(body) if body.strip().startswith("{") else {}
            print(f"   详情: {err.get('detail', body[:200])}")
        except Exception:
            pass
        return
    except Exception as e:
        print(f"   请求失败: {e}")
        print("   请确保后端已启动: python -m uvicorn marsagent.main:app --port 8000")
        return

    print(f"   状态: {status}")
    print(f"   HTML 长度: {len(html)} 字符")

    # 3. 检查 HTML 中的图片
    img_data_count = html.count("data:image")
    img_src_count = len(re.findall(r'<img[^>]+src="data:image[^"]*"', html))
    print(f"   含 data:image 的 img 标签: {img_src_count}")
    print(f"   data:image 出现次数: {img_data_count}")

    if img_data_count > 0:
        print("\n   ✅ 预览 HTML 包含图片，修复应已生效")
    else:
        print("\n   ⚠ 预览 HTML 未包含 base64 图片（可能文档无图或转换失败）")

    print("\n=== 验证完成 ===")


if __name__ == "__main__":
    main()
