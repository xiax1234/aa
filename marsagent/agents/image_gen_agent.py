"""文生图智能体：兼容 OpenAI 与接口AI /v3 文生图端点。"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx

from marsagent.agents.base import BaseAgent
from marsagent.config.llm_models_store import get_active_model_ids_by_type, get_model_config
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


def _openai_image_url(base_url: str) -> str:
    base = (base_url or "").rstrip("/")
    return f"{base}/images/generations" if "/v1" in base else f"{base}/v1/images/generations"


def _jiekou_v3_image_url(base_url: str, model_name: str) -> str:
    base = (base_url or "").rstrip("/")
    return f"{base}/{(model_name or '').strip()}"


def _is_jiekou_v3_image(base_url: str) -> bool:
    b = (base_url or "").lower()
    return "/v3" in b and "openai" not in b


def _default_v3_size(model_name: str) -> str:
    name = (model_name or "").lower()
    if "nano-banana" in name:
        return "1x1"
    return "2048x2048"


def _save_image_bytes(image_bytes: bytes, suffix: str = ".png") -> str:
    out_dir = Path("uploads/generated-images")
    out_dir.mkdir(parents=True, exist_ok=True)
    filename = f"img_{uuid4().hex[:12]}{suffix}"
    path = out_dir / filename
    path.write_bytes(image_bytes)
    return f"/uploads/generated-images/{filename}"


@agent_registry.register
class ImageGenAgent(BaseAgent):
    name = "image_gen_agent"
    description = "文生图智能体：根据文字描述生成图片，返回可预览链接"

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="文生图",
                description="根据用户输入的文字提示词生成图片（支持 OpenAI 兼容 image 模型）",
                input_types=["text"],
                output_types=["image", "url"],
                keywords=["文生图", "画图", "生成图片", "海报", "插画", "image generation"],
                priority=7,
            )
        ]

    async def _execute(self, task: AgentTask) -> AgentResult:
        params = task.parameters or {}
        instance_config = params.get("instance_config") or {}
        prompt = str(params.get("prompt") or task.instruction or "").strip()
        if not prompt:
            return AgentResult(success=False, error="缺少提示词（prompt）")

        # 优先级：参数指定 model_id > 实例配置 llm_model_id > image 类型活动模型
        model_id = str(params.get("model_id") or instance_config.get("llm_model_id") or "").strip()
        if not model_id:
            model_id = str(get_active_model_ids_by_type().get("image") or "").strip()
        if not model_id:
            return AgentResult(success=False, error="未配置可用的文生图模型，请先在大模型管理中设置 image 类型活动模型")

        cfg = get_model_config(model_id)
        model_type = str(cfg.get("model_type") or "").strip()
        if model_type != "image":
            return AgentResult(success=False, error=f"模型 {model_id} 不是文生图模型（model_type={model_type or 'unknown'}）")

        base_url = str(cfg.get("base_url") or "").strip()
        api_key = str(cfg.get("api_key") or "").strip()
        model_name = str(cfg.get("model") or cfg.get("model_name") or model_id).strip()
        if not base_url or not api_key:
            return AgentResult(success=False, error="文生图模型缺少 base_url 或 api_key")

        is_v3_image = _is_jiekou_v3_image(base_url)
        size_default = _default_v3_size(model_name) if is_v3_image else "1024x1024"
        size = str(params.get("size") or size_default).strip()
        n = int(params.get("n") or 1)
        n = 1 if n < 1 else min(n, 4)
        url = _jiekou_v3_image_url(base_url, model_name) if is_v3_image else _openai_image_url(base_url)
        payload: dict[str, Any]
        if is_v3_image:
            payload = {
                "prompt": prompt,
                "size": size,
            }
            if n > 1:
                payload["n"] = n
        else:
            payload = {
                "model": model_name,
                "prompt": prompt,
                "n": n,
                "size": size,
            }

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                r = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json=payload,
                )
                if is_v3_image and r.status_code == 400 and "/size" in (r.text or ""):
                    payload["size"] = "1x1"
                    r = await client.post(
                        url,
                        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                        json=payload,
                    )
            if r.status_code != 200:
                raw = (r.text or "")[:400]
                if r.status_code == 404:
                    msg = (
                        f"文生图模型不可用（model={model_name}）。"
                        "当前渠道可能未开通该模型或端点不兼容，请在大模型管理中更换为该渠道支持的文生图模型。"
                    )
                    return AgentResult(
                        success=False,
                        error=msg,
                        metadata={"model_id": model_id, "status_code": r.status_code, "raw": raw},
                    )
                return AgentResult(
                    success=False,
                    error=f"文生图请求失败: HTTP {r.status_code}: {raw[:200]}",
                    metadata={"model_id": model_id, "status_code": r.status_code, "raw": raw},
                )
            body = r.json() if r.content else {}
        except Exception as e:
            return AgentResult(success=False, error=f"文生图调用失败: {e}", metadata={"model_id": model_id})

        urls: list[str] = []
        if isinstance(body, dict):
            image_urls = body.get("images")
            if isinstance(image_urls, list):
                for u in image_urls:
                    su = str(u or "").strip()
                    if su:
                        urls.append(su)
            data = body.get("data")
            if isinstance(data, list):
                for item in data:
                    if not isinstance(item, dict):
                        continue
                    u = str(item.get("url") or "").strip()
                    if u:
                        urls.append(u)
                        continue
                    b64 = str(item.get("b64_json") or "").strip()
                    if b64:
                        try:
                            img_bytes = base64.b64decode(b64)
                            urls.append(_save_image_bytes(img_bytes, ".png"))
                        except Exception:
                            logger.warning("image_gen_decode_failed", model_id=model_id)

        if not urls:
            return AgentResult(success=False, error="文生图返回中没有可用图片 URL/b64", metadata={"model_id": model_id, "raw": body})

        lines = [f"已生成 {len(urls)} 张图片（模型: {model_name}）。"]
        for i, u in enumerate(urls, start=1):
            lines.append(f"{i}. {u}")
        lines.append("")
        lines.append(f"![文生图结果]({urls[0]})")

        return AgentResult(
            success=True,
            summary="\n".join(lines),
            data={"images": urls, "prompt": prompt, "model_id": model_id, "model": model_name},
            metadata={"model_id": model_id, "count": len(urls)},
        )
