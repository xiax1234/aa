"use client";

const STAGE_LABELS: Record<string, string[]> = {
  planning: ["正在分析意图...", "正在规划执行路径...", "正在选择智能体..."],
  executing: ["正在执行查询...", "智能体执行中...", "正在处理数据..."],
  merging: ["正在整合结果...", "正在生成回复...", "正在质量检查..."],
};

import { useState, useEffect } from "react";

export default function ThinkingIndicator({ stage }: { stage: string }) {
  const labels = STAGE_LABELS[stage] || STAGE_LABELS.executing;
  const [labelIdx, setLabelIdx] = useState(0);

  useEffect(() => {
    setLabelIdx(0);
    const timer = setInterval(() => {
      setLabelIdx((i) => (i + 1) % labels.length);
    }, 2800);
    return () => clearInterval(timer);
  }, [stage, labels.length]);

  return (
    <div className="bg-[var(--bg-white)] border border-[var(--border)] rounded-2xl rounded-tl-md px-4 py-3">
      <div className="flex items-center gap-3">
        {/* 动画脉冲环 */}
        <div className="relative flex items-center justify-center w-6 h-6 flex-shrink-0">
          <div className="absolute inset-0 rounded-full bg-[var(--primary)]/15 animate-ping" style={{ animationDuration: "1.8s" }} />
          <div className="absolute inset-[3px] rounded-full bg-[var(--primary)]/25 animate-pulse" />
          <div className="relative w-2 h-2 rounded-full bg-[var(--primary)]" />
        </div>
        {/* 阶段文字 */}
        <span
          key={`${stage}-${labelIdx}`}
          className="text-xs text-[var(--text-muted)] animate-fade-in"
        >
          {labels[labelIdx]}
        </span>
      </div>
      {/* 进度条 */}
      <div className="mt-2 h-0.5 rounded-full bg-[var(--border)] overflow-hidden">
        <div className="h-full rounded-full bg-[var(--primary)]/60 thinking-progress" />
      </div>
    </div>
  );
}
