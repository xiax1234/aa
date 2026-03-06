"""Agent 配置能力契约：把配置解析为真实生效能力。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from marsagent.config.agent_instance_store import (
    AGENT_TYPE_ALLOWED_BINDINGS,
    ALL_BINDING_FIELDS,
    _default_config,
    _normalize_agent_type,
)


@dataclass
class CapabilityContract:
    agent_type: str
    effective_capabilities: list[str]
    config: dict[str, Any]
    dropped_bindings: list[str]


def resolve_capability_contract(
    agent_type: str,
    config: dict[str, Any] | None,
    *,
    strict: bool = True,
) -> CapabilityContract:
    normalized_type = _normalize_agent_type(agent_type)
    allowed = AGENT_TYPE_ALLOWED_BINDINGS.get(normalized_type, set())
    cfg = _default_config()
    if isinstance(config, dict):
        cfg.update({k: v for k, v in config.items() if k in cfg})

    dropped: list[str] = []
    for field in ALL_BINDING_FIELDS:
        value = cfg.get(field)
        if field in allowed:
            continue
        has_value = bool(value) if field != "bound_apaas_menus" else bool(value and isinstance(value, dict))
        if has_value and strict:
            allow_text = ", ".join(sorted(allowed)) if allowed else "无"
            raise ValueError(
                f"智能体类型 {normalized_type} 不支持绑定 {field}，允许的绑定项: {allow_text}"
            )
        if has_value:
            dropped.append(field)
        cfg[field] = {} if field == "bound_apaas_menus" else []

    effective = [x for x in sorted(allowed) if bool(cfg.get(x))]
    return CapabilityContract(
        agent_type=normalized_type,
        effective_capabilities=effective,
        config=cfg,
        dropped_bindings=dropped,
    )
