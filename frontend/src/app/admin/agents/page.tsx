"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { listAgentInstances, updateAgentInstance, deleteAgentInstance, type AgentInstance } from "@/lib/api";
import { useAuth } from "@/components/AuthProvider";
import { useToast } from "@/components/Toast";
import { useRouter } from "next/navigation";
import { IconLoader } from "@/components/icons";

const AGENT_TYPE_LABELS: Record<string, string> = {
  db_agent: "数据库", apaas_agent: "aPaaS", browser_agent: "浏览器", mcp_agent: "MCP",
  rag_agent: "RAG", file_agent: "文件", sandbox_agent: "沙箱", api_agent: "API",
  data_clean_agent: "数据清洗", report_agent: "报告", notification_agent: "通知",
  lowcode_builder_agent: "低代码", image_gen_agent: "文生图", video_gen_agent: "文生视频",
};

export default function AdminAgentsPage() {
  const { user } = useAuth();
  const { toast } = useToast();
  const router = useRouter();
  const [instances, setInstances] = useState<AgentInstance[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (user && user.role !== "admin") router.replace("/");
  }, [user, router]);

  const load = useCallback(() => {
    listAgentInstances("all")
      .then((r) => setInstances(r.instances || []))
      .catch((e: Error) => toast(e.message, "error"))
      .finally(() => setLoading(false));
  }, [toast]);

  useEffect(() => { if (user?.role === "admin") load(); }, [user, load]);

  const setEnabled = async (inst: AgentInstance, enabled: boolean) => {
    try {
      await updateAgentInstance(inst.id, { enabled });
      toast(enabled ? "已启用" : "已停用");
      load();
    } catch (e: any) {
      toast(e.message, "error");
    }
  };

  const doDelete = async (inst: AgentInstance) => {
    if (!confirm(`确定删除「${inst.name}」？`)) return;
    try {
      await deleteAgentInstance(inst.id);
      toast("已删除");
      load();
    } catch (e: any) {
      toast(e.message, "error");
    }
  };

  if (user?.role !== "admin") return null;

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-4xl mx-auto px-4 sm:px-6 py-6">
        <h1 className="text-xl font-bold text-[var(--text-primary)] mb-2">智能体管理</h1>
        <p className="text-sm text-[var(--text-secondary)] mb-6">管理员可启用/停用、删除全部智能体实例</p>

        {loading ? (
          <div className="flex justify-center py-20"><IconLoader className="w-8 h-8 text-[var(--primary)] animate-spin" /></div>
        ) : (
          <div className="space-y-3">
            {instances.map((inst) => (
              <div key={inst.id} className="flex items-center gap-4 p-4 rounded-xl border border-[var(--border)] bg-white dark:bg-gray-800">
                <div className="flex-1 min-w-0">
                  <span className="font-medium text-sm">{inst.name}</span>
                  <span className="ml-2 text-xs text-[var(--text-muted)]">{AGENT_TYPE_LABELS[inst.agent_type] || inst.agent_type}</span>
                  <span className="ml-2 text-xs text-[var(--text-muted)]">· {inst.created_by}</span>
                  <div className="flex gap-2 mt-1">
                    {inst.published && <span className="px-1.5 py-0.5 text-[10px] rounded bg-green-100 dark:bg-green-900/30 text-green-600">供 Main 使用</span>}
                    {inst.enabled ? (
                      <span className="px-1.5 py-0.5 text-[10px] rounded bg-green-100 dark:bg-green-900/30 text-green-600">已启用</span>
                    ) : (
                      <span className="px-1.5 py-0.5 text-[10px] rounded bg-red-100 dark:bg-red-900/30 text-red-600">已停用</span>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => setEnabled(inst, !inst.enabled)}
                    className="px-3 py-1.5 text-xs border border-[var(--border)] rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700"
                  >
                    {inst.enabled ? "停用" : "启用"}
                  </button>
                  <Link href={`/chat?instance_id=${inst.id}`} className="px-3 py-1.5 text-xs bg-[var(--primary)] text-white rounded-lg" title="单实例对话：仅使用此智能体实例">单实例对话</Link>
                  <button onClick={() => doDelete(inst)} className="px-3 py-1.5 text-xs text-red-500 border border-red-200 dark:border-red-800 rounded-lg">删除</button>
                </div>
              </div>
            ))}
            {instances.length === 0 && <p className="text-sm text-[var(--text-muted)]">暂无智能体实例</p>}
          </div>
        )}
      </div>
    </div>
  );
}
