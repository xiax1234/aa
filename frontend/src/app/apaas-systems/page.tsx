"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  getAPaaSSystems,
  setAPaaSSystemEnabled,
  testAPaaSSystem,
  deleteAPaaSSystem,
  type APaaSSystemView,
} from "@/lib/api";
import { useAuth } from "@/components/AuthProvider";
import { useToast } from "@/components/Toast";
import { useRouter } from "next/navigation";
import { IconLoader } from "@/components/icons";

export default function APaaSSystemsPage() {
  const { user } = useAuth();
  const { toast } = useToast();
  const router = useRouter();
  const [systems, setSystems] = useState<APaaSSystemView[]>([]);
  const [loading, setLoading] = useState(true);
  const [togglingId, setTogglingId] = useState<string | null>(null);
  const [testingId, setTestingId] = useState<string | null>(null);

  const load = useCallback(() => {
    getAPaaSSystems()
      .then((r) => setSystems(r.systems || []))
      .catch((e: Error) => toast(e.message, "error"))
      .finally(() => setLoading(false));
  }, [toast]);

  useEffect(() => {
    if (user?.role !== "admin") {
      router.replace("/config");
      return;
    }
    load();
  }, [user, router, load]);

  const setEnabled = async (s: APaaSSystemView, enabled: boolean) => {
    setTogglingId(s.id);
    try {
      await setAPaaSSystemEnabled(s.id, enabled);
      toast(enabled ? "已启用" : "已停用");
      load();
    } catch (e: any) {
      toast(e.message || "操作失败", "error");
    } finally {
      setTogglingId(null);
    }
  };

  const doTest = async (s: APaaSSystemView) => {
    setTestingId(s.id);
    try {
      const res = await testAPaaSSystem(s.id);
      if (res?.connected) toast("连接成功");
      else toast(res?.error || "连接失败", "error");
    } catch (e: any) {
      toast(e.message || "测试失败", "error");
    } finally {
      setTestingId(null);
    }
  };

  const doDelete = async (s: APaaSSystemView) => {
    if (!confirm(`确定删除「${s.name}」？删除后智能体绑定需重新配置。`)) return;
    try {
      await deleteAPaaSSystem(s.id);
      toast("已删除");
      load();
    } catch (e: any) {
      toast(e.message || "删除失败", "error");
    }
  };

  if (user?.role !== "admin") return null;

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-4xl mx-auto px-4 sm:px-6 py-6">
        <div className="flex items-center gap-4 mb-6">
          <Link href="/config" className="text-sm text-[var(--text-muted)] hover:text-[var(--primary)]">← 能力接入</Link>
          <h1 className="text-xl font-bold text-[var(--text-primary)]">aPaaS 系统</h1>
        </div>
        <p className="text-sm text-[var(--text-secondary)] mb-6">
          基于 aPaaS（低代码）的应用在此统一配置。未启用的系统不会出现在智能体「绑定 aPaaS」的可用列表中，已绑定该系统的智能体执行时会报未就绪。
        </p>

        {loading ? (
          <div className="flex justify-center py-20"><IconLoader className="w-8 h-8 text-[var(--primary)] animate-spin" /></div>
        ) : (
          <div className="space-y-4">
            {systems.map((s) => (
              <div key={s.id} className="p-4 rounded-xl border border-[var(--border)] bg-white dark:bg-gray-800">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="font-medium text-[var(--text-primary)]">{s.name}</div>
                    <div className="flex flex-wrap gap-2 mt-2">
                      <span className="px-1.5 py-0.5 text-[10px] rounded bg-gray-100 dark:bg-gray-700 text-[var(--text-muted)]">{s.id}</span>
                      {s.enabled !== false ? (
                        <span className="px-1.5 py-0.5 text-[10px] rounded bg-green-100 dark:bg-green-900/30 text-green-600">已启用</span>
                      ) : (
                        <span className="px-1.5 py-0.5 text-[10px] rounded bg-red-100 dark:bg-red-900/30 text-red-600">已停用</span>
                      )}
                      {s.has_password && <span className="px-1.5 py-0.5 text-[10px] rounded bg-blue-100 dark:bg-blue-900/30 text-blue-600">已配置密码</span>}
                      {s.credential_active && <span className="px-1.5 py-0.5 text-[10px] rounded bg-emerald-100 dark:bg-emerald-900/30 text-emerald-600">已配置凭证</span>}
                      {(s.suggested_skills?.length ?? 0) > 0 && (
                        <span className="px-1.5 py-0.5 text-[10px] rounded bg-gray-100 dark:bg-gray-700 text-[var(--text-muted)]">Skills {(s.suggested_skills?.length ?? 0)} 个</span>
                      )}
                    </div>
                    <div className="mt-2 text-xs text-[var(--text-muted)] truncate" title={s.url}>{s.url}</div>
                    {s.username_masked && <div className="mt-0.5 text-xs text-[var(--text-muted)]">auth=legacy_password user={s.username_masked}</div>}
                  </div>
                  <div className="flex items-center gap-2 flex-shrink-0">
                    <button
                      type="button"
                      onClick={() => setEnabled(s, !(s.enabled !== false))}
                      disabled={togglingId === s.id}
                      className="px-3 py-1.5 text-xs border border-[var(--border)] rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700 disabled:opacity-50"
                    >
                      {togglingId === s.id ? "…" : (s.enabled !== false ? "停用" : "启用")}
                    </button>
                    <button
                      type="button"
                      onClick={() => doTest(s)}
                      disabled={testingId === s.id}
                      className="px-3 py-1.5 text-xs bg-green-600 text-white rounded-lg hover:bg-green-700 disabled:opacity-50"
                    >
                      {testingId === s.id ? "测试中…" : "测试"}
                    </button>
                    <button
                      type="button"
                      onClick={() => doDelete(s)}
                      className="px-3 py-1.5 text-xs text-red-500 border border-red-200 dark:border-red-800 rounded-lg hover:bg-red-50 dark:hover:bg-red-900/20"
                    >
                      删除
                    </button>
                  </div>
                </div>
              </div>
            ))}
            {systems.length === 0 && <p className="text-sm text-[var(--text-muted)]">暂无 aPaaS 系统，请通过能力接入或自动接入添加。</p>}
          </div>
        )}
      </div>
    </div>
  );
}
