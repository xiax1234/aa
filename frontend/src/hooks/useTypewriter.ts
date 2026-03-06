"use client";
import { useState, useEffect, useRef, useCallback } from "react";

/**
 * 打字机效果 hook
 * - 逐字渲染，速度可控
 * - 检测未闭合的 Markdown block（代码块、表格），暂缓渲染直到 block 完整
 */

const DEFAULT_CHAR_INTERVAL = 18; // ms per char
const FAST_CHAR_INTERVAL = 6;     // 积压过多时加速

/** 检测内容末尾是否有未闭合的 markdown block */
function hasUnclosedBlock(text: string): boolean {
  const fenceCount = (text.match(/^```/gm) || []).length;
  if (fenceCount % 2 !== 0) return true;

  const lines = text.split("\n");
  let inTable = false;
  let hasHeader = false;
  for (let i = lines.length - 1; i >= 0; i--) {
    const line = lines[i].trim();
    if (!line) {
      if (inTable && !hasHeader) return true;
      break;
    }
    if (line.startsWith("|")) {
      inTable = true;
      if (/^\|[\s:-]+\|/.test(line)) hasHeader = true;
    } else {
      break;
    }
  }
  return false;
}

/** 找到可以安全渲染的截断位置 */
function safeSliceEnd(fullText: string, targetEnd: number): number {
  const slice = fullText.slice(0, targetEnd);
  if (!hasUnclosedBlock(slice)) return targetEnd;
  const lastFence = slice.lastIndexOf("\n```");
  const lastBlank = slice.lastIndexOf("\n\n");
  const boundary = Math.max(lastFence, lastBlank);
  return boundary > 0 ? boundary : targetEnd;
}

export function useTypewriter(fullText: string, isStreaming: boolean) {
  const [displayedLength, setDisplayedLength] = useState(0);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const fullTextRef = useRef(fullText);
  const prevFullTextLenRef = useRef(0);
  fullTextRef.current = fullText;

  // 历史消息（非流式、一次性加载）直接显示全部
  const isHistorical = useRef(false);
  useEffect(() => {
    if (!isStreaming && prevFullTextLenRef.current === 0 && fullText.length > 0) {
      isHistorical.current = true;
      setDisplayedLength(fullText.length);
    }
    prevFullTextLenRef.current = fullText.length;
  }, [fullText, isStreaming]);

  const clearTimer = useCallback(() => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const tick = useCallback(() => {
    timerRef.current = null;
    setDisplayedLength((prev) => {
      const full = fullTextRef.current;
      if (prev >= full.length) return prev;

      const backlog = full.length - prev;
      const step = backlog > 120 ? 6 : backlog > 60 ? 3 : 1;
      const interval = backlog > 150 ? FAST_CHAR_INTERVAL : DEFAULT_CHAR_INTERVAL;

      const rawNext = Math.min(prev + step, full.length);
      const next = safeSliceEnd(full, rawNext);

      timerRef.current = setTimeout(tick, interval);
      return next;
    });
  }, []);

  // 当 fullText 增长时启动 tick
  useEffect(() => {
    if (isHistorical.current) return;
    if (displayedLength < fullText.length && !timerRef.current) {
      timerRef.current = setTimeout(tick, DEFAULT_CHAR_INTERVAL);
    }
    return clearTimer;
  }, [fullText.length, displayedLength, tick, clearTimer]);

  // 流结束后加速追完
  useEffect(() => {
    if (!isStreaming && !isHistorical.current && displayedLength < fullText.length && !timerRef.current) {
      timerRef.current = setTimeout(tick, FAST_CHAR_INTERVAL);
    }
  }, [isStreaming, displayedLength, fullText.length, tick]);

  const displayText = isHistorical.current ? fullText : fullText.slice(0, displayedLength);
  const isTyping = displayedLength < fullText.length && !isHistorical.current;

  return { displayText, isTyping };
}
