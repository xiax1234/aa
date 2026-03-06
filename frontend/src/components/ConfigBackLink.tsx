"use client";

import Link from "next/link";

export function ConfigBackLink() {
  return (
    <nav className="mb-4">
      <Link
        href="/config"
        className="inline-flex items-center gap-1.5 text-sm text-[var(--text-muted)] hover:text-[var(--primary)] transition-colors"
      >
        <span aria-hidden>←</span>
        返回能力接入
      </Link>
    </nav>
  );
}
