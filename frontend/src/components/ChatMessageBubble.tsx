"use client";
import { useState } from "react";
import { IconRobot, IconCopy } from "@/components/icons";
import ExecutionSteps from "@/components/ExecutionSteps";
import ChartContainer from "@/components/Chart";
import MessageContent from "@/components/MessageContent";
import { extractCitationsFromAgentResults } from "@/lib/citations";
import TraceViewer from "@/components/TraceViewer";
import ExecutionTimeline from "@/components/ExecutionTimeline";
import ErrorExplainCard from "@/components/ErrorExplainCard";
import RouteExplanationPanel from "@/components/RouteExplanationPanel";
import { dedupeChartsAgainstContent, stageText } from "@/lib/types";
import type { Message } from "@/lib/types";

export interface ChatMessageBubbleProps {
  msg: Message;
  loading: boolean;
  copiedMsgId: string;
  feedbackByIndex: Record<number, { rating: -1 | 0 | 1; comment?: string }>;
  feedbackSubmitting: string;
  expandedThinkingByMsg: Record<string, boolean>;
  onCopy: (text: string, msgId: string) => void;
  onFeedback: (msg: Message, rating: 1 | -1) => void;
  onToggleThinking: (msgId: string) => void;
  renderCrudConfirmation: (msg: Message) => React.ReactNode;
}

export default function ChatMessageBubble({
  msg,
  loading,
  copiedMsgId,
  feedbackByIndex,
  feedbackSubmitting,
  expandedThinkingByMsg,
  onCopy,
  onFeedback,
  onToggleThinking,
  renderCrudConfirmation,
}: ChatMessageBubbleProps) {
  const [traceOpen, setTraceOpen] = useState(false);
  const [timelineOpen, setTimelineOpen] = useState(false);
  const failedInfo = (() => {
    const rs = (msg.agent_results || {}) as Record<string, unknown>;
    for (const v of Object.values(rs)) {
      if (!v || typeof v !== "object") continue;
      const obj = v as Record<string, unknown>;
      if (obj.success === false || obj.error_code || obj.error) {
        const code = String(obj.error_code || "");
        const text = String(obj.error || obj.summary || "");
        const low = `${code} ${text}`.toLowerCase();
        const source: "mcp" | "apaas" | "db" | "generic" =
          low.includes("mcp") ? "mcp" : low.includes("apaas") ? "apaas" : low.includes("sql") || low.includes("db") ? "db" : "generic";
        return { source, code, text };
      }
    }
    return null;
  })();
  if (msg.role === "thinking") {
    const open = expandedThinkingByMsg[msg.id] === true;
    const preview = (msg.content || "正在分析并调度智能体...").replace(/\s+/g, " ").slice(0, 50);
    return (
      <div key={msg.id} className="flex gap-3 animate-fade-in">
        <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-[var(--primary)] to-[#6366f1] flex items-center justify-center flex-shrink-0">
          <IconRobot className="w-4 h-4 text-white" />
        </div>
        <div className="flex-1 min-w-0 bg-[var(--bg-white)] border border-[var(--border)] rounded-2xl rounded-tl-md px-4 py-3">
          <button
            type="button"
            onClick={() => onToggleThinking(msg.id)}
            className="w-full text-left text-xs text-[var(--text-muted)] hover:text-[var(--text-primary)]"
          >
            🧠 思考过程（点击{open ? "折叠" : "展开"}）：{preview || "处理中..."}
          </button>
          <div className={`overflow-hidden transition-[max-height,opacity] duration-300 ${open ? "max-h-[500px] opacity-100 mt-2" : "max-h-0 opacity-0"}`}>
            <div className="border-l-2 border-[var(--primary)]/45 pl-3 text-xs leading-relaxed whitespace-pre-wrap text-[var(--text-secondary)]">
              {msg.content || "正在分析并调度智能体..."}
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (msg.role === "user") {
    return (
      <div key={msg.id} className="flex justify-end animate-fade-in">
        <div className="max-w-[85%] md:max-w-[75%] space-y-2">
          {Array.isArray(msg.attachments) && msg.attachments.length > 0 && (
            <div className="flex justify-end gap-2 flex-wrap">
              {msg.attachments.map((url, i) => (
                /\.(png|jpe?g|gif|webp)(\?|$)/i.test(url) ? (
                  <img
                    key={i}
                    src={url}
                    alt={`附件 ${i + 1}`}
                    className="max-w-[240px] max-h-[180px] rounded-xl border border-white/20 shadow-sm object-cover cursor-pointer hover:opacity-90 transition-opacity"
                    onClick={() => window.open(url, "_blank")}
                  />
                ) : (
                  <button
                    key={i}
                    onClick={() => window.open(url, "_blank")}
                    className="px-3 py-2 rounded-lg border border-white/30 bg-white/10 text-white text-xs hover:bg-white/20 transition-colors"
                  >
                    附件 {i + 1}
                  </button>
                )
              ))}
            </div>
          )}
          {msg.content && (
            <div className="bg-[var(--primary)] text-white px-4 py-3 rounded-2xl rounded-tr-md text-sm leading-relaxed whitespace-pre-wrap shadow-sm">
              {msg.content}
            </div>
          )}
        </div>
      </div>
    );
  }

  // assistant
  return (
    <div
      key={msg.id}
      className="group flex gap-3 animate-fade-in"
      data-testid={msg.role === "assistant" ? "chat-assistant-message" : undefined}
    >
      <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-[var(--primary)] to-[#6366f1] flex items-center justify-center flex-shrink-0 mt-0.5">
        <IconRobot className="w-4 h-4 text-white" />
      </div>
      <div className="flex-1 min-w-0 space-y-3">
        {msg.route_explanation && typeof msg.route_explanation === "object" && (
          <RouteExplanationPanel explanation={msg.route_explanation as Record<string, unknown>} />
        )}
        {Array.isArray(msg.steps) && msg.steps.length > 0 && (
          <ExecutionSteps steps={msg.steps} />
        )}
        {/* 正在执行中（有步骤但还没有最终回复） */}
        {loading && msg.stage !== "done" && msg.stage !== "error" && (
          <div className="bg-[var(--bg-white)] border border-[var(--border)] rounded-2xl rounded-tl-md px-4 py-3">
            <div className="flex items-center gap-2">
              <div className="flex items-center gap-1">
                <div className="w-1.5 h-1.5 rounded-full bg-[var(--primary)] typing-dot" />
                <div className="w-1.5 h-1.5 rounded-full bg-[var(--primary)] typing-dot" />
                <div className="w-1.5 h-1.5 rounded-full bg-[var(--primary)] typing-dot" />
              </div>
              <span className="text-xs text-[var(--text-muted)]">
                {stageText[(msg.stage || "planning") as NonNullable<Message["stage"]>]}
              </span>
            </div>
          </div>
        )}
        {/* 最终回复 */}
        {msg.content && (
          <div className="relative bg-[var(--bg-white)] border border-[var(--border)] rounded-2xl rounded-tl-md px-5 py-4 text-sm leading-relaxed shadow-sm">
            <button
              type="button"
              onClick={() => void onCopy(msg.content, msg.id)}
              className="absolute right-2 top-2 inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--bg-white)] px-2 py-1 text-[10px] text-[var(--text-muted)] opacity-0 transition-opacity hover:bg-[var(--bg)] hover:text-[var(--text-primary)] group-hover:opacity-100"
              title="复制回复"
            >
              <IconCopy className="h-3.5 w-3.5" />
              {copiedMsgId === msg.id ? "已复制" : "复制"}
            </button>
            <MessageContent content={msg.content} citations={extractCitationsFromAgentResults(msg.agent_results)} />
          </div>
        )}
        {renderCrudConfirmation(msg)}
        {failedInfo && (
          <ErrorExplainCard
            source={failedInfo.source}
            errorCode={failedInfo.code}
            message={failedInfo.text}
            traceId={msg.trace_id}
          />
        )}
        {Array.isArray(msg.actions) && msg.actions.length > 0 && (
          <div className="flex items-center gap-2 flex-wrap">
            {msg.actions
              .filter((a) => a.type === "open_url" && !!a.url)
              .map((a, i) => (
                <button
                  key={`${msg.id}-action-${i}-${a.url}`}
                  type="button"
                  onClick={() => window.open(a.url, "_blank")}
                  className="px-3 py-1.5 text-xs rounded-lg border border-[var(--primary)] text-[var(--primary)] hover:bg-[var(--primary-light)]"
                  title={a.title || a.label || "打开链接"}
                >
                  {a.label || a.title || "打开链接"}
                </button>
              ))}
          </div>
        )}
        {(() => {
          const visibleCharts = dedupeChartsAgainstContent(msg.content, msg.charts);
          if (visibleCharts.length === 0) return null;
          return <ChartContainer charts={visibleCharts} />;
        })()}
        {typeof msg.message_index === "number" && (
          <div className="flex items-center gap-2 text-xs text-[var(--text-muted)]">
            <button
              type="button"
              title={feedbackByIndex[msg.message_index]?.rating === 1 ? "已好评（点击可取消）" : "好评"}
              disabled={!!feedbackSubmitting}
              onClick={() => void onFeedback(msg, 1)}
              className={`px-2 py-1 rounded border transition-colors ${
                feedbackByIndex[msg.message_index]?.rating === 1
                  ? "border-emerald-500 bg-emerald-50 text-emerald-600"
                  : "border-[var(--border)] hover:bg-gray-50 dark:hover:bg-gray-700 disabled:opacity-60"
              }`}
            >
              👍
            </button>
            <button
              type="button"
              title={feedbackByIndex[msg.message_index]?.rating === -1 ? "已差评（点击可取消）" : "差评"}
              disabled={!!feedbackSubmitting}
              onClick={() => void onFeedback(msg, -1)}
              className={`px-2 py-1 rounded border transition-colors ${
                feedbackByIndex[msg.message_index]?.rating === -1
                  ? "border-rose-500 bg-rose-50 text-rose-600"
                  : "border-[var(--border)] hover:bg-gray-50 dark:hover:bg-gray-700 disabled:opacity-60"
              }`}
            >
              👎
            </button>
            {feedbackByIndex[msg.message_index]?.rating !== undefined && feedbackByIndex[msg.message_index]?.rating !== 0 && (
              <span className="text-[var(--text-muted)]">已反馈</span>
            )}
          </div>
        )}
        {/* 查看执行详情 — TraceViewer */}
        {msg.trace_id && (
          <div className="space-y-2">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setTimelineOpen((v) => !v)}
                className="trace-toggle-btn"
              >
                <span style={{ fontSize: 10, transition: "transform 0.2s", display: "inline-block", transform: timelineOpen ? "rotate(90deg)" : "rotate(0deg)" }}>▶</span>
                执行时间线
              </button>
              <button
                type="button"
                onClick={() => setTraceOpen((v) => !v)}
                className="trace-toggle-btn"
              >
                <span style={{ fontSize: 10, transition: "transform 0.2s", display: "inline-block", transform: traceOpen ? "rotate(90deg)" : "rotate(0deg)" }}>▶</span>
                查看执行详情
              </button>
            </div>
            <div className={`trace-collapse-wrapper ${timelineOpen ? "trace-collapse-wrapper-open" : ""}`}>
              {timelineOpen && <ExecutionTimeline traceId={msg.trace_id} />}
            </div>
            <div className={`trace-collapse-wrapper ${traceOpen ? "trace-collapse-wrapper-open" : ""}`}>
              {traceOpen && <TraceViewer traceId={msg.trace_id} />}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
