"use client";

import { useEffect, useMemo, useState } from "react";
import {
  getSavedUser,
  getAPaaSSystems,
  listUsers,
  listAPaaSBindings,
  manualBindAPaaS,
  type APaaSSystemView,
  type APaaSBindingItem,
  type UserInfo,
} from "@/lib/api";
import { IconLoader, IconSettings } from "@/components/icons";

const OPS = ["query", "create", "update", "delete"] as const;

function fmt(ts?: string) {
  if (!ts) return "-";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  return d.toLocaleString();
}

export default function AdminAPaaSBindingsPage() {
  const me = getSavedUser();
  const isAdmin = me?.role === "admin";

  const [systems, setSystems] = useState<APaaSSystemView[]>([]);
  const [users, setUsers] = useState<UserInfo[]>([]);
  const [items, setItems] = useState<APaaSBindingItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [filterSystem, setFilterSystem] = useState("");
  const [filterUser, setFilterUser] = useState("");

  const [form, setForm] = useState({
    system_id: "",
    mars_user_id: "",
    apaas_user_id: "",
    apaas_user_name: "",
    is_active: true,
    allowed_operations: ["query"] as string[],
    allowed_menu_ids_text: "",
  });

  const usersMap = useMemo(() => {
    const m = new Map<string, UserInfo>();
    for (const u of users) m.set(String(u.id), u);
    return m;
  }, [users]);

  const load = async () => {
    setLoading(true);
    try {
      const [sysRes, userRes, bindingRes] = await Promise.all([
        getAPaaSSystems(),
        listUsers(),
        listAPaaSBindings({ limit: 500 }),
      ]);
      setSystems(sysRes.systems || []);
      setUsers(userRes.users || []);
      setItems(bindingRes.items || []);
    } catch (e: any) {
      alert(e?.message || "加载失败");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!isAdmin) return;
    load();
  }, [isAdmin]);

  const filtered = useMemo(() => {
    return items.filter((x) => {
      if (filterSystem && x.system_id !== filterSystem) return false;
      if (filterUser && x.mars_user_id !== filterUser) return false;
      return true;
    });
  }, [items, filterSystem, filterUser]);

  const onSave = async () => {
    if (!form.system_id || !form.mars_user_id || !form.apaas_user_id) {
      alert("请填写系统、Mars 用户、aPaaS 用户ID");
      return;
    }
    setSaving(true);
    try {
      await manualBindAPaaS({
        tenant_id: "default",
        system_id: form.system_id,
        mars_user_id: form.mars_user_id,
        apaas_user_id: form.apaas_user_id,
        apaas_user_name: form.apaas_user_name,
        is_active: form.is_active,
        allowed_operations: form.allowed_operations,
        allowed_menu_ids: form.allowed_menu_ids_text
          .split(",")
          .map((x) => x.trim())
          .filter(Boolean),
      });
      await load();
      alert("绑定保存成功");
    } catch (e: any) {
      alert(e?.message || "绑定失败");
    } finally {
      setSaving(false);
    }
  };

  if (!isAdmin) {
    return (
      <div className="h-full overflow-y-auto">
        <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg)] p-4 text-sm text-[var(--text-muted)]">
            需要管理员权限。
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="mb-6">
          <h1 className="text-xl font-bold text-[var(--text-primary)] flex items-center gap-2">
            <IconSettings className="w-5 h-5 text-[var(--primary)]" /> aPaaS 用户绑定管理
          </h1>
          <p className="text-sm text-[var(--text-muted)] mt-1">维护 Mars 用户与 aPaaS 用户映射（用于 user token/OBO 执行）。</p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 mb-6">
          <div className="lg:col-span-1 rounded-xl border border-[var(--border)] bg-[var(--bg)] p-4">
            <h3 className="text-sm font-medium mb-3">新增/更新绑定</h3>
            <div className="space-y-3">
              <div>
                <label className="block text-xs text-[var(--text-muted)] mb-1">aPaaS 系统</label>
                <select value={form.system_id} onChange={(e) => setForm((p) => ({ ...p, system_id: e.target.value }))} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-transparent">
                  <option value="">请选择</option>
                  {systems.map((s) => (
                    <option key={s.id} value={s.id}>{s.name} ({s.id})</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs text-[var(--text-muted)] mb-1">Mars 用户</label>
                <select value={form.mars_user_id} onChange={(e) => setForm((p) => ({ ...p, mars_user_id: e.target.value }))} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-transparent">
                  <option value="">请选择</option>
                  {users.map((u) => (
                    <option key={u.id} value={String(u.id)}>{u.display_name || u.username} ({u.id})</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs text-[var(--text-muted)] mb-1">aPaaS 用户ID</label>
                <input value={form.apaas_user_id} onChange={(e) => setForm((p) => ({ ...p, apaas_user_id: e.target.value }))} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm" />
              </div>
              <div>
                <label className="block text-xs text-[var(--text-muted)] mb-1">aPaaS 账号（可选）</label>
                <input value={form.apaas_user_name} onChange={(e) => setForm((p) => ({ ...p, apaas_user_name: e.target.value }))} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm" />
              </div>
              <div>
                <label className="block text-xs text-[var(--text-muted)] mb-1">允许操作</label>
                <div className="flex flex-wrap gap-2 text-xs">
                  {OPS.map((op) => {
                    const checked = form.allowed_operations.includes(op);
                    return (
                      <label key={op} className="inline-flex items-center gap-1 rounded border border-[var(--border)] px-2 py-1">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => {
                            setForm((p) => ({
                              ...p,
                              allowed_operations: e.target.checked
                                ? [...new Set([...p.allowed_operations, op])]
                                : p.allowed_operations.filter((x) => x !== op),
                            }));
                          }}
                        />
                        {op}
                      </label>
                    );
                  })}
                </div>
              </div>
              <div>
                <label className="block text-xs text-[var(--text-muted)] mb-1">菜单白名单（可选，逗号分隔 menu_id）</label>
                <input value={form.allowed_menu_ids_text} onChange={(e) => setForm((p) => ({ ...p, allowed_menu_ids_text: e.target.value }))} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm font-mono" />
              </div>
              <label className="inline-flex items-center gap-2 text-sm text-[var(--text-muted)]">
                <input type="checkbox" checked={form.is_active} onChange={(e) => setForm((p) => ({ ...p, is_active: e.target.checked }))} />
                启用绑定
              </label>
              <button onClick={onSave} disabled={saving} className="w-full px-3 py-2 rounded-lg bg-[var(--primary)] text-white text-sm disabled:opacity-50">
                {saving ? "保存中..." : "保存绑定"}
              </button>
            </div>
          </div>

          <div className="lg:col-span-2 rounded-xl border border-[var(--border)] bg-[var(--bg)] p-4">
            <div className="flex items-center justify-between mb-3 gap-2">
              <h3 className="text-sm font-medium">绑定列表</h3>
              <button onClick={load} className="px-2.5 py-1.5 text-xs border border-[var(--border)] rounded hover:bg-gray-50 dark:hover:bg-gray-700">刷新</button>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-2 mb-3">
              <select value={filterSystem} onChange={(e) => setFilterSystem(e.target.value)} className="px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-transparent">
                <option value="">全部系统</option>
                {systems.map((s) => (
                  <option key={s.id} value={s.id}>{s.name} ({s.id})</option>
                ))}
              </select>
              <select value={filterUser} onChange={(e) => setFilterUser(e.target.value)} className="px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-transparent">
                <option value="">全部用户</option>
                {users.map((u) => (
                  <option key={u.id} value={String(u.id)}>{u.display_name || u.username} ({u.id})</option>
                ))}
              </select>
            </div>

            {loading ? (
              <div className="text-sm text-[var(--text-muted)] flex items-center gap-2"><IconLoader className="w-4 h-4 animate-spin" /> 加载中...</div>
            ) : filtered.length === 0 ? (
              <div className="text-sm text-[var(--text-muted)]">暂无绑定记录</div>
            ) : (
              <div className="overflow-auto border border-[var(--border)] rounded-lg">
                <table className="min-w-full text-xs">
                  <thead className="bg-gray-50 dark:bg-gray-800/60 text-[var(--text-muted)]">
                    <tr>
                      <th className="text-left px-3 py-2">系统</th>
                      <th className="text-left px-3 py-2">Mars 用户</th>
                      <th className="text-left px-3 py-2">aPaaS 用户</th>
                      <th className="text-left px-3 py-2">权限</th>
                      <th className="text-left px-3 py-2">状态</th>
                      <th className="text-left px-3 py-2">更新时间</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filtered.map((row) => {
                      const user = usersMap.get(String(row.mars_user_id));
                      return (
                        <tr key={row.id} className="border-t border-[var(--border)]">
                          <td className="px-3 py-2">{row.system_id}</td>
                          <td className="px-3 py-2">{user ? `${user.display_name || user.username} (${row.mars_user_id})` : row.mars_user_id}</td>
                          <td className="px-3 py-2">{row.apaas_user_id}{row.apaas_user_name ? ` / ${row.apaas_user_name}` : ""}</td>
                          <td className="px-3 py-2">{(row.allowed_operations || []).join(",") || "-"}</td>
                          <td className="px-3 py-2">{row.is_active ? "启用" : "停用"}</td>
                          <td className="px-3 py-2">{fmt(row.updated_at || row.created_at)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
