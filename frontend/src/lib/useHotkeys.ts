import { useEffect, useCallback, useRef } from "react";

type HotkeyModifiers = {
  mod?: boolean;    // Ctrl (Windows/Linux) 或 Cmd (Mac)
  shift?: boolean;
  alt?: boolean;
};

type HotkeyDef = HotkeyModifiers & {
  key: string;                    // e.g. "k", "Enter", "Escape", "/"
  handler: (e: KeyboardEvent) => void;
  enableInInput?: boolean;        // 默认 false — 输入框聚焦时不触发
};

const isMac =
  typeof navigator !== "undefined" &&
  /Mac|iPod|iPhone|iPad/.test(navigator.platform);

function matchesHotkey(e: KeyboardEvent, def: HotkeyDef): boolean {
  // mod → Mac 用 metaKey，其余用 ctrlKey
  const modOk = def.mod
    ? isMac
      ? e.metaKey && !e.ctrlKey
      : e.ctrlKey && !e.metaKey
    : !e.metaKey && !e.ctrlKey;

  const shiftOk = !!def.shift === e.shiftKey;
  const altOk = !!def.alt === e.altKey;

  // 统一小写比较普通字符，特殊键保持原样
  const target = def.key.length === 1 ? def.key.toLowerCase() : def.key;
  const pressed = e.key.length === 1 ? e.key.toLowerCase() : e.key;

  return modOk && shiftOk && altOk && pressed === target;
}

function isInputFocused(): boolean {
  const el = document.activeElement;
  if (!el) return false;
  const tag = el.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  if ((el as HTMLElement).isContentEditable) return true;
  return false;
}

/**
 * 通用快捷键 hook
 *
 * @example
 * useHotkeys([
 *   { mod: true, key: "k", handler: () => focusSearch() },
 *   { key: "Escape", handler: () => cancel(), enableInInput: true },
 * ]);
 */
export function useHotkeys(hotkeys: HotkeyDef[]) {
  const ref = useRef(hotkeys);
  ref.current = hotkeys;

  const onKeyDown = useCallback((e: KeyboardEvent) => {
    for (const def of ref.current) {
      if (!matchesHotkey(e, def)) continue;
      if (!def.enableInInput && isInputFocused()) continue;
      e.preventDefault();
      e.stopPropagation();
      def.handler(e);
      return;
    }
  }, []);

  useEffect(() => {
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [onKeyDown]);
}

/** 返回当前平台的修饰键符号 */
export function modSymbol(): string {
  return isMac ? "⌘" : "Ctrl";
}

/** 格式化快捷键为可读字符串，如 "⌘ K" 或 "Ctrl+Shift+S" */
export function formatHotkey(def: Pick<HotkeyDef, "mod" | "shift" | "alt" | "key">): string {
  const parts: string[] = [];
  if (def.mod) parts.push(modSymbol());
  if (def.alt) parts.push(isMac ? "⌥" : "Alt");
  if (def.shift) parts.push(isMac ? "⇧" : "Shift");

  const keyLabel: Record<string, string> = {
    Enter: "↵",
    Escape: "Esc",
    " ": "Space",
    "/": "/",
  };
  parts.push(keyLabel[def.key] || def.key.toUpperCase());

  return isMac ? parts.join("") : parts.join("+");
}

export { isMac };
export type { HotkeyDef };
