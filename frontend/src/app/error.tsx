"use client";

import { useEffect } from "react";
import Link from "next/link";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("[GlobalError]", error);
  }, [error]);

  const isDev = process.env.NODE_ENV === "development";

  return (
    <div className="min-h-[60vh] flex items-center justify-center bg-[var(--bg)] px-4">
      <div className="text-center max-w-lg">
        <div className="text-7xl mb-6 select-none">⚠️</div>
        <h1 className="text-xl font-bold text-[var(--text-primary)] mb-2">
          页面出了点问题
        </h1>
        <p className="text-sm text-[var(--text-muted)] mb-6">
          {isDev
            ? error.message || "发生了未知错误"
            : "系统遇到了意外错误，请稍后重试。"}
        </p>
        {isDev && error.digest && (
          <p className="text-xs text-[var(--text-muted)] mb-4 font-mono">
            Digest: {error.digest}
          </p>
        )}
        <div className="flex items-center justify-center gap-3">
          <button
            onClick={reset}
            className="px-5 py-2.5 bg-[var(--primary)] text-white text-sm font-medium rounded-xl hover:bg-[var(--primary-dark)] transition-colors"
          >
            重试
          </button>
          <Link
            href="/"
            className="px-5 py-2.5 border border-[var(--border)] text-sm text-[var(--text-secondary)] rounded-xl hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors"
          >
            返回首页
          </Link>
        </div>
      </div>
    </div>
  );
}
