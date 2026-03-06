"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AgentConfigForm } from "@/components/AgentConfigForm";
import { listAgentInstances, deleteAgentInstance, type AgentInstance } from "@/lib/api";
import { IconChevronLeft, IconChat, IconLoader } from "@/components/icons";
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

export default function NewAgentPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { toast } = useToast();
  const typeFromUrl = searchParams.get("type") || undefined;
  const [existingOfType, setExistingOfType] = useState<AgentInstance[]>([]);
  const [loading, setLoading] = useState(!!typeFromUrl);

  const loadExisting = useCallback(() => {
    if (!typeFromUrl) return;
    setLoading(true);
    listAgentInstances("my")
      .then((r) => {
        const list = (r.instances || []).filter((i) => i.agent_type === typeFromUrl);
        setExistingOfType(list);
      })
      .catch(() => setExistingOfType([]))
      .finally(() => setLoading(false));
  }, [typeFromUrl]);

  useEffect(() => { loadExisting(); }, [loadExisting]);

  const handleDelete = async (inst: AgentInstance) => {
    if (!confirm(`确定删除「${inst.name}」吗？`)) return;
    try {
      await deleteAgentInstance(inst.id);
      toast("已删除");
      loadExisting();
    } catch (e: any) {
      toast(e?.message || "删除失败", "error");
    }
  };

  const typeLabel = typeFromUrl ? (AGENT_TYPE_LABELS[typeFromUrl] || typeFromUrl) : "";

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-[1600px] mx-auto px-4 sm:px-6 pt-4 pb-6">
        <nav className="flex items-center gap-2 text-sm text-[var(--text-muted)] mb-2">
          <Link href="/my-agents" className="flex items-center gap-1 hover:text-[var(--text-primary)]">
            <IconChevronLeft className="w-4 h-4" /> 我的智能体
          </Link>
          <span className="text-[var(--text-muted)]">/</span>
          <span className="text-[var(--text-primary)]">{typeFromUrl ? `基于「${typeLabel}」创建` : "新建配置"}</span>
        </nav>

        <section className="mb-4 rounded-xl border border-[var(--border)] bg-white dark:bg-gray-800 px-4 py-3">
          <h1 className="text-base font-semibold text-[var(--text-primary)]">
            {typeFromUrl ? "新建该类型的智能体" : "新建智能体"}
          </h1>
          <p className="text-sm text-[var(--text-muted)] mt-1">
            先补充名称、人设与能力边界，再保存并到右侧进行试聊调优。
          </p>
        </section>

        {typeFromUrl && (
          <section className="mb-4">
            <h2 className="text-sm font-medium text-[var(--text-primary)] mb-3">已基于该类型创建的智能体</h2>
            {loading ? (
              <div className="flex items-center gap-2 py-4 text-[var(--text-muted)]">
                <IconLoader className="w-4 h-4 animate-spin" /> 加载中…
              </div>
            ) : existingOfType.length === 0 ? (
              <p className="text-sm text-[var(--text-muted)]">暂无，下方可新建一个</p>
            ) : (
              <div className="space-y-3">
                {existingOfType.map((inst) => (
                  <div key={inst.id} className="flex flex-col gap-3 sm:flex-row sm:items-center p-4 rounded-xl border border-[var(--border)] bg-white dark:bg-gray-800">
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
                          {inst.published && <span className="px-1.5 py-0.5 text-[10px] rounded bg-green-100 dark:bg-green-900/30 text-green-600">已发布</span>}
                        </div>
                        {inst.description && <p className="text-xs text-[var(--text-muted)] mt-1 break-words">{inst.description}</p>}
                      </div>
                    </div>
                    <div className="flex items-center gap-2 flex-wrap w-full sm:w-auto sm:flex-nowrap">
                      <Link href={`/my-agents/${inst.id}`} className="px-3 py-1.5 text-xs border border-[var(--border)] rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700 whitespace-nowrap">配置</Link>
                      <Link href={`/chat?instance_id=${inst.id}`} className="px-3 py-1.5 text-xs bg-[var(--primary)] text-white rounded-lg hover:opacity-90 whitespace-nowrap">对话</Link>
                      <button type="button" onClick={() => handleDelete(inst)} className="px-3 py-1.5 text-xs text-red-500 border border-red-200 dark:border-red-800 rounded-lg hover:bg-red-50 dark:hover:bg-red-900/20 whitespace-nowrap">删除</button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

        <AgentConfigForm
          mode="create"
          initialType={typeFromUrl}
          onSuccess={(inst) => router.push(`/my-agents/${inst.id}`)}
          onCancel={() => router.push("/my-agents")}
        />
      </div>
    </div>
  );
}
