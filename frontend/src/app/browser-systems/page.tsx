"use client";
import { useEffect, useState } from "react";
import { getBrowserSystems, addBrowserSystem } from "@/lib/api";
import { IconGlobe, IconPlus, IconLoader } from "@/components/icons";
import { ConfigBackLink } from "@/components/ConfigBackLink";

const EMPTY_FORM = { id: "", name: "", login_url: "", username: "", password: "", description: "" };

export default function BrowserSystemsPage() {
  const [systems, setSystems] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [formMode, setFormMode] = useState<"hidden" | "add" | "edit">("hidden");
  const [form, setForm] = useState({ ...EMPTY_FORM });
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingHasPassword, setEditingHasPassword] = useState(false);

  const load = () => {
    getBrowserSystems().then((d) => setSystems(d.systems)).catch(() => {}).finally(() => setLoading(false));
  };
  useEffect(load, []);

  const openEdit = (sys: any) => {
    setForm({ id: sys.id, name: sys.name, login_url: sys.login_url, username: sys.username || "", password: "", description: sys.description || "" });
    setEditingId(sys.id);
    setEditingHasPassword(!!sys.has_password);
    setFormMode("edit");
  };

  const handleSave = async () => {
    if (!form.id || !form.name || !form.login_url) return alert("请填写必填项");
    try {
      await addBrowserSystem(form);
      setFormMode("hidden");
      setForm({ ...EMPTY_FORM });
      load();
    } catch (err: any) { alert(err.message); }
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
        <ConfigBackLink />
        <div className="flex items-center justify-between mb-6">
          <div>
            <h1 className="text-xl font-bold text-[var(--text-primary)] flex items-center gap-2">
              <IconGlobe className="w-5 h-5 text-[var(--primary)]" /> 老系统管理
            </h1>
            <p className="text-sm text-[var(--text-secondary)] mt-1">配置需要浏览器自动登录的老系统</p>
          </div>
          <button onClick={() => { setForm({ ...EMPTY_FORM }); setFormMode("add"); }} className="flex items-center gap-1.5 px-4 py-2 bg-[var(--primary)] text-white text-sm rounded-lg hover:bg-[var(--primary-dark)]">
            <IconPlus className="w-4 h-4" /> 添加系统
          </button>
        </div>

        {formMode !== "hidden" && (
          <div className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-6 mb-6 animate-fade-in">
            <h3 className="font-medium text-sm mb-4">{formMode === "edit" ? `编辑: ${editingId}` : "添加老系统"}</h3>
            <div className="grid grid-cols-2 gap-4">
              <div><label className="block text-xs text-[var(--text-muted)] mb-1">系统 ID *</label>
                <input value={form.id} onChange={(e) => setForm({...form, id: e.target.value})} disabled={formMode === "edit"} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)] disabled:bg-gray-50 dark:disabled:bg-gray-700" /></div>
              <div><label className="block text-xs text-[var(--text-muted)] mb-1">系统名称 *</label>
                <input value={form.name} onChange={(e) => setForm({...form, name: e.target.value})} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]" /></div>
              <div className="col-span-2"><label className="block text-xs text-[var(--text-muted)] mb-1">登录地址 *</label>
                <input placeholder="https://erp.company.com/login" value={form.login_url} onChange={(e) => setForm({...form, login_url: e.target.value})} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]" /></div>
              <div><label className="block text-xs text-[var(--text-muted)] mb-1">用户名</label>
                <input value={form.username} onChange={(e) => setForm({...form, username: e.target.value})} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]" /></div>
              <div><label className="block text-xs text-[var(--text-muted)] mb-1">密码</label>
                <input type="password" value={form.password} onChange={(e) => setForm({...form, password: e.target.value})} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]" /></div>
              <div className="col-span-2"><label className="block text-xs text-[var(--text-muted)] mb-1">描述</label>
                <input value={form.description} onChange={(e) => setForm({...form, description: e.target.value})} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]" /></div>
            </div>
            {formMode === "edit" && (
              <p className="mt-3 text-xs text-[var(--text-muted)]">
                {editingHasPassword ? "已保存密码：不填将保持不变；填写将覆盖。" : "未保存密码：请填写后保存。"}
              </p>
            )}
            <div className="flex justify-end gap-2 mt-5">
              <button onClick={() => setFormMode("hidden")} className="px-4 py-2 text-sm text-[var(--text-secondary)] hover:bg-gray-50 dark:hover:bg-gray-700 rounded-lg">取消</button>
              <button onClick={handleSave} className="px-5 py-2 bg-[var(--primary)] text-white text-sm rounded-lg hover:bg-[var(--primary-dark)]">
                {formMode === "edit" ? "保存修改" : "确认添加"}
              </button>
            </div>
          </div>
        )}

        {loading ? (
          <div className="flex justify-center py-20"><IconLoader className="w-6 h-6 text-[var(--primary)]" /></div>
        ) : systems.length === 0 ? (
          <div className="text-center py-20">
            <div className="text-4xl mb-3">🌐</div>
            <p className="text-[var(--text-muted)] text-sm">暂无老系统配置</p>
            <p className="text-xs text-[var(--text-muted)] mt-1">添加后，在对话中可以直接让 Agent 登录并抓取数据</p>
          </div>
        ) : (
          <div className="space-y-3">
            {systems.map((sys) => (
              <div key={sys.id} className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-5 hover:shadow-sm transition-shadow">
                <div className="flex items-start gap-4">
                  <div className="w-10 h-10 rounded-lg bg-purple-50 dark:bg-purple-900/30 flex items-center justify-center flex-shrink-0"><IconGlobe className="w-5 h-5 text-purple-500 dark:text-purple-400" /></div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-sm">{sys.name}</span>
                      <span className="px-1.5 py-0.5 text-[10px] bg-gray-100 dark:bg-gray-700 text-[var(--text-muted)] rounded">{sys.id}</span>
                      {sys.has_password && <span className="px-1.5 py-0.5 text-[10px] bg-emerald-50 dark:bg-emerald-900/20 text-emerald-600 rounded">🔒 已保存密码</span>}
                    </div>
                    <div className="text-xs text-[var(--text-muted)] truncate mt-1">{sys.login_url}</div>
                    <div className="flex items-center gap-3 mt-1.5 text-xs text-[var(--text-muted)]">
                      {sys.username && <span>👤 {sys.username}</span>}
                      {sys.description && <span>· {sys.description}</span>}
                    </div>
                  </div>
                  <button onClick={() => openEdit(sys)} className="px-3 py-1.5 text-xs text-[var(--primary)] border border-[var(--primary)]/30 rounded-lg hover:bg-[var(--primary-light)] transition-colors flex-shrink-0">
                    编辑
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
