"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  getFeedbackStats,
  getAgentMainRules,
  getSystemCapabilities,
  getSavedUser,
  listFeedback,
  listSkills,
  listAgentInstances,
} from "@/lib/api";
import { IconRobot, IconDatabase, IconBook, IconPlug, IconGlobe, IconSettings, IconLoader, IconFileSpreadsheet, IconDashboard, IconPaperclip, IconActivity } from "@/components/icons";

const CAPABILITY_KEYS = [
  { key: "datasources", href: "/datasources", icon: IconDatabase, label: "数据源", desc: "MySQL、PostgreSQL、SQLite 等数据库连接" },
  { key: "excel", href: "/datasources?focus=excel", icon: IconFileSpreadsheet, label: "Excel 数据表", desc: "上传 Excel，自动生成可精准查询/分析的数据源" },
  { key: "mcp", href: "/mcp", icon: IconPlug, label: "MCP 服务", desc: "Model Context Protocol 工具服务" },
  { key: "knowledge", href: "/knowledge", icon: IconBook, label: "知识库", desc: "向量库与文档检索" },
  { key: "browser", href: "/browser-systems", icon: IconGlobe, label: "老系统", desc: "浏览器登录与抓取的内部系统" },
  { key: "apaas", href: "/apaas-systems", icon: IconSettings, label: "aPaaS 系统", desc: "得帆云等低代码平台对接" },
  { key: "skills_center", href: "/skills", icon: IconDashboard, label: "Skills 中台", desc: "统一管理可复用技能词条、风险和引用关系（管理员）" },
  { key: "apaas_bindings", href: "/admin/apaas-bindings", icon: IconPaperclip, label: "aPaaS 绑定", desc: "Mars 用户与 aPaaS 用户映射管理（管理员）" },
  { key: "agent_main", href: "/agent-main", icon: IconRobot, label: "Agent-Main", desc: "编排规则与确定性路由配置" },
  { key: "dependency_health", href: "/config/dependency-health", icon: IconActivity, label: "依赖与测试", desc: "MCP、大模型、aPaaS、数据源连通性与鉴权一键检查及建议修复" },
] as const;

export default function ConfigCenterPage() {
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [feedbackStats, setFeedbackStats] = useState<{ total: number; positive: number; negative: number } | null>(null);
  const [negativeFeedbacks, setNegativeFeedbacks] = useState<Array<{ id: string; session_id: string; comment?: string; created_at?: string; doc_updated?: boolean }>>([]);
  const isAdmin = getSavedUser()?.role === "admin";

  const loadCounts = useCallback(async () => {
    setLoading(true);
    try {
      const [caps, rulesCount, agents, skillsCount] = await Promise.all([
        getSystemCapabilities().catch(() => ({
          datasources: [],
          mcp_services: [],
          browser_systems: [],
          openclaw_systems: [],
          apaas_systems: [],
          knowledge_bases: [],
        })),
        getAgentMainRules().then((r) => r.rules?.length ?? 0).catch(() => 0),
        listAgentInstances("my").then((r) => r.instances?.length ?? 0).catch(() => 0),
        isAdmin ? listSkills().then((r) => r.count ?? (r.items || []).length).catch(() => 0) : Promise.resolve(0),
      ]);
      setCounts({
        datasources: caps.datasources?.length ?? 0,
        excel: (caps.datasources || []).filter((d: { excel_imported?: boolean }) => !!d?.excel_imported).length,
        mcp: caps.mcp_services?.length ?? 0,
        knowledge: caps.knowledge_bases?.length ?? 0,
        browser: caps.browser_systems?.length ?? 0,
        apaas: caps.apaas_systems?.length ?? 0,
        skills_center: skillsCount,
        apaas_bindings: 0,
        agent_main: rulesCount,
        agents,
      });
      const stats = await getFeedbackStats().catch(() => ({ total: 0, positive: 0, negative: 0 }));
      setFeedbackStats(stats);
      if (isAdmin) {
        const negatives = await listFeedback({ rating: -1, limit: 50 }).catch(() => ({ feedbacks: [] as Array<{ id: string; session_id: string; comment?: string; created_at?: string; doc_updated?: boolean }> }));
        setNegativeFeedbacks(negatives.feedbacks || []);
      }
    } catch {
      setCounts({});
      setFeedbackStats(null);
      setNegativeFeedbacks([]);
    } finally {
      setLoading(false);
    }
  }, [isAdmin]);

  useEffect(() => {
    loadCounts();
  }, [loadCounts]);

  useEffect(() => {
    const onFocus = () => { loadCounts(); };
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [loadCounts]);

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
        <div className="mb-8">
          <h1 className="text-2xl font-bold text-[var(--text-primary)]">能力接入</h1>
          <p className="mt-1 text-sm text-[var(--text-muted)]">
            统一接入数据源、MCP、知识库、老系统、aPaaS 等基础能力，供智能体在智能体中心绑定使用。
          </p>
        </div>

        <section className="mb-10">
          <h2 className="text-sm font-semibold text-[var(--text-muted)] uppercase tracking-wide mb-4">已接入能力</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            {CAPABILITY_KEYS.filter((item) => isAdmin || (item.key !== "apaas_bindings" && item.key !== "skills_center" && item.key !== "dependency_health")).map((item) => {
              const count = loading ? null : (counts[item.key] ?? 0);
              return (
                <Link
                  key={item.key}
                  href={item.href}
                  className="flex items-start gap-4 p-4 rounded-xl border border-[var(--border)] bg-[var(--bg)] hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors"
                >
                  <div className="w-10 h-10 rounded-lg bg-[var(--primary-light)] dark:bg-blue-900/30 flex items-center justify-center flex-shrink-0">
                    <item.icon className="w-5 h-5 text-[var(--primary)]" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-[var(--text-primary)]">{item.label}</span>
                      {loading ? (
                        <IconLoader className="w-3.5 h-3.5 text-[var(--text-muted)] animate-spin" />
                      ) : item.key === "dependency_health" ? (
                        <span className="text-xs text-[var(--text-muted)]">测试台</span>
                      ) : (
                        <span className="text-xs text-[var(--text-muted)]">共 {count} 项</span>
                      )}
                    </div>
                    <div className="text-xs text-[var(--text-muted)] mt-0.5">{item.desc}</div>
                  </div>
                </Link>
              );
            })}
          </div>
        </section>

        <section id="feedback-stats" className="mb-10 scroll-mt-4">
          <h2 className="text-sm font-semibold text-[var(--text-muted)] uppercase tracking-wide mb-4">对话反馈（质量统计）</h2>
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
            {isAdmin && negativeFeedbacks.length > 0 && (
              <div className="mt-4 space-y-4">
                <p className="text-xs text-[var(--text-muted)] font-medium">最近差评（管理员）</p>
                {(() => {
                  const notUpdated = negativeFeedbacks.filter((fb) => !fb.doc_updated);
                  const updated = negativeFeedbacks.filter((fb) => !!fb.doc_updated);
                  return (
                    <>
                      {notUpdated.length > 0 && (
                        <div>
                          <p className="text-xs text-rose-600/80 mb-2">未更新文档（{notUpdated.length}）</p>
                          <div className="space-y-2">
                            {notUpdated.map((fb) => (
                              <Link key={fb.id} href={`/feedback/${encodeURIComponent(fb.session_id)}`} className="block rounded-xl border border-[var(--border)] bg-[var(--bg-white)] dark:bg-gray-800/50 px-4 py-3 hover:border-[var(--primary)]/40 hover:shadow-md transition-all">
                                <div className="text-xs text-[var(--text-muted)] font-mono">会话：{fb.session_id}</div>
                                <div className="text-sm text-[var(--text-primary)] mt-1 line-clamp-2">{(fb.comment || "").trim() || "（未填写原因）"}</div>
                              </Link>
                            ))}
                          </div>
                        </div>
                      )}
                      {updated.length > 0 && (
                        <div>
                          <p className="text-xs text-emerald-600/80 mb-2">已更新文档（{updated.length}）</p>
                          <div className="space-y-2">
                            {updated.map((fb) => (
                              <Link key={fb.id} href={`/feedback/${encodeURIComponent(fb.session_id)}`} className="block rounded-xl border border-[var(--border)] bg-[var(--bg-white)] dark:bg-gray-800/50 px-4 py-3 hover:border-[var(--primary)]/40 hover:shadow-md transition-all">
                                <div className="text-xs text-[var(--text-muted)] font-mono">会话：{fb.session_id}</div>
                                <div className="text-sm text-[var(--text-primary)] mt-1 line-clamp-2">{(fb.comment || "").trim() || "（未填写原因）"}</div>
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
          </div>
        </section>

        <section>
          <h2 className="text-sm font-semibold text-[var(--text-muted)] uppercase tracking-wide mb-4">智能体</h2>
          <Link
            href="/my-agents"
            className="flex items-start gap-4 p-4 rounded-xl border border-[var(--border)] bg-[var(--bg)] hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors"
          >
            <div className="w-10 h-10 rounded-lg bg-[var(--primary-light)] dark:bg-blue-900/30 flex items-center justify-center flex-shrink-0">
              <IconRobot className="w-5 h-5 text-[var(--primary)]" />
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <span className="font-medium text-[var(--text-primary)]">智能体中心</span>
                {loading ? (
                  <IconLoader className="w-3.5 h-3.5 text-[var(--text-muted)] animate-spin" />
                ) : (
                  <span className="text-xs text-[var(--text-muted)]">共 {counts.agents ?? 0} 个</span>
                )}
              </div>
              <div className="text-xs text-[var(--text-muted)] mt-0.5">
                创建并管理智能体；开启「供 Main 使用」且实例为「已启用」时，可被 Agent-Main 在多智能体对话中调用，也可从实例进入单实例对话。
              </div>
            </div>
          </Link>
        </section>
      </div>
    </div>
  );
}
