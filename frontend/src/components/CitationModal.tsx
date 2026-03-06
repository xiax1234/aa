"use client";

import React, { useEffect } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { IconClose } from "@/components/icons";
import type { CitationItem } from "@/lib/citations";

type Props = {
  citation: CitationItem | null;
  onClose: () => void;
};

/** 文档引用弹窗：以 HTML 格式在页面内展示文档内容 */
export default function CitationModal({ citation, onClose }: Props) {
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onClose]);

  if (!citation) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-labelledby="citation-modal-title"
    >
      <div
        className="relative mx-4 flex max-h-[85vh] w-full max-w-2xl flex-col rounded-xl border border-[var(--border)] bg-[var(--bg-white)] shadow-xl dark:bg-[var(--bg)]"
        onClick={(e) => e.stopPropagation()}
      >
        {/* 标题栏 */}
        <div className="flex shrink-0 items-center justify-between border-b border-[var(--border)] px-4 py-3">
          <h2 id="citation-modal-title" className="text-sm font-semibold text-[var(--text-primary)]">
            {citation.label} · {citation.source}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg)] hover:text-[var(--text-primary)]"
            aria-label="关闭"
          >
            <IconClose className="h-4 w-4" />
          </button>
        </div>
        {/* 内容区：以 HTML/Markdown 格式渲染 */}
        <div className="prose prose-sm dark:prose-invert max-w-none overflow-y-auto flex-1 px-4 py-4 text-[var(--text-primary)] prose-p:my-2 prose-headings:text-[var(--text-primary)]">
          {citation.content ? (
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{citation.content}</ReactMarkdown>
          ) : (
            <p className="text-sm text-[var(--text-muted)]">暂无文档内容预览，可在知识库管理中查看该文档。</p>
          )}
        </div>
      </div>
    </div>
  );
}
