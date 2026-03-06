"use client";
import { useState } from "react";

export interface ExecStep {
  id: number;
  phase: string;
  title: string;
  detail: string;
  status: string; // running | done | error | warn
  agent: string;
  data: Record<string, unknown>;
  timestamp: number;
}

const PHASE_CONFIG: Record<string, { icon: string; color: string }> = {
  intent: { icon: "🧠", color: "#6366f1" },
  planning: { icon: "📋", color: "#8b5cf6" },
  execute: { icon: "⚡", color: "#3b82f6" },
  merge: { icon: "✨", color: "#10b981" },
};

const ROLE_CONFIG: Record<string, { label: string; color: string; bg: string }> = {
  primary: { label: "主路径", color: "#3b82f6", bg: "#eff6ff" },
  supplement: { label: "辅助", color: "#8b5cf6", bg: "#f5f3ff" },
  fallback: { label: "降级", color: "#f59e0b", bg: "#fffbeb" },
};

export default function ExecutionSteps({ steps }: { steps: ExecStep[] }) {
  const safeSteps = Array.isArray(steps) ? steps : [];
  const defaultExpanded = safeSteps.length <= 3;
  const [expanded, setExpanded] = useState(defaultExpanded);
  const [expandedSql, setExpandedSql] = useState<number | null>(null);
  const [expandedSkills, setExpandedSkills] = useState<Record<number, boolean>>({});
  const [stepExpanded, setStepExpanded] = useState<Record<number, boolean>>({});

  if (!safeSteps.length) return null;

  const hasMultiRole = safeSteps.some((s) => s?.data?.role && s.data.role !== "primary");
  const strategy = safeSteps.find((s) => s?.data?.strategy)?.data?.strategy;
  const completedCount = safeSteps.filter((s) => s?.status === "done" || s?.status === "warn").length;
  const statusText = (() => {
    if (safeSteps.some((s) => s?.status === "running")) return "执行中";
    if (safeSteps.some((s) => s?.status === "error")) return "执行异常";
    return "执行完成";
  })();

  return (
    <div className="overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--bg-white)]">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center gap-2 px-4 py-2.5 text-xs font-medium text-[var(--text-secondary)] transition-colors hover:bg-gray-50 dark:hover:bg-gray-700"
      >
        <span className="text-[10px] transition-transform" style={{ transform: expanded ? "rotate(90deg)" : "rotate(0deg)" }}>▶</span>
        <span>执行过程</span>
        <span className="text-[var(--text-muted)]">（{safeSteps.length} 步）</span>
        <span className="rounded bg-[var(--bg)] px-1.5 py-0.5 text-[10px] text-[var(--text-muted)]">
          ⚡ 执行了 {safeSteps.length} 个步骤
        </span>
        {strategy === "parallel_explore" && (
          <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] text-indigo-600">多路协同</span>
        )}
        <span className="ml-auto text-[10px] text-[var(--text-muted)]">
          {statusText} · {completedCount}/{safeSteps.length}
        </span>
      </button>

      <div className={`overflow-hidden transition-[max-height,opacity] duration-300 ${expanded ? "max-h-[2200px] opacity-100" : "max-h-0 opacity-0"}`}>
        <div className="px-4 pb-3">
          <div className="space-y-0">
            {safeSteps.map((step, i) => {
              const cfg = PHASE_CONFIG[step.phase] || PHASE_CONFIG.execute;
              const isLast = i === safeSteps.length - 1;
              const role = step.data?.role;
              const roleCfg = role ? ROLE_CONFIG[String(role)] : null;
              const isWarn = step.status === "warn";
              const detailsOpen = stepExpanded[step.id] ?? false;
              const matchedSkill =
                (typeof step.data?.matched_skill === "string" ? step.data.matched_skill : "") ||
                (step.data?.metadata && typeof (step.data.metadata as Record<string, unknown>).matched_skill === "string"
                  ? String((step.data.metadata as Record<string, unknown>).matched_skill)
                  : "");
              const crudIntent =
                (typeof step.data?.crud_intent === "string" ? step.data.crud_intent : "") ||
                (step.data?.metadata && typeof (step.data.metadata as Record<string, unknown>).crud_intent === "string"
                  ? String((step.data.metadata as Record<string, unknown>).crud_intent)
                  : "");
              const confidence =
                typeof step.data?.confidence === "string" ? step.data.confidence : "";
              const detailSteps: string[] = Array.isArray(step.data?.steps)
                ? (step.data.steps as unknown[]).map((x) => String(x))
                : [];
              const datasourceText = step.data?.datasource !== undefined ? String(step.data.datasource) : "";
              const llmRouteReason =
                typeof step.data?.llm_route_reason === "string" ? step.data.llm_route_reason : "";
              const sqlText = step.data?.sql !== undefined && step.data?.sql !== null ? String(step.data.sql) : "";
              const hasRouteExplain = typeof step.data?.route_explain === "object" && step.data.route_explain !== null;
              const hasDecisionTrace = typeof step.data?.decision_trace === "object" && step.data.decision_trace !== null;

              return (
                <div key={step.id} className="animate-fade-in flex gap-3">
                  <div className="flex w-6 flex-shrink-0 flex-col items-center">
                    <div
                      className="flex h-6 w-6 flex-shrink-0 items-center justify-center rounded-full text-xs"
                      style={{
                        background: step.status === "error" ? "#fef2f2" : isWarn ? "#fffbeb" : `${cfg.color}15`,
                        color: step.status === "error" ? "#ef4444" : isWarn ? "#f59e0b" : cfg.color,
                        boxShadow: step.status === "running" ? `0 0 0 2px white, 0 0 0 4px ${cfg.color}` : undefined,
                      }}
                    >
                      {step.status === "running" ? (
                        <span className="h-2 w-2 animate-pulse rounded-full" style={{ background: cfg.color }} />
                      ) : step.status === "error" ? "✕" : isWarn ? "⚠" : cfg.icon}
                    </div>
                    {!isLast && <div className="min-h-[16px] w-px flex-1 bg-gray-200 dark:bg-gray-600" />}
                  </div>

                  <div className={`min-w-0 flex-1 ${isLast ? "pb-1" : "pb-3"}`}>
                    <button
                      type="button"
                      onClick={() => setStepExpanded((prev) => ({ ...prev, [step.id]: !detailsOpen }))}
                      className="flex w-full items-center gap-2 rounded-md py-0.5 text-left hover:bg-[var(--bg)]"
                    >
                      <span className="text-xs font-medium text-[var(--text-primary)]">{step.title}</span>
                      {step.agent && !step.title.includes(step.agent) && (
                        <span className="rounded bg-[var(--bg)] px-1.5 py-0.5 text-[10px] text-[var(--text-muted)]">{step.agent}</span>
                      )}
                      {roleCfg && hasMultiRole && (
                        <span className="rounded px-1.5 py-0.5 text-[10px] font-medium" style={{ background: roleCfg.bg, color: roleCfg.color }}>
                          {roleCfg.label}
                        </span>
                      )}
                      {confidence && confidence !== "high" && (
                        <span className="rounded bg-[var(--bg)] px-1.5 py-0.5 text-[10px] text-[var(--text-muted)]">
                          {confidence === "medium" ? "中置信" : "低置信"}
                        </span>
                      )}
                      {Array.isArray(step.data?.used_skills) && step.data.used_skills.length > 0 && (
                        <span className="rounded bg-[var(--primary-light)] px-1.5 py-0.5 text-[10px] text-[var(--primary)]">
                          Skills {step.data.used_skills.length}
                        </span>
                      )}
                      {matchedSkill && <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] text-indigo-600">skill: {matchedSkill}</span>}
                      {crudIntent && <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] text-amber-700">CRUD: {crudIntent}</span>}
                      <span className="ml-auto flex-shrink-0 text-[10px] text-[var(--text-muted)]">{step.timestamp}s</span>
                      <span className="text-[10px] text-[var(--text-muted)]">{detailsOpen ? "▲" : "▼"}</span>
                    </button>

                    <div className={`overflow-hidden transition-[max-height,opacity] duration-200 ${detailsOpen ? "max-h-[1100px] opacity-100" : "max-h-0 opacity-0"}`}>
                      {step.detail && (
                        <p className={`mt-1 text-[11px] leading-relaxed break-words ${isWarn ? "text-amber-600" : "text-[var(--text-secondary)]"}`}>
                          {step.detail}
                        </p>
                      )}

                      {detailSteps.length > 0 && (
                        <div className="mt-1.5 space-y-0.5">
                          {detailSteps.map((s, j) => (
                            <div key={j} className="flex items-center gap-1.5 text-[10px] text-[var(--text-muted)]">
                              <span className="h-1 w-1 flex-shrink-0 rounded-full bg-gray-300" />
                              {s}
                            </div>
                          ))}
                        </div>
                      )}

                      {sqlText && (
                        <div className="mt-1.5">
                          <button
                            type="button"
                            onClick={() => setExpandedSql(expandedSql === step.id ? null : step.id)}
                            className="text-[10px] text-[var(--primary)] hover:underline"
                          >
                            {expandedSql === step.id ? "收起 SQL ▲" : "查看 SQL ▼"}
                          </button>
                          {expandedSql === step.id && (
                            <pre className="mt-1 overflow-x-auto rounded-lg bg-gray-900 p-2 text-[10px] leading-relaxed text-green-400">
                              {sqlText}
                            </pre>
                          )}
                        </div>
                      )}

                      {step.data?.row_count !== undefined && (
                        <div className="mt-1 flex items-center gap-3 text-[10px] text-[var(--text-muted)]">
                          <span>📊 {String(step.data.row_count)} 行</span>
                          {typeof step.data.execution_time === "number" && <span>⏱ {step.data.execution_time.toFixed(1)}s</span>}
                          {datasourceText && <span>🗄️ {datasourceText}</span>}
                        </div>
                      )}

                      {(llmRouteReason || hasRouteExplain || hasDecisionTrace) && (
                        <div className="mt-2 rounded-md border border-[var(--border)] bg-[var(--bg)] p-2 text-[10px] text-[var(--text-secondary)]">
                          <div className="font-medium text-[var(--text-primary)]">路由解释</div>
                          {llmRouteReason.trim() && (
                            <div className="mt-1">选择原因：{llmRouteReason}</div>
                          )}
                          {hasRouteExplain && (
                            <div className="mt-1 space-y-1">
                              {(() => {
                                const re = step.data.route_explain as Record<string, unknown>;
                                const selected = re.selected && typeof re.selected === "object" ? (re.selected as Record<string, unknown>) : null;
                                const alternatives = Array.isArray(re.alternatives) ? (re.alternatives as Array<Record<string, unknown>>) : [];
                                return (
                                  <>
                                    {selected && (
                                      <div>
                                        已选：{String(selected.name || selected.instance_id || "未知")}（{String(selected.agent_type || "-")}）
                                      </div>
                                    )}
                                    {(() => {
                                      const usedBindings = selected?.used_bindings;
                                      const menus =
                                        usedBindings && typeof usedBindings === "object" && Array.isArray((usedBindings as Record<string, unknown>).available_menus)
                                          ? ((usedBindings as Record<string, unknown>).available_menus as unknown[])
                                          : [];
                                      return menus.length > 0 ? <div>菜单约束：{menus.slice(0, 4).map((x) => String(x)).join("、")}</div> : null;
                                    })()}
                                    {alternatives.length > 0 && (
                                      <div>
                                        未选候选：{alternatives.map((x) => `${String(x.name || x.instance_id || "未知")}（${String(x.not_selected_reason || "相关性较低")}）`).join("；")}
                                      </div>
                                    )}
                                  </>
                                );
                              })()}
                            </div>
                          )}
                          {hasDecisionTrace && (
                            <div className="mt-1 space-y-1 border-t border-[var(--border)] pt-1">
                              {(() => {
                                const dt = step.data.decision_trace as Record<string, unknown>;
                                const chosen = dt.chosen_route && typeof dt.chosen_route === "object" ? (dt.chosen_route as Record<string, unknown>) : null;
                                const candidates = Array.isArray(dt.route_candidates) ? (dt.route_candidates as Array<Record<string, unknown>>) : [];
                                const rejected = Array.isArray(dt.rejected_reasons) ? (dt.rejected_reasons as Array<Record<string, unknown>>) : [];
                                return (
                                  <>
                                    {chosen && (
                                      <div>
                                        决策命中：{String(chosen.name || chosen.instance_id || "未知")}（score={String(chosen.score ?? "-")}）
                                      </div>
                                    )}
                                    {candidates.length > 0 && (
                                      <div>
                                        候选链路：{candidates.slice(0, 5).map((x) => `${String(x.name || x.instance_id || "未知")}(${String(x.score ?? "-")})`).join("、")}
                                      </div>
                                    )}
                                    {rejected.length > 0 && (
                                      <div>
                                        拒绝原因：{rejected.slice(0, 5).map((x) => `${String(x.name || x.instance_id || "未知")}（${String(x.reason || "未命中")}）`).join("；")}
                                      </div>
                                    )}
                                  </>
                                );
                              })()}
                            </div>
                          )}
                        </div>
                      )}

                      {Array.isArray(step.data?.used_skills) && step.data.used_skills.length > 0 && (
                        <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-[var(--text-muted)]">
                          <span>🧩 调用技能:</span>
                          {(expandedSkills[step.id] ? step.data.used_skills : step.data.used_skills.slice(0, 8)).map((skill: string) => (
                            <span
                              key={`${step.id}-${skill}`}
                              className="max-w-[220px] truncate rounded border border-[var(--border)] bg-[var(--bg)] px-1.5 py-0.5"
                              title={skill}
                            >
                              {skill}
                            </span>
                          ))}
                          {step.data.used_skills.length > 8 && (
                            <button
                              type="button"
                              onClick={() => setExpandedSkills((prev) => ({ ...prev, [step.id]: !prev[step.id] }))}
                              className="rounded border border-[var(--border)] px-1.5 py-0.5 hover:bg-[var(--bg)]"
                            >
                              {expandedSkills[step.id] ? "收起" : `更多 +${step.data.used_skills.length - 8}`}
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
