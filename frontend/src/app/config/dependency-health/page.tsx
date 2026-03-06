"use client";

import { useState, useCallback } from "react";
import Link from "next/link";
import {
  runDependencyHealthCheck,
  type DependencyHealthResponse,
  type DependencyHealthItem,
} from "@/lib/api";
import { IconActivity, IconLoader, IconChevronLeft } from "@/components/icons";

const CATEGORY_LABELS: Record<string, string> = {
  llm: "大模型",
  mcp: "MCP 服务",
  apaas: "aPaaS 系统",
  db: "数据源",
};

function ItemRow({ item, showName }: { item: DependencyHealthItem; showName?: boolean }) {
  const name = (item.detail as Record<string, unknown> | undefined)?.name as string | undefined;
  return (
    <div
      className={`rounded-lg border p-3 ${
        item.ok
          ? "border-emerald-200 bg-emerald-50/50 dark:border-emerald-800 dark:bg-emerald-900/20"
          : "border-rose-200 bg-rose-50/50 dark:border-rose-800 dark:bg-rose-900/20"
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="font-medium text-[var(--text-primary)]">
            {showName && name ? `${item.id}（${name}）` : item.id}
          </div>
          <div className={`mt-0.5 text-sm ${item.ok ? "text-[var(--text-muted)]" : "text-rose-700 dark:text-rose-400"}`}>
            {item.message}
          </div>
          {!item.ok && item.fix_suggestion && (
            <div className="mt-2 rounded border border-amber-200 bg-amber-50/80 p-2 text-xs text-amber-800 dark:border-amber-700 dark:bg-amber-900/30 dark:text-amber-200">
              <span className="font-medium">建议修复：</span> {item.fix_suggestion}
            </div>
          )}
        </div>
        <span
          className={`shrink-0 rounded px-2 py-0.5 text-xs font-medium ${
            item.ok
              ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300"
              : "bg-rose-100 text-rose-800 dark:bg-rose-900/50 dark:text-rose-300"
          }`}
        >
          {item.ok ? "正常" : "异常"}
        </span>
      </div>
    </div>
  );
}

export default function DependencyHealthPage() {
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<DependencyHealthResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const runCheck = useCallback(async () => {
    setRunning(true);
    setError(null);
    setResult(null);
    try {
      const data = await runDependencyHealthCheck();
      setResult(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "检查请求失败");
    } finally {
      setRunning(false);
    }
  }, []);

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-3xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
        <div className="mb-6 flex items-center gap-3">
          <Link
            href="/config"
            className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--border)] hover:text-[var(--text-primary)]"
            aria-label="返回能力接入"
          >
            <IconChevronLeft className="w-5 h-5" />
          </Link>
          <div className="flex-1">
            <h1 className="text-2xl font-bold text-[var(--text-primary)]">依赖与测试</h1>
            <p className="mt-0.5 text-sm text-[var(--text-muted)]">
              一键检查 MCP、大模型、aPaaS、数据源的连通性与鉴权，并查看建议修复。
            </p>
          </div>
        </div>

        <div className="mb-6">
          <button
            type="button"
            onClick={runCheck}
            disabled={running}
            className="inline-flex items-center gap-2 rounded-lg bg-[var(--primary)] px-4 py-2.5 text-sm font-medium text-white hover:opacity-90 disabled:opacity-60"
          >
            {running ? (
              <>
                <IconLoader className="w-4 h-4 animate-spin" />
                检查中…
              </>
            ) : (
              <>
                <IconActivity className="w-4 h-4" />
                一键检查
              </>
            )}
          </button>
        </div>

        {error && (
          <div className="mb-6 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800 dark:border-rose-800 dark:bg-rose-900/30 dark:text-rose-200">
            {error}
          </div>
        )}

        {result && (
          <div className="space-y-8">
            <div className="rounded-xl border border-[var(--border)] bg-[var(--bg)] p-4">
              <h2 className="text-sm font-semibold text-[var(--text-muted)] uppercase tracking-wide mb-2">汇总</h2>
              <div className="flex gap-4">
                <span className="text-[var(--text-primary)]">
                  正常 <strong>{result.summary.ok_count}</strong> 项
                </span>
                <span className="text-rose-600 dark:text-rose-400">
                  异常 <strong>{result.summary.fail_count}</strong> 项
                </span>
              </div>
            </div>

            {(["llm", "mcp", "apaas", "db"] as const).map((key) => {
              const items = result.results[key];
              if (!items || items.length === 0) return null;
              const label = CATEGORY_LABELS[key] || key;
              return (
                <section key={key}>
                  <h2 className="text-sm font-semibold text-[var(--text-muted)] uppercase tracking-wide mb-3">
                    {label}
                  </h2>
                  <div className="space-y-2">
                    {items.map((item) => (
                      <ItemRow key={item.id} item={item} showName={key !== "llm" && key !== "db"} />
                    ))}
                  </div>
                </section>
              );
            })}
          </div>
        )}

        {!result && !running && !error && (
          <p className="text-sm text-[var(--text-muted)]">点击「一键检查」开始检测各依赖的连通性与鉴权状态。</p>
        )}
      </div>
    </div>
  );
}
