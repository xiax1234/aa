"""文件处理工具：Excel、CSV、PDF、Word 解析；富文本（含图片）转 Markdown。"""

from __future__ import annotations

import base64
import csv
import io
import re
import zipfile
from pathlib import Path
from typing import Any

from marsagent.utils.exceptions import FileProcessingError
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

# 单张图片 base64 最大长度（约 2MB），避免富内容过大
_RICH_IMAGE_MAX_B64_LEN = 2_800_000


def _get_docx_images_from_zip(file_path: Path) -> dict[str, tuple[bytes, str]]:
    """从 docx zip 中提取所有图片，供 related_parts 不可用时回退。返回 rId -> (bytes, content_type)。"""
    result: dict[str, tuple[bytes, str]] = {}
    try:
        with zipfile.ZipFile(file_path) as zf:
            rels = zf.read("word/_rels/document.xml.rels").decode("utf-8")
            for m in re.finditer(r"<Relationship\s+([^>]+)>", rels):
                attrs = m.group(1)
                id_match = re.search(r'Id="([^"]+)"', attrs)
                target_match = re.search(r'Target="([^"]+)"', attrs)
                if not id_match or not target_match:
                    continue
                rid, target = id_match.group(1), target_match.group(1)
                path = "word/" + target.lstrip("/").replace("../", "")
                if "media/" not in path:
                    continue
                try:
                    data = zf.read(path)
                    ext = Path(path).suffix.lower()
                    ct = "image/png"
                    if ext in (".jpg", ".jpeg"):
                        ct = "image/jpeg"
                    elif ext == ".gif":
                        ct = "image/gif"
                    result[rid] = (data, ct)
                except KeyError:
                    pass
    except Exception as e:  # noqa: BLE001
        logger.debug("docx_zip_images", path=str(file_path), error=str(e))
    return result


def parse_csv(file_path: str | Path, encoding: str = "utf-8") -> dict[str, Any]:
    """解析 CSV 文件。"""
    try:
        path = Path(file_path)
        with open(path, encoding=encoding, newline="") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
            columns = reader.fieldnames or []
        return {"columns": list(columns), "rows": rows, "row_count": len(rows)}
    except Exception as e:
        raise FileProcessingError(f"CSV 解析失败: {e}") from e


def parse_csv_bytes(content: bytes, encoding: str = "utf-8") -> dict[str, Any]:
    """从字节内容解析 CSV。"""
    text = content.decode(encoding)
    reader = csv.DictReader(io.StringIO(text))
    rows = list(reader)
    return {"columns": list(reader.fieldnames or []), "rows": rows, "row_count": len(rows)}


def parse_excel(file_path: str | Path, sheet_name: str | int = 0) -> dict[str, Any]:
    """解析 Excel 文件。"""
    try:
        import openpyxl

        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        sheet_names = wb.sheetnames

        if isinstance(sheet_name, str):
            ws = wb[sheet_name]
        else:
            ws = wb[sheet_names[sheet_name]]

        rows_data = []
        columns = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i == 0:
                columns = [str(c) if c else f"col_{j}" for j, c in enumerate(row)]
            else:
                row_dict = {}
                for j, val in enumerate(row):
                    col_name = columns[j] if j < len(columns) else f"col_{j}"
                    row_dict[col_name] = val
                rows_data.append(row_dict)

        wb.close()
        return {
            "columns": columns,
            "rows": rows_data,
            "row_count": len(rows_data),
            "sheet_names": sheet_names,
            "active_sheet": ws.title,
        }
    except Exception as e:
        raise FileProcessingError(f"Excel 解析失败: {e}") from e


def parse_excel_all_sheets(file_path: str | Path) -> dict[str, dict[str, Any]]:
    """解析 Excel 文件的所有 Sheet。"""
    import openpyxl

    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    result = {}
    for sheet_name in wb.sheetnames:
        result[sheet_name] = parse_excel(file_path, sheet_name)
    wb.close()
    return result


def parse_pdf(file_path: str | Path) -> dict[str, Any]:
    """解析 PDF 文件，提取文本和表格。"""
    try:
        import fitz  # PyMuPDF

        doc = fitz.open(str(file_path))
        pages = []
        full_text = []

        for page_num, page in enumerate(doc):
            text = page.get_text()
            pages.append({"page": page_num + 1, "text": text})
            full_text.append(text)

        doc.close()
        return {
            "text": "\n\n".join(full_text),
            "pages": pages,
            "page_count": len(pages),
        }
    except Exception as e:
        raise FileProcessingError(f"PDF 解析失败: {e}") from e


def parse_word(file_path: str | Path, max_chars: int = 0) -> dict[str, Any]:
    """解析 Word 文档。

    Args:
        file_path: 文件路径
        max_chars: 最大字符数限制（0=不限制）。用于超大文件防止内存溢出。
    """
    try:
        from docx import Document

        doc = Document(str(file_path))
        paragraphs = []
        total_chars = 0
        truncated = False

        for p in doc.paragraphs:
            text = p.text.strip()
            if not text:
                continue
            if max_chars and total_chars + len(text) > max_chars:
                truncated = True
                break
            paragraphs.append(text)
            total_chars += len(text)

        # 提取表格
        tables = []
        if not truncated or not max_chars:
            for table in doc.tables:
                rows_data = []
                headers = []
                for i, row in enumerate(table.rows):
                    cells = [cell.text.strip() for cell in row.cells]
                    if i == 0:
                        headers = cells
                    else:
                        rows_data.append(cells)
                tables.append({"columns": headers, "rows": rows_data})

        result = {
            "text": "\n".join(paragraphs),
            "paragraphs": paragraphs,
            "tables": tables,
            "paragraph_count": len(paragraphs),
        }
        if truncated:
            result["truncated"] = True
            result["truncated_at_chars"] = total_chars
        return result
    except Exception as e:
        raise FileProcessingError(f"Word 解析失败: {e}") from e


def parse_pptx(file_path: str | Path, max_chars: int = 0) -> dict[str, Any]:
    """解析 PowerPoint (.pptx) 文件，提取幻灯片文本和表格。

    Args:
        file_path: 文件路径
        max_chars: 最大字符数限制（0=不限制）
    """
    try:
        from pptx import Presentation

        prs = Presentation(str(file_path))
        slides_data = []
        full_text_parts = []
        total_chars = 0
        truncated = False

        for slide_num, slide in enumerate(prs.slides, 1):
            if truncated:
                break

            slide_texts = []
            slide_tables = []

            for shape in slide.shapes:
                # 提取文本框内容
                if shape.has_text_frame:
                    for paragraph in shape.text_frame.paragraphs:
                        text = paragraph.text.strip()
                        if text:
                            if max_chars and total_chars + len(text) > max_chars:
                                truncated = True
                                break
                            slide_texts.append(text)
                            total_chars += len(text)

                # 提取表格
                if shape.has_table:
                    table = shape.table
                    headers = []
                    rows_data = []
                    for i, row in enumerate(table.rows):
                        cells = [cell.text.strip() for cell in row.cells]
                        if i == 0:
                            headers = cells
                        else:
                            rows_data.append(cells)
                    slide_tables.append({"columns": headers, "rows": rows_data})

                if truncated:
                    break

            slide_content = "\n".join(slide_texts)
            if slide_content:
                slides_data.append({
                    "slide": slide_num,
                    "text": slide_content,
                    "tables": slide_tables,
                })
                full_text_parts.append(f"[幻灯片 {slide_num}]\n{slide_content}")

        result = {
            "text": "\n\n".join(full_text_parts),
            "slides": slides_data,
            "slide_count": len(prs.slides),
            "extracted_slides": len(slides_data),
        }
        if truncated:
            result["truncated"] = True
            result["truncated_at_chars"] = total_chars
        return result
    except Exception as e:
        raise FileProcessingError(f"PowerPoint 解析失败: {e}") from e


def _docx_para_text_and_images(
    para, related: dict, zip_fallback: dict[str, tuple[bytes, str]] | None = None
) -> list[str]:
    """单个段落的文本 + 内嵌图片（Markdown 片段列表）。zip_fallback 为 related_parts 不可用时的回退。"""
    out: list[str] = []
    text = para.text.strip()
    if text:
        out.append(text)
    try:
        p_elem = para._element
        for blip in p_elem.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}blip"):
            embed = blip.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed")
            if not embed:
                continue
            blob = None
            mime = "image/png"
            if embed in related:
                image_part = related[embed]
                blob = getattr(image_part, "_blob", None) or getattr(image_part, "blob", None)
                if blob:
                    ext = getattr(image_part, "content_type", "") or ""
                    if "jpeg" in ext or "jpg" in ext:
                        mime = "image/jpeg"
                    elif "gif" in ext:
                        mime = "image/gif"
            elif zip_fallback and embed in zip_fallback:
                blob, mime = zip_fallback[embed]
            if blob and len(blob) > 0:
                b64 = base64.b64encode(blob).decode("ascii")
                if len(b64) <= _RICH_IMAGE_MAX_B64_LEN:
                    out.append(f'\n\n![image](data:{mime};base64,{b64})\n\n')
    except Exception as e:  # noqa: BLE001
        logger.debug("docx_rich_image_in_para", error=str(e))
    return out


def _docx_table_to_markdown(table) -> str:
    """将 python-docx Table 转为 Markdown 表格。"""
    rows = []
    for row in table.rows:
        cells = [cell.text.strip().replace("\n", " ").replace("|", "\\|") for cell in row.cells]
        rows.append("| " + " | ".join(cells) + " |")
    if not rows:
        return ""
    ncol = max(1, len(table.rows[0].cells))
    sep = "| " + " | ".join(["---"] * ncol) + " |"
    return "\n".join([rows[0], sep] + rows[1:]) if len(rows) > 1 else rows[0]


def _docx_to_rich_markdown(file_path: str | Path) -> str:
    """将 Word 文档转为带内嵌图片和表格的 Markdown（严格按文档顺序：段落、表格、图片）。"""
    from docx import Document
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    path = Path(file_path)
    doc = Document(str(path))
    part = getattr(doc, "part", None)
    related = getattr(part, "related_parts", {}) if part else {}
    zip_fallback = _get_docx_images_from_zip(path) if path.exists() else {}
    out: list[str] = []

    def _para_images(para, rel=related, zf=zip_fallback):
        return _docx_para_text_and_images(para, rel, zf)

    try:
        body = doc.element.body
        elements = body.inner_content_elements
    except AttributeError:
        body = None
        elements = []
    if elements:
        for el in elements:
            if isinstance(el, CT_P):
                para = Paragraph(el, doc)
                out.extend(_para_images(para))
            elif isinstance(el, CT_Tbl):
                table = Table(el, doc)
                tbl_md = _docx_table_to_markdown(table)
                if tbl_md:
                    out.append("\n\n" + tbl_md + "\n\n")
                for row in table.rows:
                    for cell in row.cells:
                        for para in cell.paragraphs:
                            out.extend(_para_images(para))
    else:
        for para in doc.paragraphs:
            out.extend(_para_images(para))
        for table in doc.tables:
            tbl_md = _docx_table_to_markdown(table)
            if tbl_md:
                out.append("\n\n" + tbl_md + "\n\n")
            for row in table.rows:
                for cell in row.cells:
                    for para in cell.paragraphs:
                        out.extend(_para_images(para))
    return "\n\n".join(out).strip() if out else ""


def _pdf_to_rich_markdown(file_path: str | Path) -> str:
    """将 PDF 转为带内嵌图片的 Markdown（每页先文本后图片）。"""
    import fitz

    doc = fitz.open(str(file_path))
    out: list[str] = []
    try:
        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text().strip()
            if text:
                out.append(text)
            for img_info in page.get_images():
                xref = img_info[0]
                try:
                    base_image = doc.extract_image(xref)
                    image_bytes = base_image["image"]
                    ext = base_image.get("ext", "png")
                    mime = "image/png" if ext == "png" else f"image/{ext}" if ext in ("jpeg", "gif", "webp") else "image/png"
                    b64 = base64.b64encode(image_bytes).decode("ascii")
                    if len(b64) <= _RICH_IMAGE_MAX_B64_LEN:
                        out.append(f'\n\n![image](data:{mime};base64,{b64})\n\n')
                except Exception as e:  # noqa: BLE001
                    logger.debug("pdf_rich_image", xref=xref, error=str(e))
    finally:
        doc.close()
    return "\n\n".join(out) if out else ""


def _pptx_to_rich_markdown(file_path: str | Path) -> str:
    """将 PPTX 转为带内嵌图片的 Markdown（每页先文本后图片）。"""
    from pptx import Presentation

    prs = Presentation(str(file_path))
    out: list[str] = []
    for slide_num, slide in enumerate(prs.slides, 1):
        out.append(f"\n\n## 幻灯片 {slide_num}\n\n")
        slide_texts: list[str] = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                for p in shape.text_frame.paragraphs:
                    t = p.text.strip()
                    if t:
                        slide_texts.append(t)
            try:
                image = getattr(shape, "image", None)
                if image is not None:
                    blob = image.blob
                    if blob and len(blob) > 0:
                        ext = getattr(image, "ext", None) or "png"
                        mime = "image/png" if ext == "png" else f"image/{ext}" if ext in ("jpeg", "gif", "webp") else "image/png"
                        b64 = base64.b64encode(blob).decode("ascii")
                        if len(b64) <= _RICH_IMAGE_MAX_B64_LEN:
                            slide_texts.append(f'\n\n![image](data:{mime};base64,{b64})\n\n')
            except Exception as e:  # noqa: BLE001
                logger.debug("pptx_rich_image", shape_id=getattr(shape, "shape_id", None), error=str(e))
        out.append("\n".join(slide_texts))
    return "\n\n".join(out).strip()


def file_to_rich_markdown(file_path: str | Path) -> str | None:
    """将支持格式的文档转为带图片的 Markdown，用于文档查看页完整展示。
    支持：.docx, .pdf, .pptx, .txt, .md；其他格式返回 None。
    """
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return None
    suffix = path.suffix.lower()
    try:
        if suffix in (".docx", ".doc"):
            return _docx_to_rich_markdown(path)
        if suffix == ".pdf":
            return _pdf_to_rich_markdown(path)
        if suffix in (".pptx", ".ppt"):
            return _pptx_to_rich_markdown(path)
        if suffix in (".txt", ".md"):
            return path.read_text(encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        logger.warning("file_to_rich_markdown_failed", path=str(path), error=str(e))
        return None
    return None


def detect_file_type(file_path: str | Path) -> str:
    """根据文件扩展名判断类型。"""
    suffix = Path(file_path).suffix.lower()
    mapping = {
        ".csv": "csv",
        ".xlsx": "excel",
        ".xls": "excel",
        ".pdf": "pdf",
        ".docx": "word",
        ".doc": "word",
        ".pptx": "pptx",
        ".ppt": "pptx",
        ".txt": "text",
        ".md": "markdown",
        ".json": "json",
    }
    return mapping.get(suffix, "unknown")


def parse_file(file_path: str | Path, max_chars: int = 0) -> dict[str, Any]:
    """自动识别文件类型并解析。

    Args:
        file_path: 文件路径
        max_chars: 最大提取字符数（0=不限制）。超大文件建议设置此值防 OOM。
    """
    file_type = detect_file_type(file_path)

    # 记录大文件信息（不截断，完整提取）
    file_size = Path(file_path).stat().st_size
    if file_size > 50 * 1024 * 1024:
        logger.info("large_file_parsing", file=str(file_path), size_mb=file_size // (1024 * 1024))

    if file_type == "csv":
        return parse_csv(file_path)
    elif file_type == "excel":
        return parse_excel(file_path)
    elif file_type == "pdf":
        return parse_pdf(file_path)
    elif file_type == "word":
        return parse_word(file_path, max_chars=max_chars)
    elif file_type == "pptx":
        return parse_pptx(file_path, max_chars=max_chars)
    elif file_type in ("text", "markdown"):
        text = Path(file_path).read_text(encoding="utf-8")
        if max_chars and len(text) > max_chars:
            text = text[:max_chars]
        return {"text": text, "type": file_type}
    elif file_type == "json":
        import json
        data = json.loads(Path(file_path).read_text(encoding="utf-8"))
        return {"data": data, "type": "json"}
    else:
        raise FileProcessingError(f"不支持的文件类型: {file_type}")
