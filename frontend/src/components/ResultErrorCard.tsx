"use client";

/**
 * 对话结果区「数据结构异常」等错误时展示的可读卡片，避免白屏或未捕获异常。
 */

export interface ResultErrorCardProps {
  /** 主提示，如「表格数据结构异常」 */
  title?: string;
  /** 详细说明（可选） */
  detail?: string;
  /** 原始数据摘要，用于调试（可选，会做截断） */
  rawSummary?: string;
  /** 额外 class */
  className?: string;
}

const MAX_RAW_LENGTH = 200;

export function ResultErrorCard({ title = "结果数据异常", detail, rawSummary, className = "" }: ResultErrorCardProps) {
  const truncated =
    typeof rawSummary === "string" && rawSummary.length > MAX_RAW_LENGTH
      ? rawSummary.slice(0, MAX_RAW_LENGTH) + "…"
      : rawSummary;

  return (
    <div
      role="alert"
      className={`rounded-lg border border-amber-300 dark:border-amber-600 bg-amber-50 dark:bg-amber-950/40 px-3 py-2.5 text-sm ${className}`}
    >
      <div className="font-medium text-amber-800 dark:text-amber-200">{title}</div>
      {detail && <div className="mt-1 text-amber-700 dark:text-amber-300 text-xs">{detail}</div>}
      {truncated && (
        <details className="mt-2">
          <summary className="cursor-pointer text-xs text-amber-600 dark:text-amber-400 hover:underline">原始摘要</summary>
          <pre className="mt-1 text-[10px] text-amber-800 dark:text-amber-300 overflow-x-auto whitespace-pre-wrap break-all font-mono">
            {truncated}
          </pre>
        </details>
      )}
    </div>
  );
}
