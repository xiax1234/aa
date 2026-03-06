"""执行步骤追踪器：记录编排器每个执行步骤，供前端展示。"""

from __future__ import annotations

import time
from typing import Any, Callable


class ExecutionTracer:
    """追踪编排器的每个执行步骤，供前端展示。"""

    def __init__(self, callback: Callable | None = None, trace_id: str = "") -> None:
        self.steps: list[dict[str, Any]] = []
        self._callback = callback
        self._start_time = time.time()
        self._trace_id = trace_id

    async def add_step(
        self,
        phase: str,
        title: str,
        detail: str = "",
        status: str = "running",
        agent: str = "",
        data: dict | None = None,
    ) -> int:
        step = {
            "id": len(self.steps),
            "trace_id": self._trace_id,
            "phase": phase,
            "title": title,
            "detail": detail,
            "status": status,
            "agent": agent,
            "data": data or {},
            "timestamp": round(time.time() - self._start_time, 2),
        }
        self.steps.append(step)
        if self._callback:
            try:
                await self._callback(step)
            except Exception:
                pass
        return step["id"]

    def update_step(self, step_id: int, **kwargs) -> None:
        if 0 <= step_id < len(self.steps):
            self.steps[step_id].update(kwargs)
            self.steps[step_id]["timestamp"] = round(time.time() - self._start_time, 2)

    def to_list(self) -> list[dict[str, Any]]:
        return self.steps
