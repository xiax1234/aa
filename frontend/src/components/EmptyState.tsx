"use client";

import React from "react";
import Link from "next/link";

// ── 预设场景 ──
export type EmptyPreset = "no-data" | "no-results" | "no-permission" | "network-error";

const PRESETS: Record<EmptyPreset, { icon: string; title: string; description: string }> = {
  "no-data": {
    icon: "📭",
    title: "暂无数据",
    description: "这里还是空的，快来添加第一条数据吧。",
  },
  "no-results": {
    icon: "🔍",
    title: "未找到结果",
    description: "没有匹配的内容，试试调整搜索条件。",
  },
  "no-permission": {
    icon: "🔒",
    title: "暂无权限",
    description: "你没有访问此内容的权限，请联系管理员。",
  },
  "network-error": {
    icon: "🌐",
    title: "网络异常",
    description: "无法连接到服务器，请检查网络后重试。",
  },
};

export interface EmptyStateAction {
  label: string;
  href?: string;
  onClick?: () => void;
  primary?: boolean;
}

interface EmptyStateProps {
  /** 预设场景，会自动填充 icon/title/description */
  preset?: EmptyPreset;
  /** 自定义图标（emoji 或 ReactNode），覆盖 preset */
  icon?: React.ReactNode;
  /** 标题 */
  title?: string;
  /** 描述文字 */
  description?: string;
  /** 操作按钮列表 */
  actions?: EmptyStateAction[];
  /** 额外 className */
  className?: string;
}

export default function EmptyState({
  preset,
  icon,
  title,
  description,
  actions,
  className = "",
}: EmptyStateProps) {
  const base = preset ? PRESETS[preset] : null;
  const finalIcon = icon ?? base?.icon ?? "📭";
  const finalTitle = title ?? base?.title ?? "暂无数据";
  const finalDesc = description ?? base?.description;

  return (
    <div className={`flex flex-col items-center justify-center py-16 px-4 ${className}`}>
      <div className="text-6xl mb-5 select-none">{finalIcon}</div>
      <h3 className="text-base font-semibold text-[var(--text-primary)] mb-1.5">
        {finalTitle}
      </h3>
      {finalDesc && (
        <p className="text-sm text-[var(--text-muted)] mb-6 text-center max-w-sm">
          {finalDesc}
        </p>
      )}
      {actions && actions.length > 0 && (
        <div className="flex items-center gap-3 flex-wrap justify-center">
          {actions.map((action, i) => {
            const cls = action.primary
              ? "px-5 py-2 bg-[var(--primary)] text-white text-sm font-medium rounded-xl hover:bg-[var(--primary-dark)] transition-colors"
              : "px-5 py-2 border border-[var(--border)] text-sm text-[var(--text-secondary)] rounded-xl hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors";

            if (action.href) {
              return (
                <Link key={i} href={action.href} className={cls}>
                  {action.label}
                </Link>
              );
            }
            return (
              <button key={i} type="button" onClick={action.onClick} className={cls}>
                {action.label}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
