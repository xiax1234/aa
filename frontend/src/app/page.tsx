"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  getAgents,
  getFeedbackStats,
  getSystemHealth,
  listSessions,
  listAgentInstances,
  type AgentInfo,
  type SessionInfo,
  type AgentInstance,
} from "@/lib/api";
import { IconRobot, IconChevronRight, IconSettings } from "@/components/icons";
import { SkeletonCard, SkeletonStatCard } from "@/components/Skeleton";

const AGENT_COLORS: Record<string, string> = {
  db_agent: "#3b82f6",
  browser_agent: "#8b5cf6",
  mcp_agent: "#06b6d4",
  rag_agent: "#10b981",
  file_agent: "#f59e0b",
  sandbox_agent: "#ef4444",
  api_agent: "#6366f1",
  data_clean_agent: "#14b8a6",
  report_agent: "#f97316",
  notification_agent: "#ec4899",
  lowcode_builder_agent: "#22c55e",
  image_gen_agent: "#0ea5e9",
  video_gen_agent: "#a855f7",
};

const AGENT_EMOJIS: Record<string, string> = {
  db_agent: "🗄️",
  browser_agent: "🌐",
  mcp_agent: "🔌",
  rag_agent: "📚",
  file_agent: "📄",
  sandbox_agent: "🐍",
  api_agent: "🔗",
  data_clean_agent: "🧹",
  report_agent: "📊",
  notification_agent: "🔔",
  lowcode_builder_agent: "🧩",
  image_gen_agent: "🎨",
  video_gen_agent: "🎬",
};

const MY_INSTANCES_SHOW = 6;

export default function DashboardPage() {
  const [agents, setAgents] = useState<AgentInfo[]>([]);
  const [health, setHealth] = useState<Record<string, boolean>>({});
  const [myInstances, setMyInstances] = useState<AgentInstance[]>([]);
  const [recentSessions, setRecentSessions] = useState<SessionInfo[]>([]);
  const [todaySessionCount, setTodaySessionCount] = useState<number | null>(null);
  const [feedbackRate, setFeedbackRate] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const load = useCallback(() => {
    setLoadError(null);
    setLoading(true);
    Promise.all([getAgents(), getSystemHealth(), listAgentInstances("my")])
      .then(([agentData, healthData, instancesRes]) => {
        setAgents(agentData.agents || []);
        setHealth(healthData.agents || {});
        setMyInstances(instancesRes.instances || []);
      })
      .catch((e: Error) => {
        setAgents([]);
        setHealth({});
        setMyInstances([]);
        setLoadError(e?.message || "加载失败，请检查后端是否已启动");
      })
      .finally(() => setLoading(false));
  }, []);

  const loadDashboardStats = useCallback(() => {
    Promise.all([listSessions(50), getFeedbackStats()])
      .then(([sessionRes, feedbackRes]) => {
        const sessions = sessionRes.sessions || [];
        setRecentSessions(sessions.slice(0, 5));
        const today = new Date();
        const start = new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime();
        const end = start + 24 * 60 * 60 * 1000;
        const count = sessions.filter((s) => {
          const ts = new Date(s.updated_at).getTime();
          return Number.isFinite(ts) && ts >= start && ts < end;
        }).length;
        setTodaySessionCount(count);

        const total = Number(feedbackRes.total || 0);
        const positive = Number(feedbackRes.positive || 0);
        setFeedbackRate(total > 0 ? Math.round((positive / total) * 100) : null);
      })
      .catch(() => {
        setRecentSessions([]);
        setTodaySessionCount(null);
        setFeedbackRate(null);
      });
  }, []);

  useEffect(() => {
    queueMicrotask(load);
  }, [load]);

  useEffect(() => {
    queueMicrotask(loadDashboardStats);
  }, [loadDashboardStats]);

  if (loading) {
    return (
      <div className="h-full overflow-y-auto">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
          {/* Header placeholder */}
          <div className="mb-8">
            <div className="animate-pulse h-7 w-32 rounded bg-gray-200 dark:bg-gray-700" />
            <div className="animate-pulse h-4 w-64 rounded bg-gray-200 dark:bg-gray-700 mt-2" />
          </div>
          {/* Stat cards */}
          <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <SkeletonStatCard />
            <SkeletonStatCard />
            <SkeletonStatCard />
            <SkeletonStatCard />
          </div>
          {/* Agent grid */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
            {Array.from({ length: 8 }).map((_, i) => (
              <SkeletonCard key={i} />
            ))}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
        {/* 加载失败提示 */}
        {loadError && (
          <div className="mb-6 p-4 rounded-xl border border-red-200 dark:border-red-800 bg-red-50 dark:bg-red-900/20 flex items-center justify-between">
            <p className="text-sm text-red-700 dark:text-red-300">{loadError}</p>
            <button onClick={load} className="px-4 py-2 text-sm font-medium text-red-700 dark:text-red-300 border border-red-300 dark:border-red-700 rounded-lg hover:bg-red-100 dark:hover:bg-red-900/30">
              重试
            </button>
          </div>
        )}

        {/* Header */}
        <div className="mb-6">
          <h1 className="text-2xl font-bold text-[var(--text-primary)]">AI 工作台</h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            以「我的智能体实例」为主入口；下方为智能体类型总览，可基于类型创建新实例。
          </p>
        </div>

        {/* 角色与入口说明：类型 vs 实例、两条对话路径 */}
        <div className="mb-6 p-4 rounded-xl border border-[var(--border)] bg-[var(--bg)]">
          <div className="flex items-center gap-2 text-sm font-medium text-[var(--text-primary)] mb-2">
            <IconSettings className="w-4 h-4 text-[var(--primary)]" />
            角色与入口说明
          </div>
          <ul className="text-xs text-[var(--text-muted)] space-y-1 list-disc list-inside">
            <li>
              <strong className="text-[var(--text-secondary)]">类型 vs 实例</strong>：本页下方展示的是平台「智能体类型」；您在{" "}
              <Link href="/my-agents" className="text-[var(--primary)] hover:underline">我的智能体</Link> 中创建的是「实例」。配置/管理在能力接入与智能体中心，对话在使用端。
            </li>
            <li>
              <strong className="text-[var(--text-secondary)]">两条对话路径</strong>：①{" "}
              <Link href="/chat" className="text-[var(--primary)] hover:underline">多智能体对话</Link>（不选实例，由系统自动分派）；② 在「我的智能体」中点击某实例的「对话」进入单实例对话（固定使用该实例）。
            </li>
          </ul>
        </div>

        {/* 我的智能体实例：主入口 */}
        <div className="mb-8 rounded-xl border border-[var(--border)] bg-[var(--bg-white)] p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[var(--text-primary)]">我的智能体实例</h2>
            <Link href="/my-agents" className="text-xs text-[var(--primary)] hover:underline">
              全部 →
            </Link>
          </div>
          {myInstances.length === 0 ? (
            <p className="text-xs text-[var(--text-muted)] py-2">
              暂无实例。请到{" "}
              <Link href="/my-agents/new" className="text-[var(--primary)] hover:underline">我的智能体</Link> 创建，或从下方类型卡片「基于此类型创建」。
            </p>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {myInstances.slice(0, MY_INSTANCES_SHOW).map((inst) => (
                <div
                  key={inst.id}
                  className="rounded-lg border border-[var(--border)] p-3 hover:border-[var(--primary)]/30 transition-colors"
                >
                  <div className="flex items-start justify-between gap-2 mb-2">
                    <span className="font-medium text-sm text-[var(--text-primary)] truncate">{inst.name}</span>
                    <span className="text-[10px] text-[var(--text-muted)] flex-shrink-0">{inst.agent_type?.replace(/_/g, " ") || "—"}</span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <Link
                      href={`/chat?instance_id=${encodeURIComponent(inst.id)}`}
                      className="inline-flex items-center gap-1 px-2 py-1 text-xs font-medium text-white rounded-md bg-[var(--primary)] hover:opacity-90"
                      title="单实例对话：固定使用该实例"
                    >
                      对话
                    </Link>
                    <Link
                      href={`/my-agents/${inst.id}`}
                      className="inline-flex items-center gap-1 px-2 py-1 text-xs font-medium text-[var(--text-secondary)] border border-[var(--border)] rounded-md hover:bg-gray-50 dark:hover:bg-gray-800"
                      title="配置该实例"
                    >
                      配置
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Quick Start：多智能体对话 */}
        <Link
          href="/chat"
          className="mb-8 flex items-center gap-4 p-5 bg-gradient-to-r from-[var(--primary)] to-[#6366f1] rounded-2xl text-white hover:shadow-lg transition-shadow"
          title="多智能体对话：不绑定具体实例，由系统自动分派"
        >
          <div className="w-12 h-12 rounded-xl bg-white/20 flex items-center justify-center">
            <IconRobot className="w-7 h-7" />
          </div>
          <div className="flex-1">
            <div className="font-semibold text-base">多智能体对话</div>
            <div className="text-sm opacity-80 mt-0.5">不选实例，由 Agent-Main 自动分派；要用固定实例请从上方「我的智能体实例」点「对话」</div>
          </div>
          <IconChevronRight className="w-5 h-5 opacity-60" />
        </Link>

        <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-white)] p-4">
            <div className="text-xs text-[var(--text-muted)]">在线智能体数</div>
            <div className="mt-1 text-xl font-semibold text-[var(--text-primary)]">
              {Object.values(health).filter((v) => v !== false).length}
            </div>
          </div>
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-white)] p-4">
            <div className="text-xs text-[var(--text-muted)]">智能体类型总数</div>
            <div className="mt-1 text-xl font-semibold text-[var(--text-primary)]">{agents.length}</div>
          </div>
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-white)] p-4">
            <div className="text-xs text-[var(--text-muted)]">今日对话数</div>
            <div className="mt-1 text-xl font-semibold text-[var(--text-primary)]">
              {todaySessionCount === null ? "—" : todaySessionCount}
            </div>
          </div>
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-white)] p-4">
            <div className="text-xs text-[var(--text-muted)]">好评率</div>
            <div className="mt-1 text-xl font-semibold text-[var(--text-primary)]">
              {feedbackRate === null ? "—" : `${feedbackRate}%`}
            </div>
          </div>
        </div>

        {recentSessions.length > 0 && (
          <div className="mb-8 rounded-xl border border-[var(--border)] bg-[var(--bg-white)] p-4">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-[var(--text-primary)]">最近对话</h2>
              <Link href="/chat" className="text-xs text-[var(--primary)] hover:underline">
                查看全部
              </Link>
            </div>
            <div className="space-y-2">
              {recentSessions.map((s) => (
                <Link
                  key={s.session_id}
                  href={`/chat?session_id=${encodeURIComponent(s.session_id)}`}
                  className="block rounded-lg border border-[var(--border)] px-3 py-2 hover:bg-gray-50 dark:hover:bg-gray-800/50"
                >
                  <div className="truncate text-sm font-medium text-[var(--text-primary)]">{s.title || "新对话"}</div>
                  <div className="mt-0.5 text-xs text-[var(--text-muted)]">
                    {formatTime(s.updated_at)} · {s.message_count} 条消息
                  </div>
                </Link>
              ))}
            </div>
          </div>
        )}

        {/* 智能体类型（平台能力） */}
        <h2 className="text-sm font-semibold text-[var(--text-primary)] mb-3">智能体类型（平台能力）</h2>
        <p className="text-xs text-[var(--text-muted)] mb-4">
          共 {agents.length} 种类型；可基于类型在「我的智能体」中创建实例，或进入多智能体对话由系统自动分派。
        </p>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
          {agents.map((agent) => {
            const color = AGENT_COLORS[agent.name] || "#6366f1";
            const emoji = AGENT_EMOJIS[agent.name] || "🤖";
            const isHealthy = health[agent.name] !== false;

            return (
              <div
                key={agent.name}
                className="group bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-5 hover:shadow-md hover:border-[var(--primary)]/30 transition-all animate-fade-in"
              >
                <div className="flex items-start gap-3 mb-3">
                  <div
                    className="w-10 h-10 rounded-xl flex items-center justify-center text-xl flex-shrink-0"
                    style={{ background: `${color}15` }}
                  >
                    {emoji}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="font-medium text-sm text-[var(--text-primary)] truncate">{agent.name.replace(/_/g, " ").replace(/\b\w/g, c => c.toUpperCase()).replace("Db", "DB").replace("Mcp", "MCP").replace("Rag", "RAG").replace("Api", "API")}</span>
                      <span className={`w-1.5 h-1.5 rounded-full flex-shrink-0 ${isHealthy ? "bg-[var(--success)]" : "bg-[var(--text-muted)]"}`} />
                    </div>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] line-clamp-2 leading-relaxed mb-3">
                  {agent.description}
                </p>
                <div className="flex items-center gap-3 text-[10px] text-[var(--text-muted)] mb-3">
                  <span>执行 {agent.total_executions} 次</span>
                  <span>·</span>
                  <span>成功率 {(agent.success_rate * 100).toFixed(0)}%</span>
                </div>
                <div className="pt-2 border-t border-[var(--border)]">
                  <div className="grid grid-cols-2 gap-2">
                    <Link
                      href={`/my-agents/new?type=${agent.name}`}
                      className="py-1.5 text-center text-xs font-medium text-[var(--primary)] border border-[var(--primary)]/40 rounded-lg hover:bg-[var(--primary-light)] transition-colors"
                      title="创建该类型的专属智能体实例"
                    >
                      基于此类型创建
                    </Link>
                    <Link
                      href={`/my-agents?type=${agent.name}`}
                      className="py-1.5 text-center text-xs font-medium text-[var(--text-secondary)] border border-[var(--border)] rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
                      title="查看你已创建的该类型智能体实例"
                    >
                      查看该类型实例
                    </Link>
                  </div>
                  <Link
                    href="/chat"
                    className="mt-2 block w-full py-1.5 text-center text-xs font-medium text-white rounded-lg transition-colors"
                    style={{ background: color }}
                    title="多智能体对话：不绑定实例，系统自动分派"
                  >
                    多智能体对话
                  </Link>
                  <p className="mt-1 text-[10px] text-[var(--text-muted)] text-center">不绑定实例 · 系统自动分派；单实例对话请到「我的智能体」点实例进入</p>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function formatTime(isoStr: string): string {
  try {
    const date = new Date(isoStr);
    const now = new Date();
    const diff = now.getTime() - date.getTime();
    const mins = Math.floor(diff / 60000);
    if (mins < 1) return "刚刚";
    if (mins < 60) return `${mins} 分钟前`;
    const hours = Math.floor(mins / 60);
    if (hours < 24) return `${hours} 小时前`;
    const days = Math.floor(hours / 24);
    if (days < 7) return `${days} 天前`;
    return date.toLocaleDateString("zh-CN", { month: "short", day: "numeric" });
  } catch {
    return "";
  }
}
