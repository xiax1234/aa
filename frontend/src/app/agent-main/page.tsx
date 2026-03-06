"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ConfigBackLink } from "@/components/ConfigBackLink";
import { IconLoader, IconPlus, IconSettings } from "@/components/icons";
import {
  ApiError,
  checkAgentMainRules,
  getAgentMainRules,
  getPlannerSettings,
  getSystemModels,
  listAgentInstances,
  updatePlannerSettings,
  updateAgentMainRules,
  type AgentInstance,
  type AgentMainRule,
  type AgentMainRuleWarning,
  type AgentMainRulesHealthCheck,
  type PlannerSettings,
  type SystemModel,
} from "@/lib/api";
import { useToast } from "@/components/Toast";

const DEFAULT_PLANNER_SETTINGS = {
  no_rule_mode: "llm_dispatch",
  no_rule_fallback_reply: "当前未命中确定性规则，请补充更多上下文或切换到智能体自由分派。",
  no_rule_clarification_question:
    "未命中确定性规则。请选择下一步：\n1) 让我自动分派智能体；\n2) 指定数据源/系统后再执行。",
  execution_failure_mode: "auto_retry",
  execution_retry_count: 1,
  global_timeout_sec: 120,
  default_rule_timeout_sec: 60,
} as const;

const REQUIRED_FIELD_OPTIONS = [
  "month",
  "system",
  "business_line",
  "datasource",
  "table",
  "knowledge_base",
  "collection",
] as const;

function createEmptyRule(): AgentMainRule {
  return {
    id: `rule_${Date.now()}`,
    enabled: true,
    priority: 10,
    intent: "deterministic_rule",
    target_agent_type: "apaas_agent",
    target_instance_id: "",
    preferred_model_id: "",
    multimodal_enabled: false,
    trigger_all_keywords: [],
    trigger_examples: [],
    semantic_threshold: 0.78,
    required_fields: [],
    required_fields_hint: {},
    menu_hint: "",
    date_field_hint: "",
    summary_instruction: "",
    instruction_template: "",
    default_parameters: {},
  };
}

export default function AgentMainConfigPage() {
  const { toast } = useToast();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [rulesFile, setRulesFile] = useState("");
  const [rules, setRules] = useState<AgentMainRule[]>([]);
  const [models, setModels] = useState<SystemModel[]>([]);
  const [instances, setInstances] = useState<AgentInstance[]>([]);
  const [selectedRuleId, setSelectedRuleId] = useState("");
  const [fallbackMode, setFallbackMode] = useState(false);
  const [plannerSettings, setPlannerSettings] = useState<PlannerSettings>({ ...DEFAULT_PLANNER_SETTINGS });
  const [health, setHealth] = useState<AgentMainRulesHealthCheck | null>(null);
  const [checkingHealth, setCheckingHealth] = useState(false);
  const [highlightRuleIndex, setHighlightRuleIndex] = useState<number | null>(null);
  const warnedRef = useRef(false);

  const loadRules = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getAgentMainRules();
      const nextRules = data.rules || [];
      setRulesFile(data.rules_file || "");
      setRules(nextRules);
      setSelectedRuleId((prev) => prev || nextRules[0]?.id || "");
      setFallbackMode(false);
    } catch (e: unknown) {
      if (e instanceof ApiError && e.status === 404) {
        const fallbackRules = [createEmptyRule()];
        setFallbackMode(true);
        setRulesFile("frontend-local-fallback");
        setRules(fallbackRules);
        setSelectedRuleId(fallbackRules[0].id);
        if (!warnedRef.current) {
          toast("后端尚未提供 Agent-Main 规则接口，已切换本地编辑模式", "info");
          warnedRef.current = true;
        }
      } else {
        const message = e instanceof Error ? e.message : "加载 Agent-Main 规则失败";
        toast(message, "error");
      }
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    loadRules();
  }, [loadRules]);

  useEffect(() => {
    getSystemModels().then((r) => setModels(r.models || [])).catch(() => {});
    listAgentInstances("all").then((r) => setInstances(r.instances || [])).catch(() => {});
    getPlannerSettings().then((r) => setPlannerSettings({ ...DEFAULT_PLANNER_SETTINGS, ...(r.settings || {}) })).catch(() => {});
  }, []);

  const runHealthCheck = useCallback(async () => {
    setCheckingHealth(true);
    try {
      const result = await checkAgentMainRules();
      setHealth(result);
      return result;
    } catch (e: unknown) {
      const message = e instanceof Error ? e.message : "健康检查失败";
      toast(message, "error");
      return null;
    } finally {
      setCheckingHealth(false);
    }
  }, [toast]);

  const updateRule = (idx: number, patch: Partial<AgentMainRule>) => {
    setRules((prev) => prev.map((r, i) => (i === idx ? { ...r, ...patch } : r)));
  };

  const addRule = () => {
    const next = createEmptyRule();
    setRules((prev) => [...prev, next]);
    setSelectedRuleId(next.id);
  };

  const deleteRule = (idx: number) => {
    setRules((prev) => {
      const next = prev.filter((_, i) => i !== idx);
      const candidate = next[Math.min(idx, Math.max(next.length - 1, 0))];
      setSelectedRuleId(candidate?.id || "");
      return next;
    });
  };

  const saveRules = async () => {
    setSaving(true);
    try {
      if (fallbackMode) {
        toast("当前是本地编辑模式：请重启后端到最新版本后再保存到服务端", "error");
        return;
      }
      const cleanRules = rules.map((r) => ({
        ...r,
        id: (r.id || "").trim(),
        intent: (r.intent || "").trim(),
        target_agent_type: (r.target_agent_type || "").trim(),
        target_instance_id: (r.target_instance_id || "").trim(),
        preferred_model_id: (r.preferred_model_id || "").trim(),
        trigger_all_keywords: (r.trigger_all_keywords || []).map((k) => k.trim()).filter(Boolean),
        trigger_examples: (r.trigger_examples || []).map((k) => k.trim()).filter(Boolean),
        semantic_threshold: Number(r.semantic_threshold || 0.78),
      }));
      await updateAgentMainRules(cleanRules);
      await updatePlannerSettings(plannerSettings);
      toast("Agent-Main 规则已保存", "success");
      const check = await runHealthCheck();
      const errors = (check?.warnings || []).filter((w) => w.level === "error").length;
      const advisories = (check?.warnings || []).filter((w) => w.level !== "error").length;
      if (errors > 0) {
        toast(`保存成功，但有 ${errors} 条严重问题需修复`, "error");
      } else if (advisories > 0) {
        toast(`保存成功，但有 ${advisories} 条优化建议`, "info");
      }
      await loadRules();
    } catch (e: unknown) {
      const message = e instanceof Error ? e.message : "保存失败";
      toast(message, "error");
    } finally {
      setSaving(false);
    }
  };

  const selectedIndex = rules.findIndex((r) => r.id === selectedRuleId);
  const activeIndex = selectedIndex >= 0 ? selectedIndex : 0;
  const activeRule = rules[activeIndex];
  const levelWeight: Record<string, number> = { error: 0, warning: 1, info: 2 };
  const sortedWarnings = [...(health?.warnings || [])].sort((a, b) => {
    const d = (levelWeight[a.level] ?? 99) - (levelWeight[b.level] ?? 99);
    if (d !== 0) return d;
    return (a.rule_indices?.[0] ?? 9999) - (b.rule_indices?.[0] ?? 9999);
  });
  const warningsByRule = sortedWarnings.reduce<Record<number, AgentMainRuleWarning[]>>((acc, w) => {
    for (const idx of w.rule_indices || []) {
      if (!acc[idx]) acc[idx] = [];
      acc[idx].push(w);
    }
    return acc;
  }, {});

  const jumpToRuleIndex = (idx: number) => {
    if (idx < 0 || idx >= rules.length) return;
    const rid = rules[idx]?.id;
    if (rid) setSelectedRuleId(rid);
    setHighlightRuleIndex(idx);
    setTimeout(() => setHighlightRuleIndex(null), 2200);
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-5xl mx-auto px-4 sm:px-6 py-6">
        <ConfigBackLink />
        <div className="mb-5 flex items-start justify-between gap-4">
          <div>
            <h1 className="text-xl font-bold text-[var(--text-primary)]">Agent-Main 编排配置</h1>
            <p className="text-sm text-[var(--text-muted)] mt-1">
              这里是 Agent-Main 的“可见规则层”，可直接配置哪些场景走确定性路由，不再依赖黑盒 prompt 临场发挥。
            </p>
            {fallbackMode && (
              <p className="text-xs text-amber-600 mt-1">
                当前为本地编辑模式（后端接口未就绪，暂不能保存到服务端）
              </p>
            )}
            {rulesFile && <p className="text-xs text-[var(--text-muted)] mt-1">规则文件：{rulesFile}</p>}
            <div className="mt-3 rounded-lg border border-[var(--border)] bg-[var(--bg)] p-3 text-xs text-[var(--text-muted)]">
              <span className="font-medium text-[var(--text-primary)]">规划模式说明：</span>
              默认「优先规则」——先走确定性规则与 QueryFrame，未命中再按下方策略处理。若希望路由更依赖 LLM 选型，可由部署方设置环境变量 <code className="px-1 py-0.5 rounded bg-gray-100 dark:bg-gray-700">MARS_PLANNER_RULE_MODE=llm_first</code>。详见系统功能说明「规划模式」。
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => void runHealthCheck()}
              disabled={checkingHealth || loading}
              className="px-4 py-2 rounded-lg border border-[var(--border)] text-sm font-medium hover:bg-gray-50 dark:hover:bg-gray-700 disabled:opacity-60"
            >
              {checkingHealth ? "检查中..." : "健康检查"}
            </button>
            <button
              onClick={saveRules}
              disabled={saving || loading}
              className="px-4 py-2 rounded-lg bg-[var(--primary)] text-white text-sm font-medium hover:bg-[var(--primary-dark)] disabled:opacity-60"
            >
              {saving ? "保存中..." : "保存规则"}
            </button>
          </div>
        </div>
        {health && (
          <div className="mb-4 rounded-xl border border-[var(--border)] bg-white dark:bg-gray-800 p-4">
            <p className="text-sm font-semibold text-[var(--text-primary)] mb-2">
              规则健康检查：{health.warning_count} 条提示（共 {health.rule_count} 条规则，启用 {health.enabled_count} 条）
            </p>
            {sortedWarnings.length === 0 ? (
              <p className="text-xs text-emerald-600">未发现问题。</p>
            ) : (
              <div className="space-y-2 max-h-52 overflow-y-auto">
                {sortedWarnings.map((w, i) => (
                  <button
                    key={`${w.type}-${i}`}
                    onClick={() => jumpToRuleIndex(w.rule_indices?.[0] ?? -1)}
                    className={`w-full text-left rounded-lg border px-3 py-2 ${
                      w.level === "error"
                        ? "border-rose-300 bg-rose-50/70"
                        : w.level === "warning"
                          ? "border-amber-300 bg-amber-50/70"
                          : "border-slate-300 bg-slate-50/70"
                    }`}
                  >
                    <p className="text-xs font-medium">{w.level.toUpperCase()} · {w.type}</p>
                    <p className="text-sm text-[var(--text-primary)] mt-0.5">{w.message}</p>
                    <p className="text-xs text-[var(--text-muted)] mt-0.5">涉及规则索引：{(w.rule_indices || []).join(", ")}</p>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {loading ? (
          <div className="flex justify-center py-16"><IconLoader className="w-7 h-7 text-[var(--primary)] animate-spin" /></div>
        ) : (
          <>
            <div className="mb-4 rounded-xl border border-[var(--border)] bg-white dark:bg-gray-800 p-4">
              <h2 className="text-sm font-semibold text-[var(--text-primary)] mb-3">全局策略（Fallback / 超时）</h2>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs text-[var(--text-muted)]">无规则命中时</label>
                  <select
                    value={plannerSettings.no_rule_mode}
                    onChange={(e) => setPlannerSettings((s) => ({ ...s, no_rule_mode: e.target.value as typeof s.no_rule_mode }))}
                    className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                  >
                    <option value="llm_dispatch">LLM 自由分派</option>
                    <option value="ask_user">先提示用户选择</option>
                    <option value="fallback_reply">直接返回兜底文案</option>
                  </select>
                </div>
                <div>
                  <label className="text-xs text-[var(--text-muted)]">执行失败时</label>
                  <select
                    value={plannerSettings.execution_failure_mode}
                    onChange={(e) =>
                      setPlannerSettings((s) => ({ ...s, execution_failure_mode: e.target.value as typeof s.execution_failure_mode }))
                    }
                    className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                  >
                    <option value="auto_retry">自动重试</option>
                    <option value="degrade_other_instance">降级到同类型其他实例</option>
                    <option value="notify_user">直接通知用户失败</option>
                  </select>
                </div>
                <div>
                  <label className="text-xs text-[var(--text-muted)]">重试次数</label>
                  <input
                    type="number"
                    min={0}
                    max={2}
                    value={plannerSettings.execution_retry_count}
                    onChange={(e) => setPlannerSettings((s) => ({ ...s, execution_retry_count: Number(e.target.value || 0) }))}
                    className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                  />
                </div>
                <div>
                  <label className="text-xs text-[var(--text-muted)]">全局超时（秒）</label>
                  <input
                    type="number"
                    min={15}
                    max={600}
                    value={plannerSettings.global_timeout_sec}
                    onChange={(e) => setPlannerSettings((s) => ({ ...s, global_timeout_sec: Number(e.target.value || 120) }))}
                    className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                  />
                </div>
                <div className="md:col-span-2">
                  <label className="text-xs text-[var(--text-muted)]">规则默认超时（秒）</label>
                  <input
                    type="number"
                    min={15}
                    max={300}
                    value={plannerSettings.default_rule_timeout_sec}
                    onChange={(e) =>
                      setPlannerSettings((s) => ({ ...s, default_rule_timeout_sec: Number(e.target.value || 60) }))
                    }
                    className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                  />
                </div>
              </div>
            </div>
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
              <div className="lg:col-span-4 rounded-xl border border-[var(--border)] bg-white dark:bg-gray-800 p-3">
                <div className="flex items-center justify-between mb-3">
                  <h2 className="text-sm font-semibold text-[var(--text-primary)]">规则列表</h2>
                  <button
                    onClick={addRule}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-[var(--border)] text-xs hover:bg-gray-50 dark:hover:bg-gray-700"
                  >
                    <IconPlus className="w-3.5 h-3.5" />
                    新增
                  </button>
                </div>
                <div className="space-y-2 max-h-[65vh] overflow-y-auto">
                  {rules.map((rule, idx) => {
                    const selected = idx === activeIndex;
                    return (
                      <button
                        key={`${rule.id}-${idx}`}
                        onClick={() => setSelectedRuleId(rule.id)}
                        className={`w-full text-left rounded-lg border px-3 py-2 ${
                          selected
                            ? "border-[var(--primary)] bg-[var(--primary)]/5"
                            : "border-[var(--border)] hover:bg-gray-50 dark:hover:bg-gray-700/50"
                        } ${highlightRuleIndex === idx ? "ring-2 ring-amber-400" : ""}`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-sm font-medium text-[var(--text-primary)] truncate">{rule.id || `rule_${idx + 1}`}</span>
                          <span className={`text-[10px] px-1.5 py-0.5 rounded ${rule.enabled ? "bg-emerald-100 text-emerald-700" : "bg-gray-200 text-gray-600"}`}>
                            {rule.enabled ? "启用" : "停用"}
                          </span>
                        </div>
                        <p className="mt-1 text-xs text-[var(--text-muted)] truncate">{rule.target_agent_type || "未指定智能体类型"}</p>
                        {!!warningsByRule[idx]?.length && (
                          <div className="mt-1.5 flex items-center gap-1 flex-wrap">
                            {warningsByRule[idx].slice(0, 3).map((w, wi) => (
                              <span
                                key={`${w.type}-${wi}`}
                                className={`text-[10px] px-1.5 py-0.5 rounded ${
                                  w.level === "error"
                                    ? "bg-rose-100 text-rose-700"
                                    : w.level === "warning"
                                      ? "bg-amber-100 text-amber-700"
                                      : "bg-slate-100 text-slate-600"
                                }`}
                              >
                                {w.type}
                              </span>
                            ))}
                          </div>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="lg:col-span-8 rounded-xl border border-[var(--border)] bg-white dark:bg-gray-800 p-4">
                {!activeRule ? (
                  <p className="text-sm text-[var(--text-muted)]">暂无规则，请先新增。</p>
                ) : (
                  <>
                    <div className="mb-3 rounded-lg border border-[var(--border)] bg-[var(--bg)] p-3">
                      <p className="text-xs font-medium text-[var(--text-primary)] mb-2">流程预览（当前规则）</p>
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <span className="px-2 py-1 rounded bg-white dark:bg-gray-800 border border-[var(--border)]">
                          用户输入
                        </span>
                        <span className="text-[var(--text-muted)]">→</span>
                        <span className="px-2 py-1 rounded bg-white dark:bg-gray-800 border border-[var(--border)]">
                          规则匹配: {activeRule.id || "-"}
                        </span>
                        <span className="text-[var(--text-muted)]">→</span>
                        <span className="px-2 py-1 rounded bg-white dark:bg-gray-800 border border-[var(--border)]">
                          智能体类型: {activeRule.target_agent_type || "-"}
                        </span>
                        <span className="text-[var(--text-muted)]">→</span>
                        <span className="px-2 py-1 rounded bg-white dark:bg-gray-800 border border-[var(--border)]">
                          目标实例: {activeRule.target_instance_id || "自动选择"}
                        </span>
                        <span className="text-[var(--text-muted)]">→</span>
                        <span className="px-2 py-1 rounded bg-white dark:bg-gray-800 border border-[var(--border)]">
                          执行
                        </span>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 mb-3">
                      <IconSettings className="w-4 h-4 text-[var(--primary)]" />
                      <span className="text-sm font-semibold text-[var(--text-primary)]">规则详情</span>
                      <span className="text-xs text-[var(--text-muted)] ml-auto">优先级</span>
                      <input
                        type="number"
                        value={activeRule.priority ?? 0}
                        onChange={(e) => updateRule(activeIndex, { priority: Number(e.target.value || 0) })}
                        className="w-20 px-2 py-1 text-sm border border-[var(--border)] rounded-md bg-transparent"
                      />
                      <button
                        onClick={() => deleteRule(activeIndex)}
                        className="px-2 py-1 text-xs rounded border border-red-200 text-red-500 hover:bg-red-50"
                      >
                        删除
                      </button>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="text-xs text-[var(--text-muted)]">规则 ID</label>
                        <input
                          value={activeRule.id}
                          onChange={(e) => {
                            const nextId = e.target.value;
                            updateRule(activeIndex, { id: nextId });
                            setSelectedRuleId(nextId);
                          }}
                          className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                        />
                        {!!(warningsByRule[activeIndex] || []).find((w) => w.type === "duplicate_id") && (
                          <p className="mt-1 text-xs text-rose-600">该规则 ID 可能重复。</p>
                        )}
                      </div>
                      <div className="flex items-end">
                        <label className="text-sm text-[var(--text-secondary)] inline-flex items-center gap-1">
                          <input
                            type="checkbox"
                            checked={!!activeRule.enabled}
                            onChange={(e) => updateRule(activeIndex, { enabled: e.target.checked })}
                          />
                          启用该规则
                        </label>
                      </div>
                      <div>
                        <label className="text-xs text-[var(--text-muted)]">意图名 intent</label>
                        <input
                          value={activeRule.intent || ""}
                          onChange={(e) => updateRule(activeIndex, { intent: e.target.value })}
                          className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                        />
                      </div>
                      <div>
                        <label className="text-xs text-[var(--text-muted)]">目标智能体类型 target_agent_type</label>
                        <input
                          value={activeRule.target_agent_type || ""}
                          onChange={(e) => updateRule(activeIndex, { target_agent_type: e.target.value })}
                          className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                        />
                      </div>
                      <div>
                        <label className="text-xs text-[var(--text-muted)]">目标实例 target_instance_id（可选）</label>
                        <select
                          value={activeRule.target_instance_id || ""}
                          onChange={(e) => updateRule(activeIndex, { target_instance_id: e.target.value })}
                          className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                        >
                          <option value="">按类型自动选择</option>
                          {instances
                            .filter((x) => !activeRule.target_agent_type || x.agent_type === activeRule.target_agent_type)
                            .map((inst) => (
                              <option key={inst.id} value={inst.id}>
                                {inst.name} ({inst.id})
                              </option>
                            ))}
                        </select>
                      </div>
                      <div>
                        <label className="text-xs text-[var(--text-muted)]">执行模型 preferred_model_id</label>
                        <select
                          value={activeRule.preferred_model_id || ""}
                          onChange={(e) => updateRule(activeIndex, { preferred_model_id: e.target.value })}
                          className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                        >
                          <option value="">默认模型（系统活动模型）</option>
                          {models.map((m) => (
                            <option key={m.model_id} value={m.model_id}>
                              {m.model_id} · {m.model_name}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="flex items-end">
                        <label className="text-sm text-[var(--text-secondary)] inline-flex items-center gap-1">
                          <input
                            type="checkbox"
                            checked={!!activeRule.multimodal_enabled}
                            onChange={(e) => updateRule(activeIndex, { multimodal_enabled: e.target.checked })}
                          />
                          启用多模态
                        </label>
                      </div>
                      <div className="sm:col-span-2">
                        <label className="text-xs text-[var(--text-muted)]">触发关键词（全部命中）</label>
                        <input
                          value={(activeRule.trigger_all_keywords || []).join(", ")}
                          onChange={(e) =>
                            updateRule(activeIndex, {
                              trigger_all_keywords: e.target.value
                                .split(",")
                                .map((x) => x.trim())
                                .filter(Boolean),
                            })
                          }
                          placeholder="例如：apaas, 项目收入管理, 预计开票"
                          className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                        />
                        {!!(warningsByRule[activeIndex] || []).find((w) => w.type === "missing_keywords" || w.type === "duplicate_keywords" || w.type === "keyword_subset") && (
                          <p className="mt-1 text-xs text-amber-600">
                            关键词存在风险：{(warningsByRule[activeIndex] || [])
                              .filter((w) => w.type === "missing_keywords" || w.type === "duplicate_keywords" || w.type === "keyword_subset")
                              .map((w) => w.type)
                              .join(" / ")}
                          </p>
                        )}
                      </div>
                      <div className="sm:col-span-2">
                        <label className="text-xs text-[var(--text-muted)]">示例用户输入（语义匹配，换行分隔）</label>
                        <textarea
                          value={(activeRule.trigger_examples || []).join("\n")}
                          onChange={(e) =>
                            updateRule(activeIndex, {
                              trigger_examples: e.target.value
                                .split("\n")
                                .map((x) => x.trim())
                                .filter(Boolean),
                            })
                          }
                          rows={3}
                          placeholder="例如：帮我查项目收入管理里本月已开票的数据"
                          className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                        />
                        {!!(warningsByRule[activeIndex] || []).find((w) => w.type === "missing_examples") && (
                          <p className="mt-1 text-xs text-slate-500">建议补充触发示例，提升语义匹配稳定性。</p>
                        )}
                      </div>
                      <div>
                        <label className="text-xs text-[var(--text-muted)]">语义阈值 semantic_threshold</label>
                        <input
                          type="number"
                          min={0.5}
                          max={0.95}
                          step={0.01}
                          value={activeRule.semantic_threshold ?? 0.78}
                          onChange={(e) =>
                            updateRule(activeIndex, {
                              semantic_threshold: Number(e.target.value || 0.78),
                            })
                          }
                          className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                        />
                      </div>
                      <div className="sm:col-span-2">
                        <label className="text-xs text-[var(--text-muted)]">必填字段</label>
                        <div className="mt-1 flex flex-wrap gap-3">
                          {REQUIRED_FIELD_OPTIONS.map((field) => {
                            const checked = (activeRule.required_fields || []).includes(field);
                            return (
                              <label key={field} className="text-sm text-[var(--text-secondary)] inline-flex items-center gap-1">
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  onChange={(e) => {
                                    const set = new Set(activeRule.required_fields || []);
                                    if (e.target.checked) set.add(field);
                                    else set.delete(field);
                                    updateRule(activeIndex, { required_fields: Array.from(set) });
                                  }}
                                />
                                {field}
                              </label>
                            );
                          })}
                        </div>
                      </div>
                      <div className="sm:col-span-2">
                        <label className="text-xs text-[var(--text-muted)]">缺字段提示（JSON）</label>
                        <textarea
                          value={JSON.stringify(activeRule.required_fields_hint || {}, null, 2)}
                          onChange={(e) => {
                            try {
                              updateRule(activeIndex, { required_fields_hint: JSON.parse(e.target.value || "{}") });
                            } catch {}
                          }}
                          rows={4}
                          className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg font-mono bg-transparent"
                        />
                      </div>
                      <div>
                        <label className="text-xs text-[var(--text-muted)]">菜单提示 menu_hint</label>
                        <input
                          value={activeRule.menu_hint || ""}
                          onChange={(e) => updateRule(activeIndex, { menu_hint: e.target.value })}
                          className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                        />
                      </div>
                      <div>
                        <label className="text-xs text-[var(--text-muted)]">日期字段提示 date_field_hint</label>
                        <input
                          value={activeRule.date_field_hint || ""}
                          onChange={(e) => updateRule(activeIndex, { date_field_hint: e.target.value })}
                          className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                        />
                      </div>
                      <div className="sm:col-span-2">
                        <label className="text-xs text-[var(--text-muted)]">执行指令模板 instruction_template</label>
                        <textarea
                          value={activeRule.instruction_template || ""}
                          onChange={(e) => updateRule(activeIndex, { instruction_template: e.target.value })}
                          rows={3}
                          className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                        />
                      </div>
                      <div className="sm:col-span-2">
                        <label className="text-xs text-[var(--text-muted)]">汇总指令 summary_instruction</label>
                        <textarea
                          value={activeRule.summary_instruction || ""}
                          onChange={(e) => updateRule(activeIndex, { summary_instruction: e.target.value })}
                          rows={2}
                          className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg bg-transparent"
                        />
                      </div>
                      <div className="sm:col-span-2">
                        <label className="text-xs text-[var(--text-muted)]">默认参数 default_parameters（JSON）</label>
                        <textarea
                          value={JSON.stringify(activeRule.default_parameters || {}, null, 2)}
                          onChange={(e) => {
                            try {
                              updateRule(activeIndex, { default_parameters: JSON.parse(e.target.value || "{}") });
                            } catch {}
                          }}
                          rows={4}
                          className="mt-1 w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg font-mono bg-transparent"
                        />
                      </div>
                    </div>
                  </>
                )}
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
