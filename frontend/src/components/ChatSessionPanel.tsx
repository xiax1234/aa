"use client";
import { IconPlus, IconChat, IconLoader } from "@/components/icons";
import { formatTime } from "@/lib/types";
import type { SessionInfo } from "@/lib/types";

export interface ChatSessionPanelProps {
  sessionPanelOpen: boolean;
  setSessionPanelOpen: (open: boolean) => void;
  sessions: SessionInfo[];
  sessionsLoading: boolean;
  sessionId: string;
  sessionFilter: string;
  setSessionFilter: (filter: string) => void;
  filteredSessions: SessionInfo[];
  editingSessionId: string | null;
  editingTitle: string;
  setEditingTitle: (title: string) => void;
  renaming: boolean;
  exportingSessionId: string | null;
  onNewChat: () => void;
  onLoadSession: (sid: string) => void;
  onStartRename: (s: SessionInfo, e: React.MouseEvent) => void;
  onCancelRename: (e?: React.MouseEvent) => void;
  onSubmitRename: (sid: string, e?: React.MouseEvent) => void;
  onExportSession: (sid: string, e?: React.MouseEvent) => void;
  onDeleteSession: (sid: string, e: React.MouseEvent) => void;
}

export default function ChatSessionPanel({
  sessionPanelOpen,
  sessions,
  sessionsLoading,
  sessionId,
  sessionFilter,
  setSessionFilter,
  filteredSessions,
  editingSessionId,
  editingTitle,
  setEditingTitle,
  renaming,
  exportingSessionId,
  onNewChat,
  onLoadSession,
  onStartRename,
  onCancelRename,
  onSubmitRename,
  onExportSession,
  onDeleteSession,
}: ChatSessionPanelProps) {
  return (
    <div className={`fixed inset-y-0 left-0 z-30 w-[280px] md:w-[260px] h-full bg-[var(--bg-white)] border-r border-[var(--border)] flex flex-col flex-shrink-0 transition-transform duration-200 md:static md:translate-x-0 ${
      sessionPanelOpen ? "translate-x-0" : "-translate-x-full"
    }`}>
      <div className="p-3">
        <button
          onClick={onNewChat}
          className="w-full flex items-center justify-center gap-2 px-4 py-2.5 bg-[var(--primary)] text-white text-sm font-medium rounded-xl hover:bg-[var(--primary-dark)] transition-colors"
        >
          <IconPlus className="w-4 h-4" />
          新建对话
        </button>
        <div className="relative mt-2.5">
          <input
            value={sessionFilter}
            onChange={(e) => setSessionFilter(e.target.value)}
            placeholder="搜索对话标题..."
            className="w-full rounded-lg border border-[var(--border)] bg-[var(--bg-white)] px-3 py-2 pr-8 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--primary)]/40"
          />
          {sessionFilter && (
            <button
              type="button"
              onClick={() => setSessionFilter("")}
              className="absolute right-2 top-1/2 -translate-y-1/2 text-xs text-[var(--text-muted)] hover:text-[var(--text-primary)]"
              title="清空搜索"
            >
              ✕
            </button>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto px-2 pb-2">
        {sessionsLoading ? (
          <div className="flex justify-center py-8">
            <IconLoader className="w-4 h-4 text-[var(--text-muted)]" />
          </div>
        ) : sessions.length === 0 ? (
          <div className="text-center py-10">
            <IconChat className="w-8 h-8 text-gray-200 dark:text-gray-700 mx-auto mb-2" />
            <p className="text-xs text-[var(--text-muted)]">暂无对话记录</p>
          </div>
        ) : filteredSessions.length === 0 ? (
          <div className="text-center py-10">
            <IconChat className="w-8 h-8 text-gray-200 dark:text-gray-700 mx-auto mb-2" />
            <p className="text-xs text-[var(--text-muted)]">未找到相关对话</p>
          </div>
        ) : (
          <div className="space-y-0.5">
            {filteredSessions.map((s) => {
              const isActive = s.session_id === sessionId;
              const timeStr = formatTime(s.updated_at);
              return (
                <div
                  key={s.session_id}
                  onClick={() => onLoadSession(s.session_id)}
                  className={`group flex items-start gap-2.5 px-3 py-2.5 rounded-lg cursor-pointer transition-colors ${
                    isActive
                      ? "bg-[var(--primary-light)] text-[var(--primary)]"
                      : "hover:bg-gray-50 dark:hover:bg-gray-800 text-[var(--text-secondary)]"
                  }`}
                >
                  <IconChat className="w-4 h-4 mt-0.5 flex-shrink-0 opacity-50" />
                    <div className="flex-1 min-w-0">
                    {editingSessionId === s.session_id ? (
                      <input
                        value={editingTitle}
                        onClick={(e) => e.stopPropagation()}
                        onChange={(e) => setEditingTitle(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") void onSubmitRename(s.session_id);
                          if (e.key === "Escape") onCancelRename();
                        }}
                        className="w-full text-[13px] px-1.5 py-0.5 rounded border border-[var(--primary)] bg-[var(--bg-white)] outline-none"
                        maxLength={80}
                        autoFocus
                      />
                    ) : (
                      <div className={`text-[13px] truncate ${isActive ? "font-medium" : ""}`}>
                        {s.title || "新对话"}
                      </div>
                    )}
                    <div className="flex items-center gap-2 mt-0.5">
                      <span className="text-[10px] text-[var(--text-muted)]">{timeStr}</span>
                      <span className="text-[10px] text-[var(--text-muted)]">{s.message_count} 条</span>
                    </div>
                  </div>
                  {editingSessionId === s.session_id ? (
                    <div className="flex items-center gap-1">
                      <button
                        onClick={(e) => void onSubmitRename(s.session_id, e)}
                        disabled={renaming}
                        className="text-green-500 hover:text-green-400 text-xs p-0.5 disabled:opacity-40"
                        title="保存"
                      >
                        ✓
                      </button>
                      <button
                        onClick={(e) => onCancelRename(e)}
                        disabled={renaming}
                        className="text-[var(--text-muted)] hover:text-red-500 text-xs p-0.5 disabled:opacity-40"
                        title="取消"
                      >
                        ✕
                      </button>
                    </div>
                  ) : (
                    <div className="flex items-center gap-1">
                      <button
                        onClick={(e) => onStartRename(s, e)}
                        className="opacity-0 group-hover:opacity-100 text-[var(--text-muted)] hover:text-[var(--primary)] text-xs p-0.5 transition-opacity"
                        title="重命名"
                      >
                        ✎
                      </button>
                      <button
                        onClick={(e) => void onExportSession(s.session_id, e)}
                        disabled={exportingSessionId === s.session_id}
                        className="opacity-0 group-hover:opacity-100 text-[var(--text-muted)] hover:text-emerald-500 text-xs p-0.5 transition-opacity disabled:opacity-40"
                        title="导出 Markdown"
                      >
                        {exportingSessionId === s.session_id ? "…" : "⭳"}
                      </button>
                      <button
                        onClick={(e) => onDeleteSession(s.session_id, e)}
                        className="opacity-0 group-hover:opacity-100 text-[var(--text-muted)] hover:text-red-500 text-xs p-0.5 transition-opacity"
                        title="删除对话"
                      >
                        ✕
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
