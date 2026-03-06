"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";

import { ConfigBackLink } from "@/components/ConfigBackLink";
import { useAuth } from "@/components/AuthProvider";
import { useToast } from "@/components/Toast";
import { IconLoader, IconSettings } from "@/components/icons";
import {
  getAPaaSSystems,
  listSkills,
  testAPaaSSystem,
  testAPaaSSystemCredentials,
  testOpenClawSystem,
  type APaaSSystemView,
  type SkillCenterItem,
} from "@/lib/api";

type SkillBindingLike = { type?: string; id?: string; system_id?: string; name?: string };
type SkillMetaLike = { system_id?: string };

type SkillBindingTarget = {
  type: string;
  systemId: string;
  label: string;
};

type SkillTestPhase = "credential" | "system" | "health-check" | "unsupported";

type SkillTestStep = {
  id: string;
  target: SkillBindingTarget;
  phase: SkillTestPhase;
  request: {
    method: "POST";
    endpoint: string;
    content: string;
  };
  ok: boolean;
  elapsedMs: number;
  response: unknown;
  error?: string;
};

type SkillTestRun = {
  id: string;
  skillId: string;
  skillName: string;
  content: string;
  startedAt: string;
  finishedAt: string;
  passed: number;
  failed: number;
  steps: SkillTestStep[];
};

function getErrorMessage(err: unknown): string {
  if (err instanceof Error) return err.message;
  return "请求失败";
}

function inferSkillBindingType(item: SkillCenterItem): string {
  const category = String(item.category || "").toLowerCase();
  const tags = (item.tags || []).map((x) => String(x || "").toLowerCase());
  if (category.includes("openclaw") || tags.some((t) => t.includes("openclaw"))) return "openclaw";
  if (category.includes("apaas") || tags.some((t) => t.includes("apaas"))) return "apaas";
  return category || "";
}

function resolveBindingTargets(item: SkillCenterItem | null): SkillBindingTarget[] {
  if (!item) return [];
  const inferredType = inferSkillBindingType(item);
  const out: SkillBindingTarget[] = [];
  const dedup = new Set<string>();

  if (Array.isArray(item.bindings)) {
    for (const raw of item.bindings) {
      if (!raw || typeof raw !== "object") continue;
      const b = raw as SkillBindingLike;
      const systemId = String(b.id || b.system_id || "").trim();
      if (!systemId) continue;
      const type = String(b.type || inferredType || "").trim().toLowerCase();
      const key = `${type}:${systemId}`.toLowerCase();
      if (dedup.has(key)) continue;
      dedup.add(key);
      out.push({
        type,
        systemId,
        label: String(b.name || systemId),
      });
    }
  }

  if (!out.length) {
    const meta = item.meta && typeof item.meta === "object" ? (item.meta as SkillMetaLike) : undefined;
    const systemId = String(meta?.system_id || "").trim();
    if (systemId) {
      out.push({ type: inferredType, systemId, label: systemId });
    }
  }
  return out;
}

function toPrettyJson(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function formatDateTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", { hour12: false });
}

function buildRequestContent(
  skill: SkillCenterItem,
  target: SkillBindingTarget,
  phase: SkillTestPhase,
  content: string,
): string {
  const endpoint =
    phase === "credential"
      ? `/api/v1/apaas-systems/${target.systemId}/credentials/test`
      : phase === "system"
        ? `/api/v1/apaas-systems/${target.systemId}/test`
        : phase === "health-check"
          ? `/api/v1/openclaw-systems/${target.systemId}/health-check`
          : "(unsupported)";
  return [
    `Skill: ${skill.name} (${skill.id})`,
    `Target: ${target.label} [${target.type || "unknown"}:${target.systemId}]`,
    `Phase: ${phase}`,
    `Request: POST ${endpoint}`,
    `Test Content: ${content || "(empty)"}`,
  ].join("\n");
}

export default function SkillTestPage() {
  const { user } = useAuth();
  const { toast } = useToast();
  const router = useRouter();
  const searchParams = useSearchParams();
  const skillIdFromUrl = searchParams.get("skill_id") || "";

  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [skills, setSkills] = useState<SkillCenterItem[]>([]);
  const [apaasSystems, setAPaaSSystems] = useState<APaaSSystemView[]>([]);
  const [selectedSkillId, setSelectedSkillId] = useState("");
  const [testContent, setTestContent] = useState("测试连接并返回可用性状态");
  const [runs, setRuns] = useState<SkillTestRun[]>([]);
  const [progress, setProgress] = useState("");

  const selectedSkill = useMemo(
    () => skills.find((item) => item.id === selectedSkillId) || null,
    [skills, selectedSkillId],
  );
  const targets = useMemo(() => resolveBindingTargets(selectedSkill), [selectedSkill]);
  const apaasSystemMap = useMemo(() => {
    const out = new Map<string, APaaSSystemView>();
    for (const item of apaasSystems) {
      out.set(String(item.id || "").trim(), item);
    }
    return out;
  }, [apaasSystems]);

  useEffect(() => {
    if (user && user.role !== "admin") {
      router.replace("/");
    }
  }, [user, router]);

  const loadSkills = useCallback(async () => {
    setLoading(true);
    try {
      const [skillRes, apaasRes] = await Promise.all([
        listSkills(),
        getAPaaSSystems().catch(() => ({ systems: [] })),
      ]);
      const nextSkills = skillRes.items || [];
      setSkills(nextSkills);
      setAPaaSSystems(apaasRes.systems || []);

      if (!nextSkills.length) {
        setSelectedSkillId("");
        return;
      }

      const preferred =
        (skillIdFromUrl && nextSkills.some((x) => x.id === skillIdFromUrl) && skillIdFromUrl) ||
        (selectedSkillId && nextSkills.some((x) => x.id === selectedSkillId) && selectedSkillId) ||
        nextSkills[0].id;
      setSelectedSkillId(preferred);
    } catch (err: unknown) {
      toast(getErrorMessage(err) || "加载 Skill 失败", "error");
      setSkills([]);
    } finally {
      setLoading(false);
    }
  }, [selectedSkillId, skillIdFromUrl, toast]);

  useEffect(() => {
    loadSkills();
  }, [loadSkills]);

  const runTest = async () => {
    if (!selectedSkill) {
      toast("请先选择 Skill", "error");
      return;
    }
    if (!targets.length) {
      toast("该 Skill 未绑定系统，无法测试", "error");
      return;
    }

    const startedAt = new Date().toISOString();
    const steps: SkillTestStep[] = [];

    setRunning(true);
    setProgress("准备开始测试...");
    try {
      for (const target of targets) {
        if (target.type.includes("apaas")) {
          const cfg = apaasSystemMap.get(target.systemId);
          const authType = String(cfg?.auth_type || "").trim().toLowerCase();
          const shouldRunCredential = authType === "client_credentials" || authType === "oauth2" || authType === "custom";
          if (shouldRunCredential) {
            setProgress(`测试 ${target.label}（凭证）...`);
            const credentialStart = Date.now();
            try {
              const credentialRes = await testAPaaSSystemCredentials(target.systemId);
              const credentialOk = !!credentialRes.ok;
              steps.push({
                id: `${target.type}:${target.systemId}:credential`,
                target,
                phase: "credential",
                request: {
                  method: "POST",
                  endpoint: `/api/v1/apaas-systems/${target.systemId}/credentials/test`,
                  content: buildRequestContent(selectedSkill, target, "credential", testContent),
                },
                ok: credentialOk,
                elapsedMs: Date.now() - credentialStart,
                response: credentialRes,
                error: credentialOk ? undefined : String(credentialRes.error || "凭证测试失败"),
              });
              if (credentialOk) {
                continue;
              }
            } catch (err: unknown) {
              steps.push({
                id: `${target.type}:${target.systemId}:credential`,
                target,
                phase: "credential",
                request: {
                  method: "POST",
                  endpoint: `/api/v1/apaas-systems/${target.systemId}/credentials/test`,
                  content: buildRequestContent(selectedSkill, target, "credential", testContent),
                },
                ok: false,
                elapsedMs: Date.now() - credentialStart,
                response: null,
                error: getErrorMessage(err),
              });
            }
          }

          setProgress(`测试 ${target.label}（系统连通）...`);
          const systemStart = Date.now();
          try {
            const systemRes = await testAPaaSSystem(target.systemId);
            const systemOk = !!systemRes.connected;
            steps.push({
              id: `${target.type}:${target.systemId}:system`,
              target,
              phase: "system",
              request: {
                method: "POST",
                endpoint: `/api/v1/apaas-systems/${target.systemId}/test`,
                content: buildRequestContent(selectedSkill, target, "system", testContent),
              },
              ok: systemOk,
              elapsedMs: Date.now() - systemStart,
              response: systemRes,
              error: systemOk ? undefined : String(systemRes.error || "系统连通测试失败"),
            });
          } catch (err: unknown) {
            steps.push({
              id: `${target.type}:${target.systemId}:system`,
              target,
              phase: "system",
              request: {
                method: "POST",
                endpoint: `/api/v1/apaas-systems/${target.systemId}/test`,
                content: buildRequestContent(selectedSkill, target, "system", testContent),
              },
              ok: false,
              elapsedMs: Date.now() - systemStart,
              response: null,
              error: getErrorMessage(err),
            });
          }
          continue;
        }

        if (target.type.includes("openclaw")) {
          setProgress(`测试 ${target.label}（健康检查）...`);
          const healthStart = Date.now();
          try {
            const healthRes = await testOpenClawSystem(target.systemId);
            const ok = String(healthRes.status || "").toLowerCase() === "ok";
            steps.push({
              id: `${target.type}:${target.systemId}:health-check`,
              target,
              phase: "health-check",
              request: {
                method: "POST",
                endpoint: `/api/v1/openclaw-systems/${target.systemId}/health-check`,
                content: buildRequestContent(selectedSkill, target, "health-check", testContent),
              },
              ok,
              elapsedMs: Date.now() - healthStart,
              response: healthRes,
              error: ok ? undefined : String(healthRes.detail || healthRes.suggestion || "健康检查失败"),
            });
          } catch (err: unknown) {
            steps.push({
              id: `${target.type}:${target.systemId}:health-check`,
              target,
              phase: "health-check",
              request: {
                method: "POST",
                endpoint: `/api/v1/openclaw-systems/${target.systemId}/health-check`,
                content: buildRequestContent(selectedSkill, target, "health-check", testContent),
              },
              ok: false,
              elapsedMs: Date.now() - healthStart,
              response: null,
              error: getErrorMessage(err),
            });
          }
          continue;
        }

        steps.push({
          id: `${target.type || "unknown"}:${target.systemId}:unsupported`,
          target,
          phase: "unsupported",
          request: {
            method: "POST",
            endpoint: "(unsupported)",
            content: buildRequestContent(selectedSkill, target, "unsupported", testContent),
          },
          ok: false,
          elapsedMs: 0,
          response: null,
          error: `暂不支持该绑定类型测试：${target.type || "unknown"}`,
        });
      }

      const finishedAt = new Date().toISOString();
      const passed = steps.filter((x) => x.ok).length;
      const failed = steps.length - passed;
      const run: SkillTestRun = {
        id: `${selectedSkill.id}-${Date.now()}`,
        skillId: selectedSkill.id,
        skillName: selectedSkill.name,
        content: testContent,
        startedAt,
        finishedAt,
        passed,
        failed,
        steps,
      };
      setRuns((prev) => [run, ...prev].slice(0, 20));
      setProgress(`测试完成：成功 ${passed}，失败 ${failed}`);
      if (failed === 0) {
        toast(`测试通过：${passed}/${steps.length}`, "success");
      } else if (passed > 0) {
        toast(`部分通过：成功 ${passed}，失败 ${failed}`, "error");
      } else {
        toast("测试失败，请查看测试明细", "error");
      }
    } finally {
      setRunning(false);
    }
  };

  if (user?.role !== "admin") return null;

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
        <ConfigBackLink />
        <div className="mb-6">
          <h1 className="text-xl font-bold text-[var(--text-primary)] flex items-center gap-2">
            <IconSettings className="w-5 h-5 text-[var(--primary)]" /> Skills 测试中心
          </h1>
          <p className="text-sm text-[var(--text-secondary)] mt-1">查看测试内容、请求明细和测试结果（原始响应）</p>
        </div>

        <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-white)] p-4 mb-5">
          {loading ? (
            <div className="py-6 flex items-center text-sm text-[var(--text-muted)]">
              <IconLoader className="w-4 h-4 mr-2" /> 加载 Skill 列表中...
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs text-[var(--text-muted)] mb-1">选择 Skill</label>
                <select
                  value={selectedSkillId}
                  onChange={(e) => {
                    const next = e.target.value;
                    setSelectedSkillId(next);
                    const url = next ? `/skills/test?skill_id=${encodeURIComponent(next)}` : "/skills/test";
                    router.replace(url);
                  }}
                  className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-transparent outline-none focus:border-[var(--primary)]"
                >
                  {!skills.length ? <option value="">暂无 Skill</option> : null}
                  {skills.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name} ({item.id})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs text-[var(--text-muted)] mb-1">绑定目标</label>
                <div className="h-[42px] px-3 border border-[var(--border)] rounded-lg text-sm flex items-center text-[var(--text-secondary)]">
                  {targets.length ? `${targets.length} 个目标` : "无绑定目标"}
                </div>
              </div>
              <div className="md:col-span-2">
                <label className="block text-xs text-[var(--text-muted)] mb-1">测试内容</label>
                <textarea
                  rows={3}
                  value={testContent}
                  onChange={(e) => setTestContent(e.target.value)}
                  placeholder="例如：测试连接并返回系统健康状态。"
                  className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]"
                />
                <p className="mt-1 text-xs text-[var(--text-muted)]">当前测试主要做连通性与鉴权验证，不会写入业务数据。</p>
              </div>
              <div className="md:col-span-2 flex items-center justify-between">
                <div className="text-xs text-[var(--text-muted)]">{progress || "点击“开始测试”后显示进度"}</div>
                <button
                  type="button"
                  onClick={runTest}
                  disabled={running || !selectedSkillId || !targets.length}
                  className="px-4 py-2 rounded-lg bg-[var(--primary)] text-white text-sm hover:bg-[var(--primary-dark)] disabled:opacity-60 disabled:cursor-not-allowed"
                >
                  {running ? "测试中..." : "开始测试"}
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-white)] p-4 mb-5">
          <h2 className="text-sm font-semibold text-[var(--text-primary)] mb-3">测试目标预览</h2>
          {!selectedSkill ? (
            <div className="text-sm text-[var(--text-muted)]">请先选择 Skill。</div>
          ) : targets.length === 0 ? (
            <div className="text-sm text-[var(--text-muted)]">该 Skill 没有可测试绑定。</div>
          ) : (
            <div className="space-y-2">
              {targets.map((target) => (
                <div key={`${target.type}:${target.systemId}`} className="px-3 py-2 border border-[var(--border)] rounded-lg text-xs">
                  <div className="text-[var(--text-primary)] font-medium">{target.label}</div>
                  <div className="text-[var(--text-muted)] mt-0.5">
                    type: {target.type || "unknown"} · system_id: {target.systemId}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-white)] p-4">
          <h2 className="text-sm font-semibold text-[var(--text-primary)] mb-3">测试结果</h2>
          {runs.length === 0 ? (
            <div className="text-sm text-[var(--text-muted)]">暂无测试记录。</div>
          ) : (
            <div className="space-y-4">
              {runs.map((run) => (
                <div key={run.id} className="rounded-lg border border-[var(--border)] overflow-hidden">
                  <div className="px-3 py-2 bg-gray-50 dark:bg-gray-800/60 border-b border-[var(--border)]">
                    <div className="text-sm text-[var(--text-primary)] font-medium">
                      {run.skillName} ({run.skillId})
                    </div>
                    <div className="text-xs text-[var(--text-muted)] mt-0.5">
                      开始: {formatDateTime(run.startedAt)} · 结束: {formatDateTime(run.finishedAt)} · 成功 {run.passed} / 失败 {run.failed}
                    </div>
                    <div className="text-xs text-[var(--text-secondary)] mt-1 whitespace-pre-wrap">测试内容：{run.content || "(empty)"}</div>
                  </div>
                  <div className="p-3 space-y-3">
                    {run.steps.map((step) => (
                      <div key={step.id} className="rounded-lg border border-[var(--border)] p-3">
                        <div className="flex items-center justify-between gap-2">
                          <div className="text-xs text-[var(--text-primary)] font-medium">
                            {step.target.label} · {step.phase}
                          </div>
                          <div className="flex items-center gap-2">
                            <span
                              className={`inline-flex px-2 py-0.5 rounded text-[10px] ${
                                step.ok
                                  ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300"
                                  : "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-300"
                              }`}
                            >
                              {step.ok ? "成功" : "失败"}
                            </span>
                            <span className="text-[10px] text-[var(--text-muted)]">{step.elapsedMs} ms</span>
                          </div>
                        </div>
                        <div className="mt-2 grid grid-cols-1 lg:grid-cols-2 gap-3">
                          <div>
                            <div className="text-[11px] text-[var(--text-muted)] mb-1">测试请求内容</div>
                            <pre className="text-[11px] p-2 rounded border border-[var(--border)] bg-[var(--bg)] overflow-x-auto whitespace-pre-wrap">
                              {step.request.content}
                            </pre>
                          </div>
                          <div>
                            <div className="text-[11px] text-[var(--text-muted)] mb-1">测试结果</div>
                            <pre className="text-[11px] p-2 rounded border border-[var(--border)] bg-[var(--bg)] overflow-x-auto whitespace-pre-wrap">
                              {toPrettyJson(step.response)}
                            </pre>
                            {step.error ? <div className="text-[11px] text-red-500 mt-1">错误：{step.error}</div> : null}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
