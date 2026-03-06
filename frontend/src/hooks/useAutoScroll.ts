"use client";
import { useRef, useCallback, useEffect, useState } from "react";

/**
 * 智能自动滚动 hook
 * - 新内容到来时自动滚动到底部
 * - 用户手动上滚时暂停自动滚动
 * - 有新消息时显示 "↓ 新消息" 浮动按钮
 */
export function useAutoScroll(deps: unknown[]) {
  const containerRef = useRef<HTMLDivElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const [userScrolledUp, setUserScrolledUp] = useState(false);
  const [hasNewMessage, setHasNewMessage] = useState(false);
  const isAutoScrolling = useRef(false);

  const isNearBottom = useCallback(() => {
    const el = containerRef.current;
    if (!el) return true;
    return el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  }, []);

  const scrollToBottom = useCallback((behavior: ScrollBehavior = "smooth") => {
    isAutoScrolling.current = true;
    endRef.current?.scrollIntoView({ behavior });
    // reset flag after scroll completes
    setTimeout(() => { isAutoScrolling.current = false; }, 100);
  }, []);

  // 监听滚动事件
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const handleScroll = () => {
      if (isAutoScrolling.current) return;
      const nearBottom = isNearBottom();
      setUserScrolledUp(!nearBottom);
      if (nearBottom) setHasNewMessage(false);
    };

    el.addEventListener("scroll", handleScroll, { passive: true });
    return () => el.removeEventListener("scroll", handleScroll);
  }, [isNearBottom]);

  // deps 变化时（消息更新），决定是否自动滚动
  useEffect(() => {
    if (!userScrolledUp) {
      scrollToBottom();
    } else {
      setHasNewMessage(true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  const jumpToBottom = useCallback(() => {
    setUserScrolledUp(false);
    setHasNewMessage(false);
    scrollToBottom();
  }, [scrollToBottom]);

  return { containerRef, endRef, hasNewMessage, userScrolledUp, jumpToBottom };
}
