"use client";
import { useState, useEffect, useCallback } from "react";
import { listUsers, updateUser, deleteUser, register, type UserInfo } from "@/lib/api";
import { useAuth } from "@/components/AuthProvider";
import { useToast } from "@/components/Toast";
import { useRouter } from "next/navigation";

export default function UsersPage() {
  const { user: currentUser } = useAuth();
  const { toast } = useToast();
  const router = useRouter();
  const [users, setUsers] = useState<UserInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [editingUser, setEditingUser] = useState<UserInfo | null>(null);
  const [showAddForm, setShowAddForm] = useState(false);

  // 新增用户表单
  const [newUsername, setNewUsername] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newDisplayName, setNewDisplayName] = useState("");
  const [newRole, setNewRole] = useState("user");

  // 编辑表单
  const [editDisplayName, setEditDisplayName] = useState("");
  const [editRole, setEditRole] = useState("");
  const [editPassword, setEditPassword] = useState("");

  // 权限检查
  useEffect(() => {
    if (currentUser && currentUser.role !== "admin") {
      router.replace("/");
    }
  }, [currentUser, router]);

  const fetchUsers = useCallback(async () => {
    try {
      const res = await listUsers();
      setUsers(res.users);
    } catch (err: any) {
      toast(err.message, "error");
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => { fetchUsers(); }, [fetchUsers]);

  const handleAdd = async () => {
    if (!newUsername.trim() || !newPassword.trim()) {
      toast("用户名和密码不能为空", "error"); return;
    }
    try {
      await register(newUsername, newPassword, newDisplayName);
      // 如果需要设置非默认角色，注册后再更新
      if (newRole !== "user") {
        const res = await listUsers();
        const created = res.users.find((u) => u.username === newUsername);
        if (created) await updateUser(created.id, { role: newRole });
      }
      toast("用户创建成功", "success");
      setShowAddForm(false);
      setNewUsername(""); setNewPassword(""); setNewDisplayName(""); setNewRole("user");
      fetchUsers();
    } catch (err: any) {
      toast(err.message, "error");
    }
  };

  const handleEdit = async () => {
    if (!editingUser) return;
    const data: Record<string, any> = {};
    if (editDisplayName !== editingUser.display_name) data.display_name = editDisplayName;
    if (editRole !== editingUser.role) data.role = editRole;
    if (editPassword) data.password = editPassword;
    if (Object.keys(data).length === 0) { setEditingUser(null); return; }

    try {
      await updateUser(editingUser.id, data);
      toast("用户信息已更新", "success");
      setEditingUser(null);
      fetchUsers();
    } catch (err: any) {
      toast(err.message, "error");
    }
  };

  const handleDelete = async (u: UserInfo) => {
    if (u.id === currentUser?.id) { toast("不能删除自己", "error"); return; }
    if (!confirm(`确定要删除用户 "${u.display_name || u.username}" 吗？`)) return;
    try {
      await deleteUser(u.id);
      toast("用户已删除", "success");
      fetchUsers();
    } catch (err: any) {
      toast(err.message, "error");
    }
  };

  const startEdit = (u: UserInfo) => {
    setEditingUser(u);
    setEditDisplayName(u.display_name);
    setEditRole(u.role);
    setEditPassword("");
  };

  const roleColor: Record<string, string> = {
    admin: "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400",
    user: "bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400",
    viewer: "bg-gray-100 text-gray-600 dark:bg-gray-800 dark:text-gray-400",
  };
  const roleLabel: Record<string, string> = { admin: "管理员", user: "用户", viewer: "访客" };

  if (currentUser?.role !== "admin") return null;

  return (
    <div className="h-full overflow-y-auto p-8">
      <div className="max-w-4xl mx-auto animate-fade-in">
        <div className="flex items-center justify-between mb-6">
          <div>
            <h1 className="text-2xl font-bold text-[var(--text-primary)]">用户管理</h1>
            <p className="text-sm text-[var(--text-muted)] mt-1">管理系统用户账号和权限</p>
          </div>
          <button
            onClick={() => setShowAddForm(!showAddForm)}
            className="px-4 py-2 rounded-lg bg-[var(--primary)] text-white text-sm font-medium hover:bg-[var(--primary-dark)] transition-colors"
          >
            {showAddForm ? "取消" : "添加用户"}
          </button>
        </div>

        {/* Add User Form */}
        {showAddForm && (
          <div className="bg-[var(--bg-white)] rounded-xl p-6 mb-6 border border-[var(--border)] shadow-[var(--shadow)] animate-fade-in">
            <h3 className="text-sm font-semibold text-[var(--text-primary)] mb-4">创建新用户</h3>
            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="block text-xs text-[var(--text-muted)] mb-1">用户名 *</label>
                <input value={newUsername} onChange={(e) => setNewUsername(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-[var(--bg)] text-sm text-[var(--text-primary)] focus:ring-2 focus:ring-[var(--primary)] focus:border-transparent" placeholder="username" />
              </div>
              <div>
                <label className="block text-xs text-[var(--text-muted)] mb-1">密码 *</label>
                <input type="password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-[var(--bg)] text-sm text-[var(--text-primary)] focus:ring-2 focus:ring-[var(--primary)] focus:border-transparent" placeholder="password" />
              </div>
              <div>
                <label className="block text-xs text-[var(--text-muted)] mb-1">显示名称</label>
                <input value={newDisplayName} onChange={(e) => setNewDisplayName(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-[var(--bg)] text-sm text-[var(--text-primary)] focus:ring-2 focus:ring-[var(--primary)] focus:border-transparent" placeholder="可选" />
              </div>
              <div>
                <label className="block text-xs text-[var(--text-muted)] mb-1">角色</label>
                <select value={newRole} onChange={(e) => setNewRole(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-[var(--bg)] text-sm text-[var(--text-primary)] focus:ring-2 focus:ring-[var(--primary)] focus:border-transparent">
                  <option value="admin">管理员</option>
                  <option value="user">用户</option>
                  <option value="viewer">访客</option>
                </select>
              </div>
            </div>
            <div className="mt-4 flex justify-end">
              <button onClick={handleAdd}
                className="px-4 py-2 rounded-lg bg-[var(--primary)] text-white text-sm font-medium hover:bg-[var(--primary-dark)] transition-colors">
                创建
              </button>
            </div>
          </div>
        )}

        {/* User List */}
        {loading ? (
          <div className="text-center py-12 text-[var(--text-muted)]">加载中...</div>
        ) : (
          <div className="space-y-3">
            {users.map((u) => (
              <div key={u.id} className="bg-[var(--bg-white)] rounded-xl p-5 border border-[var(--border)] shadow-[var(--shadow)] flex items-center justify-between">
                {editingUser?.id === u.id ? (
                  /* Edit Mode */
                  <div className="flex-1 grid grid-cols-4 gap-3 items-end">
                    <div>
                      <label className="block text-xs text-[var(--text-muted)] mb-1">显示名称</label>
                      <input value={editDisplayName} onChange={(e) => setEditDisplayName(e.target.value)}
                        className="w-full px-3 py-1.5 rounded border border-[var(--border)] bg-[var(--bg)] text-sm text-[var(--text-primary)]" />
                    </div>
                    <div>
                      <label className="block text-xs text-[var(--text-muted)] mb-1">角色</label>
                      <select value={editRole} onChange={(e) => setEditRole(e.target.value)}
                        className="w-full px-3 py-1.5 rounded border border-[var(--border)] bg-[var(--bg)] text-sm text-[var(--text-primary)]"
                        disabled={u.id === currentUser?.id}>
                        <option value="admin">管理员</option>
                        <option value="user">用户</option>
                        <option value="viewer">访客</option>
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs text-[var(--text-muted)] mb-1">新密码（留空不改）</label>
                      <input type="password" value={editPassword} onChange={(e) => setEditPassword(e.target.value)}
                        className="w-full px-3 py-1.5 rounded border border-[var(--border)] bg-[var(--bg)] text-sm text-[var(--text-primary)]" placeholder="不修改" />
                    </div>
                    <div className="flex gap-2">
                      <button onClick={handleEdit}
                        className="px-3 py-1.5 rounded bg-[var(--primary)] text-white text-sm hover:bg-[var(--primary-dark)]">保存</button>
                      <button onClick={() => setEditingUser(null)}
                        className="px-3 py-1.5 rounded border border-[var(--border)] text-sm text-[var(--text-secondary)] hover:bg-gray-50 dark:hover:bg-gray-800">取消</button>
                    </div>
                  </div>
                ) : (
                  /* View Mode */
                  <>
                    <div className="flex items-center gap-4">
                      <div className="w-10 h-10 rounded-full bg-[var(--primary)] flex items-center justify-center text-white font-medium">
                        {(u.display_name || u.username).charAt(0).toUpperCase()}
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-medium text-[var(--text-primary)]">{u.display_name || u.username}</span>
                          <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${roleColor[u.role] || roleColor.viewer}`}>
                            {roleLabel[u.role] || u.role}
                          </span>
                          {u.id === currentUser?.id && (
                            <span className="text-xs text-[var(--text-muted)]">(当前用户)</span>
                          )}
                        </div>
                        <p className="text-sm text-[var(--text-muted)]">@{u.username}</p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <button onClick={() => startEdit(u)}
                        className="px-3 py-1.5 rounded-lg text-sm text-[var(--text-secondary)] hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors">
                        编辑
                      </button>
                      {u.id !== currentUser?.id && (
                        <button onClick={() => handleDelete(u)}
                          className="px-3 py-1.5 rounded-lg text-sm text-[var(--error)] hover:bg-red-50 dark:hover:bg-red-900/20 transition-colors">
                          删除
                        </button>
                      )}
                    </div>
                  </>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
