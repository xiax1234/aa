"use client";

import React, { useState, useRef } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { getApiBase } from "@/lib/api";
import { IconCopy } from "@/components/icons";
import { useToast } from "@/components/Toast";
import { downloadCitation, type CitationItem } from "@/lib/citations";

export type { CitationItem };

function normalizeUrl(url: string): string {
  const raw = (url || "").trim();
  if (!raw || raw.startsWith("data:")) return raw;

  const apiBase = getApiBase();
  if (raw.startsWith("/uploads/")) return `${apiBase}${raw}`;
  if (raw.startsWith("uploads/")) return `${apiBase}/${raw}`;
  if (!/^https?:\/\//i.test(raw)) return raw;

  try {
    const target = new URL(raw);
    if (target.hostname !== "localhost" && target.hostname !== "127.0.0.1") return raw;
    const api = new URL(apiBase);
    target.protocol = api.protocol;
    target.host = api.host;
    return target.toString();
  } catch {
    return raw;
  }
}

function CodeBlock({
  className,
  children,
  ...props
}: React.HTMLAttributes<HTMLElement> & { inline?: boolean; children?: React.ReactNode }) {
  const [copied, setCopied] = useState(false);
  const { toast } = useToast();
  const code = String(children || "").replace(/\n$/, "");
  const inline = !className?.includes("language-");

  if (inline) {
    return (
      <code
        className="rounded bg-gray-100 dark:bg-gray-700 px-1 py-0.5 text-[0.9em] text-rose-600 dark:text-rose-300"
        {...props}
      >
        {children}
      </code>
    );
  }

  const lang = (className || "").replace("language-", "").trim() || "text";

  const copyCode = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
      toast("已复制", "success");
    } catch {
      toast("复制失败", "error");
    }
  };

  return (
    <div className="my-2 overflow-hidden rounded-lg border border-slate-700/80 bg-slate-900">
      <div className="flex items-center justify-between border-b border-slate-700/80 bg-slate-800/90 px-3 py-1.5 text-[11px]">
        <span className="font-medium uppercase tracking-wide text-slate-300">{lang}</span>
        <button
          type="button"
          onClick={copyCode}
          className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-slate-300 hover:bg-slate-700/80 hover:text-white"
          title="复制代码"
        >
          <IconCopy className="h-3.5 w-3.5" />
          {copied ? "已复制" : "复制"}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 text-xs leading-relaxed text-slate-100">
        <code className={className} {...props}>
          {code}
        </code>
      </pre>
    </div>
  );
}

function TableWithCopy({ children }: { children: React.ReactNode }) {
  const tableContainerRef = useRef<HTMLDivElement>(null);
  const [copied, setCopied] = useState(false);
  const { toast } = useToast();

  const copyTable = async () => {
    const div = tableContainerRef.current;
    if (!div) return;
    const table = div.querySelector("table");
    if (!table) return;
    const rows = Array.from(table.querySelectorAll("tr"));
    const text = rows
      .map((row) =>
        Array.from(row.querySelectorAll("th, td"))
          .map((c) => (c.textContent || "").trim().replace(/\n/g, " "))
          .join("\t")
      )
      .join("\n");
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
      toast("已复制", "success");
    } catch {
      toast("复制失败", "error");
    }
  };

  return (
    <div className="my-3 overflow-x-auto rounded-lg border border-[var(--border)] relative group/table">
      <button
        type="button"
        onClick={copyTable}
        className="absolute right-2 top-2 z-10 inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--bg-white)] px-2 py-1 text-[10px] text-[var(--text-muted)] opacity-0 transition-opacity hover:bg-[var(--bg)] hover:text-[var(--text-primary)] group-hover/table:opacity-100"
        title="复制表格"
      >
        <IconCopy className="h-3.5 w-3.5" />
        {copied ? "已复制" : "复制"}
      </button>
      <div ref={tableContainerRef}>
        <table className="min-w-full text-xs md:text-sm">{children}</table>
      </div>
    </div>
  );
}

/** 将 [文档N] 转为 Markdown 链接，以便用自定义组件渲染为引用 */
function contentWithCitationLinks(raw: string): string {
  return raw.replace(/\[文档(\d+)\]/g, (_, n) => `[文档${n}](citation:${n})`);
}

export default function MessageContent({ content, citations }: { content: string; citations?: CitationItem[] }) {
  const { toast } = useToast();
  const hasCitations = Array.isArray(citations) && citations.length > 0;
  const displayContent = hasCitations ? contentWithCitationLinks(content) : (content || "");

  const handleCitationClick = (citation: CitationItem) => {
    void downloadCitation(citation, (msg) => toast(msg, "success"), (msg) => toast(msg, "error"));
  };

  return (
    <>
      <div className="prose prose-sm dark:prose-invert max-w-none prose-p:my-2 prose-ul:my-2 prose-ol:my-2 prose-li:my-1 prose-headings:my-2 prose-headings:text-[var(--text-primary)] prose-strong:text-[var(--text-primary)] prose-code:before:content-none prose-code:after:content-none">
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{
            a: ({ href, children }) => {
              const citationMatch = typeof href === "string" && href.startsWith("citation:");
              const num = citationMatch ? parseInt(href!.replace("citation:", ""), 10) : NaN;
              const citation = !isNaN(num) && citations ? citations.find((c) => c.index === num) : null;
              if (citation) {
                return (
                  <button
                    type="button"
                    onClick={() => handleCitationClick(citation)}
                    className="inline-flex items-center gap-0.5 rounded px-1 py-0.5 text-[var(--primary)] underline underline-offset-2 hover:bg-[var(--primary)]/10 cursor-pointer bg-transparent border-none font-inherit"
                    title={`来源：${citation.source}，点击下载原文档`}
                  >
                    {children}
                  </button>
                );
              }
              const url = normalizeUrl(href || "");
              if (!url) {
                return <span className="text-[var(--primary)] underline underline-offset-2 break-all">{children}</span>;
              }
              return (
                <a
                  href={url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-[var(--primary)] underline underline-offset-2 break-all"
                >
                  {children}
                </a>
              );
            },
          img: ({ src, alt }) => {
            const url = normalizeUrl(typeof src === "string" ? src : "");
            return (
              <span className="block space-y-1">
                <img
                  src={url}
                  alt={alt || "image"}
                  className="max-w-full max-h-[420px] rounded-lg border border-[var(--border)] object-contain bg-black/5 cursor-zoom-in"
                  onClick={() => window.open(url, "_blank")}
                />
                {alt ? <span className="block text-xs text-[var(--text-muted)]">{alt}</span> : null}
              </span>
            );
          },
          table: ({ children }) => <TableWithCopy>{children}</TableWithCopy>,
          thead: ({ children }) => <thead className="bg-gray-50 dark:bg-gray-700/50">{children}</thead>,
          th: ({ children }) => (
            <th className="border-b border-[var(--border)] px-3 py-2 text-left font-semibold text-[var(--text-primary)]">
              {children}
            </th>
          ),
          td: ({ children }) => <td className="border-b border-[var(--border)] px-3 py-2 align-top last:border-b-0">{children}</td>,
          tr: ({ children }) => <tr className="odd:bg-white even:bg-gray-50/60 dark:odd:bg-gray-800 dark:even:bg-gray-800/60">{children}</tr>,
          code: CodeBlock,
          h1: ({ children }) => <h1 className="text-lg font-semibold">{children}</h1>,
          h2: ({ children }) => <h2 className="text-base font-semibold">{children}</h2>,
          h3: ({ children }) => <h3 className="text-sm font-semibold">{children}</h3>,
        }}
      >
        {displayContent}
      </ReactMarkdown>
    </div>
      {hasCitations && (
        <div className="mt-4 pt-3 border-t border-[var(--border)]">
          <p className="text-xs font-medium text-[var(--text-muted)] mb-2">引用文档</p>
          <ul className="space-y-1.5 text-xs">
            {citations!.map((c) => (
              <li key={c.index}>
                <button
                  type="button"
                  onClick={() => handleCitationClick(c)}
                  className="inline-flex items-center gap-1.5 text-left text-[var(--primary)] hover:underline underline-offset-2 cursor-pointer bg-transparent border-none p-0 font-inherit w-full"
                  title={`点击下载原文档：${c.source}`}
                >
                  <span className="text-[var(--text-muted)] shrink-0">[{c.label}]</span>
                  <span className="truncate">{c.source}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}
