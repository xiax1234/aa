"use client";
import { useRef } from "react";
import { IconSend, IconLoader, IconPaperclip, IconMic } from "@/components/icons";
import { getFileExt } from "@/lib/types";
import type { PendingFile } from "@/lib/types";

export interface ChatInputBarProps {
  input: string;
  loading: boolean;
  uploading: boolean;
  pendingFiles: PendingFile[];
  isRecording: boolean;
  isTranscribing: boolean;
  speechSupported: boolean;
  isDragging: boolean;
  onInputChange: (e: React.ChangeEvent<HTMLTextAreaElement>) => void;
  onKeyDown: (e: React.KeyboardEvent) => void;
  onPaste: (e: React.ClipboardEvent) => void;
  onDragOver: (e: React.DragEvent) => void;
  onDragLeave: () => void;
  onDrop: (e: React.DragEvent) => void;
  onSend: () => void;
  onToggleVoice: () => void;
  onAddFiles: (files: FileList | File[]) => void;
  onRemovePendingFile: (index: number) => void;
  inputRef: React.RefObject<HTMLTextAreaElement | null>;
}

export default function ChatInputBar({
  input,
  loading,
  uploading,
  pendingFiles,
  isRecording,
  isTranscribing,
  speechSupported,
  isDragging,
  onInputChange,
  onKeyDown,
  onPaste,
  onDragOver,
  onDragLeave,
  onDrop,
  onSend,
  onToggleVoice,
  onAddFiles,
  onRemovePendingFile,
  inputRef,
}: ChatInputBarProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);

  return (
    <div
      className={`flex-shrink-0 px-3 md:px-6 pb-4 md:pb-5 pt-2 transition-colors ${isDragging ? "bg-[var(--primary-light)]/50" : ""}`}
      onDragOver={onDragOver}
      onDragLeave={onDragLeave}
      onDrop={onDrop}
    >
      <div className="max-w-3xl mx-auto">
        {/* 拖拽提示 */}
        {isDragging && (
          <div className="mb-2 py-4 rounded-xl border-2 border-dashed border-[var(--primary)] bg-[var(--primary-light)]/50 text-center">
            <p className="text-sm text-[var(--primary)] font-medium">松开即可添加附件</p>
          </div>
        )}

        {/* 待上传图片预览 */}
        {pendingFiles.length > 0 && (
          <div className="flex items-center gap-2 mb-2 flex-wrap">
            {pendingFiles.map((pf, i) => (
              <div key={i} className="relative group">
                {pf.preview ? (
                  <img
                    src={pf.preview}
                    alt={`待上传 ${i + 1}`}
                    className="w-16 h-16 rounded-lg object-cover border border-[var(--border)] shadow-sm"
                  />
                ) : (
                  <div className="w-16 h-16 rounded-lg border border-[var(--border)] shadow-sm bg-[var(--bg)] text-[10px] text-[var(--text-muted)] flex items-center justify-center px-1 text-center">
                    {getFileExt(pf.file.name).toUpperCase() || "FILE"}
                  </div>
                )}
                <button
                  onClick={() => onRemovePendingFile(i)}
                  className="absolute -top-1.5 -right-1.5 w-5 h-5 rounded-full bg-red-500 text-white text-[10px] flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity shadow"
                >
                  ✕
                </button>
              </div>
            ))}
            {uploading && (
              <div className="flex items-center gap-1 text-xs text-[var(--text-muted)]">
                <IconLoader className="w-3 h-3" /> 上传中...
              </div>
            )}
          </div>
        )}

        <div className="mb-2 flex items-center gap-2 flex-wrap">
          <span className="text-[10px] px-2 py-1 rounded-full border border-[var(--border)] text-[var(--text-muted)] bg-[var(--bg-white)]">
            附件：图片/PDF/Word/PPT/Excel/CSV/TXT/MD/JSON
          </span>
          <span className={`text-[10px] px-2 py-1 rounded-full border ${
            speechSupported
              ? "border-[var(--border)] text-[var(--text-muted)] bg-[var(--bg-white)]"
              : "border-amber-500/40 text-amber-300 bg-amber-500/10"
          }`}>
            语音：{speechSupported ? "录音可用（将进行云端转写）" : "当前浏览器不支持"}
          </span>
          {isRecording && (
            <span className="text-[10px] px-2 py-1 rounded-full border border-red-500/40 text-red-300 bg-red-500/10 animate-pulse">
              正在语音输入...
            </span>
          )}
          {isTranscribing && (
            <span className="text-[10px] px-2 py-1 rounded-full border border-[var(--primary)]/40 text-[var(--primary)] bg-[var(--primary)]/10 animate-pulse">
              语音转写中...
            </span>
          )}
        </div>

        <div className="flex items-end gap-2 bg-[var(--bg-white)] rounded-2xl border border-[var(--border)] shadow-sm px-4 py-3 focus-within:border-[var(--primary)]/50 focus-within:shadow-md transition-all">
          {/* 附件按钮 */}
          <button
            onClick={() => fileInputRef.current?.click()}
            disabled={loading}
            className="w-8 h-8 rounded-lg text-[var(--text-muted)] hover:text-[var(--primary)] hover:bg-[var(--primary-light)] flex items-center justify-center transition-colors flex-shrink-0 disabled:opacity-30"
            title="上传附件（图片/PDF/Word/PPT/Excel/CSV/TXT/MD/JSON）"
          >
            <IconPaperclip className="w-5 h-5" />
          </button>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*,.pdf,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.csv,.txt,.md,.json"
            multiple
            className="hidden"
            onChange={(e) => { if (e.target.files) onAddFiles(e.target.files); e.target.value = ""; }}
          />
          {/* 语音按钮 */}
          <button
            onClick={onToggleVoice}
            disabled={loading || uploading || isTranscribing || !speechSupported}
            className={`w-8 h-8 rounded-lg flex items-center justify-center transition-colors flex-shrink-0 disabled:opacity-30 ${
              isRecording
                ? "text-red-500 bg-red-500/10"
                : "text-[var(--text-muted)] hover:text-[var(--primary)] hover:bg-[var(--primary-light)]"
            }`}
            title={!speechSupported ? "当前浏览器不支持语音输入" : (isRecording ? "停止语音输入" : (isTranscribing ? "语音转写中" : "语音输入"))}
          >
            <IconMic className="w-5 h-5" />
          </button>

          <textarea
            ref={inputRef}
            value={input}
            onChange={onInputChange}
            onKeyDown={onKeyDown}
            onPaste={onPaste}
            placeholder="描述你的需求，支持语音、附件上传、粘贴或拖拽附件..."
            rows={1}
            data-testid="chat-input"
            className="flex-1 resize-none bg-transparent text-sm text-[var(--text-primary)] placeholder-[var(--text-muted)] outline-none max-h-32 leading-relaxed"
            style={{ minHeight: "24px" }}
            disabled={loading}
          />
          <button
            onClick={() => onSend()}
            disabled={(!input.trim() && pendingFiles.length === 0) || loading}
            className="w-8 h-8 rounded-lg bg-[var(--primary)] text-white flex items-center justify-center hover:bg-[var(--primary-dark)] disabled:opacity-30 disabled:cursor-not-allowed transition-colors flex-shrink-0"
          >
            {loading ? <IconLoader className="w-4 h-4" /> : <IconSend className="w-4 h-4" />}
          </button>
        </div>
        <p className="text-center text-[10px] text-[var(--text-muted)] mt-2">Shift+Enter 换行 · Enter 发送 · 支持语音输入 · 附件上传（图片/PDF/Word/PPT/Excel/CSV/TXT/MD/JSON） · 粘贴/拖拽附件</p>
      </div>
    </div>
  );
}
