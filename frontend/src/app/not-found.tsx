"use client";

import Link from "next/link";

export default function NotFound() {
  return (
    <div className="min-h-screen flex items-center justify-center bg-[var(--bg)] px-4">
      <div className="text-center max-w-md">
        <div className="text-8xl mb-6 select-none">🌌</div>
        <h1 className="text-5xl font-bold text-[var(--text-primary)] mb-3">404</h1>
        <h2 className="text-lg font-medium text-[var(--text-secondary)] mb-2">
          页面未找到
        </h2>
        <p className="text-sm text-[var(--text-muted)] mb-8">
          你访问的页面不存在或已被移除，请检查地址是否正确。
        </p>
        <Link
          href="/"
          className="inline-flex items-center gap-2 px-6 py-2.5 bg-[var(--primary)] text-white text-sm font-medium rounded-xl hover:bg-[var(--primary-dark)] transition-colors shadow-sm"
        >
          ← 返回首页
        </Link>
      </div>
    </div>
  );
}
