"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { getExecutionTimeline, type ExecutionTimelineItem } from "@/lib/api";

function formatDuration(ms: number): string {
  if (ms >= 1000) return `${(ms / 1000).toFixed(1)}s`;
  return `${ms}ms`;
}

function TimelineStepRow({ item, index }: { item: ExecutionTimelineItem; index: number }) {
  const failed = String(item.status || "").toLowerCase() === "error" || !!item.error_code;
  const elapsed = item.elapsed_ms ?? 0;
  const phaseLabel = item.phase || "step";
  const stepLabel = item.step || "-";
  const agentLabel = item.agent_name ? ` · ${item.agent_name}` : "";

  return (
    <div
      className={`rounded border-l-4 px-2 py-1.5 text-[11px] ${
        failed
          ? "border-l-red-500 bg-red-50 dark:bg-red-950/30 text-red-800 dark:text-red-200"
          : "border-l-[var(--border)] bg-[var(--bg)] text-[var(--text-secondary)]"
      }`}
      data-testid={failed ? "timeline-step-error" : "timeline-step"}
    >
      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
        <span className="font-medium text-[var(--text-primary)]">{phaseLabel}</span>
        <span className="text-[var(--text-muted)]">{stepLabel}</span>
        {item.agent_name && (
          <span className="text-[10px] text-[var(--text-muted)]" title="agent">
            {item.agent_name}
          </span>
        )}
        <span
          className={`ml-auto shrink-0 rounded px-1.5 py-0.5 font-mono text-[10px] ${
            failed ? "bg-red-200/60 dark:bg-red-900/50" : "bg-[var(--border)]/50 text-[var(--text-muted)]"
          }`}
          title="耗时"
        >
          {formatDuration(elapsed)}
        </span>
      </div>
      {(item.error_code || item.message) && (
        <div className="mt-1 flex items-start gap-1 text-red-700 dark:text-red-300">
          <span className="shrink-0" aria-hidden>
            ⚠
          </span>
          <span>
            {item.error_code ? `[${item.error_code}]` : ""}
            {item.error_code && item.message ? " " : ""}
            {item.message || ""}
          </span>
        </div>
      )}
    </div>
  );
}

export interface ExecutionTimelineProps {
  traceId: string;
  /** 是否在独立页展示（隐藏「在新页查看」链接） */
  standalone?: boolean;
}

export default function ExecutionTimeline({ traceId, standalone = false }: ExecutionTimelineProps) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showFailedOnly, setShowFailedOnly] = useState(false);
  const [items, setItems] = useState<ExecutionTimelineItem[]>([]);
  const [total, setTotal] = useState(0);

  useEffect(() => {
    let alive = true;
    getExecutionTimeline(traceId, { page: 1, pageSize: 300 })
      .then((res) => {
        if (!alive) return;
        setItems(res.items || []);
        setTotal(res.total ?? res.items?.length ?? 0);
        setError("");
      })
      .catch((e: unknown) => {
        if (!alive) return;
        setError(e instanceof Error ? e.message : "加载执行时间线失败");
      })
      .finally(() => {
        if (!alive) return;
        setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [traceId]);

  const visible = useMemo(() => {
    if (!showFailedOnly) return items;
    return items.filter((x) => String(x.status || "").toLowerCase() === "error" || !!x.error_code);
  }, [items, showFailedOnly]);

  const firstError = useMemo(
    () => visible.find((x) => String(x.status || "").toLowerCase() === "error" || !!x.error_code),
    [visible]
  );

  const totalElapsed = useMemo(
    () => items.reduce((acc, x) => acc + (x.elapsed_ms ?? 0), 0),
    [items]
  );

  return (
    <div className="rounded-lg border border-[var(--border)] bg-[var(--bg-white)] p-3">
      <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
        <span className="font-medium text-[var(--text-primary)]">执行时间线</span>
        {total > 0 && (
          <span className="text-[10px] text-[var(--text-muted)]">
            共 {total} 步 · 总耗时 {formatDuration(totalElapsed)}
          </span>
        )}
        <button
          type="button"
          onClick={() => navigator.clipboard?.writeText(traceId)}
          className="rounded border border-[var(--border)] px-1.5 py-0.5 text-[10px] text-[var(--text-muted)] hover:bg-[var(--bg)]"
        >
          复制 trace_id
        </button>
        {!standalone && (
          <Link
            href={`/execution-timeline?trace_id=${encodeURIComponent(traceId)}`}
            target="_blank"
            rel="noopener noreferrer"
            className="rounded border border-[var(--border)] px-1.5 py-0.5 text-[10px] text-[var(--primary)] hover:bg-[var(--primary-light)]"
          >
            在新页查看
          </Link>
        )}
        <label className="ml-auto inline-flex items-center gap-1 text-[10px] text-[var(--text-muted)]">
          <input type="checkbox" checked={showFailedOnly} onChange={(e) => setShowFailedOnly(e.target.checked)} />
          仅看失败步骤
        </label>
      </div>
      {loading && <div className="text-xs text-[var(--text-muted)]">加载中...</div>}
      {error && <div className="text-xs text-red-600">{error}</div>}
      {!loading && !error && (
        <div className="space-y-1">
          {visible.length === 0 ? (
            <div className="text-xs text-[var(--text-muted)]">暂无时间线数据</div>
          ) : (
            visible.map((item, i) => <TimelineStepRow key={`${item.ts}-${i}`} item={item} index={i} />)
          )}
          {firstError && (
            <div className="mt-2 rounded border border-amber-200 bg-amber-50 dark:border-amber-800 dark:bg-amber-950/40 p-2 text-[11px] text-amber-800 dark:text-amber-200">
              错误详情：{firstError.step || firstError.phase || "未知步骤"}
              {firstError.error_code ? ` (${firstError.error_code})` : ""}
              {firstError.message ? ` — ${firstError.message}` : ""}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
