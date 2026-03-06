"use client";

import { useEffect, useMemo, useState } from "react";
import { getSystemMetrics } from "@/lib/api";

type SvcStat = { id: string; successRate: number; avgLatency: number; lastError?: string };

function asRecord(v: unknown): Record<string, unknown> {
  return v && typeof v === "object" ? (v as Record<string, unknown>) : {};
}

export default function ServiceHealthBadges() {
  const [items, setItems] = useState<SvcStat[]>([]);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const m = await getSystemMetrics();
        const mcp = asRecord(m?.mcp);
        const services = asRecord(mcp.services);
        const arr = Object.entries(services).map(([id, v]) => {
          const svc = asRecord(v);
          const lastErr = asRecord(svc.last_error);
          return {
            id,
            successRate: Number(svc.success_rate || 0),
            avgLatency: Number(svc.avg_latency_ms || 0),
            lastError: lastErr.error_code ? String(lastErr.error_code) : "",
          };
        });
        arr.sort((a, b) => a.successRate - b.successRate);
        if (alive) setItems(arr.slice(0, 4));
      } catch {
        if (alive) setItems([]);
      }
    };
    load();
    const timer = setInterval(load, 60_000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);

  const summary = useMemo(() => {
    if (!items.length) return "MCP 未采集";
    const avg = items.reduce((a, b) => a + b.successRate, 0) / items.length;
    if (avg >= 0.95) return "MCP 健康";
    if (avg >= 0.8) return "MCP 警告";
    return "MCP 异常";
  }, [items]);

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="rounded-full border border-[var(--border)] bg-[var(--bg)] px-2 py-0.5 text-[10px] text-[var(--text-muted)] hover:bg-gray-50 dark:hover:bg-gray-700"
      >
        {summary}
      </button>
      {open && (
        <div className="absolute right-0 z-20 mt-1 w-64 rounded-lg border border-[var(--border)] bg-[var(--bg-white)] p-2 shadow-lg">
          <div className="mb-1 text-[11px] font-medium text-[var(--text-primary)]">服务健康（60s 刷新）</div>
          {!items.length && <div className="text-[10px] text-[var(--text-muted)]">暂无 MCP 指标</div>}
          <div className="space-y-1">
            {items.map((x) => (
              <div key={x.id} className="rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1 text-[10px]">
                <div className="flex items-center gap-1">
                  <span className="truncate font-medium">{x.id}</span>
                  <span className="ml-auto">{Math.round(x.successRate * 100)}%</span>
                </div>
                <div className="text-[var(--text-muted)]">延迟 {Math.round(x.avgLatency)}ms{x.lastError ? ` · 最近错误 ${x.lastError}` : ""}</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
