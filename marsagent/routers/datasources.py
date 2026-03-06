"""数据源管理路由。"""

from __future__ import annotations

import io
import json
import re
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from marsagent.config.datasource_config import datasource_config
from marsagent.models.schemas import DataSourceConfig
from marsagent.tools.db_tools import db_manager
from marsagent.utils.logger import get_logger

from ._deps import _require_admin

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/datasources", tags=["datasources"])


class DataSourceRequest(BaseModel):
    id: str
    name: str
    type: str
    connection_url: str
    description: str = ""
    max_connections: int = 5
    query_timeout: int = 60
    read_only: bool = True


# -- 工具函数 --

def _slugify_excel_id(name: str) -> str:
    s = (name or "").strip().lower()
    s = re.sub(r"\s+", "_", s)
    s = re.sub(r"[^0-9a-zA-Z_\u4e00-\u9fff]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s[:40] or "excel"


def _normalize_datasource_type(raw: Any) -> str:
    if raw is None:
        return ""
    if hasattr(raw, "value"):
        raw = getattr(raw, "value")
    s = str(raw).strip().lower()
    if s.startswith("datasourcetype."):
        s = s.split(".", 1)[1]
    return s


def _dedupe_headers(headers: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out: list[str] = []
    for h in headers:
        base = str(h) if h is not None else ""
        base = base.strip() or "col"
        n = seen.get(base, 0)
        seen[base] = n + 1
        out.append(base if n == 0 else f"{base}_{n+1}")
    return out


def _slugify_table_name(name: str) -> str:
    s = (name or "").strip().lower()
    s = re.sub(r"\s+", "_", s)
    s = re.sub(r"[^0-9a-zA-Z_]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s or "sheet"


def _derive_table_display_name(table_code: str, table_comment: str = "") -> str:
    comment = (table_comment or "").strip()
    if comment:
        for sep in ("，", ",", "（", "("):
            if sep in comment:
                head = comment.split(sep, 1)[0].strip()
                if head:
                    return head
        return comment
    code = (table_code or "").strip()
    if not code:
        return ""
    parts = [p for p in code.replace("-", "_").split("_") if p]
    if not parts:
        return code
    return " ".join(p.upper() if len(p) <= 3 else p.capitalize() for p in parts)


# -- 路由 --

@router.get("")
async def list_datasources(request: Request):
    """获取数据源列表。"""
    _require_admin(request)
    return {"datasources": [ds.model_dump() for ds in datasource_config.list_datasources()]}


@router.post("")
async def add_datasource(auth_request: Request, request: DataSourceRequest):
    """添加数据源。"""
    _require_admin(auth_request)
    config = DataSourceConfig(**request.model_dump())
    datasource_config.add_datasource(config)
    try:
        db_manager.add_datasource(config)
        datasource_config.save_to_file()
        return {"message": f"数据源 {config.name} 添加成功", "id": config.id}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"数据源配置失败: {e}")


@router.post("/import-excel")
async def import_excel_datasource(
    request: Request,
    file: UploadFile = File(...),
    ds_id: str = Form(default=""),
    name: str = Form(default=""),
    description: str = Form(default=""),
    target_datasource_id: str = Form(default=""),
):
    """导入 Excel(xlsx) 到 MySQL，并注册为数据源。"""
    _require_admin(request)

    import pandas as pd
    import sqlalchemy

    filename = file.filename or "uploaded.xlsx"
    suffix = Path(filename).suffix.lower()
    if suffix not in (".xlsx", ".xlsm"):
        raise HTTPException(status_code=400, detail="仅支持 .xlsx/.xlsm（如为 .xls 请先另存为 .xlsx）")

    content = await file.read()
    if len(content) > 200 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="文件过大，最大支持 200MB")

    target_id = (target_datasource_id or "").strip()
    if not target_id:
        candidates = [
            d
            for d in datasource_config.list_datasources()
            if _normalize_datasource_type(getattr(d, "type", "")) == "mysql"
            and not str(getattr(d, "id", "")).startswith("excel_")
        ]
        if len(candidates) == 1:
            target_id = candidates[0].id
        else:
            raise HTTPException(status_code=400, detail="请先在「数据源」添加 MySQL 数据源，并在导入时指定 target_datasource_id")

    target_cfg = datasource_config.get_datasource(target_id)
    if not target_cfg:
        raise HTTPException(status_code=404, detail=f"目标数据源不存在: {target_id}")
    target_type = _normalize_datasource_type(getattr(target_cfg, "type", ""))
    if target_type != "mysql":
        raise HTTPException(
            status_code=400,
            detail=f"当前仅支持导入到 MySQL 数据源（type=mysql，当前={target_type or 'unknown'}）",
        )

    base_id = (ds_id or "").strip() or f"excel_{_slugify_excel_id(Path(filename).stem)}"
    existing_ids = {d.id for d in datasource_config.list_datasources()}
    final_id = base_id
    if final_id in existing_ids:
        for i in range(2, 1000):
            candidate = f"{base_id}_{i}"
            if candidate not in existing_ids:
                final_id = candidate
                break
        else:
            final_id = f"{base_id}_{uuid.uuid4().hex[:6]}"

    ds_name = (name or "").strip() or Path(filename).stem
    ds_desc = (description or "").strip() or f"Excel 导入: {filename}（存储于 MySQL 数据源 {target_id}）"

    try:
        sheets: dict[str, Any] = pd.read_excel(io.BytesIO(content), sheet_name=None, engine="openpyxl")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Excel 解析失败: {e}")

    if not sheets:
        raise HTTPException(status_code=400, detail="未读取到任何 Sheet")

    table_infos: list[dict[str, int | str]] = []
    used_table_names: set[str] = set()
    engine = sqlalchemy.create_engine(target_cfg.connection_url, pool_size=1, pool_recycle=3600, echo=False)
    try:
        for sheet_name, df in sheets.items():
            if df is None:
                continue
            df = df.copy()
            df.columns = _dedupe_headers([str(c) if c is not None else "" for c in list(df.columns)])
            sheet_slug = _slugify_table_name(sheet_name or "Sheet1")
            prefix = f"{final_id}__"
            max_sheet_len = max(8, 64 - len(prefix))
            tname = f"{prefix}{sheet_slug[:max_sheet_len]}"
            if tname in used_table_names:
                for i in range(2, 1000):
                    cand = f"{tname[: max(0, 64 - (len(str(i)) + 1))]}_{i}"
                    if cand not in used_table_names:
                        tname = cand
                        break
            used_table_names.add(tname)
            df.to_sql(tname, engine, if_exists="replace", index=False, chunksize=2000, method="multi")
            table_infos.append({"table": tname, "sheet": sheet_name, "rows": int(len(df)), "cols": int(len(df.columns))})
    finally:
        try:
            engine.dispose()
        except Exception:
            pass

    if not table_infos:
        raise HTTPException(status_code=400, detail="没有可导入的数据（可能所有 Sheet 都为空）")

    connection_url = target_cfg.connection_url
    config = DataSourceConfig(
        id=final_id,
        name=f"{ds_name}（Excel）",
        type="mysql",
        connection_url=connection_url,
        description=ds_desc,
        read_only=True,
        included_tables=[t["table"] for t in table_infos],
        catalog_tables=[t["table"] for t in table_infos],
        catalog_table_details=[
            {
                "table_code": str(t["table"]),
                "table_name": str(t.get("sheet") or t["table"]),
                "table_comment": f"Excel: {filename} / Sheet: {t.get('sheet')} / Stored in: {target_id}",
            }
            for t in table_infos
        ],
    )

    datasource_config.add_datasource(config)
    try:
        db_manager.remove_datasource(final_id)
    except Exception:
        pass
    try:
        db_manager.add_datasource(config)
        datasource_config.save_to_file()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"数据源注册失败: {e}")

    return {
        "message": f"Excel 已导入到 MySQL（目标数据源: {target_id}），并注册为可绑定的数据源",
        "datasource_id": final_id,
        "name": ds_name,
        "type": "mysql",
        "connection_url": connection_url,
        "tables": table_infos,
    }


@router.get("/{ds_id}/schema")
async def get_datasource_schema(ds_id: str, request: Request):
    """获取数据源完整 Schema（表名、字段名、字段类型、注释、主键）。"""
    _require_admin(request)
    ds_config = datasource_config.get_datasource(ds_id)
    if not ds_config:
        raise HTTPException(status_code=404, detail=f"数据源 {ds_id} 不存在")
    try:
        schema = db_manager.get_schema(ds_id)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"获取 Schema 失败: {e}")

    # 附加 catalog 中的业务名称映射
    catalog_map: dict[str, dict[str, str]] = {}
    for detail in (ds_config.catalog_table_details or []):
        if isinstance(detail, dict):
            code = str(detail.get("table_code") or "").strip()
            if code:
                catalog_map[code] = {
                    "display_name": str(detail.get("table_name") or ""),
                    "business_comment": str(detail.get("table_comment") or ""),
                }

    tables = []
    for t in schema.get("tables", []):
        tname = t.get("name", "")
        cat = catalog_map.get(tname, {})
        tables.append({
            "name": tname,
            "comment": t.get("comment", ""),
            "display_name": cat.get("display_name", ""),
            "business_comment": cat.get("business_comment", ""),
            "columns": t.get("columns", []),
            "primary_keys": t.get("primary_keys", []),
        })

    db_name = db_manager.get_database_name(ds_id)
    return {
        "datasource_id": ds_id,
        "datasource_name": ds_config.name,
        "database": db_name,
        "table_count": len(tables),
        "tables": tables,
    }


@router.post("/{ds_id}/test")
async def test_datasource(ds_id: str, request: Request):
    """测试数据源连接。"""
    _require_admin(request)
    ok = db_manager.test_connection(ds_id)
    return {"datasource_id": ds_id, "connected": ok}


@router.get("/{ds_id}/tables")
async def list_datasource_tables(ds_id: str, request: Request):
    """获取数据源中所有表的列表。"""
    _require_admin(request)
    try:
        schema = db_manager.get_schema(ds_id)
        all_tables = [{"name": t["name"], "comment": t.get("comment", ""), "columns": len(t.get("columns", []))} for t in schema.get("tables", [])]
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"获取表列表失败: {e}")

    ds_config = datasource_config.get_datasource(ds_id)
    included = ds_config.included_tables if ds_config else []

    return {
        "datasource_id": ds_id,
        "tables": all_tables,
        "included_tables": included,
        "total_tables": len(all_tables),
    }


@router.put("/{ds_id}/tables")
async def update_datasource_tables(ds_id: str, request: Request, tables: list[str] = Body(default=[])):
    """更新数据源接入的表。"""
    _require_admin(request)
    ds_config = datasource_config.get_datasource(ds_id)
    if not ds_config:
        raise HTTPException(status_code=404, detail=f"数据源 {ds_id} 不存在")

    ds_config.included_tables = tables
    try:
        schema = db_manager.get_schema(ds_id, respect_filter=False)
        all_tables = schema.get("tables", [])
        table_map: dict[str, dict] = {
            str(t.get("name", "")).strip(): t for t in all_tables if str(t.get("name", "")).strip()
        }
        target_codes = list(tables) if tables else list(table_map.keys())
        ds_config.catalog_tables = target_codes
        ds_config.catalog_table_details = [
            {
                "table_code": code,
                "table_name": _derive_table_display_name(
                    code, str((table_map.get(code, {}) or {}).get("comment", ""))
                ),
                "table_comment": str((table_map.get(code, {}) or {}).get("comment", "")).strip(),
            }
            for code in target_codes
        ]
    except Exception:
        ds_config.catalog_tables = list(tables)
        ds_config.catalog_table_details = [
            {
                "table_code": code,
                "table_name": _derive_table_display_name(code, ""),
                "table_comment": "",
            }
            for code in tables
        ]
    datasource_config.add_datasource(ds_config)
    datasource_config.save_to_file()

    return {
        "message": f"已更新，接入 {len(tables)} 张表" if tables else "已更新，接入全部表",
        "included_tables": tables,
    }


@router.post("/{ds_id}/query")
async def query_datasource(ds_id: str, request: Request, payload: dict):
    """对数据源执行 SQL 查询。"""
    _require_admin(request)
    sql = payload.get("sql", "")
    max_rows = payload.get("max_rows", 100)
    if not sql:
        raise HTTPException(status_code=400, detail="SQL 不能为空")
    try:
        result = db_manager.execute_query(ds_id, sql, max_rows=max_rows)
        return {
            "datasource_id": ds_id,
            "columns": result["columns"],
            "rows": result["rows"],
            "row_count": result["row_count"],
            "truncated": result.get("truncated", False),
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/{ds_id}")
async def remove_datasource(ds_id: str, request: Request):
    """删除数据源。"""
    _require_admin(request)
    db_manager.remove_datasource(ds_id)
    datasource_config.remove_datasource(ds_id)
    datasource_config.save_to_file()
    return {"message": f"数据源 {ds_id} 已删除"}
