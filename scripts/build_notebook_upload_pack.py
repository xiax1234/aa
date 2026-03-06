#!/usr/bin/env python3
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import struct
from pathlib import Path
from typing import Dict, List, Tuple
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile


IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
INLINE_CODE_RE = re.compile(r"`([^`]+)`")
VALID_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif"}


def clean_inline_md(text: str) -> str:
    text = LINK_RE.sub(r"\1 (\2)", text)
    text = INLINE_CODE_RE.sub(r"\1", text)
    text = text.replace("**", "").replace("__", "").replace("*", "")
    return text.strip()


def get_image_size(path: Path) -> Tuple[int, int]:
    ext = path.suffix.lower()
    data = path.read_bytes()
    if ext == ".png" and len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        width, height = struct.unpack(">II", data[16:24])
        return int(width), int(height)
    if ext in {".jpg", ".jpeg"} and data.startswith(b"\xff\xd8"):
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            i += 2
            if marker in {0xD8, 0xD9, 0x01} or 0xD0 <= marker <= 0xD7:
                continue
            seg_len = struct.unpack(">H", data[i : i + 2])[0]
            if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
                if i + 7 < len(data):
                    height, width = struct.unpack(">HH", data[i + 3 : i + 7])
                    return int(width), int(height)
                break
            i += seg_len
    return (960, 540)


def px_to_emu(px: int) -> int:
    return int(px * 9525)


def scaled_emu(width_px: int, height_px: int, max_width_emu: int = 5_800_000) -> Tuple[int, int]:
    cx = max(px_to_emu(width_px), 1)
    cy = max(px_to_emu(height_px), 1)
    if cx <= max_width_emu:
        return cx, cy
    ratio = max_width_emu / cx
    return max_width_emu, max(int(cy * ratio), 1)


def parse_markdown(md_file: Path) -> List[Dict[str, str]]:
    lines = md_file.read_text(encoding="utf-8").splitlines()
    blocks: List[Dict[str, str]] = []
    in_code = False
    code_buf: List[str] = []

    def flush_code() -> None:
        nonlocal code_buf
        if code_buf:
            blocks.append({"type": "code", "text": "\n".join(code_buf)})
            code_buf = []

    for raw in lines:
        line = raw.rstrip("\n")
        s = line.strip()

        if s.startswith("```"):
            if in_code:
                flush_code()
                in_code = False
            else:
                in_code = True
            continue

        if in_code:
            code_buf.append(line)
            continue

        if not s:
            blocks.append({"type": "blank"})
            continue

        img = IMAGE_RE.fullmatch(s)
        if img:
            alt, src = img.group(1).strip(), img.group(2).strip()
            abs_src = (md_file.parent / src).resolve()
            blocks.append({"type": "image", "alt": alt or "image", "src": str(abs_src)})
            continue

        if s.startswith("#"):
            level = min(len(s) - len(s.lstrip("#")), 6)
            blocks.append({"type": "heading", "level": str(level), "text": clean_inline_md(s[level:].strip())})
            continue

        if s.startswith("- "):
            blocks.append({"type": "list", "text": clean_inline_md(s[2:].strip())})
            continue

        if re.match(r"^\d+\.\s+", s):
            item = re.sub(r"^\d+\.\s+", "", s)
            blocks.append({"type": "olist", "text": clean_inline_md(item)})
            continue

        if s.startswith(">"):
            blocks.append({"type": "quote", "text": clean_inline_md(s[1:].strip())})
            continue

        blocks.append({"type": "para", "text": clean_inline_md(s)})

    if in_code:
        flush_code()
    return blocks


def paragraph_xml(text: str, *, style: str = "", bold: bool = False, size_half_points: int = 22) -> str:
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    rpr_parts = ["<w:rPr>"]
    if bold:
        rpr_parts.append("<w:b/>")
    if size_half_points:
        rpr_parts.append(f'<w:sz w:val="{size_half_points}"/>')
        rpr_parts.append(f'<w:szCs w:val="{size_half_points}"/>')
    rpr_parts.append("</w:rPr>")
    rpr = "".join(rpr_parts)
    t = escape(text)
    return f'<w:p>{ppr}<w:r>{rpr}<w:t xml:space="preserve">{t}</w:t></w:r></w:p>'


def image_xml(rid: str, name: str, cx: int, cy: int, docpr_id: int) -> str:
    name_e = escape(name)
    return (
        "<w:p><w:r><w:drawing>"
        '<wp:inline distT="0" distB="0" distL="0" distR="0">'
        f'<wp:extent cx="{cx}" cy="{cy}"/>'
        f'<wp:docPr id="{docpr_id}" name="{name_e}"/>'
        "<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect=\"1\"/></wp:cNvGraphicFramePr>"
        "<a:graphic><a:graphicData uri=\"http://schemas.openxmlformats.org/drawingml/2006/picture\">"
        "<pic:pic>"
        "<pic:nvPicPr><pic:cNvPr id=\"0\" name=\"image\"/><pic:cNvPicPr/></pic:nvPicPr>"
        f"<pic:blipFill><a:blip r:embed=\"{rid}\"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>"
        f"<pic:spPr><a:xfrm><a:off x=\"0\" y=\"0\"/><a:ext cx=\"{cx}\" cy=\"{cy}\"/></a:xfrm>"
        "<a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom></pic:spPr>"
        "</pic:pic>"
        "</a:graphicData></a:graphic>"
        "</wp:inline>"
        "</w:drawing></w:r></w:p>"
    )


def write_docx_from_markdown(md_file: Path, out_docx: Path) -> Tuple[bool, str]:
    blocks = parse_markdown(md_file)
    out_docx.parent.mkdir(parents=True, exist_ok=True)

    image_entries: List[Tuple[str, Path]] = []
    image_rid_by_src: Dict[str, str] = {}
    rel_id = 10
    for b in blocks:
        if b.get("type") != "image":
            continue
        src = Path(b["src"])
        if not src.exists():
            continue
        ext = src.suffix.lower()
        if ext not in VALID_IMAGE_EXTS:
            continue
        if str(src) in image_rid_by_src:
            continue
        rid = f"rId{rel_id}"
        rel_id += 1
        media_name = f"image{len(image_entries)+1}{ext}"
        image_rid_by_src[str(src)] = rid
        image_entries.append((media_name, src))

    body_parts: List[str] = []
    docpr_id = 1
    heading_size = {1: 36, 2: 30, 3: 26, 4: 24, 5: 22, 6: 22}

    for b in blocks:
        typ = b.get("type")
        if typ == "blank":
            body_parts.append(paragraph_xml(""))
        elif typ == "heading":
            lvl = int(b.get("level", "1"))
            text = b.get("text", "")
            body_parts.append(paragraph_xml(text, style=f"Heading{lvl}", bold=True, size_half_points=heading_size.get(lvl, 22)))
        elif typ == "list":
            body_parts.append(paragraph_xml(f"• {b.get('text', '')}"))
        elif typ == "olist":
            body_parts.append(paragraph_xml(f"1) {b.get('text', '')}"))
        elif typ == "quote":
            body_parts.append(paragraph_xml(f"引用: {b.get('text', '')}"))
        elif typ == "code":
            for line in b.get("text", "").splitlines() or [""]:
                body_parts.append(paragraph_xml(f"    {line}", size_half_points=20))
        elif typ == "image":
            src = b.get("src", "")
            rid = image_rid_by_src.get(src)
            if not rid:
                body_parts.append(paragraph_xml(f"[图片缺失] {b.get('alt', 'image')}"))
                continue
            img_path = Path(src)
            width_px, height_px = get_image_size(img_path)
            cx, cy = scaled_emu(width_px, height_px)
            body_parts.append(image_xml(rid, img_path.name, cx, cy, docpr_id))
            docpr_id += 1
            alt = b.get("alt", "").strip()
            if alt:
                body_parts.append(paragraph_xml(f"图: {alt}", size_half_points=20))
        else:
            body_parts.append(paragraph_xml(b.get("text", "")))

    sect_pr = (
        "<w:sectPr>"
        '<w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/>'
        "</w:sectPr>"
    )

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        "<w:body>"
        + "".join(body_parts)
        + sect_pr
        + "</w:body></w:document>"
    )

    rels = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">',
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>',
    ]
    for i, (media_name, src) in enumerate(image_entries, start=1):
        rid = image_rid_by_src[str(src)]
        rels.append(
            f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/{media_name}"/>'
        )
    rels.append("</Relationships>")
    document_rels_xml = "".join(rels)

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading4"><w:name w:val="heading 4"/><w:basedOn w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading5"><w:name w:val="heading 5"/><w:basedOn w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading6"><w:name w:val="heading 6"/><w:basedOn w:val="Normal"/></w:style>'
        "</w:styles>"
    )

    now = dt.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
    title = escape(md_file.stem)
    core_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:dcmitype="http://purl.org/dc/dcmitype/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f"<dc:title>{title}</dc:title>"
        "<dc:creator>Codex</dc:creator>"
        f'<dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created>'
        f'<dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified>'
        "</cp:coreProperties>"
    )

    app_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
        'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
        "<Application>Codex</Application>"
        "</Properties>"
    )

    content_types = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
        '<Default Extension="xml" ContentType="application/xml"/>',
        '<Default Extension="png" ContentType="image/png"/>',
        '<Default Extension="jpg" ContentType="image/jpeg"/>',
        '<Default Extension="jpeg" ContentType="image/jpeg"/>',
        '<Default Extension="gif" ContentType="image/gif"/>',
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>',
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>',
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>',
        '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>',
        "</Types>",
    ]

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
        "</Relationships>"
    )

    with ZipFile(out_docx, "w", compression=ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "".join(content_types))
        z.writestr("_rels/.rels", root_rels)
        z.writestr("docProps/core.xml", core_xml)
        z.writestr("docProps/app.xml", app_xml)
        z.writestr("word/document.xml", document_xml)
        z.writestr("word/styles.xml", styles_xml)
        z.writestr("word/_rels/document.xml.rels", document_rels_xml)
        for media_name, src in image_entries:
            z.writestr(f"word/media/{media_name}", src.read_bytes())

    return True, f"images={len(image_entries)}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Notebook upload package from lowcode-kb.")
    parser.add_argument("--src", required=True, help="Path to lowcode-kb folder.")
    parser.add_argument("--out", required=True, help="Output folder for package.")
    args = parser.parse_args()

    src = Path(args.src).resolve()
    out = Path(args.out).resolve()
    if not src.exists():
        raise SystemExit(f"source not found: {src}")

    today = dt.datetime.now().strftime("%Y%m%d")
    pack_root = out / f"notebook-upload-pack-{today}"
    curated_md_dir = pack_root / "markdown-curated"
    curated_docx_dir = pack_root / "docx-curated"
    full_kb_dir = pack_root / "lowcode-kb-full"

    if pack_root.exists():
        shutil.rmtree(pack_root)
    curated_md_dir.mkdir(parents=True, exist_ok=True)
    curated_docx_dir.mkdir(parents=True, exist_ok=True)

    curated_files: List[Path] = [src / "README.md"]
    curated_files.extend(sorted((src / "topics").glob("*.md")))
    curated_files.extend(sorted((src / "appendix").glob("*.md")))

    report: List[str] = []
    report.append("# 上传包说明")
    report.append("")
    report.append("## 推荐上传顺序（NotebookLM）")
    report.append("1. 上传 `docx-curated/` 下全部 docx（图文优先）")
    report.append("2. 再上传 `markdown-curated/` 下 md（增强检索）")
    report.append("3. 如需完整资料追溯，使用 `lowcode-kb-full-*.zip`")
    report.append("")
    report.append("## 文件转换结果")

    for md in curated_files:
        md_dst = curated_md_dir / md.name
        shutil.copy2(md, md_dst)
        docx_path = curated_docx_dir / f"{md.stem}.docx"
        ok, msg = write_docx_from_markdown(md, docx_path)
        if ok:
            report.append(f"- {md.name} -> {docx_path.name} ({msg})")
        else:
            report.append(f"- {md.name} -> 失败: {msg}")

    shutil.copytree(src, full_kb_dir, dirs_exist_ok=True)
    for ds in full_kb_dir.rglob(".DS_Store"):
        ds.unlink(missing_ok=True)

    (pack_root / "UPLOAD-README.md").write_text("\n".join(report).rstrip() + "\n", encoding="utf-8")

    curated_zip = out / f"notebook-upload-curated-{today}.zip"
    full_zip = out / f"lowcode-kb-full-{today}.zip"
    curated_zip.unlink(missing_ok=True)
    full_zip.unlink(missing_ok=True)
    shutil.make_archive(str(curated_zip.with_suffix("")), "zip", root_dir=pack_root, base_dir=".")
    shutil.make_archive(str(full_zip.with_suffix("")), "zip", root_dir=pack_root, base_dir="lowcode-kb-full")

    print(f"pack_root={pack_root}")
    print(f"curated_zip={curated_zip}")
    print(f"full_zip={full_zip}")


if __name__ == "__main__":
    main()
