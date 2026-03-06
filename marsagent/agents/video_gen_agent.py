"""文生视频智能体：兼容 OpenAI 风格与接口AI端点，返回可播放视频链接。"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from marsagent.agents.base import BaseAgent
from marsagent.config.llm_models_store import get_active_model_ids_by_type, get_model_config
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask


def _openai_video_url(base_url: str) -> str:
    base = (base_url or "").rstrip("/")
    return f"{base}/video/generations" if "/v1" in base else f"{base}/v1/video/generations"


def _jiekou_v3_video_url(base_url: str, model_name: str) -> str:
    base = (base_url or "").rstrip("/")
    return f"{base}/{(model_name or '').strip()}"


def _is_jiekou_v3_video(base_url: str) -> bool:
    b = (base_url or "").lower()
    return "/v3" in b and "openai" not in b


def _extract_video_urls(body: Any) -> list[str]:
    urls: list[str] = []
    if not isinstance(body, dict):
        return urls

    direct = body.get("video_url")
    if isinstance(direct, str) and direct.strip():
        urls.append(direct.strip())

    videos = body.get("videos")
    if isinstance(videos, list):
        for item in videos:
            if isinstance(item, str) and item.strip():
                urls.append(item.strip())
            elif isinstance(item, dict):
                for k in ("url", "video_url", "output_url", "download_url"):
                    v = item.get(k)
                    if isinstance(v, str) and v.strip():
                        urls.append(v.strip())
                        break

    data = body.get("data")
    if isinstance(data, list):
        for item in data:
            if not isinstance(item, dict):
                continue
            for k in ("url", "video_url", "output_url", "download_url"):
                v = item.get(k)
                if isinstance(v, str) and v.strip():
                    urls.append(v.strip())
                    break

    dedup: list[str] = []
    for u in urls:
        if u not in dedup:
            dedup.append(u)
    return dedup


def _extract_status(body: Any) -> str:
    if not isinstance(body, dict):
        return ""
    for key in ("status", "state", "task_status"):
        value = body.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip().lower()
    data = body.get("data")
    if isinstance(data, dict):
        for key in ("status", "state", "task_status"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip().lower()
    return ""


def _jiekou_async_result_url(base_url: str) -> str:
    base = (base_url or "").rstrip("/")
    return f"{base}/async/task-result"


async def _poll_jiekou_async_videos(
    *,
    base_url: str,
    api_key: str,
    task_id: str,
    timeout_seconds: int = 90,
    interval_seconds: float = 3.0,
) -> tuple[list[str], dict[str, Any] | None, str | None]:
    result_url = _jiekou_async_result_url(base_url)
    elapsed = 0.0
    last_body: dict[str, Any] | None = None
    last_status = ""

    async with httpx.AsyncClient(timeout=30.0) as client:
        while elapsed < timeout_seconds:
            try:
                r = await client.get(
                    result_url,
                    params={"task_id": task_id},
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                if r.status_code == 200:
                    body = r.json() if r.content else {}
                    if isinstance(body, dict):
                        last_body = body
                        videos = _extract_video_urls(body)
                        if videos:
                            return videos, body, None
                        status = _extract_status(body)
                        last_status = status
                        if status in {"failed", "fail", "error", "cancelled", "canceled"}:
                            return [], body, f"异步文生视频任务失败（status={status or 'unknown'}）"
                else:
                    raw = (r.text or "")[:200]
                    return [], None, f"查询异步文生视频结果失败: HTTP {r.status_code}: {raw}"
            except Exception as e:
                return [], None, f"查询异步文生视频结果失败: {e}"

            await asyncio.sleep(interval_seconds)
            elapsed += interval_seconds

    return [], last_body, f"异步文生视频任务超时（task_id={task_id}, status={last_status or 'unknown'}）"


@agent_registry.register
class VideoGenAgent(BaseAgent):
    name = "video_gen_agent"
    description = "文生视频智能体：根据文字描述生成视频，返回可播放链接"

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="文生视频",
                description="根据用户输入的文字提示词生成视频（支持 video 类型模型）",
                input_types=["text"],
                output_types=["video", "url"],
                keywords=["文生视频", "生成视频", "视频生成", "t2v", "kling", "video"],
                priority=7,
            )
        ]

    async def _execute(self, task: AgentTask) -> AgentResult:
        params = task.parameters or {}
        instance_config = params.get("instance_config") or {}
        prompt = str(params.get("prompt") or task.instruction or "").strip()
        if not prompt:
            return AgentResult(success=False, error="缺少提示词（prompt）")

        model_id = str(params.get("model_id") or instance_config.get("llm_model_id") or "").strip()
        if not model_id:
            model_id = str(get_active_model_ids_by_type().get("video") or "").strip()
        if not model_id:
            return AgentResult(success=False, error="未配置可用的文生视频模型，请先在大模型管理中设置 video 类型活动模型")

        cfg = get_model_config(model_id)
        model_type = str(cfg.get("model_type") or "").strip()
        if model_type != "video":
            return AgentResult(success=False, error=f"模型 {model_id} 不是文生视频模型（model_type={model_type or 'unknown'}）")

        base_url = str(cfg.get("base_url") or "").strip()
        api_key = str(cfg.get("api_key") or "").strip()
        model_name = str(cfg.get("model") or cfg.get("model_name") or model_id).strip()
        if not base_url or not api_key:
            return AgentResult(success=False, error="文生视频模型缺少 base_url 或 api_key")

        duration = int(params.get("duration") or 5)
        duration = min(15, max(3, duration))
        aspect_ratio = str(params.get("aspect_ratio") or "16:9").strip()
        quality = str(params.get("quality") or "standard").strip()
        poll_timeout_seconds = int(params.get("poll_timeout_seconds") or 90)
        poll_timeout_seconds = max(10, min(300, poll_timeout_seconds))
        poll_interval_seconds = float(params.get("poll_interval_seconds") or 3.0)
        poll_interval_seconds = max(1.0, min(10.0, poll_interval_seconds))

        is_v3 = _is_jiekou_v3_video(base_url)
        url = _jiekou_v3_video_url(base_url, model_name) if is_v3 else _openai_video_url(base_url)

        payload: dict[str, Any]
        if is_v3:
            payload = {
                "prompt": prompt,
                "duration": duration,
                "aspect_ratio": aspect_ratio,
                "quality": quality,
            }
        else:
            payload = {
                "model": model_name,
                "prompt": prompt,
                "duration": duration,
                "aspect_ratio": aspect_ratio,
                "quality": quality,
            }

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                r = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json=payload,
                )
            if r.status_code != 200:
                raw = (r.text or "")[:400]
                if r.status_code == 404:
                    return AgentResult(
                        success=False,
                        error=(
                            f"文生视频模型不可用（model={model_name}）。"
                            "该渠道可能未开通此模型或端点不兼容，请在大模型管理中更换为可用视频模型。"
                        ),
                        metadata={"model_id": model_id, "status_code": r.status_code, "raw": raw},
                    )
                return AgentResult(
                    success=False,
                    error=f"文生视频请求失败: HTTP {r.status_code}: {raw[:200]}",
                    metadata={"model_id": model_id, "status_code": r.status_code, "raw": raw},
                )
            body = r.json() if r.content else {}
        except Exception as e:
            return AgentResult(success=False, error=f"文生视频调用失败: {e}", metadata={"model_id": model_id})

        videos = _extract_video_urls(body)
        task_id = str((body or {}).get("task_id") or (body or {}).get("id") or "").strip() if isinstance(body, dict) else ""

        if not videos and task_id and is_v3:
            polled_videos, polled_body, poll_error = await _poll_jiekou_async_videos(
                base_url=base_url,
                api_key=api_key,
                task_id=task_id,
                timeout_seconds=poll_timeout_seconds,
                interval_seconds=poll_interval_seconds,
            )
            if polled_videos:
                videos = polled_videos
            elif poll_error:
                lines = [
                    f"文生视频任务已创建（模型: {model_name}）。",
                    f"task_id: {task_id}",
                    poll_error,
                    "你可以稍后重试，或到控制台按 task_id 查询结果。",
                ]
                return AgentResult(
                    success=True,
                    summary="\n".join(lines),
                    data={"task_id": task_id, "prompt": prompt, "model_id": model_id, "model": model_name},
                    metadata={"model_id": model_id, "task_id": task_id, "async": True, "poll_error": poll_error, "raw": polled_body},
                )

        if not videos:
            return AgentResult(success=False, error="文生视频返回中没有可用视频 URL", metadata={"model_id": model_id, "raw": body})

        lines = [f"已生成 {len(videos)} 段视频（模型: {model_name}）。"]
        for i, u in enumerate(videos, start=1):
            lines.append(f"{i}. {u}")

        return AgentResult(
            success=True,
            summary="\n".join(lines),
            data={"videos": videos, "prompt": prompt, "model_id": model_id, "model": model_name},
            metadata={"model_id": model_id, "count": len(videos)},
        )
