"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useParams } from "next/navigation";
import { getAgentInstance, updateAgentInstance, type AgentInstance } from "@/lib/api";
import { AgentConfigForm } from "@/components/AgentConfigForm";
import { IconChevronLeft, IconLoader } from "@/components/icons";
import { useToast } from "@/components/Toast";

export default function EditAgentPage() {
  const router = useRouter();
  const params = useParams();
  const { toast } = useToast();
  const id = typeof params?.id === "string" ? params.id : "";
  const [instance, setInstance] = useState<AgentInstance | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    if (!id) {
      setLoading(false);
      setError("缺少实例 ID");
      return;
    }
    setLoading(true);
    setError(null);
    getAgentInstance(id)
      .then(setInstance)
      .catch((e: Error) => setError(e.message || "加载失败"))
      .finally(() => setLoading(false));
  }, [id]);

  useEffect(() => { load(); }, [load]);

  const handlePublish = useCallback(async () => {
    if (!instance) return;
    try {
      await updateAgentInstance(instance.id, { published: !instance.published });
      toast(instance.published ? "已下架" : "已发布");
      load();
    } catch (e: any) {
      toast(e.message || "操作失败", "error");
    }
  }, [instance, toast, load]);

  if (loading) {
    return (
      <div className="h-full flex items-center justify-center">
        <IconLoader className="w-8 h-8 text-[var(--primary)] animate-spin" />
      </div>
    );
  }
  if (error || !instance) {
    return (
      <div className="h-full overflow-y-auto">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 py-6">
          <p className="text-[var(--text-muted)] mb-4">{error || "实例不存在"}</p>
          <Link href="/my-agents" className="text-[var(--primary)] hover:underline">返回我的智能体</Link>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-[1600px] mx-auto px-4 sm:px-6 pt-4 pb-6">
        {/* 顶栏：面包屑 */}
        <nav className="flex flex-wrap items-center gap-2 text-sm text-[var(--text-muted)] mb-3">
          <Link href="/my-agents" className="flex items-center gap-1 hover:text-[var(--text-primary)]">
            <IconChevronLeft className="w-4 h-4" /> 我的智能体
          </Link>
          <span className="text-[var(--text-muted)]">/</span>
          <span className="text-[var(--text-primary)]">编辑：{instance.name}</span>
          {instance.published && <span className="px-1.5 py-0.5 text-[10px] rounded bg-green-100 dark:bg-green-900/30 text-green-600">供 Main 使用</span>}
          {instance.enabled ? (
            <span className="px-1.5 py-0.5 text-[10px] rounded bg-green-100 dark:bg-green-900/30 text-green-600">已启用</span>
          ) : (
            <span className="px-1.5 py-0.5 text-[10px] rounded bg-red-100 dark:bg-red-900/30 text-red-600">已停用</span>
          )}
        </nav>

        <AgentConfigForm
          mode="edit"
          instance={instance}
          onSuccess={(updated) => setInstance(updated)}
          onCancel={() => router.push("/my-agents")}
          onReset={load}
          onPublish={handlePublish}
        />
      </div>
    </div>
  );
}
