"use client";

/** 基础脉冲块 */
function Pulse({ className = "" }: { className?: string }) {
  return (
    <div
      className={`animate-pulse rounded bg-gray-200 dark:bg-gray-700 ${className}`}
    />
  );
}

/** 文本行占位 */
export function SkeletonLine({
  width = "w-full",
  height = "h-4",
}: {
  width?: string;
  height?: string;
}) {
  return <Pulse className={`${width} ${height}`} />;
}

/** 卡片占位 — 匹配工作台 agent 卡片 / 知识库卡片 */
export function SkeletonCard() {
  return (
    <div className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-5 space-y-3">
      <div className="flex items-start gap-3">
        <Pulse className="w-10 h-10 rounded-xl flex-shrink-0" />
        <div className="flex-1 space-y-2">
          <Pulse className="h-4 w-2/3" />
          <Pulse className="h-3 w-1/3" />
        </div>
      </div>
      <Pulse className="h-3 w-full" />
      <Pulse className="h-3 w-4/5" />
      <div className="pt-2 border-t border-[var(--border)] space-y-2">
        <Pulse className="h-8 w-full rounded-lg" />
        <Pulse className="h-8 w-full rounded-lg" />
      </div>
    </div>
  );
}

/** 统计数字卡片占位 — 匹配工作台顶部 4 个统计格 */
export function SkeletonStatCard() {
  return (
    <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-white)] p-4 space-y-2">
      <Pulse className="h-3 w-16" />
      <Pulse className="h-6 w-10" />
    </div>
  );
}

/** 表格占位 — 匹配数据源列表 */
export function SkeletonTable({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-3">
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-5"
        >
          <div className="flex items-start gap-4">
            <Pulse className="w-10 h-10 rounded-lg flex-shrink-0" />
            <div className="flex-1 space-y-2">
              <div className="flex items-center gap-2">
                <Pulse className="h-4 w-28" />
                <Pulse className="h-4 w-12 rounded" />
                <Pulse className="h-4 w-14 rounded" />
              </div>
              <Pulse className="h-3 w-3/4" />
              <Pulse className="h-3 w-1/2 font-mono" />
            </div>
            <div className="flex items-center gap-1.5 flex-shrink-0">
              <Pulse className="h-7 w-14 rounded-lg" />
              <Pulse className="h-7 w-14 rounded-lg" />
              <Pulse className="h-7 w-12 rounded-lg" />
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

/** 聊天消息占位 — 匹配 chat 页面会话列表侧栏 */
export function SkeletonChat({ lines = 4 }: { lines?: number }) {
  return (
    <div className="space-y-2 px-2">
      {Array.from({ length: lines }).map((_, i) => (
        <div
          key={i}
          className="flex items-start gap-2.5 px-3 py-2.5 rounded-lg"
        >
          <Pulse className="w-4 h-4 mt-0.5 rounded flex-shrink-0" />
          <div className="flex-1 space-y-1.5">
            <Pulse className="h-4 w-3/4" />
            <div className="flex items-center gap-2">
              <Pulse className="h-3 w-12" />
              <Pulse className="h-3 w-10" />
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

/** 智能体列表项占位 — 匹配 my-agents 页面 */
export function SkeletonAgentItem() {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center p-4 rounded-xl border border-[var(--border)] bg-white dark:bg-gray-800">
      <Pulse className="w-4 h-4 rounded flex-shrink-0" />
      <div className="flex items-start gap-3 min-w-0 flex-1">
        <Pulse className="w-10 h-10 rounded-full flex-shrink-0" />
        <div className="flex-1 space-y-2">
          <div className="flex items-center gap-2">
            <Pulse className="h-4 w-32" />
            <Pulse className="h-4 w-20 rounded" />
          </div>
          <Pulse className="h-3 w-3/5" />
          <div className="flex gap-1.5">
            <Pulse className="h-4 w-14 rounded" />
            <Pulse className="h-4 w-14 rounded" />
          </div>
        </div>
      </div>
      <div className="flex items-center gap-2 flex-shrink-0">
        <Pulse className="h-7 w-20 rounded-lg" />
        <Pulse className="h-7 w-12 rounded-lg" />
        <Pulse className="h-7 w-12 rounded-lg" />
        <Pulse className="h-7 w-12 rounded-lg" />
      </div>
    </div>
  );
}

/** 知识库卡片占位 */
export function SkeletonKnowledgeCard() {
  return (
    <div className="border border-[var(--border)] rounded-lg overflow-hidden">
      <div className="flex items-center gap-3 px-4 py-3 bg-gray-50 dark:bg-gray-700">
        <Pulse className="w-4 h-4 rounded flex-shrink-0" />
        <Pulse className="w-5 h-5 rounded flex-shrink-0" />
        <Pulse className="h-4 w-24" />
        <Pulse className="h-3 w-20 ml-2" />
      </div>
    </div>
  );
}
