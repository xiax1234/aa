#!/usr/bin/env python3
from __future__ import annotations

import argparse
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Tuple
import xml.etree.ElementTree as ET


W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
VALID_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}


@dataclass(frozen=True)
class SourceSpec:
    slug: str
    filename: str
    kind: str  # docx | pptx
    title: str


SOURCES: List[SourceSpec] = [
    SourceSpec("training-exercises", "低代码平台-配置培训练习题.pptx", "pptx", "低代码平台配置培训练习题"),
    SourceSpec("training-manual", "低代码平台-配置培训手册.pptx", "pptx", "低代码平台配置培训手册"),
    SourceSpec("operation-manual", "aPaaS平台操作手册.docx", "docx", "aPaaS平台操作手册"),
    SourceSpec("operation-guide", "aPaaS平台操作指南.docx", "docx", "aPaaS平台操作指南"),
    SourceSpec("backend-dev-guide", "aPaaS平台后端自开发指南.docx", "docx", "aPaaS平台后端自开发指南"),
    SourceSpec("frontend-dev-guide", "aPaaS平台前端自开发指南.docx", "docx", "aPaaS平台前端自开发指南"),
    SourceSpec("openapi-guide", "aPaaS平台OpenAPI文档.docx", "docx", "aPaaS平台OpenAPI文档"),
    SourceSpec("training-checklist", "aPaaS前端&后端培训准备工作Checklist.docx", "docx", "aPaaS前后端培训准备Checklist"),
]


DOCX_HEADING_LEVEL_MAP: Dict[str, Dict[str, int]] = {
    "operation-manual": {"2": 1, "3": 2, "4": 2, "5": 3, "6": 4, "Heading1": 1, "Heading2": 2, "Heading3": 3},
    "operation-guide": {"2": 1, "3": 1, "4": 2, "5": 3, "Heading1": 1, "Heading2": 2, "Heading3": 3},
    "backend-dev-guide": {"1": 1, "Heading1": 1, "Heading2": 2},
    "frontend-dev-guide": {"1": 1, "2": 2, "3": 3, "4": 4, "Heading1": 1, "Heading2": 2, "Heading3": 3},
    "openapi-guide": {"2": 1, "3": 2, "4": 3, "5": 4, "6": 5, "Heading1": 1, "Heading2": 2, "Heading3": 3, "Heading4": 4},
    "training-checklist": {"2": 1, "3": 2, "Heading1": 1, "Heading2": 2},
}


def norm_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    text = re.sub(r"-\s*\d+\s*-", "", text).strip()
    text = text.replace("", "")
    return text


def safe_name(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", name).strip("-")


def read_docx_styles(zf: zipfile.ZipFile) -> Dict[str, str]:
    styles: Dict[str, str] = {}
    if "word/styles.xml" not in zf.namelist():
        return styles
    try:
        root = ET.fromstring(zf.read("word/styles.xml"))
    except ET.ParseError:
        return styles
    for style in root.findall(f".//{W_NS}style"):
        style_id = style.attrib.get(f"{W_NS}styleId") or style.attrib.get("styleId")
        name_elt = style.find(f"{W_NS}name")
        if not style_id or name_elt is None:
            continue
        val = name_elt.attrib.get(f"{W_NS}val") or name_elt.attrib.get("val")
        if val:
            styles[style_id] = val
    return styles


def heading_level(style_id: str, style_name: str, level_map: Dict[str, int]) -> int:
    if style_id in level_map:
        return level_map[style_id]
    if style_name in level_map:
        return level_map[style_name]

    lower_id = style_id.lower()
    lower_name = style_name.lower()
    for token in (lower_id, lower_name):
        m = re.search(r"heading\s*([1-6])", token)
        if m:
            return int(m.group(1))
        m = re.search(r"标题\s*([1-6])", token)
        if m:
            return int(m.group(1))
    return 0


def extract_docx_digest(
    src: Path,
    slug: str,
    title: str,
    out_md: Path,
    asset_dir: Path,
    max_lines_per_section: int = 12,
    max_sections: int = 220,
    max_images: int = 40,
) -> Dict[str, int]:
    level_map = DOCX_HEADING_LEVEL_MAP.get(slug, {})
    with zipfile.ZipFile(src) as zf:
        style_names = read_docx_styles(zf)
        all_names = zf.namelist()
        media = [n for n in all_names if n.startswith("word/media/")]

        asset_dir.mkdir(parents=True, exist_ok=True)
        exported_images: List[str] = []
        export_idx = 0
        for media_name in media:
            ext = Path(media_name).suffix.lower()
            if ext not in VALID_IMAGE_EXTS:
                continue
            export_idx += 1
            if export_idx > max_images:
                break
            ext = Path(media_name).suffix.lower() or ".bin"
            out_name = f"docx-{export_idx:03d}{ext}"
            dst = asset_dir / out_name
            with zf.open(media_name) as r, dst.open("wb") as w:
                shutil.copyfileobj(r, w)
            exported_images.append(out_name)

        sections: List[Tuple[int, str, List[str]]] = []
        current_level = 2
        current_title = "文档摘要"
        current_lines: List[str] = []

        def flush_section() -> None:
            nonlocal current_lines
            if not current_lines and current_title != "文档摘要":
                return
            sections.append((current_level, current_title, current_lines[:]))
            current_lines = []

        para_count = 0
        for _, elem in ET.iterparse(zf.open("word/document.xml"), events=("end",)):
            if elem.tag != f"{W_NS}p":
                continue

            para_count += 1
            style_id = ""
            ppr = elem.find(f"{W_NS}pPr")
            if ppr is not None:
                pstyle = ppr.find(f"{W_NS}pStyle")
                if pstyle is not None:
                    style_id = pstyle.attrib.get(f"{W_NS}val") or pstyle.attrib.get("val") or ""

            style_name = style_names.get(style_id, "")
            level = heading_level(style_id, style_name, level_map)
            text = norm_text("".join((t.text or "") for t in elem.iter(f"{W_NS}t")))
            elem.clear()
            if not text:
                continue
            if text in {"目录", "CONTENTS"}:
                continue
            if re.search(r"^\d+(\.\d+)*\s*.*-\s*\d+\s*-$", text):
                continue

            if level > 0 and len(sections) < max_sections:
                flush_section()
                current_level = min(level + 1, 6)
                current_title = text
                current_lines = []
                continue

            if len(current_lines) < max_lines_per_section:
                if text not in current_lines:
                    current_lines.append(text)

        flush_section()

    lines: List[str] = []
    lines.append(f"# {title}（结构化提炼）")
    lines.append("")
    lines.append(f"> 来源文件：`{src.name}`")
    lines.append("")
    lines.append("## 文档信息")
    lines.append(f"- 章节数：{len(sections)}")
    lines.append(f"- 段落总数：{para_count}")
    lines.append(f"- 原始图片数：{len(media)}")
    lines.append(f"- 已提取图片数：{len(exported_images)}")
    lines.append("")
    lines.append("## 章节摘要")
    lines.append("")

    for level, sec_title, sec_lines in sections:
        if sec_title in {"文档摘要"} and not sec_lines:
            continue
        heading_marks = "#" * max(level, 2)
        lines.append(f"{heading_marks} {sec_title}")
        lines.append("")
        if sec_lines:
            for ln in sec_lines:
                lines.append(f"- {ln}")
        else:
            lines.append("- （本节无可提取正文）")
        lines.append("")

    if exported_images:
        lines.append("## 图示摘录")
        lines.append("")
        for img in exported_images[:6]:
            lines.append(f"![{title}-{img}](../assets/{slug}/{img})")
            lines.append("")

    out_md.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return {
        "sections": len(sections),
        "paragraphs": para_count,
        "images_total": len(media),
        "images_exported": len(exported_images),
    }


def slide_image_map(zf: zipfile.ZipFile, slide_idx: int) -> List[str]:
    rel_path = f"ppt/slides/_rels/slide{slide_idx}.xml.rels"
    if rel_path not in zf.namelist():
        return []
    try:
        root = ET.fromstring(zf.read(rel_path))
    except ET.ParseError:
        return []
    imgs: List[str] = []
    for rel in root.findall(f".//{R_NS}Relationship"):
        target = rel.attrib.get("Target", "")
        if "/media/" not in target:
            continue
        media_name = target.split("/media/", 1)[-1]
        imgs.append(f"ppt/media/{media_name}")
    return imgs


def extract_pptx_digest(src: Path, title: str, slug: str, out_md: Path, asset_dir: Path) -> Dict[str, int]:
    with zipfile.ZipFile(src) as zf:
        names = zf.namelist()
        slide_files = sorted(
            [n for n in names if n.startswith("ppt/slides/slide") and n.endswith(".xml")],
            key=lambda p: int(re.search(r"slide(\d+)\.xml$", p).group(1)),  # type: ignore[union-attr]
        )

        asset_dir.mkdir(parents=True, exist_ok=True)
        lines: List[str] = []
        lines.append(f"# {title}（结构化提炼）")
        lines.append("")
        lines.append(f"> 来源文件：`{src.name}`")
        lines.append("")
        lines.append("## 文档信息")
        lines.append(f"- 幻灯片数：{len(slide_files)}")
        lines.append("")
        lines.append("## 幻灯片摘要")
        lines.append("")

        exported_count = 0
        referenced_total = 0
        for slide_path in slide_files:
            m = re.search(r"slide(\d+)\.xml$", slide_path)
            if not m:
                continue
            idx = int(m.group(1))
            texts: List[str] = []
            for _, elem in ET.iterparse(zf.open(slide_path), events=("end",)):
                if elem.tag == f"{A_NS}t":
                    t = norm_text(elem.text or "")
                    if t:
                        texts.append(t)
                elem.clear()
            if not texts:
                continue
            title_text = texts[0]
            bullet_texts = []
            seen = set()
            for t in texts[1:]:
                if t in seen:
                    continue
                seen.add(t)
                bullet_texts.append(t)
                if len(bullet_texts) >= 8:
                    break

            lines.append(f"### Slide {idx:02d} - {title_text}")
            lines.append("")
            if bullet_texts:
                for b in bullet_texts:
                    lines.append(f"- {b}")
            else:
                lines.append("- （本页以图片或图形为主）")
            lines.append("")

            slide_images = slide_image_map(zf, idx)
            referenced_total += len(slide_images)
            img_idx = 0
            for media_name in slide_images:
                if media_name not in names:
                    continue
                ext = Path(media_name).suffix.lower() or ".png"
                if ext not in VALID_IMAGE_EXTS:
                    continue
                img_idx += 1
                if img_idx > 3:
                    break
                out_name = f"slide-{idx:02d}-{img_idx:02d}{ext}"
                dst = asset_dir / out_name
                with zf.open(media_name) as r, dst.open("wb") as w:
                    shutil.copyfileobj(r, w)
                exported_count += 1
                lines.append(f"![{title}-slide{idx}-{img_idx}](../assets/{slug}/{out_name})")
                lines.append("")

    out_md.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return {"slides": len(slide_files), "images_referenced": referenced_total, "images_exported": exported_count}


def write_source_index(index_path: Path, rows: Iterable[Tuple[SourceSpec, Dict[str, int]]]) -> None:
    lines = [
        "# 源文档映射",
        "",
        "| 文档 | 类型 | 提炼文件 | 图片目录 | 核心统计 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for spec, stats in rows:
        stat_text = " / ".join(f"{k}:{v}" for k, v in stats.items())
        lines.append(
            f"| {spec.title} | `{spec.kind}` | `../sources/{spec.slug}.md` | `../assets/{spec.slug}/` | {stat_text} |"
        )
    lines.append("")
    index_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build low-code markdown knowledge base from DOCX/PPTX sources.")
    parser.add_argument(
        "--src-dir",
        default="/Users/mars/低代码/aPaaS培训",
        help="Source folder containing the provided DOCX/PPTX files.",
    )
    parser.add_argument("--out-dir", default="docs/lowcode-kb", help="Knowledge base output directory.")
    args = parser.parse_args()

    src_dir = Path(args.src_dir)
    out_dir = Path(args.out_dir)
    sources_dir = out_dir / "sources"
    assets_dir = out_dir / "assets"
    appendix_dir = out_dir / "appendix"
    sources_dir.mkdir(parents=True, exist_ok=True)
    assets_dir.mkdir(parents=True, exist_ok=True)
    appendix_dir.mkdir(parents=True, exist_ok=True)

    rows: List[Tuple[SourceSpec, Dict[str, int]]] = []
    for spec in SOURCES:
        src = src_dir / spec.filename
        if not src.exists():
            rows.append((spec, {"missing": 1}))
            continue
        out_md = sources_dir / f"{spec.slug}.md"
        asset_subdir = assets_dir / spec.slug
        if asset_subdir.exists():
            shutil.rmtree(asset_subdir)
        if spec.kind == "docx":
            stats = extract_docx_digest(src, spec.slug, spec.title, out_md, asset_subdir)
        else:
            stats = extract_pptx_digest(src, spec.title, spec.slug, out_md, asset_subdir)
        rows.append((spec, stats))

    write_source_index(appendix_dir / "source-index.md", rows)


if __name__ == "__main__":
    main()
