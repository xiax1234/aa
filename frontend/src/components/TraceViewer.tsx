"use client";
import { useState, useEffect, useCallback } from "react";
import { getTraceDetail, type TraceDetail, type TraceSpan } from "@/lib/api";

/* ------------------------------------------------------------------ */
/*  耗时颜色                                                           */
/* ------------------------------------------------------------------ */
function durationColor(ms: number): string {
  if (ms < 1000) return "var(--success)";
  if (ms <= 5000) return "var(--warning)";
  return "var(--error)";
}

function fmtDuration(ms: number): string {
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(2)}s`;
}

/* ------------------------------------------------------------------ */
/*  状态 badge                                                         */
/* ------------------------------------------------------------------ */
const STATUS_MAP: Record<string, { label: string; cls: string }> = {
  running:  { label: "运行中", cls: "trace-badge-running" },
  success:  { label: "成功",   cls: "trace-badge-success" },
  done:     { label: "成功",   cls: "trace-badge-success" },
  error:    { label: "失败",   cls: "trace-badge-error" },
  failed:   { label: "失败",   cls: "trace-badge-error" },
};

function StatusBadge({ status }: { status: string }) {
  const cfg = STATUS_MAP[status] || { label: status, cls: "trace-badge-default" };
  return <span className={`trace-badge ${cfg.cls}`}>{cfg.label}</span>;
}

/* ------------------------------------------------------------------ */
/*  JSON 格式化展示                                                     */
/* ------------------------------------------------------------------ */
function JsonBlock({ data }: { data: unknown }) {
  if (data === undefined || data === null) return <span className="text-[var(--text-muted)] text-[11px]">—</span>;
  const text = typeof data === "string" ? data : JSON.stringify(data, null, 2);
  return (
    <pre className="trace-json-block">
      {text}
    </pre>
  );
}

/* ------------------------------------------------------------------ */
/*  单个 Span 节点                                                      */
/* ------------------------------------------------------------------ */
function SpanNode({ span, timelineStart, timelineTotal }: {
  span: TraceSpan;
  timelineStart: number;
  timelineTotal: number;
}) {
  const [open, setOpen] = useState(false);
  const isError = span.status === "error" || span.status === "failed";
  const offsetPct = timelineTotal > 0 ? ((span.start_time - timelineStart) / timelineTotal) * 100 : 0;
  const widthPct = timelineTotal > 0 ? Math.max((span.duration_ms / timelineTotal) * 100, 1.5) : 100;

  return (
    <div className={`trace-span ${isError ? "trace-span-error" : ""}`}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="trace-span-header"
        aria-expanded={open}
      >
        <span className="trace-span-name">{span.agent_name}</span>
        <StatusBadge status={span.status} />
        <span
          className="trace-span-duration"
          style={{ color: durationColor(span.duration_ms) }}
        >
          {fmtDuration(span.duration_ms)}
        </span>
        <span className="trace-span-chevron">{open ? "▲" : "▼"}</span>
      </button>

      {/* 时间线条 */}
      <div className="trace-bar-track">
        <div
          className="trace-bar-fill"
          style={{
            left: `${offsetPct}%`,
            width: `${widthPct}%`,
            background: isError ? "var(--error)" : durationColor(span.duration_ms),
          }}
        />
      </div>

      {/* 摘要行 */}
      {(span.input_summary || span.output_summary) && (
        <div className="trace-span-summaries">
          {span.input_summary && (
            <span className="trace-summary-tag">入: {span.input_summary}</span>
          )}
          {span.output_summary && (
            <span className="trace-summary-tag">出: {span.output_summary}</span>
          )}
        </div>
      )}

      {/* 展开详情 */}
      <div className={`trace-span-detail ${open ? "trace-span-detail-open" : ""}`}>
        {isError && span.error && (
          <div className="trace-error-box">
            <span className="trace-error-label">错误信息</span>
            <p className="trace-error-text">{span.error}</p>
          </div>
        )}
        {span.input !== undefined && (
          <div>
            <span className="trace-detail-label">输入</span>
            <JsonBlock data={span.input} />
          </div>
        )}
        {span.output !== undefined && (
          <div>
            <span className="trace-detail-label">输出</span>
            <JsonBlock data={span.output} />
          </div>
        )}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/*  并行分组渲染                                                        */
/* ------------------------------------------------------------------ */
function groupByParallel(spans: TraceSpan[]): TraceSpan[][] {
  if (spans.length === 0) return [];
  const sorted = [...spans].sort((a, b) => a.start_time - b.start_time);
  const groups: TraceSpan[][] = [];
  let currentGroup: TraceSpan[] = [sorted[0]];
  let currentEnd = sorted[0].start_time + sorted[0].duration_ms;

  for (let i = 1; i < sorted.length; i++) {
    const s = sorted[i];
    // 如果 start_time 在上一个 span 结束之前，视为并行
    if (s.start_time < currentEnd) {
      currentGroup.push(s);
      currentEnd = Math.max(currentEnd, s.start_time + s.duration_ms);
    } else {
      groups.push(currentGroup);
      currentGroup = [s];
      currentEnd = s.start_time + s.duration_ms;
    }
  }
  groups.push(currentGroup);
  return groups;
}

/* ------------------------------------------------------------------ */
/*  主组件                                                              */
/* ------------------------------------------------------------------ */
export interface TraceViewerProps {
  /** 直接传入 trace 数据（独立页面使用） */
  traceData?: TraceDetail;
  /** 通过 traceId 远程加载 */
  traceId?: string;
}

export default function TraceViewer({ traceData, traceId }: TraceViewerProps) {
  const [data, setData] = useState<TraceDetail | null>(traceData ?? null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (id: string) => {
    setLoading(true);
    setError(null);
    try {
      const detail = await getTraceDetail(id);
      setData(detail);
    } catch (e: any) {
      setError(e?.message || "加载 trace 失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (traceData) {
      setData(traceData);
      return;
    }
    if (traceId) {
      load(traceId);
    }
  }, [traceId, traceData, load]);

  if (loading) {
    return (
      <div className="trace-viewer">
        <div className="trace-loading">
          <div className="trace-loading-dot" />
          <div className="trace-loading-dot" />
          <div className="trace-loading-dot" />
          <span>加载追踪数据...</span>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="trace-viewer">
        <div className="trace-error-banner">{error}</div>
      </div>
    );
  }

  if (!data || !data.spans || data.spans.length === 0) {
    return (
      <div className="trace-viewer">
        <div className="trace-empty">暂无追踪数据</div>
      </div>
    );
  }

  const timelineStart = Math.min(...data.spans.map((s) => s.start_time));
  const timelineEnd = Math.max(...data.spans.map((s) => s.start_time + s.duration_ms));
  const timelineTotal = timelineEnd - timelineStart || 1;
  const groups = groupByParallel(data.spans);

  return (
    <div className="trace-viewer">
      {/* 头部摘要 */}
      <div className="trace-header">
        <span className="trace-header-title">Agent 执行追踪</span>
        <span className="trace-header-meta">
          {data.spans.length} 个节点 · 总耗时 {fmtDuration(timelineTotal)}
        </span>
      </div>

      {/* 时间线 */}
      <div className="trace-timeline">
        {groups.map((group, gi) => (
          <div key={gi} className={group.length > 1 ? "trace-parallel-group" : ""}>
            {group.length > 1 && (
              <div className="trace-parallel-label">并行 ×{group.length}</div>
            )}
            <div className={group.length > 1 ? "trace-parallel-lanes" : ""}>
              {group.map((span) => (
                <SpanNode
                  key={span.span_id}
                  span={span}
                  timelineStart={timelineStart}
                  timelineTotal={timelineTotal}
                />
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
