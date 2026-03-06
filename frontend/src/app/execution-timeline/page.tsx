"use client";

import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { Suspense, useMemo } from "react";
import ExecutionTimeline from "@/components/ExecutionTimeline";

function ExecutionTimelineContent() {
  const searchParams = useSearchParams();
  const traceId = useMemo(() => searchParams.get("trace_id")?.trim() ?? "", [searchParams]);

  if (!traceId) {
    return (
      <div className="mx-auto max-w-2xl rounded-lg border border-[var(--border)] bg-[var(--bg-white)] p-6 text-center">
        <h2 className="text-lg font-medium text-[var(--text-primary)]">执行时间线</h2>
        <p className="mt-2 text-sm text-[var(--text-muted)]">
          请从会话消息中点击「在新页查看」打开某次执行的时间线，或在此页 URL 后加上{" "}
          <code className="rounded bg-[var(--bg)] px-1">?trace_id=你的trace_id</code>。
        </p>
        <Link
          href="/chat"
          className="mt-4 inline-block text-sm text-[var(--primary)] hover:underline"
        >
          ← 返回对话
        </Link>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <div className="flex items-center gap-2 text-sm">
        <Link
          href="/chat"
          className="text-[var(--text-muted)] hover:text-[var(--primary)]"
        >
          ← 返回对话
        </Link>
        <span className="text-[var(--text-muted)]">/</span>
        <span className="font-medium text-[var(--text-primary)]">执行时间线</span>
      </div>
      <ExecutionTimeline traceId={traceId} standalone />
    </div>
  );
}

export default function ExecutionTimelinePage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-3xl rounded-lg border border-[var(--border)] bg-[var(--bg-white)] p-6 text-center text-sm text-[var(--text-muted)]">
          加载中...
        </div>
      }
    >
      <ExecutionTimelineContent />
    </Suspense>
  );
}
