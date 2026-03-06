"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";

import { ConfigBackLink } from "@/components/ConfigBackLink";
import { useAuth } from "@/components/AuthProvider";
import { useToast } from "@/components/Toast";
import { IconClose, IconLoader, IconPlus, IconSettings } from "@/components/icons";
import {
  createSkill,
  deduplicateSkills,
  deleteSkill,
  getSkillUsage,
  listSkills,
  migrateExistingSkills,
  testAPaaSSystem,
  testAPaaSSystemCredentials,
  testOpenClawSystem,
  updateSkill,
  type SkillCenterItem,
  type SkillCenterUsageResponse,
} from "@/lib/api";

type Mode = "hidden" | "add" | "edit";

type SkillFormState = {
  id: string;
  name: string;
  description: string;
  category: string;
  tags_text: string;
  agent_types_text: string;
  operations_text: string;
  intent_scope_text: string;
  operation_mode: "read" | "write";
  requires_confirmation: boolean;
  risk_level: string;
  enabled: boolean;
  bindings_json: string;
  meta_json: string;
};

const EMPTY_FORM: SkillFormState = {
  id: "",
  name: "",
  description: "",
  category: "",
  tags_text: "",
  agent_types_text: "",
  operations_text: "",
  intent_scope_text: "",
  operation_mode: "read",
  requires_confirmation: false,
  risk_level: "",
  enabled: true,
  bindings_json: "[]",
  meta_json: "{}",
};

const PAGE_SIZE_OPTIONS = [10, 20, 50];

function getErrorMessage(err: unknown): string {
  if (err instanceof Error) return err.message;
  return "请求失败";
}

function parseCsv(text: string): string[] {
  return text
    .split(",")
    .map((x) => x.trim())
    .filter((x) => !!x);
}

function toCsv(items: string[] | undefined): string {
  return (items || []).join(", ");
}

function toPrettyJson(value: unknown, fallback: string): string {
  try {
    return JSON.stringify(value ?? JSON.parse(fallback), null, 2);
  } catch {
    return fallback;
  }
}

function getFormFromSkill(item: SkillCenterItem): SkillFormState {
  return {
    id: item.id || "",
    name: item.name || "",
    description: item.description || "",
    category: item.category || "",
    tags_text: toCsv(item.tags),
    agent_types_text: toCsv(item.agent_types),
    operations_text: toCsv(item.operations),
    intent_scope_text: toCsv(item.intent_scope),
    operation_mode: item.operation_mode === "write" ? "write" : "read",
    requires_confirmation: !!item.requires_confirmation,
    risk_level: item.risk_level || "",
    enabled: item.enabled !== false,
    bindings_json: toPrettyJson(item.bindings || [], "[]"),
    meta_json: toPrettyJson(item.meta || {}, "{}"),
  };
}

function usageMapFromPayload(usage: SkillCenterUsageResponse | null): Record<string, { total: number; config: number; instance: number }> {
  const out: Record<string, { total: number; config: number; instance: number }> = {};
  for (const item of usage?.items || []) {
    out[item.id] = {
      total: item.total_ref_count || 0,
      config: item.agent_configs_ref_count || 0,
      instance: item.agent_instances_ref_count || 0,
    };
  }
  return out;
}

export default function SkillsCenterPage() {
  const { user } = useAuth();
  const { toast } = useToast();
  const router = useRouter();

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [migrating, setMigrating] = useState(false);
  const [deduplicating, setDeduplicating] = useState(false);
  const [testingId, setTestingId] = useState<string | null>(null);
  const [items, setItems] = useState<SkillCenterItem[]>([]);
  const [usage, setUsage] = useState<SkillCenterUsageResponse | null>(null);

  const [mode, setMode] = useState<Mode>("hidden");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState<SkillFormState>({ ...EMPTY_FORM });

  const [q, setQ] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [enabledFilter, setEnabledFilter] = useState<"all" | "enabled" | "disabled">("all");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState<number>(10);
  const [openMoreId, setOpenMoreId] = useState<string | null>(null);

  useEffect(() => {
    if (user && user.role !== "admin") {
      router.replace("/");
    }
  }, [user, router]);

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const enabled = enabledFilter === "all" ? undefined : enabledFilter === "enabled";
      const [skillsRes, usageRes] = await Promise.all([
        listSkills({ q, category: categoryFilter, enabled }),
        getSkillUsage().catch(() => ({ count: 0, items: [], summary: { skills: 0, used_skills: 0 } })),
      ]);
      setItems(skillsRes.items || []);
      setUsage(usageRes);
    } catch (err: unknown) {
      toast(getErrorMessage(err) || "加载 Skills 失败", "error");
      setItems([]);
      setUsage(null);
    } finally {
      setLoading(false);
    }
  }, [categoryFilter, enabledFilter, q, toast]);

  useEffect(() => {
    reload();
  }, [reload]);

  useEffect(() => {
    setPage(1);
  }, [q, categoryFilter, enabledFilter, pageSize]);

  const usageMap = useMemo(() => usageMapFromPayload(usage), [usage]);
  const categories = useMemo(() => {
    const set = new Set<string>();
    for (const item of items) {
      const cat = String(item.category || "").trim();
      if (cat) set.add(cat);
    }
    return Array.from(set).sort();
  }, [items]);

  const totalItems = items.length;
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));
  const currentPage = Math.min(page, totalPages);
  const pageStart = totalItems === 0 ? 0 : (currentPage - 1) * pageSize + 1;
  const pageEnd = Math.min(currentPage * pageSize, totalItems);
  const pagedItems = useMemo(() => {
    const start = (currentPage - 1) * pageSize;
    return items.slice(start, start + pageSize);
  }, [items, currentPage, pageSize]);
  const pageNumbers = useMemo(() => {
    const windowSize = 5;
    const start = Math.max(1, Math.min(currentPage - Math.floor(windowSize / 2), Math.max(1, totalPages - windowSize + 1)));
    const end = Math.min(totalPages, start + windowSize - 1);
    const arr: number[] = [];
    for (let p = start; p <= end; p += 1) arr.push(p);
    return arr;
  }, [currentPage, totalPages]);

  const openCreate = () => {
    setMode("add");
    setEditingId(null);
    setForm({ ...EMPTY_FORM });
  };

  const openEdit = (item: SkillCenterItem) => {
    setMode("edit");
    setEditingId(item.id);
    setForm(getFormFromSkill(item));
  };

  const closeForm = () => {
    setMode("hidden");
    setEditingId(null);
    setForm({ ...EMPTY_FORM });
  };

  const isFormOpen = mode !== "hidden";

  useEffect(() => {
    if (!isFormOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        closeForm();
      }
    };
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [isFormOpen]);

  const buildPayload = () => {
    const bindings = JSON.parse(form.bindings_json || "[]");
    const meta = JSON.parse(form.meta_json || "{}");
    if (!Array.isArray(bindings)) {
      throw new Error("bindings JSON 必须是数组");
    }
    if (!meta || typeof meta !== "object" || Array.isArray(meta)) {
      throw new Error("meta JSON 必须是对象");
    }
    return {
      id: form.id.trim(),
      name: form.name.trim(),
      description: form.description.trim(),
      category: form.category.trim(),
      tags: parseCsv(form.tags_text),
      agent_types: parseCsv(form.agent_types_text),
      operations: parseCsv(form.operations_text),
      intent_scope: parseCsv(form.intent_scope_text),
      operation_mode: form.operation_mode,
      requires_confirmation: form.requires_confirmation,
      risk_level: form.risk_level.trim(),
      enabled: form.enabled,
      bindings,
      meta,
    };
  };

  const handleSave = async () => {
    if (!form.name.trim()) {
      toast("Skill 名称不能为空", "error");
      return;
    }
    let payload: ReturnType<typeof buildPayload>;
    try {
      payload = buildPayload();
    } catch (err: unknown) {
      toast(getErrorMessage(err) || "JSON 格式错误", "error");
      return;
    }

    setSaving(true);
    try {
      if (mode === "edit" && editingId) {
        await updateSkill(editingId, payload);
        toast("Skill 已更新", "success");
      } else {
        await createSkill(payload);
        toast("Skill 已创建", "success");
      }
      closeForm();
      await reload();
    } catch (err: unknown) {
      toast(getErrorMessage(err) || "保存失败", "error");
    } finally {
      setSaving(false);
    }
  };

  const handleToggleEnabled = async (item: SkillCenterItem) => {
    try {
      await updateSkill(item.id, { enabled: !(item.enabled !== false) });
      toast(`Skill 已${item.enabled !== false ? "停用" : "启用"}`, "success");
      await reload();
    } catch (err: unknown) {
      toast(getErrorMessage(err) || "状态更新失败", "error");
    }
  };

  const handleDelete = async (item: SkillCenterItem) => {
    if (!confirm(`确定删除 Skill「${item.name}」？`)) return;
    try {
      await deleteSkill(item.id);
      toast("Skill 已删除", "success");
      if (editingId === item.id) closeForm();
      await reload();
    } catch (err: unknown) {
      toast(getErrorMessage(err) || "删除失败", "error");
    }
  };

  type SkillBindingLike = { type?: string; id?: string; system_id?: string; name?: string };
  type SkillMetaLike = { system_id?: string };

  const inferSkillBindingType = (item: SkillCenterItem): string => {
    const category = String(item.category || "").toLowerCase();
    const tags = (item.tags || []).map((x) => String(x || "").toLowerCase());
    if (category.includes("openclaw") || tags.some((t) => t.includes("openclaw"))) return "openclaw";
    if (category.includes("apaas") || tags.some((t) => t.includes("apaas"))) return "apaas";
    return category || "";
  };

  const resolveBindingTargets = (item: SkillCenterItem): Array<{ type: string; systemId: string; label: string }> => {
    const inferredType = inferSkillBindingType(item);
    const out: Array<{ type: string; systemId: string; label: string }> = [];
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
  };

  const handleTestSkill = async (item: SkillCenterItem) => {
    const targets = resolveBindingTargets(item);
    if (!targets.length) {
      toast("该 Skill 未绑定系统，无法测试", "error");
      return;
    }
    setTestingId(item.id);
    try {
      const success: string[] = [];
      const failed: string[] = [];

      for (const target of targets) {
        if (target.type.includes("apaas")) {
          const credRes = await testAPaaSSystemCredentials(target.systemId);
          if (credRes.ok) {
            success.push(`${target.label}(凭证)`);
            continue;
          }
          const legacyRes = await testAPaaSSystem(target.systemId);
          if (legacyRes.connected) {
            success.push(`${target.label}(legacy)`);
          } else {
            failed.push(`${target.label}: ${credRes.error || legacyRes.error || "系统不可用"}`);
          }
          continue;
        }
        if (target.type.includes("openclaw")) {
          const res = await testOpenClawSystem(target.systemId);
          if ((res.status || "").toLowerCase() === "ok") {
            success.push(`${target.label}`);
          } else {
            failed.push(`${target.label}: ${res.detail || res.suggestion || "系统不可用"}`);
          }
          continue;
        }
        failed.push(`${target.label}: 暂不支持该 Skill 类型测试 (${target.type || "unknown"})`);
      }

      if (success.length > 0 && failed.length === 0) {
        toast(`测试成功（${success.length}/${targets.length}）：${success.join("，")}`, "success");
      } else if (success.length > 0) {
        toast(`部分成功（${success.length}/${targets.length}），失败：${failed.join("；")}`, "error");
      } else {
        if (failed.length > 0) {
          toast(`测试失败：${failed.join("；")}`, "error");
        } else {
          toast("测试失败：系统不可用", "error");
        }
      }
    } catch (err: unknown) {
      toast(getErrorMessage(err) || "测试失败", "error");
    } finally {
      setTestingId(null);
    }
  };

  const handleMigrateExisting = async () => {
    setMigrating(true);
    try {
      const result = await migrateExistingSkills({ dry_run: false, overwrite: false });
      toast(`迁移完成：新增 ${result.created}，更新 ${result.updated}，跳过 ${result.skipped}，失败 ${result.errors}`, result.errors > 0 ? "error" : "success");
      await reload();
    } catch (err: unknown) {
      toast(getErrorMessage(err) || "迁移失败", "error");
    } finally {
      setMigrating(false);
    }
  };

  const handleDeduplicate = async () => {
    setDeduplicating(true);
    try {
      const result = await deduplicateSkills({ dry_run: false });
      toast(`去重完成：合并组 ${result.groups}，更新 ${result.updated}，移除 ${result.removed}，失败 ${result.errors}`, result.errors > 0 ? "error" : "success");
      await reload();
    } catch (err: unknown) {
      toast(getErrorMessage(err) || "去重失败", "error");
    } finally {
      setDeduplicating(false);
    }
  };

  if (user?.role !== "admin") return null;

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
        <ConfigBackLink />
        <div className="flex items-center justify-between mb-6">
          <div>
            <h1 className="text-xl font-bold text-[var(--text-primary)] flex items-center gap-2">
              <IconSettings className="w-5 h-5 text-[var(--primary)]" /> Skills 中台
            </h1>
            <p className="text-sm text-[var(--text-secondary)] mt-1">统一管理技能词条、风险等级、确认门和引用统计</p>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handleDeduplicate}
              disabled={deduplicating}
              className="px-4 py-2 border border-[var(--border)] text-[var(--text-secondary)] text-sm rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800 disabled:opacity-60"
            >
              {deduplicating ? "去重中..." : "去重重复 Skills"}
            </button>
            <button
              onClick={handleMigrateExisting}
              disabled={migrating}
              className="px-4 py-2 border border-[var(--border)] text-[var(--text-secondary)] text-sm rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800 disabled:opacity-60"
            >
              {migrating ? "迁移中..." : "迁移存量 Skills"}
            </button>
            <button
              onClick={openCreate}
              className="flex items-center gap-1.5 px-4 py-2 bg-[var(--primary)] text-white text-sm rounded-lg hover:bg-[var(--primary-dark)]"
            >
              <IconPlus className="w-4 h-4" /> 新建 Skill
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 mb-5">
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-white)] p-4">
            <div className="text-xs text-[var(--text-muted)]">技能总数</div>
            <div className="text-xl font-semibold text-[var(--text-primary)]">{usage?.summary.skills ?? items.length}</div>
          </div>
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-white)] p-4">
            <div className="text-xs text-[var(--text-muted)]">已被引用</div>
            <div className="text-xl font-semibold text-[var(--text-primary)]">{usage?.summary.used_skills ?? 0}</div>
          </div>
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-white)] p-4">
            <div className="text-xs text-[var(--text-muted)]">启用中</div>
            <div className="text-xl font-semibold text-[var(--text-primary)]">{items.filter((x) => x.enabled !== false).length}</div>
          </div>
        </div>

        <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-white)] p-4 mb-5">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
            <input
              placeholder="搜索名称/描述/标签"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]"
            />
            <select
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-transparent outline-none focus:border-[var(--primary)]"
            >
              <option value="">全部分类</option>
              {categories.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <select
              value={enabledFilter}
              onChange={(e) => setEnabledFilter(e.target.value as "all" | "enabled" | "disabled")}
              className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-transparent outline-none focus:border-[var(--primary)]"
            >
              <option value="all">全部状态</option>
              <option value="enabled">仅启用</option>
              <option value="disabled">仅停用</option>
            </select>
            <button
              onClick={reload}
              className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm text-[var(--text-secondary)] hover:bg-gray-50 dark:hover:bg-gray-800"
            >
              刷新
            </button>
          </div>
        </div>

        <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-white)] overflow-hidden">
          <div className="px-4 py-3 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-3 text-xs text-[var(--text-secondary)]">
            <div>
              共 {totalItems} 条，当前显示 {pageStart}-{pageEnd}
            </div>
            <div className="flex items-center gap-2">
              <span>每页</span>
              <select
                value={pageSize}
                onChange={(e) => setPageSize(Number(e.target.value))}
                className="px-2 py-1 border border-[var(--border)] rounded-md bg-transparent text-xs outline-none focus:border-[var(--primary)]"
              >
                {PAGE_SIZE_OPTIONS.map((size) => (
                  <option key={size} value={size}>
                    {size}
                  </option>
                ))}
              </select>
            </div>
          </div>
          {loading ? (
            <div className="flex items-center justify-center py-12 text-[var(--text-muted)]">
              <IconLoader className="w-5 h-5 mr-2" /> 加载 Skills 中...
            </div>
          ) : items.length === 0 ? (
            <div className="py-12 text-center text-sm text-[var(--text-muted)]">暂无 Skill，点击右上角创建。</div>
          ) : (
            <div className="overflow-x-auto max-h-[60vh]">
              <table className="w-full text-sm">
                <thead className="bg-gray-50 dark:bg-gray-800/60 sticky top-0 z-10">
                  <tr className="text-left text-[var(--text-muted)]">
                    <th className="px-4 py-3 font-medium">Skill</th>
                    <th className="px-4 py-3 font-medium">模式/风险</th>
                    <th className="px-4 py-3 font-medium">引用统计</th>
                    <th className="px-4 py-3 font-medium">状态</th>
                    <th className="px-4 py-3 font-medium text-right">操作</th>
                  </tr>
                </thead>
                <tbody>
                  {pagedItems.map((item) => {
                    const refs = usageMap[item.id] || { total: 0, config: 0, instance: 0 };
                    return (
                      <tr key={item.id} className="border-t border-[var(--border)] align-top">
                        <td className="px-4 py-3">
                          <div className="font-medium text-[var(--text-primary)]">{item.name}</div>
                          <div className="text-xs text-[var(--text-muted)] mt-1">{item.id}</div>
                          {item.description ? <div className="text-xs text-[var(--text-secondary)] mt-1">{item.description}</div> : null}
                          {(item.tags || []).length > 0 ? (
                            <div className="mt-1 flex flex-wrap gap-1">
                              {(item.tags || []).slice(0, 6).map((t) => (
                                <span key={t} className="px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-700 text-[10px] text-[var(--text-muted)]">
                                  {t}
                                </span>
                              ))}
                            </div>
                          ) : null}
                        </td>
                        <td className="px-4 py-3">
                          <div className="text-xs text-[var(--text-secondary)]">mode: {item.operation_mode || "read"}</div>
                          <div className="text-xs text-[var(--text-secondary)]">risk: {item.risk_level || "-"}</div>
                          <div className="text-xs text-[var(--text-secondary)]">确认门: {item.requires_confirmation ? "是" : "否"}</div>
                          <div className="text-xs text-[var(--text-muted)] mt-1">分类: {item.category || "-"}</div>
                        </td>
                        <td className="px-4 py-3">
                          <div className="text-xs text-[var(--text-secondary)]">总引用: {refs.total}</div>
                          <div className="text-xs text-[var(--text-secondary)]">配置引用: {refs.config}</div>
                          <div className="text-xs text-[var(--text-secondary)]">实例引用: {refs.instance}</div>
                        </td>
                        <td className="px-4 py-3">
                          <button
                            type="button"
                            role="switch"
                            aria-checked={item.enabled !== false}
                            onClick={() => handleToggleEnabled(item)}
                            className={`relative inline-flex h-6 w-11 flex-shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors focus:outline-none focus:ring-2 focus:ring-[var(--primary)] focus:ring-offset-1 ${
                              item.enabled !== false ? "bg-[var(--primary)]" : "bg-gray-200 dark:bg-gray-600"
                            }`}
                            title={item.enabled !== false ? "点击停用" : "点击启用"}
                          >
                            <span
                              className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow ring-0 transition-transform ${
                                item.enabled !== false ? "translate-x-5" : "translate-x-0.5"
                              }`}
                            />
                          </button>
                          <span className="ml-2 text-xs text-[var(--text-muted)]">{item.enabled !== false ? "启用" : "停用"}</span>
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex justify-end gap-2 items-center">
                            <div className="relative">
                              <button
                                type="button"
                                onClick={() => setOpenMoreId(openMoreId === item.id ? null : item.id)}
                                className="px-2.5 py-1 rounded border border-[var(--border)] text-xs text-[var(--text-secondary)] hover:bg-gray-50 dark:hover:bg-gray-800"
                                title="测试相关"
                              >
                                更多
                              </button>
                              {openMoreId === item.id && (
                                <>
                                  <div className="fixed inset-0 z-10" aria-hidden onClick={() => setOpenMoreId(null)} />
                                  <div className="absolute right-0 top-full mt-1 z-20 py-1 min-w-[100px] rounded-lg border border-[var(--border)] bg-[var(--bg-white)] shadow-lg">
                                    <Link
                                      href={`/skills/test?skill_id=${encodeURIComponent(item.id)}`}
                                      className="block px-3 py-2 text-xs text-[var(--text-primary)] hover:bg-gray-50 dark:hover:bg-gray-800"
                                      onClick={() => setOpenMoreId(null)}
                                    >
                                      测试页（新开页）
                                    </Link>
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setOpenMoreId(null);
                                        handleTestSkill(item);
                                      }}
                                      disabled={testingId === item.id}
                                      className="w-full text-left px-3 py-2 text-xs text-[var(--text-primary)] hover:bg-gray-50 dark:hover:bg-gray-800 disabled:opacity-60"
                                    >
                                      {testingId === item.id ? "测试中..." : "接口测试"}
                                    </button>
                                  </div>
                                </>
                              )}
                            </div>
                            <button
                              onClick={() => openEdit(item)}
                              className="px-2.5 py-1 rounded border border-[var(--border)] text-xs text-[var(--text-secondary)] hover:bg-gray-50 dark:hover:bg-gray-800"
                            >
                              编辑
                            </button>
                            <button onClick={() => handleDelete(item)} className="px-2.5 py-1 rounded border border-red-300 text-xs text-red-600 hover:bg-red-50 dark:hover:bg-red-900/20">
                              删除
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          {!loading && items.length > 0 ? (
            <div className="px-4 py-3 border-t border-[var(--border)] flex flex-wrap items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setPage(Math.max(1, currentPage - 1))}
                disabled={currentPage <= 1}
                className="px-2.5 py-1 rounded border border-[var(--border)] text-xs text-[var(--text-secondary)] disabled:opacity-50 disabled:cursor-not-allowed hover:bg-gray-50 dark:hover:bg-gray-800"
              >
                上一页
              </button>
              {pageNumbers.map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => setPage(p)}
                  className={`px-2.5 py-1 rounded border text-xs ${
                    p === currentPage
                      ? "border-[var(--primary)] bg-[var(--primary)] text-white"
                      : "border-[var(--border)] text-[var(--text-secondary)] hover:bg-gray-50 dark:hover:bg-gray-800"
                  }`}
                >
                  {p}
                </button>
              ))}
              <button
                type="button"
                onClick={() => setPage(Math.min(totalPages, currentPage + 1))}
                disabled={currentPage >= totalPages}
                className="px-2.5 py-1 rounded border border-[var(--border)] text-xs text-[var(--text-secondary)] disabled:opacity-50 disabled:cursor-not-allowed hover:bg-gray-50 dark:hover:bg-gray-800"
              >
                下一页
              </button>
            </div>
          ) : null}
        </div>
      </div>

      {isFormOpen ? (
        <div className="fixed inset-0 z-50">
          <button
            type="button"
            aria-label="关闭编辑抽屉"
            onClick={closeForm}
            className="absolute inset-0 bg-slate-950/45 animate-fade-in"
          />
          <aside className="absolute inset-y-0 right-0 w-full max-w-[920px] p-2 sm:p-4">
            <div className="h-full rounded-2xl border border-[var(--border)] bg-[var(--bg-white)] shadow-2xl flex flex-col animate-drawer-in-right">
              <div className="flex items-center justify-between px-4 sm:px-5 py-4 border-b border-[var(--border)]">
                <h3 className="text-sm font-semibold text-[var(--text-primary)]">{mode === "edit" ? `编辑 Skill: ${editingId}` : "新建 Skill"}</h3>
                <button
                  type="button"
                  onClick={closeForm}
                  className="w-8 h-8 inline-flex items-center justify-center rounded-md border border-[var(--border)] text-[var(--text-secondary)] hover:bg-gray-50 dark:hover:bg-gray-800"
                >
                  <IconClose className="w-4 h-4" />
                </button>
              </div>

              <div className="flex-1 overflow-y-auto px-4 sm:px-5 py-4">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs text-[var(--text-muted)] mb-1">Skill ID（可选）</label>
                    <input
                      value={form.id}
                      onChange={(e) => setForm((p) => ({ ...p, id: e.target.value }))}
                      disabled={mode === "edit"}
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)] disabled:bg-gray-50 dark:disabled:bg-gray-700"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-[var(--text-muted)] mb-1">名称 *</label>
                    <input
                      value={form.name}
                      onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-[var(--text-muted)] mb-1">分类</label>
                    <input
                      value={form.category}
                      onChange={(e) => setForm((p) => ({ ...p, category: e.target.value }))}
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-[var(--text-muted)] mb-1">风险等级</label>
                    <input
                      value={form.risk_level}
                      onChange={(e) => setForm((p) => ({ ...p, risk_level: e.target.value }))}
                      placeholder="low / medium / high"
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]"
                    />
                  </div>
                  <div className="md:col-span-2">
                    <label className="block text-xs text-[var(--text-muted)] mb-1">描述</label>
                    <textarea
                      value={form.description}
                      onChange={(e) => setForm((p) => ({ ...p, description: e.target.value }))}
                      rows={2}
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-[var(--text-muted)] mb-1">标签（逗号分隔）</label>
                    <input
                      value={form.tags_text}
                      onChange={(e) => setForm((p) => ({ ...p, tags_text: e.target.value }))}
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-[var(--text-muted)] mb-1">可用 Agent 类型（逗号分隔）</label>
                    <input
                      value={form.agent_types_text}
                      onChange={(e) => setForm((p) => ({ ...p, agent_types_text: e.target.value }))}
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-[var(--text-muted)] mb-1">操作集合（逗号分隔）</label>
                    <input
                      value={form.operations_text}
                      onChange={(e) => setForm((p) => ({ ...p, operations_text: e.target.value }))}
                      placeholder="query, create, update"
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-[var(--text-muted)] mb-1">意图范围（逗号分隔）</label>
                    <input
                      value={form.intent_scope_text}
                      onChange={(e) => setForm((p) => ({ ...p, intent_scope_text: e.target.value }))}
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-[var(--text-muted)] mb-1">操作模式</label>
                    <select
                      value={form.operation_mode}
                      onChange={(e) => setForm((p) => ({ ...p, operation_mode: e.target.value as "read" | "write" }))}
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-transparent outline-none focus:border-[var(--primary)]"
                    >
                      <option value="read">read</option>
                      <option value="write">write</option>
                    </select>
                  </div>
                  <div className="flex items-center gap-5 text-sm pt-6">
                    <label className="inline-flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={form.requires_confirmation}
                        onChange={(e) => setForm((p) => ({ ...p, requires_confirmation: e.target.checked }))}
                      />
                      需要确认门
                    </label>
                    <label className="inline-flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={form.enabled}
                        onChange={(e) => setForm((p) => ({ ...p, enabled: e.target.checked }))}
                      />
                      启用
                    </label>
                  </div>
                  <div className="md:col-span-2">
                    <label className="block text-xs text-[var(--text-muted)] mb-1">bindings JSON（数组）</label>
                    <textarea
                      value={form.bindings_json}
                      onChange={(e) => setForm((p) => ({ ...p, bindings_json: e.target.value }))}
                      rows={4}
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-xs font-mono outline-none focus:border-[var(--primary)]"
                    />
                  </div>
                  <div className="md:col-span-2">
                    <label className="block text-xs text-[var(--text-muted)] mb-1">meta JSON（对象）</label>
                    <textarea
                      value={form.meta_json}
                      onChange={(e) => setForm((p) => ({ ...p, meta_json: e.target.value }))}
                      rows={4}
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-xs font-mono outline-none focus:border-[var(--primary)]"
                    />
                  </div>
                </div>
              </div>

              <div className="px-4 sm:px-5 py-3 border-t border-[var(--border)] flex justify-end gap-2">
                <button
                  onClick={closeForm}
                  className="px-4 py-2 rounded-lg border border-[var(--border)] text-sm text-[var(--text-secondary)] hover:bg-gray-50 dark:hover:bg-gray-800"
                >
                  取消
                </button>
                <button
                  onClick={handleSave}
                  disabled={saving}
                  className="px-4 py-2 rounded-lg bg-[var(--primary)] text-white text-sm hover:bg-[var(--primary-dark)] disabled:opacity-60"
                >
                  {saving ? "保存中..." : "保存"}
                </button>
              </div>
            </div>
          </aside>
        </div>
      ) : null}
    </div>
  );
}
