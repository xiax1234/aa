"use client";
import { useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { register, ApiError } from "@/lib/api";
import { IconRobot } from "@/components/icons";

export default function LoginPage() {
  const { login } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [success, setSuccess] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setSuccess("");

    if (!username.trim() || !password.trim()) {
      setError("请输入用户名和密码");
      return;
    }
    if (password.length < 4) {
      setError("密码至少 4 个字符");
      return;
    }

    setLoading(true);
    try {
      if (mode === "login") {
        await login(username, password);
      } else {
        await register(username, password, displayName);
        setSuccess("注册成功！正在登录...");
        // 注册后自动登录
        await login(username, password);
      }
    } catch (err: any) {
      const msg = err?.message || "操作失败";
      const status = err?.status;
      const isServiceUnavailable = status === 503;
      const isNetworkError = status === 0 || err?.code === "NETWORK_ERROR" || err?.code === "TIMEOUT";
      if (isServiceUnavailable || isNetworkError) {
        setError(
          msg +
            "\n\n开发环境请尝试：用户名 admin，密码 admin123；并确认后端已启动（端口 8000）。"
        );
      } else {
        setError(msg);
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-[var(--bg)] px-4">
      <div className="w-full max-w-[400px] animate-fade-in">
        {/* Logo */}
        <div className="text-center mb-8">
          <div className="inline-flex items-center justify-center w-14 h-14 rounded-2xl bg-[var(--primary)] mb-4">
            <IconRobot className="w-8 h-8 text-white" />
          </div>
          <h1 className="text-2xl font-bold text-[var(--text-primary)]">MarsAgent</h1>
          <p className="text-sm text-[var(--text-muted)] mt-1">企业级多智能体数据分析平台</p>
        </div>

        {/* Card */}
        <div className="bg-[var(--bg-white)] rounded-2xl p-8 shadow-[var(--shadow-md)] border border-[var(--border)]">
          {/* Tab */}
          <div className="flex mb-6 bg-[var(--bg)] rounded-lg p-1">
            <button
              onClick={() => { setMode("login"); setError(""); setSuccess(""); }}
              className={`flex-1 py-2 text-sm font-medium rounded-md transition-colors ${
                mode === "login"
                  ? "bg-[var(--bg-white)] text-[var(--text-primary)] shadow-sm"
                  : "text-[var(--text-muted)] hover:text-[var(--text-secondary)]"
              }`}
            >
              登录
            </button>
            <button
              onClick={() => { setMode("register"); setError(""); setSuccess(""); }}
              className={`flex-1 py-2 text-sm font-medium rounded-md transition-colors ${
                mode === "register"
                  ? "bg-[var(--bg-white)] text-[var(--text-primary)] shadow-sm"
                  : "text-[var(--text-muted)] hover:text-[var(--text-secondary)]"
              }`}
            >
              注册
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-[var(--text-secondary)] mb-1.5">
                用户名
              </label>
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-lg border border-[var(--border)] bg-[var(--bg)] text-[var(--text-primary)] text-sm focus:outline-none focus:ring-2 focus:ring-[var(--primary)] focus:border-transparent transition-colors placeholder:text-[var(--text-muted)]"
                placeholder="请输入用户名"
                autoComplete="username"
                autoFocus
              />
            </div>

            {mode === "register" && (
              <div>
                <label className="block text-sm font-medium text-[var(--text-secondary)] mb-1.5">
                  显示名称
                </label>
                <input
                  type="text"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-lg border border-[var(--border)] bg-[var(--bg)] text-[var(--text-primary)] text-sm focus:outline-none focus:ring-2 focus:ring-[var(--primary)] focus:border-transparent transition-colors placeholder:text-[var(--text-muted)]"
                  placeholder="可选，默认使用用户名"
                />
              </div>
            )}

            <div>
              <label className="block text-sm font-medium text-[var(--text-secondary)] mb-1.5">
                密码
              </label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-lg border border-[var(--border)] bg-[var(--bg)] text-[var(--text-primary)] text-sm focus:outline-none focus:ring-2 focus:ring-[var(--primary)] focus:border-transparent transition-colors placeholder:text-[var(--text-muted)]"
                placeholder="请输入密码"
                autoComplete={mode === "login" ? "current-password" : "new-password"}
              />
            </div>

            {error && (
              <div className="text-sm text-[var(--error)] bg-red-50 dark:bg-red-900/20 px-3 py-2 rounded-lg whitespace-pre-line">
                {error}
              </div>
            )}
            {success && (
              <div className="text-sm text-[var(--success)] bg-green-50 dark:bg-green-900/20 px-3 py-2 rounded-lg">
                {success}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 rounded-lg bg-[var(--primary)] text-white text-sm font-medium hover:bg-[var(--primary-dark)] disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
            >
              {loading ? "处理中..." : mode === "login" ? "登录" : "注册"}
            </button>
          </form>

          {mode === "login" && (
            <p className="text-xs text-[var(--text-muted)] text-center mt-4">
              默认管理员: admin / admin123
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
