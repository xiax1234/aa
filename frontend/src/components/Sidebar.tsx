"use client";
import { useState, useRef, useEffect } from "react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import {
  IconRobot,
  IconChat,
  IconDashboard,
  IconPlus,
  IconSettings,
  IconChevronLeft,
  IconChevronRight,
  IconMenu,
  IconClose,
  IconFeedback,
} from "./icons";
import ThemeToggle from "./ThemeToggle";
import { useAuth } from "./AuthProvider";

const SIDEBAR_COLLAPSED_KEY = "sidebar-collapsed";

type NavItem = {
  href: string;
  icon: React.ComponentType<{ className?: string }>;
  label: string;
  /** 可选 tooltip，侧栏折叠或需要补充说明时显示 */
  title?: string;
  adminOnly?: boolean;
  /** 当 pathname 匹配这些前缀时，本项不高亮（用于父级路由排除有独立菜单的子路径） */
  excludePaths?: string[];
};
type ChatNavItem = NavItem & { chatMode?: "multi" | "instance" };
const NAV_SECTIONS: { title: string; items: ChatNavItem[] }[] = [
  {
    title: "使用",
    items: [
      { href: "/", icon: IconDashboard, label: "工作台", title: "我的智能体实例入口与类型总览；类型 vs 实例说明" },
      { href: "/chat", icon: IconChat, label: "多智能体对话", title: "不绑定实例，由 Agent-Main 自动分派", chatMode: "multi" },
      { href: "/my-agents", icon: IconChat, label: "单实例对话", title: "从我的智能体选择实例后进入；固定使用所选智能体", chatMode: "instance" },
    ],
  },
  {
    title: "配置",
    items: [
      { href: "/config", icon: IconSettings, label: "能力接入", excludePaths: ["/config/feedback"] },
      { href: "/config/feedback", icon: IconFeedback, label: "对话反馈", adminOnly: true, title: "质量统计与差评管理" },
      { href: "/skills", icon: IconSettings, label: "Skills 中台", adminOnly: true },
      { href: "/llm-models", icon: IconSettings, label: "大模型管理" },
      { href: "/agent-main", icon: IconSettings, label: "Agent-Main" },
      { href: "/my-agents", icon: IconRobot, label: "我的智能体", title: "智能体实例：创建、配置、单实例对话入口" },
    ],
  },
];

interface SidebarProps {
  mobileOpen: boolean;
  onToggleMobile: () => void;
  onCloseMobile: () => void;
}

export default function Sidebar({ mobileOpen, onToggleMobile, onCloseMobile }: SidebarProps) {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const instanceId = searchParams.get("instance_id") || undefined;
  const { user, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const [isDesktop, setIsDesktop] = useState(false);
  const [isEmbed, setIsEmbed] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const sidebarRef = useRef<HTMLElement>(null);
  const touchStartRef = useRef<{ x: number; y: number; time: number } | null>(null);
  const [collapsed, setCollapsed] = useState(() => {
    if (typeof window === "undefined") return false;
    try {
      return localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === "1";
    } catch {
      return false;
    }
  });

  // 移动端向左滑动关闭侧边栏
  useEffect(() => {
    if (isDesktop || !mobileOpen) return;
    const el = sidebarRef.current;
    if (!el) return;

    const onTouchStart = (e: TouchEvent) => {
      const touch = e.touches[0];
      touchStartRef.current = { x: touch.clientX, y: touch.clientY, time: Date.now() };
    };
    const onTouchEnd = (e: TouchEvent) => {
      if (!touchStartRef.current) return;
      const touch = e.changedTouches[0];
      const dx = touch.clientX - touchStartRef.current.x;
      const dy = touch.clientY - touchStartRef.current.y;
      const dt = Date.now() - touchStartRef.current.time;
      touchStartRef.current = null;
      // 向左滑动超过 60px，且水平位移大于垂直位移，且在 300ms 内完成
      if (dx < -60 && Math.abs(dx) > Math.abs(dy) && dt < 300) {
        onCloseMobile();
      }
    };

    el.addEventListener("touchstart", onTouchStart, { passive: true });
    el.addEventListener("touchend", onTouchEnd, { passive: true });
    return () => {
      el.removeEventListener("touchstart", onTouchStart);
      el.removeEventListener("touchend", onTouchEnd);
    };
  }, [isDesktop, mobileOpen, onCloseMobile]);

  useEffect(() => {
    try {
      localStorage.setItem(SIDEBAR_COLLAPSED_KEY, collapsed ? "1" : "0");
    } catch {}
  }, [collapsed]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const media = window.matchMedia("(min-width: 1024px)");
    const sync = () => setIsDesktop(media.matches);
    sync();
    if (typeof media.addEventListener === "function") {
      media.addEventListener("change", sync);
      return () => media.removeEventListener("change", sync);
    }
    media.addListener(sync);
    return () => media.removeListener(sync);
  }, []);

  // 嵌入（iframe）时不显示全局导航菜单按钮，悬浮框内无需侧栏入口
  useEffect(() => {
    if (typeof window === "undefined") return;
    setIsEmbed(window.self !== window.top);
  }, []);

  // 点击外部关闭菜单
  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    }
    if (menuOpen) document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [menuOpen]);

  useEffect(() => {
    if (isDesktop && mobileOpen) {
      onCloseMobile();
    }
  }, [isDesktop, mobileOpen, onCloseMobile]);

  const roleLabel: Record<string, string> = { admin: "管理员", user: "用户", viewer: "访客" };
  const effectiveCollapsed = isDesktop ? collapsed : false;
  const closeMobileIfNeeded = () => {
    if (!isDesktop) onCloseMobile();
  };

  return (
    <>
      {!isEmbed && (
        <button
          type="button"
          onClick={onToggleMobile}
          data-testid="global-sidebar-toggle"
          className="lg:hidden fixed top-3 left-3 z-50 w-10 h-10 rounded-xl border border-[var(--border)] bg-white/95 dark:bg-gray-900/95 text-[var(--text-primary)] shadow-[var(--shadow)] flex items-center justify-center"
          aria-label={mobileOpen ? "关闭导航菜单" : "打开导航菜单"}
        >
          {mobileOpen ? <IconClose className="w-5 h-5" /> : <IconMenu className="w-5 h-5" />}
        </button>
      )}
      {mobileOpen && (
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="关闭侧边栏遮罩"
          className="lg:hidden fixed inset-0 z-30 bg-slate-900/35"
        />
      )}
      <aside
        ref={sidebarRef}
        data-testid="global-sidebar"
        className={`fixed inset-y-0 left-0 z-40 w-[240px] bg-white dark:bg-gray-900 border-r border-[var(--border)] dark:border-gray-800 flex flex-col flex-shrink-0 transition-[transform,width] duration-200 ease-out ${
          mobileOpen ? "translate-x-0" : "-translate-x-full"
        } lg:translate-x-0 lg:static ${effectiveCollapsed ? "lg:w-16" : "lg:w-[240px]"}`}
      >
        {/* 收起/展开：固定在侧边栏右侧中间，仅桌面端 */}
        {isDesktop && (
          <button
            type="button"
            onClick={() => setCollapsed(!collapsed)}
            className="absolute right-0 top-1/2 z-10 -translate-y-1/2 translate-x-1/2 w-6 h-10 flex items-center justify-center rounded-l-lg border border-[var(--border)] dark:border-gray-700 border-r-0 bg-white dark:bg-gray-900 text-[var(--text-muted)] hover:bg-gray-50 dark:hover:bg-gray-800 hover:text-[var(--text-primary)] shadow-sm"
            title={effectiveCollapsed ? "展开侧边栏" : "收起侧边栏"}
            aria-label={effectiveCollapsed ? "展开侧边栏" : "收起侧边栏"}
          >
            {effectiveCollapsed ? <IconChevronRight className="w-3.5 h-3.5" /> : <IconChevronLeft className="w-3.5 h-3.5" />}
          </button>
        )}

        {/* Logo */}
        <div className={`h-16 flex items-center border-b border-[var(--border)] dark:border-gray-800 flex-shrink-0 ${effectiveCollapsed ? "justify-center px-0" : "gap-2.5 px-5"}`}>
          <Link href="/" className={`flex items-center gap-2.5 min-w-0 ${effectiveCollapsed ? "flex-1 justify-center" : ""}`} onClick={closeMobileIfNeeded}>
            <div className="w-8 h-8 rounded-lg bg-[var(--primary)] flex items-center justify-center flex-shrink-0">
              <IconRobot className="w-5 h-5 text-white" />
            </div>
            {!effectiveCollapsed && <span className="text-lg font-semibold text-[var(--text-primary)] dark:text-gray-100 truncate">MarsAgent</span>}
          </Link>
        </div>

        {/* New Chat */}
        <div className={`pt-4 pb-2 flex-shrink-0 ${effectiveCollapsed ? "px-2" : "px-3"}`}>
          {instanceId ? (
            <a
              href={`/chat?instance_id=${encodeURIComponent(instanceId)}`}
              title="在当前实例下新建对话"
              onClick={(e) => {
                closeMobileIfNeeded();
                if (pathname === "/chat" && searchParams.get("instance_id") === instanceId) {
                  e.preventDefault();
                  window.location.href = `/chat?instance_id=${encodeURIComponent(instanceId)}`;
                }
              }}
              className={`flex items-center rounded-lg bg-[var(--primary)] text-white text-sm font-medium hover:bg-[var(--primary-dark)] transition-colors ${effectiveCollapsed ? "justify-center p-2.5" : "gap-2 px-4 py-2.5"}`}
            >
              <IconPlus className="w-4 h-4 flex-shrink-0" />
              {!effectiveCollapsed && <span>新建对话</span>}
            </a>
          ) : (
            <Link
              href="/chat"
              title="新建多智能体对话（不绑定实例）"
              onClick={closeMobileIfNeeded}
              className={`flex items-center rounded-lg bg-[var(--primary)] text-white text-sm font-medium hover:bg-[var(--primary-dark)] transition-colors ${effectiveCollapsed ? "justify-center p-2.5" : "gap-2 px-4 py-2.5"}`}
            >
              <IconPlus className="w-4 h-4 flex-shrink-0" />
              {!effectiveCollapsed && <span>新建对话</span>}
            </Link>
          )}
        </div>

        {/* Navigation：使用 / 配置 分组 */}
        <nav className={`flex-1 py-2 overflow-y-auto overflow-x-hidden ${effectiveCollapsed ? "px-2 space-y-0.5" : "px-3 space-y-4"}`}>
          {NAV_SECTIONS.map((section) => (
            <div key={section.title} className="space-y-0.5">
              {!effectiveCollapsed && (
                <div className="px-3 py-1.5 text-xs font-medium text-[var(--text-muted)] dark:text-gray-500 uppercase tracking-wide">
                  {section.title}
                </div>
              )}
              {section.items
                .filter((item) => !item.adminOnly || user?.role === "admin")
                .map((item) => {
                const chatItem = item as ChatNavItem;
                let isActive: boolean;
                if (chatItem.chatMode === "multi") {
                  isActive = pathname.startsWith("/chat") && !instanceId;
                } else if (chatItem.chatMode === "instance") {
                  isActive = pathname.startsWith("/chat") && !!instanceId;
                } else {
                  const baseActive = pathname === item.href || (item.href !== "/" && pathname.startsWith(item.href));
                  const isExcluded = item.excludePaths?.some((ex) => pathname.startsWith(ex));
                  isActive = baseActive && !isExcluded;
                }
                const href = chatItem.chatMode === "instance" && instanceId
                  ? `/chat?instance_id=${encodeURIComponent(instanceId)}`
                  : item.href;
                return (
                  <Link
                    key={item.href + (chatItem.chatMode === "instance" ? (instanceId || "") : "")}
                    href={href}
                    onClick={closeMobileIfNeeded}
                    title={effectiveCollapsed ? item.label : (item.title ?? item.label)}
                    className={`flex items-center rounded-lg text-sm transition-colors ${
                      effectiveCollapsed ? "justify-center py-2.5 px-0" : "gap-3 px-3 py-2.5"
                    } ${
                      isActive
                        ? "bg-[var(--primary-light)] dark:bg-blue-900/30 text-[var(--primary)] font-medium"
                        : "text-[var(--text-secondary)] dark:text-gray-400 hover:bg-gray-50 dark:hover:bg-gray-800 hover:text-[var(--text-primary)] dark:hover:text-gray-200"
                    }`}
                  >
                    <item.icon className="w-[18px] h-[18px] flex-shrink-0" />
                    {!effectiveCollapsed && <span className="truncate">{item.label}</span>}
                  </Link>
                );
              })}
            </div>
          ))}
        </nav>

        {/* Footer: 收起时「用户+主题」在上、「展开」单独在最底；展开时常规布局 */}
        <div className={`relative border-t border-[var(--border)] dark:border-gray-800 flex-shrink-0 ${effectiveCollapsed ? "px-2 py-3" : "px-3 py-3"}`} ref={menuRef}>
          {/* User Menu Dropdown：收缩时向右弹出，两种状态共用 */}
          {menuOpen && (
            <div className={`absolute py-1 animate-fade-in z-50 bg-[var(--bg-white)] dark:bg-gray-800 rounded-lg shadow-[var(--shadow-md)] border border-[var(--border)] dark:border-gray-700 ${
              effectiveCollapsed ? "bottom-0 left-full ml-1 w-48 min-w-[12rem]" : "bottom-full left-3 right-3 mb-1"
            }`}>
              <div className="px-3 py-2 border-b border-[var(--border)] dark:border-gray-700">
                <p className="text-sm font-medium text-[var(--text-primary)]">{user?.display_name || user?.username}</p>
                <p className="text-xs text-[var(--text-muted)]">{roleLabel[user?.role || ""] || user?.role}</p>
              </div>
              {user?.role === "admin" && (
                <>
                  <Link href="/admin/users" onClick={() => { setMenuOpen(false); closeMobileIfNeeded(); }} className="flex items-center gap-2 px-3 py-2 text-sm text-[var(--text-secondary)] hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors">
                    <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M15 19.128a9.38 9.38 0 002.625.372 9.337 9.337 0 004.121-.952 4.125 4.125 0 00-7.533-2.493M15 19.128v-.003c0-1.113-.285-2.16-.786-3.07M15 19.128v.106A12.318 12.318 0 018.624 21c-2.331 0-4.512-.645-6.374-1.766l-.001-.109a6.375 6.375 0 0111.964-3.07M12 6.375a3.375 3.375 0 11-6.75 0 3.375 3.375 0 016.75 0zm8.25 2.25a2.625 2.625 0 11-5.25 0 2.625 2.625 0 015.25 0z" /></svg>
                    用户管理
                  </Link>
                  <Link href="/admin/agents" onClick={() => { setMenuOpen(false); closeMobileIfNeeded(); }} className="flex items-center gap-2 px-3 py-2 text-sm text-[var(--text-secondary)] hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors">
                    <IconRobot className="w-4 h-4" />
                    智能体管理
                  </Link>
                  <Link href="/admin/apaas-bindings" onClick={() => { setMenuOpen(false); closeMobileIfNeeded(); }} className="flex items-center gap-2 px-3 py-2 text-sm text-[var(--text-secondary)] hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors">
                    <IconSettings className="w-4 h-4" />
                    aPaaS 绑定管理
                  </Link>
                </>
              )}
              <button
                onClick={() => { setMenuOpen(false); closeMobileIfNeeded(); logout(); }}
                className="w-full flex items-center gap-2 px-3 py-2 text-sm text-[var(--error)] hover:bg-red-50 dark:hover:bg-red-900/20 transition-colors"
              >
                <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M15.75 9V5.25A2.25 2.25 0 0013.5 3h-6a2.25 2.25 0 00-2.25 2.25v13.5A2.25 2.25 0 007.5 21h6a2.25 2.25 0 002.25-2.25V15m3 0l3-3m0 0l-3-3m3 3H9" /></svg>
                退出登录
              </button>
            </div>
          )}

          {effectiveCollapsed ? (
            <div className="flex flex-col items-center gap-2">
              <button
                onClick={() => setMenuOpen(!menuOpen)}
                className="p-1.5 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors"
                title={user?.display_name || user?.username || "用户"}
                aria-label="用户菜单"
              >
                <div className="w-8 h-8 rounded-full bg-[var(--primary)] flex items-center justify-center text-sm font-medium text-white">
                  {(user?.display_name || user?.username || "U").charAt(0).toUpperCase()}
                </div>
              </button>
              <ThemeToggle />
            </div>
          ) : (
            <div className="flex items-center justify-between">
              <button
                onClick={() => setMenuOpen(!menuOpen)}
                className="flex items-center min-w-0 gap-2 px-2 py-1.5 hover:bg-gray-50 dark:hover:bg-gray-800 rounded-lg transition-colors"
              >
                <div className="w-7 h-7 rounded-full bg-[var(--primary)] flex items-center justify-center text-xs font-medium text-white flex-shrink-0">
                  {(user?.display_name || user?.username || "U").charAt(0).toUpperCase()}
                </div>
                <span className="text-sm text-[var(--text-primary)] dark:text-gray-300 truncate max-w-[120px]">
                  {user?.display_name || user?.username || "用户"}
                </span>
                <svg className={`w-3.5 h-3.5 text-[var(--text-muted)] transition-transform flex-shrink-0 ${menuOpen ? "rotate-180" : ""}`} fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 15l7-7 7 7" /></svg>
              </button>
              <ThemeToggle />
            </div>
          )}
        </div>
      </aside>
    </>
  );
}
