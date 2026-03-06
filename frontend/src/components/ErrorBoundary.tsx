"use client";

import React from "react";
import Link from "next/link";

interface ErrorBoundaryProps {
  children: React.ReactNode;
  fallback?: React.ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
  error: Error | null;
  retryCount: number;
}

const MAX_AUTO_RETRY = 1;

export class ErrorBoundary extends React.Component<ErrorBoundaryProps, ErrorBoundaryState> {
  constructor(props: ErrorBoundaryProps) {
    super(props);
    this.state = { hasError: false, error: null, retryCount: 0 };
  }

  static getDerivedStateFromError(error: Error): Partial<ErrorBoundaryState> {
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, errorInfo: React.ErrorInfo) {
    console.error("[ErrorBoundary]", error, errorInfo);

    // 自动重试一次
    if (this.state.retryCount < MAX_AUTO_RETRY) {
      console.info(`[ErrorBoundary] 自动重试 (${this.state.retryCount + 1}/${MAX_AUTO_RETRY})`);
      this.setState((prev) => ({
        hasError: false,
        error: null,
        retryCount: prev.retryCount + 1,
      }));
    }
  }

  private handleManualRetry = () => {
    this.setState({ hasError: false, error: null, retryCount: 0 });
  };

  render() {
    if (this.state.hasError) {
      if (this.props.fallback) return this.props.fallback;

      const isDev = process.env.NODE_ENV === "development";

      return (
        <div className="flex flex-col items-center justify-center min-h-[280px] p-8">
          <div className="text-center max-w-md">
            <div className="text-5xl mb-5 select-none">😵</div>
            <h2 className="text-lg font-semibold text-[var(--text-primary)] mb-2">
              页面加载出错了
            </h2>
            <p className="text-sm text-[var(--text-muted)] mb-2">
              {isDev
                ? this.state.error?.message || "发生了未知错误"
                : "组件渲染时遇到了问题，请尝试重试。"}
            </p>
            {this.state.retryCount > 0 && (
              <p className="text-xs text-[var(--text-muted)] mb-4">
                已自动重试 {this.state.retryCount} 次仍然失败
              </p>
            )}
            <div className="flex items-center justify-center gap-3 mt-4">
              <button
                onClick={this.handleManualRetry}
                className="px-5 py-2 text-sm bg-[var(--primary)] text-white rounded-xl hover:bg-[var(--primary-dark)] transition-colors"
              >
                重试
              </button>
              <Link
                href="/"
                className="px-5 py-2 text-sm border border-[var(--border)] text-[var(--text-secondary)] rounded-xl hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors"
              >
                返回首页
              </Link>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

export function WSConnectionStatus({
  connected,
  reconnecting,
}: {
  connected: boolean;
  reconnecting: boolean;
}) {
  if (connected) return null;

  return (
    <div className="fixed bottom-4 right-4 z-50 flex items-center gap-2 px-4 py-2 rounded-lg bg-amber-100 dark:bg-amber-900/50 border border-amber-300 dark:border-amber-700 shadow-lg animate-fade-in">
      {reconnecting ? (
        <>
          <div className="w-2 h-2 rounded-full bg-amber-500 animate-pulse" />
          <span className="text-sm text-amber-700 dark:text-amber-300">正在重新连接...</span>
        </>
      ) : (
        <>
          <div className="w-2 h-2 rounded-full bg-red-500" />
          <span className="text-sm text-red-700 dark:text-red-300">连接已断开</span>
        </>
      )}
    </div>
  );
}
