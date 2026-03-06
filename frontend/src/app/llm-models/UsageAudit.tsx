"use client";

import { useMemo } from "react";
import { IconLoader } from "@/components/icons";
import { type ModelUsageAuditItem, type SystemModel } from "@/lib/api";

type TimeRange = "1h" | "6h" | "24h" | "7d";

type Props = {
  rows: ModelUsageAuditItem[];
  summary: {
    total_calls: number;
    success_rate: number;
    sensitive_hit_rate: number;
    total_tokens: number;
  } | null;
  loading: boolean;
  models: SystemModel[];
  filterModelId: string;
  filterSensitiveOnly: boolean;
  filterTimeRange: TimeRange;
  page: number;
  pageSize: number;
  onFilterModelIdChange: (v: string) => void;
  onFilterSensitiveOnlyChange: (v: boolean) => void;
  onFilterTimeRangeChange: (v: TimeRange) => void;
  onPageChange: (v: number) => void;
  onRefresh: () => void;
};

function toMs(range: TimeRange): number {
  if (range === "1h") return 60 * 60 * 1000;
  if (range === "6h") return 6 * 60 * 60 * 1000;
  if (range === "24h") return 24 * 60 * 60 * 1000;
  return 7 * 24 * 60 * 60 * 1000;
}

export function UsageAudit(props: Props) {
  const {
    rows,
    summary,
    loading,
    models,
    filterModelId,
    filterSensitiveOnly,
    filterTimeRange,
    page,
    pageSize,
    onFilterModelIdChange,
    onFilterSensitiveOnlyChange,
    onFilterTimeRangeChange,
    onPageChange,
    onRefresh,
  } = props;

  const filteredRows = useMemo(() => {
    const now = Date.now();
    const within = toMs(filterTimeRange);
    return (rows || []).filter((row) => {
      const ts = Date.parse(String(row.created_at || ""));
      if (Number.isNaN(ts)) return false;
      return now - ts <= within;
    });
  }, [rows, filterTimeRange]);

  const totalPages = Math.max(1, Math.ceil(filteredRows.length / pageSize));
  const safePage = Math.min(Math.max(1, page), totalPages);
  const start = (safePage - 1) * pageSize;
  const pageRows = filteredRows.slice(start, start + pageSize);

  return (
    <div className="mt-8 p-4 rounded-xl border border-[var(--border)] bg-[var(--bg-elevated)]">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h3 className="text-sm font-semibold">模型调用记录</h3>
        <div className="flex items-center gap-2 flex-wrap">
          <select
            value={filterTimeRange}
            onChange={(e) => onFilterTimeRangeChange(e.target.value as TimeRange)}
            className="px-2 py-1.5 text-xs border border-[var(--border)] rounded-lg bg-[var(--bg)]"
          >
            <option value="1h">最近 1 小时</option>
            <option value="6h">最近 6 小时</option>
            <option value="24h">最近 24 小时</option>
            <option value="7d">最近 7 天</option>
          </select>
          <select
            value={filterModelId}
            onChange={(e) => onFilterModelIdChange(e.target.value)}
            className="px-2 py-1.5 text-xs border border-[var(--border)] rounded-lg bg-[var(--bg)]"
          >
            <option value="">全部模型</option>
            {models.map((m) => (
              <option key={m.model_id} value={m.model_id}>
                {m.model_name}
              </option>
            ))}
          </select>
          <label className="text-xs flex items-center gap-1">
            <input
              type="checkbox"
              checked={filterSensitiveOnly}
              onChange={(e) => onFilterSensitiveOnlyChange(e.target.checked)}
            />
            仅敏感命中
          </label>
          <button
            type="button"
            onClick={onRefresh}
            className="px-2.5 py-1.5 text-xs border border-[var(--border)] rounded-lg hover:bg-[var(--bg)]"
          >
            刷新
          </button>
        </div>
      </div>

      {summary && (
        <div className="mt-3 grid grid-cols-2 sm:grid-cols-4 gap-2">
          <div className="text-xs rounded-lg border border-[var(--border)] p-2">
            调用数：<span className="font-medium">{summary.total_calls}</span>
          </div>
          <div className="text-xs rounded-lg border border-[var(--border)] p-2">
            成功率：<span className="font-medium">{Math.round((summary.success_rate || 0) * 100)}%</span>
          </div>
          <div className="text-xs rounded-lg border border-[var(--border)] p-2">
            敏感命中率：<span className="font-medium">{Math.round((summary.sensitive_hit_rate || 0) * 100)}%</span>
          </div>
          <div className="text-xs rounded-lg border border-[var(--border)] p-2">
            总 Tokens：<span className="font-medium">{summary.total_tokens}</span>
          </div>
        </div>
      )}

      <div className="mt-3 border border-[var(--border)] rounded-lg overflow-hidden">
        {loading ? (
          <div className="py-8 flex items-center justify-center text-[var(--text-muted)]">
            <IconLoader className="w-4 h-4 animate-spin mr-2" /> 加载中
          </div>
        ) : filteredRows.length === 0 ? (
          <div className="py-8 text-center text-xs text-[var(--text-muted)]">暂无调用记录</div>
        ) : (
          <>
            <div className="hidden md:block overflow-x-auto">
              <table className="min-w-full text-xs">
                <thead className="bg-[var(--bg)]">
                  <tr>
                    <th className="px-2 py-2 text-left">时间</th>
                    <th className="px-2 py-2 text-left">用户</th>
                    <th className="px-2 py-2 text-left">模型</th>
                    <th className="px-2 py-2 text-left">Agent</th>
                    <th className="px-2 py-2 text-left">成功</th>
                    <th className="px-2 py-2 text-left">耗时(ms)</th>
                    <th className="px-2 py-2 text-left">Tokens</th>
                    <th className="px-2 py-2 text-left">敏感</th>
                  </tr>
                </thead>
                <tbody>
                  {pageRows.map((row, idx) => (
                    <tr key={`${row.trace_id || "na"}-${start + idx}`} className="border-t border-[var(--border)]">
                      <td className="px-2 py-2 whitespace-nowrap">{String(row.created_at || "").replace("T", " ").slice(0, 19)}</td>
                      <td className="px-2 py-2">{row.username || "-"}</td>
                      <td className="px-2 py-2">{row.model_id || "-"}</td>
                      <td className="px-2 py-2">{row.agent_name || "-"}</td>
                      <td className="px-2 py-2">{row.success ? "是" : "否"}</td>
                      <td className="px-2 py-2">{row.latency_ms || 0}</td>
                      <td className="px-2 py-2">{row.total_tokens || 0}</td>
                      <td className="px-2 py-2">
                        {row.sensitive_input || row.sensitive_output ? (row.sensitive_types || []).join(", ") || "命中" : "-"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="md:hidden space-y-2 p-2">
              {pageRows.map((row, idx) => (
                <div key={`${row.trace_id || "na"}-mobile-${start + idx}`} className="rounded-lg border border-[var(--border)] p-2 text-xs">
                  <p className="font-medium">{row.model_name || row.model_id}</p>
                  <p className="text-[var(--text-muted)] mt-1">{String(row.created_at || "").replace("T", " ").slice(0, 19)}</p>
                  <p className="mt-1">用户：{row.username || "-"}</p>
                  <p>Agent：{row.agent_name || "-"}</p>
                  <p>耗时：{row.latency_ms || 0}ms / Tokens：{row.total_tokens || 0}</p>
                  <p>状态：{row.success ? "成功" : `失败${row.error_code ? ` (${row.error_code})` : ""}`}</p>
                  <p>敏感：{row.sensitive_input || row.sensitive_output ? (row.sensitive_types || []).join(", ") || "命中" : "无"}</p>
                </div>
              ))}
            </div>
          </>
        )}
      </div>

      {filteredRows.length > 0 && (
        <div className="mt-3 flex items-center justify-between text-xs text-[var(--text-muted)]">
          <p>
            第 {safePage}/{totalPages} 页，共 {filteredRows.length} 条（每页 {pageSize} 条）
          </p>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => onPageChange(Math.max(1, safePage - 1))}
              disabled={safePage <= 1}
              className="px-2 py-1 border border-[var(--border)] rounded disabled:opacity-40"
            >
              上一页
            </button>
            <button
              type="button"
              onClick={() => onPageChange(Math.min(totalPages, safePage + 1))}
              disabled={safePage >= totalPages}
              className="px-2 py-1 border border-[var(--border)] rounded disabled:opacity-40"
            >
              下一页
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

