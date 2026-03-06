"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  getSystemModels,
  addOrUpdateLLMModel,
  deleteLLMModel,
  testLLMModel,
  setSystemActiveModel,
  getModelUsageAudit,
  getModelUsageSummary,
  type SystemModel,
  type LLMModelCreatePayload,
  type ModelUsageAuditItem,
} from "@/lib/api";
import { IconSettings, IconPlus, IconLoader } from "@/components/icons";
import { ConfigBackLink } from "@/components/ConfigBackLink";
import { useToast } from "@/components/Toast";
import { type FormMode } from "./ModelFormModal";
import { ModelFormFields } from "./ModelFormFields";
import { ModelList } from "./ModelList";
import { UsageAudit } from "./UsageAudit";

const EMPTY_FORM: LLMModelCreatePayload = {
  model_id: "",
  model_name: "",
  base_url: "",
  api_key: "",
  provider: "openai",
  model: "",
  max_tokens: 4096,
  temperature: 0.1,
  supports_multimodal: true,
  model_type: "chat",
  status: "active",
};

type TimeRange = "1h" | "6h" | "24h" | "7d";

function getErrorMessage(err: unknown): string {
  if (err instanceof Error) return err.message;
  return "请求失败";
}

function toHours(range: TimeRange): number {
  if (range === "1h") return 1;
  if (range === "6h") return 6;
  if (range === "24h") return 24;
  return 24 * 7;
}

export default function LLMModelsPage() {
  const { toast } = useToast();
  const [models, setModels] = useState<SystemModel[]>([]);
  const [activeModelId, setActiveModelId] = useState<string>("");
  const [activeByType, setActiveByType] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string>("");

  const [formOpen, setFormOpen] = useState(false);
  const [formMode, setFormMode] = useState<FormMode>("add");
  const [form, setForm] = useState<LLMModelCreatePayload>({ ...EMPTY_FORM });
  const [testingId, setTestingId] = useState<string>("");
  const [saving, setSaving] = useState(false);

  const [usageLoading, setUsageLoading] = useState(false);
  const [usageRows, setUsageRows] = useState<ModelUsageAuditItem[]>([]);
  const [usageSummary, setUsageSummary] = useState<{
    total_calls: number;
    success_rate: number;
    sensitive_hit_rate: number;
    total_tokens: number;
  } | null>(null);

  const [usageFilterModelId, setUsageFilterModelId] = useState<string>("");
  const [usageFilterSensitive, setUsageFilterSensitive] = useState(false);
  const [usageFilterTimeRange, setUsageFilterTimeRange] = useState<TimeRange>("24h");
  const [usagePage, setUsagePage] = useState(1);
  const usagePageSize = 20;
  const [activeTab, setActiveTab] = useState<"models" | "usage">("models");

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError("");
    try {
      const r = await getSystemModels();
      setModels(r.models || []);
      setActiveModelId(r.active_model_id || "");
      setActiveByType(r.active_model_ids_by_type || {});
    } catch (e: unknown) {
      const msg = getErrorMessage(e);
      setLoadError(msg);
      toast(`加载模型列表失败：${msg}`, "error");
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    load();
  }, [load]);

  const loadUsage = useCallback(async () => {
    setUsageLoading(true);
    try {
      const hours = toHours(usageFilterTimeRange);
      const [rows, summary] = await Promise.all([
        getModelUsageAudit({
          limit: 500,
          model_id: usageFilterModelId || undefined,
          sensitive_only: usageFilterSensitive,
        }),
        getModelUsageSummary({ hours, model_id: usageFilterModelId || undefined }),
      ]);
      setUsageRows(rows.items || []);
      setUsageSummary(summary);
    } catch (e: unknown) {
      toast(`加载调用记录失败：${getErrorMessage(e)}`, "error");
    } finally {
      setUsageLoading(false);
    }
  }, [toast, usageFilterModelId, usageFilterSensitive, usageFilterTimeRange]);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadUsage();
      setUsagePage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [loadUsage]);

  const openAdd = () => {
    setFormMode("add");
    setForm({ ...EMPTY_FORM });
    setFormOpen(true);
  };

  const openEdit = (m: SystemModel) => {
    setFormMode("edit");
    setForm({
      model_id: m.model_id,
      model_name: m.model_name || "",
      base_url: m.base_url || "",
      api_key: "",
      provider: m.provider || "openai",
      model: m.model || "",
      max_tokens: m.max_tokens ?? 4096,
      temperature: m.temperature ?? 0.1,
      supports_multimodal: m.supports_multimodal ?? true,
      model_type: m.model_type || "chat",
      status: m.status || "active",
    });
    setFormOpen(true);
  };

  const handleSave = async () => {
    if (!form.model_id?.trim() || !form.model_name?.trim() || !form.base_url?.trim()) {
      toast("请填写 model_id、显示名称、Base URL", "error");
      return;
    }
    setSaving(true);
    try {
      await addOrUpdateLLMModel(form);
      toast("保存成功", "success");
      setFormOpen(false);
      setForm({ ...EMPTY_FORM });
      await load();
    } catch (e: unknown) {
      toast(getErrorMessage(e), "error");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (modelId: string) => {
    if (!confirm(`确定删除大模型 "${modelId}" 吗？`)) return;
    try {
      await deleteLLMModel(modelId);
      toast("已删除", "success");
      await load();
    } catch (e: unknown) {
      toast(getErrorMessage(e), "error");
    }
  };

  const handleTest = async (modelId: string) => {
    setTestingId(modelId);
    try {
      const r = await testLLMModel(modelId);
      if (r.ok) toast(`联通性正常：${r.message}`, "success");
      else {
        const msg = r.fix_suggestion ? `${r.message}\n建议：${r.fix_suggestion}` : r.message;
        toast(`测试失败：${msg}`, "error");
      }
    } catch (e: unknown) {
      toast(getErrorMessage(e), "error");
    } finally {
      setTestingId("");
    }
  };

  const handleSetActive = async (modelId: string) => {
    try {
      const result = await setSystemActiveModel(modelId);
      toast("已设为当前活动模型", "success");
      setActiveModelId(result.active_model_id || modelId);
      if (result.active_model_ids_by_type) {
        setActiveByType(result.active_model_ids_by_type);
      }
      await load();
    } catch (e: unknown) {
      toast(getErrorMessage(e), "error");
    }
  };

  const usageSummaryView = useMemo(() => {
    if (!usageSummary) return null;
    return {
      total_calls: usageSummary.total_calls,
      success_rate: usageSummary.success_rate,
      sensitive_hit_rate: usageSummary.sensitive_hit_rate,
      total_tokens: usageSummary.total_tokens,
    };
  }, [usageSummary]);

  return (
    <div className="h-full overflow-y-auto bg-[var(--bg)] text-[var(--text-primary)]">
      <ConfigBackLink />
      <div className="relative max-w-5xl mx-auto px-4 py-6">
        <div className="mb-6">
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <IconSettings className="w-6 h-6 text-[var(--primary)]" /> 大模型管理
          </h1>
          <p className="text-sm text-[var(--text-secondary)] mt-1">
            配置大模型接入（Base URL、API Key）、测试联通性并设置活动模型。智能体中的「模型配置」将从此处获取可选模型。每种类型（对话/视觉/文生视频等）可各选一个活动模型。
          </p>
        </div>

        <div className="mb-4 inline-flex rounded-lg border border-[var(--border)] bg-[var(--bg-elevated)] p-1">
          <button
            type="button"
            onClick={() => setActiveTab("models")}
            className={`px-3 py-1.5 text-sm rounded-md ${
              activeTab === "models"
                ? "bg-[var(--primary)] text-white"
                : "text-[var(--text-secondary)] hover:bg-[var(--bg)]"
            }`}
          >
            大模型配置
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("usage")}
            className={`px-3 py-1.5 text-sm rounded-md ${
              activeTab === "usage"
                ? "bg-[var(--primary)] text-white"
                : "text-[var(--text-secondary)] hover:bg-[var(--bg)]"
            }`}
          >
            调用记录
          </button>
        </div>

        {activeTab === "models" && !formOpen && (
          <div className="flex items-center justify-between gap-4 mb-4">
            <p className="text-sm text-[var(--text-muted)]">
              当前活动模型：<span className="font-medium text-[var(--text-primary)]">{activeModelId || "—"}</span>
            </p>
            <button
              type="button"
              onClick={openAdd}
              className="inline-flex items-center gap-2 px-3 py-2 border border-[var(--border)] rounded-lg text-sm hover:bg-[var(--bg-elevated)]"
            >
              <IconPlus className="w-4 h-4" /> 添加大模型
            </button>
          </div>
        )}

        {activeTab === "models" && formOpen ? (
          <section className="mb-8 rounded-xl border border-[var(--border)] bg-[var(--bg-white)] dark:bg-[var(--bg-elevated)] p-5 shadow-sm">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-lg font-semibold text-[var(--text-primary)]">
                {formMode === "edit" ? `编辑：${form.model_id}` : "添加大模型"}
              </h2>
              <button
                type="button"
                onClick={() => { setFormOpen(false); setForm({ ...EMPTY_FORM }); }}
                className="text-sm text-[var(--text-muted)] hover:text-[var(--text-primary)]"
              >
                返回列表
              </button>
            </div>
            <div className="mb-4">
              <ModelFormFields
                form={form}
                mode={formMode}
                onChange={(patch) => setForm((prev) => ({ ...prev, ...patch }))}
              />
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={handleSave}
                disabled={saving}
                className="px-4 py-2 bg-[var(--primary)] text-white rounded-lg text-sm hover:opacity-90 disabled:opacity-50 flex items-center gap-2"
              >
                {saving && <IconLoader className="w-4 h-4 animate-spin" />}
                保存
              </button>
              <button
                type="button"
                onClick={() => { setFormOpen(false); setForm({ ...EMPTY_FORM }); }}
                className="px-4 py-2 border border-[var(--border)] rounded-lg text-sm hover:bg-[var(--bg)]"
              >
                取消
              </button>
            </div>
          </section>
        ) : null}

        {activeTab === "models" ? (
          loading ? (
            <div className="flex items-center justify-center py-12">
              <IconLoader className="w-8 h-8 animate-spin text-[var(--text-muted)]" />
            </div>
          ) : loadError ? (
            <div className="p-4 rounded-xl border border-red-300 bg-red-50 text-red-700 text-sm">
              <p>模型列表加载失败：{loadError}</p>
              <button
                type="button"
                onClick={load}
                className="mt-2 px-3 py-1.5 text-xs border border-red-300 rounded-lg hover:bg-red-100"
              >
                重试
              </button>
            </div>
          ) : models.length === 0 && !formOpen ? (
            <div className="py-12 text-center text-[var(--text-muted)]">
              <p className="text-sm">暂无大模型配置</p>
              <p className="text-xs mt-1">首次启动已从环境变量初始化千问与 Opus4.6，请刷新或点击「添加大模型」</p>
            </div>
          ) : (
            <ModelList
              models={models}
              activeByType={activeByType}
              testingId={testingId}
              onTest={handleTest}
              onSetActive={handleSetActive}
              onEdit={openEdit}
              onDelete={handleDelete}
            />
          )
        ) : (
          <UsageAudit
            rows={usageRows}
            summary={usageSummaryView}
            loading={usageLoading}
            models={models}
            filterModelId={usageFilterModelId}
            filterSensitiveOnly={usageFilterSensitive}
            filterTimeRange={usageFilterTimeRange}
            page={usagePage}
            pageSize={usagePageSize}
            onFilterModelIdChange={(v) => {
              setUsageFilterModelId(v);
              setUsagePage(1);
            }}
            onFilterSensitiveOnlyChange={(v) => {
              setUsageFilterSensitive(v);
              setUsagePage(1);
            }}
            onFilterTimeRangeChange={(v) => {
              setUsageFilterTimeRange(v);
              setUsagePage(1);
            }}
            onPageChange={setUsagePage}
            onRefresh={loadUsage}
          />
        )}
      </div>
    </div>
  );
}
