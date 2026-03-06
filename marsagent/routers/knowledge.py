"""知识库管理路由。"""

from __future__ import annotations

import json
import os
import re
import hashlib
import unicodedata
from uuid import uuid4
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse

from marsagent.utils.logger import get_logger
from marsagent.services.knowledge_service import build_knowledge_error

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/knowledge", tags=["knowledge"])
ALLOWED_UPLOAD_SUFFIXES = {".pdf", ".docx", ".doc", ".pptx", ".ppt", ".xlsx", ".xls", ".csv", ".txt", ".md"}

# 知识库原始文件存储目录（用于下载时保留原格式），使用项目根目录的绝对路径避免 CWD 影响
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
KNOWLEDGE_FILES_DIR = _PROJECT_ROOT / "knowledge_files"
KNOWLEDGE_FILES_DIR.mkdir(parents=True, exist_ok=True)

# 扩展名 -> Content-Type 映射
_EXT_TO_MEDIA_TYPE = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".ppt": "application/vnd.ms-powerpoint",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel",
    ".csv": "text/csv",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
}


def _sanitize_source_for_path(source: str) -> str:
    """将 source 转为安全的文件系统路径（替换路径分隔符等）。"""
    s = str(source or "").strip() or "unnamed"
    s = s.replace("\\", "_").replace("/", "_").replace("..", "_")
    return re.sub(r"[^\w\s.-]", "_", s).strip("._ ") or "unnamed"


def _storage_key(collection_id: str, source: str) -> str:
    """基于 collection_id + source 生成确定性存储键，避免路径歧义。"""
    raw = f"{collection_id}\0{source}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _get_stored_file_path(collection_id: str, source: str, *, use_hash: bool = True) -> Path:
    """获取知识库来源对应的原始文件存储路径。
    use_hash=True 使用哈希键（推荐，避免特殊字符问题）；use_hash=False 使用传统安全文件名（兼容旧数据）。
    """
    if use_hash:
        key = _storage_key(collection_id, source)
        return KNOWLEDGE_FILES_DIR / collection_id / f"{key}.raw"
    safe_source = _sanitize_source_for_path(source)
    return KNOWLEDGE_FILES_DIR / collection_id / safe_source


def _get_stored_meta_path(collection_id: str, source: str, *, use_hash: bool = True) -> Path:
    """获取原始文件的元数据路径（存储 content_type 和 original_filename）。"""
    if use_hash:
        key = _storage_key(collection_id, source)
        return KNOWLEDGE_FILES_DIR / collection_id / f"{key}.meta"
    return _get_stored_file_path(collection_id, source, use_hash=False).with_suffix(".meta")


def _find_stored_file_by_original_filename(collection_id: str, source: str) -> tuple[Path, Path] | None:
    """当按 source 直接路径找不到时，扫描该知识库下所有 .meta，按 original_filename 匹配。"""
    coll_dir = KNOWLEDGE_FILES_DIR / collection_id
    if coll_dir.exists():
        found = _scan_collection_for_original_filename(coll_dir, source)
        if found:
            return found
    return None


def _find_stored_file_by_original_filename_any_collection(source: str) -> tuple[Path, Path] | None:
    """在所有知识库中按 original_filename 查找，用于 citation 的 collection 为显示名时。"""
    source_stripped = (source or "").strip()
    if not source_stripped:
        return None
    for coll_dir in KNOWLEDGE_FILES_DIR.iterdir():
        if not coll_dir.is_dir():
            continue
        found = _scan_collection_for_original_filename(coll_dir, source_stripped)
        if found:
            return found
    return None


def _norm_filename(name: str) -> str:
    """Unicode 规范化，避免 NFC/NFD 等导致匹配失败。"""
    return unicodedata.normalize("NFC", (name or "").strip())


def _scan_collection_for_original_filename(coll_dir: Path, source: str) -> tuple[Path, Path] | None:
    """扫描指定目录下的 .meta，按 original_filename 匹配（含 Unicode 规范化，兼容包含关系）。"""
    want = _norm_filename(source)
    if not want:
        return None
    for meta_path in coll_dir.glob("*.meta"):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            orig = _norm_filename(meta.get("original_filename") or "")
            if not orig:
                continue
            if orig != want and want not in orig and orig not in want:
                continue
            raw_path = meta_path.with_suffix(".raw")
            if raw_path.exists():
                return (raw_path, meta_path)
        except (OSError, json.JSONDecodeError):
            continue
    return None


def _kb_error(
    status_code: int,
    error_code: str,
    message: str,
    suggestion: str = "",
    *,
    request_id: str,
    extra: dict[str, Any] | None = None,
) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail=build_knowledge_error(
            error_code=error_code,
            message=message,
            request_id=request_id,
            suggestion=suggestion,
            extra=extra,
        ),
    )


def _normalize_collection_name(raw: str) -> tuple[str, str]:
    """将用户输入的知识库名转为 Chroma 可接受的 collection id。"""
    name = str(raw or "").strip() or "default"
    # Chroma 规则：3-512, 仅 [a-zA-Z0-9._-], 且首尾为字母数字
    if re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,510}[A-Za-z0-9]$", name):
        return name, name

    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("._-")
    if len(slug) < 3:
        slug = "kb"
    if not re.match(r"^[A-Za-z0-9]", slug):
        slug = f"k{slug}"
    if not re.match(r".*[A-Za-z0-9]$", slug):
        slug = f"{slug}0"
    digest = hashlib.md5(name.encode("utf-8")).hexdigest()[:6]
    safe = f"{slug[:500]}-{digest}"
    if len(safe) < 3:
        safe = f"kb-{digest}"
    return safe, name


@router.post("/upload")
async def upload_knowledge(
    collection: str = "default",
    file: UploadFile | None = None,
    text: str = "",
    replace_source: str = Query("", description="更新时指定要替换的文档来源名"),
):
    """上传文档到知识库。支持 docx/pptx/pdf/txt/md/csv/xlsx，最大 500MB。
    replace_source: 更新时指定要替换的文档来源名，使用新文件内容替换原文档。"""
    from marsagent.agents.rag_agent import chunk_text_with_meta, vector_store

    request_id = f"kb_{uuid4().hex[:12]}"
    logger.info("knowledge_upload_started", request_id=request_id, collection=collection)

    collection_id, display_name = _normalize_collection_name(collection)
    content = text
    source = "direct_input"

    if file:
        replace_val = str(replace_source or "").strip() if replace_source is not None else ""
        source = (replace_val or file.filename or "uploaded_file")
        import tempfile
        suffix = "." + file.filename.split(".")[-1] if file.filename and "." in file.filename else ".txt"
        suffix_lower = suffix.lower()
        if suffix_lower not in ALLOWED_UPLOAD_SUFFIXES:
            raise _kb_error(
                400,
                "UNSUPPORTED_FORMAT",
                f"不支持的文件格式: {suffix_lower}",
                "请上传 PDF/Word/PowerPoint/Excel/CSV/TXT/Markdown 文件。",
                request_id=request_id,
                extra={"filename": source},
            )
        tmp_path = ""
        total_size = 0
        max_size = 500 * 1024 * 1024

        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp_path = tmp.name
            while True:
                chunk = await file.read(8 * 1024 * 1024)
                if not chunk:
                    break
                total_size += len(chunk)
                if total_size > 0 and total_size % (64 * 1024 * 1024) < len(chunk):
                    logger.info(
                        "knowledge_upload_chunk_progress",
                        request_id=request_id,
                        source=source,
                        uploaded_mb=total_size // (1024 * 1024),
                    )
                if total_size > max_size:
                    os.unlink(tmp_path)
                    raise _kb_error(
                        400,
                        "FILE_TOO_LARGE",
                        f"文件大小不能超过 500MB（当前 {total_size // (1024 * 1024)}MB）",
                        "请压缩文件、拆分文件或只上传关键章节。",
                        request_id=request_id,
                        extra={"filename": source, "size": total_size},
                    )
                tmp.write(chunk)

        logger.info("knowledge_file_received", request_id=request_id, source=source, size_mb=total_size // (1024 * 1024))

        try:
            if file.filename and file.filename.endswith((".txt", ".md")):
                content = Path(tmp_path).read_text(encoding="utf-8")
            else:
                from marsagent.tools.file_tools import parse_file
                parsed = parse_file(tmp_path)
                content = parsed.get("text", "")
                if not content and parsed.get("rows"):
                    content = json.dumps(parsed["rows"], ensure_ascii=False)
                if parsed.get("truncated"):
                    logger.warning("knowledge_file_truncated", source=source, chars=parsed.get("truncated_at_chars"))

            # 保存原始文件，供下载时保留原格式（使用哈希路径避免特殊字符问题）
            try:
                stored_dir = KNOWLEDGE_FILES_DIR / collection_id
                stored_dir.mkdir(parents=True, exist_ok=True)
                stored_path = _get_stored_file_path(collection_id, source, use_hash=True)
                meta_path = _get_stored_meta_path(collection_id, source, use_hash=True)
                with open(tmp_path, "rb") as f_in:
                    stored_path.write_bytes(f_in.read())
                ext = "." + (file.filename or "").split(".")[-1].lower() if file.filename and "." in file.filename else ".txt"
                content_type = _EXT_TO_MEDIA_TYPE.get(ext, "application/octet-stream")
                meta_path.write_text(
                    json.dumps({"content_type": content_type, "original_filename": file.filename or source}, ensure_ascii=False),
                    encoding="utf-8",
                )
                logger.info("knowledge_file_stored", source=source, path=str(stored_path))
            except OSError as e:  # noqa: BLE001
                logger.warning(
                    "knowledge_file_store_failed",
                    source=source,
                    stored_path=str(stored_path),
                    error=str(e),
                )
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            raise _kb_error(
                400,
                "FILE_PARSE_FAILED",
                f"文件解析失败: {e}",
                "请检查文件是否损坏，或转换为 txt/markdown 后再上传。",
                request_id=request_id,
                extra={"filename": source},
            )
        finally:
            os.unlink(tmp_path)

    if not content:
        raise _kb_error(
            400,
            "EMPTY_CONTENT",
            "没有可上传的内容",
            "请确认文本非空，或检查文档是否包含可提取文本。",
            request_id=request_id,
            extra={"filename": source},
        )

    replaced = False
    if collection_id in vector_store.list_collections():
        info = vector_store.get_collection_info(collection_id)
        if source in info.get("sources", {}):
            vector_store.delete_by_source(collection_id, source)
            replaced = True
            logger.info("knowledge_source_replaced", collection=collection_id, source=source)

    chunks, metadatas = chunk_text_with_meta(content, source=source)
    try:
        vector_store.add_documents(collection_id, chunks, metadatas)
    except Exception as e:  # noqa: BLE001
        logger.exception("knowledge_upload_failed", request_id=request_id, collection=collection_id, source=source)
        raise _kb_error(
            500,
            "KNOWLEDGE_WRITE_FAILED",
            f"知识库写入失败: {e}",
            "请检查向量库服务状态与磁盘空间后重试。",
            request_id=request_id,
            extra={"filename": source, "collection": collection_id},
        )

    action = "替换" if replaced else "上传"
    return {
        "message": f"成功{action}到知识库 '{display_name}'",
        "chunks": len(chunks),
        "source": source,
        "replaced": replaced,
        "collection": collection_id,
        "display_name": display_name,
        "request_id": request_id,
    }


@router.get("")
async def list_knowledge():
    """获取知识库列表。"""
    from marsagent.agents.rag_agent import vector_store
    collections = vector_store.list_collections()
    details = []
    for name in collections:
        info = vector_store.get_collection_info(name)
        details.append(info)
    return {"collections": collections, "details": details}


@router.get("/{collection}")
async def get_knowledge_detail(collection: str):
    """获取指定知识库详情。"""
    from marsagent.agents.rag_agent import vector_store
    collection_id, display_name = _normalize_collection_name(collection)
    if collection_id not in vector_store.list_collections():
        raise HTTPException(status_code=404, detail=f"知识库 '{display_name}' 不存在")
    info = vector_store.get_collection_info(collection_id)
    return info


@router.delete("/{collection}")
async def delete_knowledge(collection: str):
    """删除整个知识库。"""
    from marsagent.agents.rag_agent import vector_store
    collection_id, display_name = _normalize_collection_name(collection)
    if collection_id not in vector_store.list_collections():
        raise HTTPException(status_code=404, detail=f"知识库 '{display_name}' 不存在")
    vector_store.delete_collection(collection_id)
    # 删除该知识库的原始文件存储
    coll_dir = KNOWLEDGE_FILES_DIR / collection_id
    if coll_dir.exists():
        try:
            import shutil
            shutil.rmtree(coll_dir)
        except OSError as e:  # noqa: BLE001
            logger.warning("knowledge_files_dir_delete_failed", path=str(coll_dir), error=str(e))
    logger.info("knowledge_collection_deleted", collection=collection_id)
    return {"message": f"知识库 '{display_name}' 已删除"}


_PREVIEW_IMG_PLACEHOLDER = "MARSAGENT_IMG_PLACEHOLDER"


def _markdown_to_preview_html(md_content: str, title: str) -> str:
    """将富 Markdown（含 data:image base64）转为完整 HTML 页面，供新窗口预览（与知识库下载同一套转换结果）。
    图片先替换为纯文本占位符再转 markdown（避免 HTML 注释被转义导致占位符可见），转完再替换为 img 标签。"""
    import html
    # 先把 ![alt](data:image/...;base64,...) 抽走，转成纯文本占位符（markdown 会转义 <!-- --> 导致占位符原样显示）
    image_blocks: list[str] = []
    def _repl(match: re.Match) -> str:
        alt, data_url = match.group(1), match.group(2)
        idx = len(image_blocks)
        image_blocks.append(f'<img src="{html.escape(data_url)}" alt="{html.escape(alt or "image")}" class="max-w-full h-auto rounded-lg"/>')
        return f"\n\n{_PREVIEW_IMG_PLACEHOLDER}_{idx}\n\n"
    md_safe = re.sub(r"!\[([^\]]*)\]\s*\((data:image/[^)]+)\)", _repl, md_content)
    try:
        import markdown
        md_extras = ["extra", "nl2br", "sane_lists"]
        try:
            body_html = markdown.markdown(md_safe, extensions=md_extras)
        except Exception:  # noqa: BLE001
            body_html = markdown.markdown(md_safe)
    except ImportError:
        body_html = "<pre>" + html.escape(md_safe) + "</pre>"
    for i, img_tag in enumerate(image_blocks):
        body_html = body_html.replace(f"{_PREVIEW_IMG_PLACEHOLDER}_{i}", img_tag)
    title_esc = html.escape(title)
    return (
        "<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"UTF-8\"/>"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"/>"
        "<title>" + title_esc + "</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:48rem;margin:0 auto;padding:1rem 1.5rem;line-height:1.6;color:#111;background:#fff;} "
        "img{max-width:100%;height:auto;border-radius:8px;border:1px solid #e5e7eb;} "
        "pre{overflow-x:auto;} "
        "h1,h2,h3{color:#111;} "
        "@media (prefers-color-scheme:dark){body{color:#f3f4f6;background:#111;} img{border-color:#374151;} h1,h2,h3{color:#f3f4f6;}}</style>"
        "</head><body><article>" + body_html + "</article></body></html>"
    )


@router.get("/{collection}/source/{source:path}")
async def download_knowledge_source(
    collection: str,
    source: str,
    format: str = Query("auto", description="auto=优先原格式, text=仅文本, rich=富文本(含图片)"),
    preview: bool = Query(False, description="返回完整 HTML 页面供新窗口预览，与下载使用同一套转换"),
):
    """下载/查看知识库中指定来源的文档。format=auto 时返回原文件下载；text=仅合并文本；rich=富 Markdown（含图片）供文档查看页使用；preview=1 时返回 HTML 页面供新窗口预览。"""
    from marsagent.agents.rag_agent import vector_store
    from marsagent.tools.file_tools import file_to_rich_markdown

    collection_id, display_name = _normalize_collection_name(collection)
    chunks = vector_store.get_documents_by_source(collection_id, source) if collection_id in vector_store.list_collections() else []
    resolved_source = source
    stored_path_preview = None
    meta_path_preview = None

    # 当知识库不存在或无 chunks 且为预览/rich 时：按文件名在所有知识库中查找文件（解决引用里 collection 为显示名或错误的情况）
    if (format == "rich" or preview) and (collection_id not in vector_store.list_collections() or not chunks):
        found = _find_stored_file_by_original_filename_any_collection(source)
        if found:
            stored_path_preview, meta_path_preview = found
            collection_id = stored_path_preview.parent.name
            logger.info("knowledge_preview_found_any_collection", source=source, collection_id=collection_id)
            chunks = vector_store.get_documents_by_source(collection_id, source)
            if not chunks:
                info = vector_store.get_collection_info(collection_id)
                for stored in (info.get("sources") or {}).keys():
                    if _norm_filename(stored) == _norm_filename(source) or source in stored or stored in source:
                        chunks = vector_store.get_documents_by_source(collection_id, stored)
                        if chunks:
                            resolved_source = stored
                            break

    if collection_id not in vector_store.list_collections():
        raise HTTPException(status_code=404, detail=f"知识库 '{display_name}' 不存在")
    # 当 source 未精确匹配时，尝试按文件名匹配（解决引用中的显示名与向量库中 source 不一致的情况，如低代码知识库）
    if not chunks and (format == "rich" or preview):
        info = vector_store.get_collection_info(collection_id)
        stored_sources = list((info.get("sources") or {}).keys())
        source_norm = _norm_filename(source)
        for stored in stored_sources:
            if stored == source:
                resolved_source = stored
                chunks = vector_store.get_documents_by_source(collection_id, stored)
                break
            if source_norm and _norm_filename(stored) == source_norm:
                resolved_source = stored
                chunks = vector_store.get_documents_by_source(collection_id, stored)
                break
            if source_norm in _norm_filename(stored) or _norm_filename(stored) in source_norm:
                resolved_source = stored
                chunks = vector_store.get_documents_by_source(collection_id, stored)
                if chunks:
                    logger.info("knowledge_source_resolved_by_filename", requested=source, resolved=stored)
                    break
    if not chunks:
        raise HTTPException(status_code=404, detail=f"知识库 '{display_name}' 中没有来源为 '{source}' 的文档")

    # format=rich 或 preview：返回带图片的 Markdown（或 HTML），与知识库下载使用同一套转换
    if format == "rich" or preview:
        stored_path = stored_path_preview
        meta_path = meta_path_preview
        # 若无预查结果，再按文件名或 collection+source 查找
        if stored_path is None:
            found = _find_stored_file_by_original_filename_any_collection(source)
            if found:
                stored_path, meta_path = found
                logger.info("knowledge_rich_file_matched_any_collection", source=source, path=str(stored_path))
        if stored_path is None:
            for use_hash in (True, False):
                sp = _get_stored_file_path(collection_id, source, use_hash=use_hash)
                mp = _get_stored_meta_path(collection_id, source, use_hash=use_hash)
                if sp.exists():
                    stored_path, meta_path = sp, mp
                    break
        if stored_path is None:
            found = _find_stored_file_by_original_filename(collection_id, source)
            if found:
                stored_path, meta_path = found
                logger.info("knowledge_rich_file_matched_by_original_filename", source=source, path=str(stored_path))
        if stored_path is None:
            for cid in vector_store.list_collections():
                if cid == collection_id:
                    continue
                found = _find_stored_file_by_original_filename(cid, source)
                if found:
                    stored_path, meta_path = found
                    logger.info("knowledge_rich_file_matched_other_collection", source=source, collection_id=cid, path=str(stored_path))
                    break
        if stored_path is not None and stored_path.exists():
            path_for_convert = stored_path
            temp_path = None
            if stored_path.suffix.lower() == ".raw" and meta_path and meta_path.exists():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    orig_name = meta.get("original_filename", source)
                    ext = ""
                    if orig_name and "." in orig_name:
                        ext = "." + orig_name.rsplit(".", 1)[-1].lower()
                    if ext and ext in ALLOWED_UPLOAD_SUFFIXES:
                        import tempfile
                        fd, temp_path = tempfile.mkstemp(suffix=ext, prefix="kb_rich_")
                        os.close(fd)
                        Path(temp_path).write_bytes(stored_path.read_bytes())
                        path_for_convert = Path(temp_path)
                except (OSError, json.JSONDecodeError) as e:  # noqa: BLE001
                    logger.warning("knowledge_rich_meta_failed", source=source, error=str(e))
            try:
                rich_content = file_to_rich_markdown(path_for_convert)
                if rich_content and rich_content.strip():
                    has_images = "data:image" in rich_content
                    logger.info("knowledge_rich_returned", source=source, has_images=has_images, len=len(rich_content))
                    if preview:
                        return HTMLResponse(_markdown_to_preview_html(rich_content, source))
                    return {"content": rich_content, "source": source}
            except Exception as e:  # noqa: BLE001
                logger.warning("knowledge_rich_convert_failed", source=source, path=str(path_for_convert), error=str(e))
            finally:
                if temp_path and Path(temp_path).exists():
                    try:
                        os.unlink(temp_path)
                    except OSError:
                        pass
        # 无原始文件或转换失败，使用合并文本（完整切片）
        logger.info("knowledge_rich_using_chunks", source=resolved_source, collection_id=collection_id)
        content = "\n\n".join(chunks)
        if preview:
            return HTMLResponse(_markdown_to_preview_html(content, source))
        return {"content": content, "source": source}

    # 优先返回原始文件（保留原格式）：先试哈希路径（新存储），再试传统路径（兼容旧数据）
    if format != "text":
        for use_hash in (True, False):
            stored_path = _get_stored_file_path(collection_id, source, use_hash=use_hash)
            meta_path = _get_stored_meta_path(collection_id, source, use_hash=use_hash)
            if stored_path.exists():
                try:
                    media_type = "application/octet-stream"
                    filename = source
                    if meta_path.exists():
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                        media_type = meta.get("content_type", media_type)
                        filename = meta.get("original_filename", source)
                    else:
                        # 无 meta 时从 source 或路径推断
                        ext = stored_path.suffix.lower() if not use_hash else ""
                        if ext and ext in _EXT_TO_MEDIA_TYPE:
                            media_type = _EXT_TO_MEDIA_TYPE[ext]
                        filename = source if "." in source else str(stored_path.name)
                    from urllib.parse import quote
                    filename_ascii = quote(filename, safe="")
                    response = FileResponse(
                        path=str(stored_path),
                        filename=filename,
                        media_type=media_type,
                    )
                    if filename_ascii != filename:
                        response.headers["Content-Disposition"] = (
                            f"attachment; filename*=UTF-8''{filename_ascii}"
                        )
                    return response
                except (OSError, json.JSONDecodeError) as e:  # noqa: BLE001
                    logger.warning("knowledge_file_read_failed", source=source, error=str(e))
                break
        logger.info(
            "knowledge_original_file_not_found",
            source=source,
            collection_id=collection_id,
        )

    # 无原始文件或 format=text 时返回合并文本
    content = "\n\n".join(chunks)
    return {"content": content, "source": source}


def _delete_stored_file(collection_id: str, source: str) -> None:
    """删除知识库来源对应的原始文件及元数据（包括哈希路径和传统路径）。"""
    for use_hash in (True, False):
        stored_path = _get_stored_file_path(collection_id, source, use_hash=use_hash)
        meta_path = _get_stored_meta_path(collection_id, source, use_hash=use_hash)
        for p in (stored_path, meta_path):
            if p.exists():
                try:
                    p.unlink()
                except OSError as e:  # noqa: BLE001
                    logger.warning("knowledge_file_delete_failed", path=str(p), error=str(e))


@router.delete("/{collection}/source/{source:path}")
async def delete_knowledge_source(collection: str, source: str):
    """删除知识库中指定来源的文档。"""
    from marsagent.agents.rag_agent import vector_store
    collection_id, display_name = _normalize_collection_name(collection)
    if collection_id not in vector_store.list_collections():
        raise HTTPException(status_code=404, detail=f"知识库 '{display_name}' 不存在")
    deleted = vector_store.delete_by_source(collection_id, source)
    if deleted == 0:
        raise HTTPException(status_code=404, detail=f"知识库 '{display_name}' 中没有来源为 '{source}' 的文档")
    _delete_stored_file(collection_id, source)
    return {"message": f"已从 '{display_name}' 删除 '{source}' 的 {deleted} 个文本块", "deleted_chunks": deleted}
