"""图片附件视觉处理。"""

from __future__ import annotations

from typing import Any

from marsagent.core.state import OrchestratorState
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

def _extract_image_attachments(state: OrchestratorState) -> list[str]:
    """从状态中提取图片附件路径。"""
    attachments = state.get("attachments", [])
    shared = state.get("shared_memory", {})
    user_attachments = shared.get("user_attachments", [])
    all_urls = list(set(attachments + user_attachments))
    image_exts = (".png", ".jpg", ".jpeg", ".gif", ".webp")
    out: list[str] = []
    for u in all_urls:
        try:
            base = str(u or "").split("?", 1)[0].split("#", 1)[0].lower()
        except Exception:
            base = str(u or "").lower()
        if any(base.endswith(ext) for ext in image_exts):
            out.append(u)
    return out

async def _handle_image_with_vision(user_message: str, image_paths: list[str]) -> str | None:
    """用多模态 VL 模型分析图片内容。"""
    import base64
    import pathlib
    from urllib.parse import urlparse

    from marsagent.config.model_registry import get_active_model_id, get_model_config, list_models
    from marsagent.config.settings import settings

    def _resolve_vision_cfg() -> tuple[str, str, str]:
        """解析多模态模型配置（可通过环境变量覆盖）。"""
        requested_model = (settings.vision.model_name or "").strip()
        requested_base = (settings.vision.base_url or "").strip()
        requested_key = (settings.vision.api_key or "").strip()

        cfg = get_model_config(get_active_model_id())
        if not bool(cfg.get("supports_multimodal", True)):
            for item in list_models():
                if bool(item.get("supports_multimodal", True)):
                    cfg = item
                    break

        model_name = requested_model or str(cfg.get("model_name") or settings.llm.model or "qwen-vl-plus")
        base_url = requested_base or str(cfg.get("base_url") or settings.llm.base_url)
        api_key = requested_key or str(cfg.get("api_key") or settings.llm.api_key)
        return model_name, base_url, api_key

    def _try_local_upload_path(img_url: str) -> pathlib.Path | None:
        """把 /uploads 路径（含 localhost 完整 URL）映射为本地文件路径。"""
        raw = (img_url or "").strip()
        if not raw:
            return None
        if raw.startswith("/uploads/"):
            return pathlib.Path("uploads") / raw.split("/uploads/")[-1]
        parsed = urlparse(raw)
        if parsed.path.startswith("/uploads/"):
            host = (parsed.hostname or "").lower()
            if host in ("", "localhost", "127.0.0.1"):
                return pathlib.Path("uploads") / parsed.path.split("/uploads/")[-1]
        return None

    # 构建多模态消息内容
    content: list[dict] = [{"type": "text", "text": user_message.split("\n\n用户上传了")[0].strip() or "请描述这张图片的内容"}]

    for img_url in image_paths[:3]:  # 最多 3 张
        # 本地 uploads 图片统一转为 base64，避免云端视觉模型访问 localhost URL 失败。
        local_path = _try_local_upload_path(img_url)
        if local_path is not None:
            if local_path.exists():
                b64 = base64.b64encode(local_path.read_bytes()).decode()
                suffix = local_path.suffix.lower().replace(".", "")
                mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}.get(suffix, "image/png")
                content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})
            else:
                content.append({"type": "text", "text": f"[图片文件不存在: {img_url}]"})
        else:
            content.append({"type": "image_url", "image_url": {"url": img_url}})

    try:
        import httpx

        model_name, base_url, api_key = _resolve_vision_cfg()
        resp = await httpx.AsyncClient(timeout=60).post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model_name,
                "messages": [{"role": "user", "content": content}],
                "max_tokens": 2000,
            },
        )
        if resp.status_code == 200:
            return resp.json()["choices"][0]["message"]["content"]
        else:
            logger.warning("vision_model_failed", status=resp.status_code, model=model_name, body=resp.text[:200])
            return None
    except Exception as e:
        logger.warning("vision_model_error", error=str(e))
        return None
