"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  listAgentInstances,
  updateAgentInstance,
  deleteAgentInstance,
  type AgentInstance,
} from "@/lib/api";
import { IconPlus, IconLoader, IconChat } from "@/components/icons";
import { SkeletonAgentItem } from "@/components/Skeleton";
import { ConfigBackLink } from "@/components/ConfigBackLink";
import { useToast } from "@/components/Toast";

const AGENT_TYPE_LABELS: Record<string, string> = {
  db_agent: "数据库智能体",
  apaas_agent: "aPaaS 智能体",
  browser_agent: "浏览器智能体",
  mcp_agent: "MCP 智能体",
  rag_agent: "RAG 知识库智能体",
  file_agent: "文件智能体",
  sandbox_agent: "沙箱智能体",
  api_agent: "API 智能体",
  data_clean_agent: "数据清洗智能体",
  report_agent: "报告智能体",
  notification_agent: "通知智能体",
  lowcode_builder_agent: "低代码搭建智能体",
  image_gen_agent: "文生图智能体",
  video_gen_agent: "文生视频智能体",
};

type MainFilter = "all" | "main" | "not_main";
type SortMode = "updated_desc" | "name_asc" | "created_desc" | "exec_desc";
type GroupFilter = "all" | "system" | "custom";

function errorMessage(err: unknown, fallback: string): string {
  if (err && typeof err === "object" && "message" in err && typeof (err as { message?: unknown }).message === "string") {
    return (err as { message: string }).message;
  }
  return fallback;
}

function safeCount(v: unknown): number {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
}

function capabilityTags(inst: AgentInstance): string[] {
  const cfg = inst.config || {};
  const tags = [
    { label: "DB", count: (cfg.bound_datasources || []).length },
    { label: "aPaaS", count: (cfg.bound_apaas || []).length },
    { label: "MCP", count: (cfg.bound_mcp || []).length },
    { label: "Browser", count: (cfg.bound_browser || []).length },
    { label: "KB", count: (cfg.bound_knowledge || []).length },
    { label: "Skills", count: (cfg.skills || []).length },
  ];
  return tags.filter((t) => t.count > 0).map((t) => `${t.label}×${t.count}`);
}

function isSystemDefault(inst: AgentInstance): boolean {
  const createdBy = (inst.created_by || "").toLowerCase();
  const name = (inst.name || "").toUpperCase();
  return createdBy === "system" || createdBy === "marsagent" || name.includes("AUTO_") || name.startsWith("SYSTEM_");
}

export default function MyAgentsPage() {
  const searchParams = useSearchParams();
  const { toast } = useToast();

  const [myList, setMyList] = useState<AgentInstance[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchText, setSearchText] = useState("");
  const [filterType, setFilterType] = useState("");
  const [filterMain, setFilterMain] = useState<MainFilter>("all");
  const [sortMode, setSortMode] = useState<SortMode>("updated_desc");
  const [groupFilter, setGroupFilter] = useState<GroupFilter>("all");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [batchLoading, setBatchLoading] = useState(false);

  const typeFromUrl = (searchParams.get("type") || "").trim();
  useEffect(() => {
    if (typeFromUrl) setFilterType(typeFromUrl);
  }, [typeFromUrl]);

  const load = useCallback(() => {
    setLoading(true);
    listAgentInstances("my")
      .then((r) => setMyList(r.instances || []))
      .catch((e: Error) => toast(e.message, "error"))
      .finally(() => setLoading(false));
  }, [toast]);

  useEffect(() => {
    load();
  }, [load]);

  const processedList = useMemo(() => {
    const kw = searchText.trim().toLowerCase();
    const list = myList.filter((x) => {
      if (kw) {
        const name = (x.name || "").toLowerCase();
        const desc = (x.description || "").toLowerCase();
        if (!name.includes(kw) && !desc.includes(kw)) return false;
      }
      if (filterType && x.agent_type !== filterType) return false;
      if (filterMain === "main" && !x.published) return false;
      if (filterMain === "not_main" && x.published) return false;
      if (groupFilter === "system" && !isSystemDefault(x)) return false;
      if (groupFilter === "custom" && isSystemDefault(x)) return false;
      return true;
    });

    list.sort((a, b) => {
      if (sortMode === "name_asc") return (a.name || "").localeCompare(b.name || "", "zh-CN");
      if (sortMode === "created_desc") return +new Date(b.created_at || 0) - +new Date(a.created_at || 0);
      if (sortMode === "exec_desc") return safeCount(b.execution_count) - safeCount(a.execution_count);
      return +new Date(b.updated_at || 0) - +new Date(a.updated_at || 0);
    });
    return list;
  }, [myList, searchText, filterType, filterMain, groupFilter, sortMode]);

  useEffect(() => {
    setSelectedIds((prev) => prev.filter((id) => processedList.some((x) => x.id === id)));
  }, [processedList]);

  const allSelected = processedList.length > 0 && selectedIds.length === processedList.length;

  const toggleUseByMain = async (inst: AgentInstance, target?: boolean) => {
    try {
      const next = typeof target === "boolean" ? target : !inst.published;
      await updateAgentInstance(inst.id, { published: next });
      toast(next ? "已开启：可被 Main 调用" : "已关闭：Main 将不再调用");
      load();
    } catch (e: unknown) {
      toast(errorMessage(e, "操作失败"), "error");
    }
  };

  const doDelete = async (inst: AgentInstance) => {
    if (!confirm(`确定删除「${inst.name}」吗？`)) return;
    try {
      await deleteAgentInstance(inst.id);
      toast("已删除");
      load();
    } catch (e: unknown) {
      toast(errorMessage(e, "删除失败"), "error");
    }
  };

  const doBatchToggleMain = async (target: boolean) => {
    if (selectedIds.length === 0) return;
    setBatchLoading(true);
    try {
      await Promise.all(
        selectedIds.map((id) => {
          const found = myList.find((x) => x.id === id);
          if (!found || found.published === target) return Promise.resolve();
          return updateAgentInstance(id, { published: target });
        })
      );
      toast(target ? "批量开启成功" : "批量关闭成功");
      setSelectedIds([]);
      load();
    } catch (e: unknown) {
      toast(errorMessage(e, "批量操作失败"), "error");
    } finally {
      setBatchLoading(false);
    }
  };

  const doBatchDelete = async () => {
    if (selectedIds.length === 0) return;
    if (!confirm(`确定删除选中的 ${selectedIds.length} 个智能体吗？`)) return;
    setBatchLoading(true);
    try {
      await Promise.all(selectedIds.map((id) => deleteAgentInstance(id)));
      toast("批量删除完成");
      setSelectedIds([]);
      load();
    } catch (e: unknown) {
      toast(errorMessage(e, "批量删除失败"), "error");
    } finally {
      setBatchLoading(false);
    }
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-5xl mx-auto px-4 sm:px-6 py-6">
        <ConfigBackLink />
        <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0 sm:pr-4">
            <h1 className="text-xl font-bold text-[var(--text-primary)]">智能体中心</h1>
            <p className="text-sm text-[var(--text-secondary)] mt-1">
              创建并管理智能体。可按名称/类型快速筛选，支持批量设置「供 Main 使用」和批量删除。Agent-Main 仅调度同时满足「供 Main 使用」与「已启用」的实例；未启用时需联系管理员恢复。
            </p>
          </div>
          <Link href="/my-agents/new" className="inline-flex w-full sm:w-auto items-center justify-center gap-2 whitespace-nowrap px-4 py-2 rounded-lg bg-[var(--primary)] text-white text-sm font-medium hover:bg-[var(--primary-dark)]">
            <IconPlus className="w-4 h-4" /> 创建智能体
          </Link>
        </div>

        <div className="mb-4 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-2">
          <input
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            placeholder="搜索名称 / 描述"
            className="lg:col-span-2 px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-white dark:bg-gray-800"
          />
          <select
            value={filterType}
            onChange={(e) => setFilterType(e.target.value)}
            className="px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-white dark:bg-gray-800"
          >
            <option value="">全部类型</option>
            {Object.entries(AGENT_TYPE_LABELS).map(([k, v]) => (
              <option key={k} value={k}>{v}</option>
            ))}
          </select>
          <select
            value={filterMain}
            onChange={(e) => setFilterMain(e.target.value as MainFilter)}
            className="px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-white dark:bg-gray-800"
          >
            <option value="all">全部状态</option>
            <option value="main">仅供 Main</option>
            <option value="not_main">仅未供 Main</option>
          </select>
          <select
            value={sortMode}
            onChange={(e) => setSortMode(e.target.value as SortMode)}
            className="px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-white dark:bg-gray-800"
          >
            <option value="updated_desc">按最近更新</option>
            <option value="created_desc">按创建时间</option>
            <option value="name_asc">按名称</option>
            <option value="exec_desc">按执行次数</option>
          </select>
        </div>
        <div className="mb-4 inline-flex rounded-lg border border-[var(--border)] overflow-hidden">
          {([
            ["all", "全部"],
            ["system", "系统默认"],
            ["custom", "自定义"],
          ] as Array<[GroupFilter, string]>).map(([k, label]) => (
            <button
              key={k}
              type="button"
              onClick={() => setGroupFilter(k)}
              className={`px-3 py-1.5 text-sm ${
                groupFilter === k
                  ? "bg-[var(--primary)] text-white"
                  : "bg-white dark:bg-gray-800 text-[var(--text-secondary)] hover:bg-gray-50 dark:hover:bg-gray-700"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="mb-4 rounded-xl border border-[var(--border)] bg-white dark:bg-gray-800 px-4 py-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
          <p className="text-sm text-[var(--text-secondary)]">
            共 {myList.length} 个 · 当前结果 {processedList.length} 个 · 已选 {selectedIds.length} 个
          </p>
          <div className="flex items-center gap-2 flex-wrap">
            <button
              type="button"
              disabled={batchLoading || selectedIds.length === 0}
              onClick={() => doBatchToggleMain(true)}
              className="px-3 py-1.5 text-xs rounded-lg border border-green-300 text-green-700 disabled:opacity-50"
            >
              批量设为供 Main
            </button>
            <button
              type="button"
              disabled={batchLoading || selectedIds.length === 0}
              onClick={() => doBatchToggleMain(false)}
              className="px-3 py-1.5 text-xs rounded-lg border border-[var(--border)] disabled:opacity-50"
            >
              批量取消供 Main
            </button>
            <button
              type="button"
              disabled={batchLoading || selectedIds.length === 0}
              onClick={doBatchDelete}
              className="px-3 py-1.5 text-xs rounded-lg border border-red-200 text-red-600 disabled:opacity-50"
            >
              批量删除
            </button>
          </div>
        </div>

        {loading ? (
          <div className="space-y-3">
            {Array.from({ length: 4 }).map((_, i) => (
              <SkeletonAgentItem key={i} />
            ))}
          </div>
        ) : processedList.length === 0 ? (
          <p className="text-sm text-[var(--text-muted)]">暂无符合条件的智能体。</p>
        ) : (
          <section>
            <div className="mb-2">
              <label className="inline-flex items-center gap-2 text-sm text-[var(--text-secondary)]">
                <input
                  type="checkbox"
                  checked={allSelected}
                  onChange={(e) => {
                    if (e.target.checked) setSelectedIds(processedList.map((x) => x.id));
                    else setSelectedIds([]);
                  }}
                />
                全选当前结果
              </label>
            </div>
            <div className="space-y-3">
              {processedList.map((inst) => {
                const tags = capabilityTags(inst);
                const isSelected = selectedIds.includes(inst.id);
                return (
                  <div key={inst.id} className="flex flex-col gap-3 sm:flex-row sm:items-center p-4 rounded-xl border border-[var(--border)] bg-white dark:bg-gray-800">
                    <label className="inline-flex items-center pt-1 sm:pt-0">
                      <input
                        type="checkbox"
                        checked={isSelected}
                        onChange={(e) =>
                          setSelectedIds((prev) =>
                            e.target.checked ? [...prev, inst.id] : prev.filter((x) => x !== inst.id)
                          )
                        }
                      />
                    </label>
                    <div className="flex items-start gap-3 min-w-0 flex-1">
                      {(inst.config?.avatar || "").trim() ? (
                        <img src={inst.config!.avatar} alt="" className="w-10 h-10 rounded-full object-cover border border-[var(--border)] flex-shrink-0" onError={(e) => { (e.target as HTMLImageElement).style.display = "none"; }} />
                      ) : (
                        <div className="w-10 h-10 rounded-full bg-[var(--primary)]/20 flex items-center justify-center flex-shrink-0">
                          <IconChat className="w-5 h-5 text-[var(--primary)]" />
                        </div>
                      )}
                      <div className="flex-1 min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-medium text-sm break-words">{inst.name}</span>
                          <span className="px-1.5 py-0.5 text-[10px] rounded bg-gray-100 dark:bg-gray-700 text-[var(--text-muted)]">
                            {AGENT_TYPE_LABELS[inst.agent_type] || inst.agent_type}
                          </span>
                          {inst.published && <span className="px-1.5 py-0.5 text-[10px] rounded bg-green-100 dark:bg-green-900/30 text-green-600">供 Main 使用</span>}
                          {inst.enabled ? (
                            <span className="px-1.5 py-0.5 text-[10px] rounded bg-green-100 dark:bg-green-900/30 text-green-600">已启用</span>
                          ) : (
                            <span className="px-1.5 py-0.5 text-[10px] rounded bg-red-100 dark:bg-red-900/30 text-red-600">已停用</span>
                          )}
                          <Link
                            href={`/my-agents/${inst.id}/logs`}
                            className="px-1.5 py-0.5 text-[10px] rounded bg-blue-50 dark:bg-blue-900/20 text-blue-700 hover:underline"
                            title="查看执行日志"
                          >
                            执行 {safeCount(inst.execution_count)} 次
                          </Link>
                        </div>
                        {inst.description && <p className="text-xs text-[var(--text-muted)] mt-1 break-words">{inst.description}</p>}
                        {inst.responsibility && (
                          <p className="text-xs text-[var(--text-secondary)] mt-1 break-words">
                            职责：{inst.responsibility}
                          </p>
                        )}
                        {tags.length > 0 && (
                          <div className="mt-2 flex flex-wrap gap-1.5">
                            {tags.map((tag) => (
                              <span key={tag} className="px-1.5 py-0.5 text-[10px] rounded bg-[var(--bg)] border border-[var(--border)] text-[var(--text-secondary)]">
                                {tag}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                    <div className="flex items-center gap-2 flex-wrap w-full sm:w-auto sm:flex-nowrap">
                      <button
                        onClick={() => toggleUseByMain(inst)}
                        className={`px-3 py-1.5 text-xs rounded-lg border transition-colors whitespace-nowrap ${
                          inst.published
                            ? "border-green-300 dark:border-green-700 bg-green-50 dark:bg-green-900/20 text-green-700 dark:text-green-400"
                            : "border-[var(--border)] hover:bg-gray-50 dark:hover:bg-gray-700"
                        }`}
                        title={inst.published ? "关闭后 Main 将不再调用此智能体" : "开启后可被 Agent-Main 在智能对话中调用"}
                      >
                        {inst.published ? "供 Main 使用" : "不供 Main 使用"}
                      </button>
                      <Link href={`/my-agents/${inst.id}`} className="px-3 py-1.5 text-xs border border-[var(--border)] rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700 whitespace-nowrap">配置</Link>
                      <Link href={`/chat?instance_id=${inst.id}`} className="px-3 py-1.5 text-xs bg-[var(--primary)] text-white rounded-lg hover:opacity-90 whitespace-nowrap" title="单实例对话：仅使用此智能体实例">单实例对话</Link>
                      <button onClick={() => doDelete(inst)} className="px-3 py-1.5 text-xs text-red-500 border border-red-200 dark:border-red-800 rounded-lg hover:bg-red-50 dark:hover:bg-red-900/20 whitespace-nowrap">删除</button>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
