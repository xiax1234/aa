"use client";

import { useState, useEffect, useCallback, type ReactNode } from "react";
import { useHotkeys, formatHotkey, modSymbol, isMac, type HotkeyDef } from "@/lib/useHotkeys";

/* ─── Kbd 标签 ─── */
function Kbd({ children }: { children: ReactNode }) {
  return (
    <kbd className="inline-flex items-center justify-center min-w-[20px] h-5 px-1.5 rounded border border-[var(--border)] bg-[var(--bg)] text-[10px] font-mono text-[var(--text-muted)] leading-none">
      {children}
    </kbd>
  );
}

/* ─── ShortcutBadge：在按钮旁显示快捷键 ─── */
export function ShortcutBadge({ def }: { def: Pick<HotkeyDef, "mod" | "shift" | "alt" | "key"> }) {
  return (
    <span className="hidden sm:inline-flex items-center gap-0.5 ml-1.5">
      {def.mod && <Kbd>{modSymbol()}</Kbd>}
      {def.alt && <Kbd>{isMac ? "⌥" : "Alt"}</Kbd>}
      {def.shift && <Kbd>{isMac ? "⇧" : "Shift"}</Kbd>}
      <Kbd>{def.key === "Enter" ? "↵" : def.key === "Escape" ? "Esc" : def.key === "/" ? "/" : def.key.toUpperCase()}</Kbd>
    </span>
  );
}

/* ─── 快捷键帮助面板 ─── */
type ShortcutGroup = {
  title: string;
  items: { label: string; keys: Pick<HotkeyDef, "mod" | "shift" | "alt" | "key"> }[];
};

const SHORTCUT_GROUPS: ShortcutGroup[] = [
  {
    title: "聊天",
    items: [
      { label: "发送消息", keys: { mod: true, key: "Enter" } },
      { label: "新建对话", keys: { mod: true, key: "n" } },
      { label: "切换会话面板", keys: { mod: true, shift: true, key: "s" } },
      { label: "取消当前请求", keys: { key: "Escape" } },
      { label: "聚焦输入框", keys: { mod: true, key: "k" } },
    ],
  },
  {
    title: "全局",
    items: [
      { label: "折叠/展开侧边栏", keys: { mod: true, key: "b" } },
      { label: "切换暗色/亮色模式", keys: { mod: true, key: "d" } },
      { label: "打开快捷键帮助", keys: { mod: true, key: "/" } },
    ],
  },
];

export function ShortcutHelpPanel({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  // Escape 关闭
  useEffect(() => {
    if (!open) return;
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <>
      <button
        type="button"
        className="fixed inset-0 z-50 bg-black/40"
        onClick={onClose}
        aria-label="关闭快捷键帮助"
      />
      <div className="fixed inset-0 z-50 flex items-center justify-center pointer-events-none">
        <div
          className="pointer-events-auto w-full max-w-md mx-4 bg-[var(--bg-white)] rounded-2xl border border-[var(--border)] shadow-xl animate-fade-in"
          role="dialog"
          aria-label="键盘快捷键"
        >
          <div className="flex items-center justify-between px-5 py-4 border-b border-[var(--border)]">
            <h2 className="text-sm font-semibold text-[var(--text-primary)]">键盘快捷键</h2>
            <button
              type="button"
              onClick={onClose}
              className="text-[var(--text-muted)] hover:text-[var(--text-primary)] text-lg leading-none"
              aria-label="关闭"
            >
              ✕
            </button>
          </div>
          <div className="px-5 py-4 max-h-[60vh] overflow-y-auto space-y-5">
            {SHORTCUT_GROUPS.map((group) => (
              <div key={group.title}>
                <p className="text-xs font-medium text-[var(--text-muted)] uppercase tracking-wide mb-2">
                  {group.title}
                </p>
                <div className="space-y-1.5">
                  {group.items.map((item) => (
                    <div
                      key={item.label}
                      className="flex items-center justify-between py-1.5"
                    >
                      <span className="text-sm text-[var(--text-secondary)]">{item.label}</span>
                      <span className="flex items-center gap-0.5">
                        {item.keys.mod && <Kbd>{modSymbol()}</Kbd>}
                        {item.keys.alt && <Kbd>{isMac ? "⌥" : "Alt"}</Kbd>}
                        {item.keys.shift && <Kbd>{isMac ? "⇧" : "Shift"}</Kbd>}
                        <Kbd>
                          {item.keys.key === "Enter"
                            ? "↵"
                            : item.keys.key === "Escape"
                              ? "Esc"
                              : item.keys.key === "/"
                                ? "/"
                                : item.keys.key.toUpperCase()}
                        </Kbd>
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
          <div className="px-5 py-3 border-t border-[var(--border)] text-center">
            <span className="text-[10px] text-[var(--text-muted)]">
              按 Esc 关闭 · {isMac ? "Mac 使用 ⌘ 代替 Ctrl" : ""}
            </span>
          </div>
        </div>
      </div>
    </>
  );
}

/* ─── useShortcutHelp：管理帮助面板开关 ─── */
export function useShortcutHelp() {
  const [open, setOpen] = useState(false);
  const toggle = useCallback(() => setOpen((v) => !v), []);
  const close = useCallback(() => setOpen(false), []);
  return { open, toggle, close };
}

export { formatHotkey };
