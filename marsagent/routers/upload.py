"""文件上传 + 语音转写路由。"""

from __future__ import annotations

import os
import tempfile
from contextlib import suppress
from typing import Any

import httpx
from fastapi import APIRouter, File, HTTPException, UploadFile

from marsagent.config.settings import settings
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["upload"])

_LOCAL_STT_MODEL: Any = None

# 上传目录
import pathlib
UPLOAD_DIR = pathlib.Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)


@router.post("/api/v1/upload")
async def upload_file(file: UploadFile = File(...)):
    """上传文件（图片/附件），返回可访问的 URL。"""
    import uuid

    allowed_types = {
        "image/png", "image/jpeg", "image/gif", "image/webp",
        "application/pdf", "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.ms-powerpoint",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "text/plain", "text/markdown", "text/csv", "application/json",
    }
    if file.content_type and file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型: {file.content_type}")

    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="文件大小不能超过 10MB")

    ext = ""
    if file.filename and "." in file.filename:
        ext = "." + file.filename.rsplit(".", 1)[-1].lower()
    elif file.content_type:
        ext_map = {
            "image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp",
            "application/pdf": ".pdf", "application/msword": ".doc",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
            "application/vnd.ms-powerpoint": ".ppt",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
            "application/vnd.ms-excel": ".xls",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
            "text/plain": ".txt", "text/markdown": ".md", "text/csv": ".csv", "application/json": ".json",
        }
        ext = ext_map.get(file.content_type, "")

    filename = f"{uuid.uuid4().hex[:12]}{ext}"
    filepath = UPLOAD_DIR / filename
    filepath.write_bytes(content)

    url = f"/uploads/{filename}"
    logger.info("file_uploaded", filename=filename, size=len(content), content_type=file.content_type)

    return {"url": url, "filename": filename, "size": len(content), "content_type": file.content_type or ""}


@router.post("/api/v1/speech/transcribe")
async def speech_transcribe(file: UploadFile = File(...)):
    """语音转写（录音文件 -> 文本）。"""
    raw_content_type = (file.content_type or "").strip().lower()
    content_type = raw_content_type.split(";", 1)[0].strip() if raw_content_type else ""
    allowed_audio_types = {"audio/webm", "audio/wav", "audio/mpeg", "audio/mp4", "audio/x-m4a", "audio/ogg"}
    if content_type and content_type not in allowed_audio_types:
        raise HTTPException(status_code=400, detail=f"不支持的音频类型: {file.content_type}")

    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="音频内容为空")
    if len(audio_bytes) > 25 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="音频大小不能超过 25MB")

    ext = ".webm"
    if file.filename and "." in file.filename:
        ext = "." + file.filename.rsplit(".", 1)[-1].lower()
    elif content_type:
        ext_map = {
            "audio/webm": ".webm", "audio/wav": ".wav", "audio/mpeg": ".mp3",
            "audio/mp4": ".mp4", "audio/x-m4a": ".m4a", "audio/ogg": ".ogg",
        }
        ext = ext_map.get(content_type, ".webm")

    def _transcribe_local(audio_data: bytes, suffix: str) -> str:
        global _LOCAL_STT_MODEL
        try:
            from faster_whisper import WhisperModel
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"本地语音模型未安装（请安装 faster-whisper）: {e}")

        model_name = (settings.stt.local_model or "small").strip() or "small"
        device = (settings.stt.local_device or "auto").strip() or "auto"
        compute_type = (settings.stt.local_compute_type or "int8").strip() or "int8"
        language = (settings.stt.language or "zh").strip() or None
        beam_size = max(1, int(settings.stt.local_beam_size or 5))
        best_of = max(1, int(settings.stt.local_best_of or 5))
        temperature = float(settings.stt.local_temperature if settings.stt.local_temperature is not None else 0.0)
        vad_filter = bool(settings.stt.local_vad_filter)

        if _LOCAL_STT_MODEL is None:
            logger.info("local_stt_model_loading", model=model_name, device=device, compute_type=compute_type)
            _LOCAL_STT_MODEL = WhisperModel(model_name, device=device, compute_type=compute_type)

        with tempfile.NamedTemporaryFile(suffix=suffix or ".webm", delete=False) as tmp:
            tmp.write(audio_data)
            tmp_path = tmp.name

        try:
            segments, _info = _LOCAL_STT_MODEL.transcribe(
                tmp_path, language=language, vad_filter=vad_filter,
                beam_size=beam_size, best_of=best_of, temperature=temperature,
            )
            text = "".join((seg.text or "") for seg in segments).strip()
            return text
        finally:
            with suppress(Exception):
                os.remove(tmp_path)

    stt_provider = (settings.stt.provider or "remote").strip().lower()
    stt_model = (settings.stt.model or "whisper-1").strip() or "whisper-1"
    text = ""
    if stt_provider == "local":
        text = _transcribe_local(audio_bytes, ext)
    else:
        stt_base_url = (settings.stt.base_url or settings.llm.base_url or "").rstrip("/")
        stt_api_key = (settings.stt.api_key or settings.llm.api_key or "").strip()
        base_url = stt_base_url
        if not base_url:
            raise HTTPException(status_code=500, detail="未配置 STT Base URL（MARS_STT_BASE_URL），无法执行语音转写")
        if not stt_api_key:
            raise HTTPException(status_code=500, detail="未配置 STT API Key（MARS_STT_API_KEY），无法执行语音转写")
        stt_url = f"{base_url}/audio/transcriptions"
        headers = {"Authorization": f"Bearer {stt_api_key}"}
        files = {"file": (f"recording{ext}", audio_bytes, content_type or "audio/webm")}
        data = {"model": stt_model}

        try:
            async with httpx.AsyncClient(timeout=90, trust_env=False) as client:
                resp = await client.post(stt_url, headers=headers, files=files, data=data)
            if resp.status_code >= 400:
                logger.warning("speech_transcribe_failed", status_code=resp.status_code, body=resp.text[:500])
                fallback_local = bool(settings.stt.fallback_local)
                if fallback_local:
                    text = _transcribe_local(audio_bytes, ext)
                else:
                    raise HTTPException(
                        status_code=502,
                        detail="语音转写服务调用失败（请检查 MARS_STT_BASE_URL/MARS_STT_MODEL 是否支持 /audio/transcriptions）",
                    )
            else:
                payload = resp.json()
                text = (payload.get("text") or "").strip()
        except HTTPException:
            raise
        except Exception as e:
            logger.warning("speech_transcribe_exception", error=str(e))
            fallback_local = bool(settings.stt.fallback_local)
            if fallback_local:
                text = _transcribe_local(audio_bytes, ext)
            else:
                raise HTTPException(status_code=502, detail=f"语音转写失败: {e}")

    if not text:
        raise HTTPException(status_code=502, detail="语音转写无结果，请重试或缩短录音")
    return {"text": text, "model": stt_model if stt_provider != "local" else (settings.stt.local_model or "small")}
