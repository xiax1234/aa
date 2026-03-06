"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { getFeedbackStats, listFeedback } from "@/lib/api";
import { IconLoader, IconChevronLeft, IconFeedback } from "@/components/icons";

export default function FeedbackPage() {
  const [loading, setLoading] = useState(true);
  const [feedbackStats, setFeedbackStats] = useState<{ total: number; positive: number; negative: number } | null>(null);
  const [negativeFeedbacks, setNegativeFeedbacks] = useState<
    Array<{ id: string; session_id: string; comment?: string; created_at?: string; doc_updated?: boolean }>
  >([]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [stats, negatives] = await Promise.all([
        getFeedbackStats().catch(() => ({ total: 0, positive: 0, negative: 0 })),
        listFeedback({ rating: -1, limit: 50 }).catch(() => ({ feedbacks: [] })),
      ]);
      setFeedbackStats(stats);
      setNegativeFeedbacks(negatives.feedbacks || []);
    } catch {
      setFeedbackStats(null);
      setNegativeFeedbacks([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    const onFocus = () => load();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [load]);

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
        <div className="mb-8 flex items-center gap-3">
          <Link
            href="/config"
            className="inline-flex items-center gap-1.5 text-sm text-[var(--text-muted)] hover:text-[var(--primary)] transition-colors"
          >
            <IconChevronLeft className="w-4 h-4" />
            返回能力接入
          </Link>
        </div>

        <div className="mb-8">
          <div className="flex items-center gap-3 mb-2">
            <div className="w-10 h-10 rounded-xl bg-[var(--primary-light)] dark:bg-blue-900/30 flex items-center justify-center">
              <IconFeedback className="w-5 h-5 text-[var(--primary)]" />
            </div>
            <div>
              <h1 className="text-2xl font-bold text-[var(--text-primary)]">对话反馈</h1>
              <p className="text-sm text-[var(--text-muted)] mt-0.5">质量统计与差评管理</p>
            </div>
          </div>
        </div>

        <section className="mb-10">
          <h2 className="text-sm font-semibold text-[var(--text-muted)] uppercase tracking-wide mb-4">质量统计</h2>
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg)] p-4">
            {loading || !feedbackStats ? (
              <div className="text-sm text-[var(--text-muted)] flex items-center gap-2">
                <IconLoader className="w-4 h-4 animate-spin" /> 加载反馈统计...
              </div>
            ) : (
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <div className="rounded-lg border border-[var(--border)] p-3">
                  <div className="text-xs text-[var(--text-muted)]">总反馈</div>
                  <div className="text-lg font-semibold text-[var(--text-primary)]">{feedbackStats.total}</div>
                </div>
                <div className="rounded-lg border border-[var(--border)] p-3">
                  <div className="text-xs text-[var(--text-muted)]">好评</div>
                  <div className="text-lg font-semibold text-emerald-600">{feedbackStats.positive}</div>
                </div>
                <div className="rounded-lg border border-[var(--border)] p-3">
                  <div className="text-xs text-[var(--text-muted)]">差评</div>
                  <div className="text-lg font-semibold text-rose-600">{feedbackStats.negative}</div>
                </div>
                <div className="rounded-lg border border-[var(--border)] p-3">
                  <div className="text-xs text-[var(--text-muted)]">好评率</div>
                  <div className="text-lg font-semibold text-[var(--text-primary)]">
                    {feedbackStats.total > 0 ? `${Math.round((feedbackStats.positive / feedbackStats.total) * 100)}%` : "-"}
                  </div>
                </div>
              </div>
            )}
          </div>
        </section>

        <section>
          <h2 className="text-sm font-semibold text-[var(--text-muted)] uppercase tracking-wide mb-4">最近差评</h2>
          {negativeFeedbacks.length === 0 && !loading ? (
            <div className="rounded-xl border border-[var(--border)] bg-[var(--bg)] p-8 text-center text-sm text-[var(--text-muted)]">
              暂无差评
            </div>
          ) : (
            <div className="space-y-4">
              {(() => {
                const notUpdated = negativeFeedbacks.filter((fb) => !fb.doc_updated);
                const updated = negativeFeedbacks.filter((fb) => !!fb.doc_updated);
                return (
                  <>
                    {notUpdated.length > 0 && (
                      <div>
                        <p className="text-xs text-rose-600/80 mb-2 font-medium">未更新文档（{notUpdated.length}）</p>
                        <div className="space-y-2">
                          {notUpdated.map((fb) => (
                            <Link
                              key={fb.id}
                              href={`/feedback/${encodeURIComponent(fb.session_id)}`}
                              className="block rounded-xl border border-[var(--border)] bg-[var(--bg-white)] dark:bg-gray-800/50 px-4 py-3 hover:border-[var(--primary)]/40 hover:shadow-md transition-all"
                            >
                              <div className="text-xs text-[var(--text-muted)] font-mono">会话：{fb.session_id}</div>
                              <div className="text-sm text-[var(--text-primary)] mt-1 line-clamp-2">
                                {(fb.comment || "").trim() || "（未填写原因）"}
                              </div>
                            </Link>
                          ))}
                        </div>
                      </div>
                    )}
                    {updated.length > 0 && (
                      <div>
                        <p className="text-xs text-emerald-600/80 mb-2 font-medium">已更新文档（{updated.length}）</p>
                        <div className="space-y-2">
                          {updated.map((fb) => (
                            <Link
                              key={fb.id}
                              href={`/feedback/${encodeURIComponent(fb.session_id)}`}
                              className="block rounded-xl border border-[var(--border)] bg-[var(--bg-white)] dark:bg-gray-800/50 px-4 py-3 hover:border-[var(--primary)]/40 hover:shadow-md transition-all"
                            >
                              <div className="text-xs text-[var(--text-muted)] font-mono">会话：{fb.session_id}</div>
                              <div className="text-sm text-[var(--text-primary)] mt-1 line-clamp-2">
                                {(fb.comment || "").trim() || "（未填写原因）"}
                              </div>
                            </Link>
                          ))}
                        </div>
                      </div>
                    )}
                  </>
                );
              })()}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
