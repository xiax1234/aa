"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  getChatHistory,
  getSessionFeedback,
  getKnowledgeBases,
  uploadKnowledge,
  updateFeedback,
  type FeedbackRecord,
} from "@/lib/api";
import { IconChevronLeft, IconBook, IconLoader, IconClose, IconPaperclip, IconPlus } from "@/components/icons";
import MessageContent from "@/components/MessageContent";
import { extractCitationsFromAgentResults } from "@/lib/citations";
import { useToast } from "@/components/Toast";

type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  charts?: unknown[];
  steps?: unknown[];
  message_index?: number;
  agent_results?: Record<string, unknown>;
};

export default function FeedbackDetailPage() {
  const params = useParams();
  const sessionId = typeof params?.session_id === "string" ? params.session_id : "";
  const { toast } = useToast();
  const [messages, setMessages] = useState<Message[]>([]);
  const [feedbacks, setFeedbacks] = useState<FeedbackRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [addDocOpen, setAddDocOpen] = useState(false);
  const [collections, setCollections] = useState<{ name: string }[]>([]);
  const [selectedCollection, setSelectedCollection] = useState("default");
  const [files, setFiles] = useState<File[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState("");
  const [markingId, setMarkingId] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    if (!sessionId) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [historyRes, feedbackRes] = await Promise.all([
        getChatHistory(sessionId),
        getSessionFeedback(sessionId),
      ]);
      let assistantIdx = 0;
      const msgs: Message[] = (historyRes.messages || []).map((m: Record<string, unknown>, i: number) => ({
        id: `m_${i}`,
        role: (m.role as "user" | "assistant") || "user",
        content: String(m.content ?? ""),
        charts: Array.isArray(m.charts) ? m.charts : [],
        steps: Array.isArray(m.execution_steps) ? m.execution_steps : (Array.isArray(m.steps) ? m.steps : []),
        message_index: (m.role as string) === "assistant" ? (typeof m.message_index === "number" ? m.message_index : assistantIdx++) : undefined,
        agent_results: (m.agent_results && typeof m.agent_results === "object") ? (m.agent_results as Record<string, unknown>) : undefined,
      }));
      setMessages(msgs);
      setFeedbacks(feedbackRes.feedbacks || []);
    } catch {
      setMessages([]);
      setFeedbacks([]);
      toast("加载失败", "error");
    } finally {
      setLoading(false);
    }
  }, [sessionId, toast]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (addDocOpen) {
      getKnowledgeBases()
        .then((r) => {
          const details = r.details || [];
          const names = details.length > 0 ? details.map((d) => ({ name: d.name })) : [{ name: "default" }];
          setCollections(names);
          if (names.length > 0 && !names.some((n) => n.name === selectedCollection)) {
            setSelectedCollection(names[0].name);
          }
        })
        .catch(() => setCollections([{ name: "default" }]));
    }
  }, [addDocOpen]);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const input = e.target;
    const list = input?.files;
    if (!list || list.length === 0) return;
    const fileList = Array.from(list);
    setFiles((prev) => [...prev, ...fileList]);
    input.value = "";
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    const items = e.dataTransfer?.files;
    if (items?.length) setFiles((prev) => [...prev, ...Array.from(items)]);
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
  };

  const handleMarkDocUpdated = async (feedbackId: string) => {
    setMarkingId(feedbackId);
    try {
      await updateFeedback(feedbackId, { doc_updated: true });
      toast("已标记为已更新文档", "success");
      load();
    } catch {
      toast("标记失败", "error");
    } finally {
      setMarkingId(null);
    }
  };

  const handleUpload = async () => {
    if (files.length === 0) {
      toast("请先选择文档", "error");
      return;
    }
    setUploading(true);
    let successCount = 0;
    let totalChunks = 0;
    try {
      for (let i = 0; i < files.length; i++) {
        setUploadProgress(`正在上传 ${i + 1}/${files.length}: ${files[i].name}`);
        try {
          const res = await uploadKnowledge(selectedCollection, files[i]);
          successCount += 1;
          totalChunks += res.chunks || 0;
        } catch (err: unknown) {
          const msg = err && typeof err === "object" && "message" in err ? String((err as { message: string }).message) : "未知错误";
          toast(`${files[i].name} 上传失败: ${msg}`, "error");
        }
      }
      setUploadProgress("");
      setFiles([]);
      setAddDocOpen(false);
      toast(`已同步到知识库「${selectedCollection}」：${successCount} 个文件，共 ${totalChunks} 个文本块`, "success");
      for (const fb of feedbacks.filter((f) => f.rating === -1 && !f.doc_updated)) {
        try {
          await updateFeedback(fb.id, { doc_updated: true });
        } catch {
          // ignore
        }
      }
      if (feedbacks.some((f) => f.rating === -1 && !f.doc_updated)) load();
    } catch {
      setUploadProgress("");
      setUploading(false);
      toast("上传失败", "error");
    }
    setUploading(false);
  };

  const ratingLabel = (r: number) => (r === 1 ? "好评" : r === -1 ? "差评" : "已取消");
  const ratingStyle = (r: number) =>
    r === 1
      ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300"
      : r === -1
        ? "bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300"
        : "bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-400";

  return (
    <div className="h-screen flex flex-col bg-[var(--bg)] overflow-hidden">
      <main className="flex-1 min-h-0 flex flex-col">
        {/* main-header：固定高度与位置 */}
        <header className="main-header flex-shrink-0 h-14 border-b border-[var(--border)] bg-[var(--bg-white)]">
          <div className="max-w-3xl mx-auto h-full px-4 flex items-center justify-between">
            <Link
              href="/config"
              className="flex items-center gap-1.5 text-sm text-[var(--text-muted)] hover:text-[var(--primary)]"
            >
              <IconChevronLeft className="w-4 h-4" /> 返回能力接入
            </Link>
            <span className="text-xs text-[var(--text-muted)] font-mono truncate max-w-[180px]" title={sessionId}>
              {sessionId}
            </span>
          </div>
        </header>

        {/* main-content：固定高度，内部可滚动 */}
        <div className="main-content flex-1 min-h-0 overflow-y-auto">
          <div className="max-w-3xl mx-auto px-4 py-6">
            {!sessionId ? (
              <div className="py-20 text-center text-[var(--text-muted)]">
                <p className="text-sm">缺少会话 ID</p>
                <Link href="/config" className="mt-2 inline-block text-[var(--primary)] hover:underline">返回能力接入</Link>
              </div>
            ) : loading ? (
              <div className="flex items-center justify-center py-20 text-[var(--text-muted)]">
                <IconLoader className="w-8 h-8 animate-spin mr-2" />
                加载中…
              </div>
            ) : (
              <>
                {/* 提示：仅查看，不可对话 */}
                <div className="mb-6 rounded-xl border-2 border-amber-300 dark:border-amber-700 bg-amber-50 dark:bg-amber-900/30 px-4 py-4">
                  <p className="text-sm font-medium text-amber-900 dark:text-amber-100 mb-1">
                    本页仅用于查看会话与反馈，不可在此继续对话。
                  </p>
                  <p className="text-sm text-amber-800 dark:text-amber-200 mb-3">
                    如需补充知识库以改进回答，请使用下方「新增文档到知识库」。若要继续与该会话对话，请前往对话页。
                  </p>
                  <Link
                    href={`/chat?session_id=${encodeURIComponent(sessionId)}`}
                    className="inline-flex items-center gap-1.5 text-sm font-medium text-[var(--primary)] hover:underline"
                  >
                    前往对话页继续对话 →
                  </Link>
                </div>

                {/* 对话历史（只读） */}
                <section className="mb-10">
                  <h2 className="text-sm font-semibold text-[var(--text-muted)] uppercase tracking-wide mb-4">
                    对话内容
                  </h2>
                  <div className="space-y-5">
                    {messages.length === 0 ? (
                      <p className="text-sm text-[var(--text-muted)] py-8 text-center">暂无消息记录</p>
                    ) : (
                      messages.map((msg) =>
                        msg.role === "user" ? (
                          <div key={msg.id} className="flex justify-end">
                            <div className="max-w-[85%] rounded-2xl rounded-tr-md bg-[var(--primary)] text-white px-4 py-3 text-sm whitespace-pre-wrap">
                              {msg.content}
                            </div>
                          </div>
                        ) : (
                          <div key={msg.id} className="flex gap-3">
                            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-[var(--primary)] to-[#6366f1] flex items-center justify-center flex-shrink-0" />
                            <div className="flex-1 min-w-0 rounded-2xl rounded-tl-md border border-[var(--border)] bg-[var(--bg-white)] px-4 py-3 text-sm">
                              <MessageContent content={msg.content} citations={extractCitationsFromAgentResults(msg.agent_results)} />
                            </div>
                          </div>
                        )
                      )
                    )}
                  </div>
                </section>

                {/* 客户反馈 */}
                <section className="mb-10">
                  <h2 className="text-sm font-semibold text-[var(--text-muted)] uppercase tracking-wide mb-4">
                    客户反馈
                  </h2>
                  {feedbacks.length === 0 ? (
                    <div className="rounded-2xl border border-[var(--border)] bg-[var(--bg-white)] px-4 py-8 text-center text-sm text-[var(--text-muted)]">
                      该会话暂无反馈记录
                    </div>
                  ) : (
                    <div className="space-y-3">
                      {feedbacks.map((fb) => (
                        <div
                          key={fb.id}
                          className="rounded-2xl border border-[var(--border)] bg-[var(--bg-white)] dark:bg-gray-800/50 p-4 shadow-sm"
                        >
                          <div className="flex flex-wrap items-center gap-2 mb-2">
                            <span
                              className={`inline-flex items-center px-2.5 py-1 rounded-full text-xs font-medium ${ratingStyle(fb.rating)}`}
                            >
                              {fb.rating === 1 ? "👍" : fb.rating === -1 ? "👎" : "○"} {ratingLabel(fb.rating)}
                            </span>
                            {fb.rating === -1 && fb.doc_updated && (
                              <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300">
                                已更新文档
                              </span>
                            )}
                            {fb.message_index !== undefined && (
                              <span className="text-xs text-[var(--text-muted)]">第 {fb.message_index + 1} 条回复</span>
                            )}
                            {fb.created_at && (
                              <span className="text-xs text-[var(--text-muted)] ml-auto">
                                {new Date(fb.created_at).toLocaleString("zh-CN")}
                              </span>
                            )}
                          </div>
                          {(fb.comment || "").trim() ? (
                            <p className="text-sm text-[var(--text-primary)] leading-relaxed whitespace-pre-wrap mt-2 pl-1 border-l-2 border-[var(--border)]">
                              {fb.comment}
                            </p>
                          ) : (
                            <p className="text-xs text-[var(--text-muted)] mt-1">（未填写原因）</p>
                          )}
                          {fb.rating === -1 && !fb.doc_updated && (
                            <div className="mt-3 pt-3 border-t border-[var(--border)]">
                              <button
                                type="button"
                                disabled={!!markingId}
                                onClick={() => void handleMarkDocUpdated(fb.id)}
                                className="text-xs text-[var(--primary)] hover:underline disabled:opacity-50 flex items-center gap-1"
                              >
                                {markingId === fb.id ? <IconLoader className="w-3.5 h-3.5 animate-spin" /> : null}
                                已更新文档，点此同步状态
                              </button>
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </section>
              </>
            )}
          </div>
        </div>

        {/* main-footer：固定高度与位置 */}
        {sessionId && !loading && (
          <footer className="main-footer flex-shrink-0 h-[72px] border-t border-[var(--border)] bg-[var(--bg)] flex items-center">
            <div className="max-w-3xl w-full mx-auto px-4">
              <button
                type="button"
                onClick={() => setAddDocOpen(true)}
                className="w-full rounded-2xl border-2 border-dashed border-[var(--primary)]/40 bg-[var(--primary-light)]/10 hover:bg-[var(--primary-light)]/20 text-[var(--primary)] py-3 px-4 flex items-center justify-center gap-2 font-medium transition-colors"
              >
                <IconBook className="w-5 h-5" />
                新增文档到知识库
              </button>
            </div>
          </footer>
        )}
      </main>

      {/* 新增文档弹窗 */}
      {addDocOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50"
          onClick={() => {
            if (!uploading) {
              setFiles([]);
              setAddDocOpen(false);
            }
          }}
        >
          <div
            className="w-full max-w-md rounded-2xl border border-[var(--border)] bg-[var(--bg-white)] dark:bg-gray-800 shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between px-5 py-4 border-b border-[var(--border)]">
              <h3 className="text-base font-semibold text-[var(--text-primary)] flex items-center gap-2">
                <IconBook className="w-5 h-5 text-[var(--primary)]" />
                上传文档到知识库
              </h3>
              <button
                type="button"
                onClick={() => !uploading && setAddDocOpen(false)}
                className="p-2 rounded-lg text-[var(--text-muted)] hover:bg-gray-100 dark:hover:bg-gray-700"
                aria-label="关闭"
              >
                <IconClose className="w-5 h-5" />
              </button>
            </div>
            <div className="p-5 space-y-4">
              <div>
                <label className="block text-sm font-medium text-[var(--text-secondary)] mb-2">同步到知识库</label>
                <select
                  value={selectedCollection}
                  onChange={(e) => setSelectedCollection(e.target.value)}
                  disabled={uploading}
                  className="w-full px-4 py-2.5 rounded-xl border border-[var(--border)] bg-[var(--bg)] text-[var(--text-primary)]"
                >
                  {collections.map((c) => (
                    <option key={c.name} value={c.name}>{c.name}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-sm font-medium text-[var(--text-secondary)] mb-2">选择文件</label>
                <div
                  onDrop={handleDrop}
                  onDragOver={handleDragOver}
                  className={`relative w-full min-h-[120px] py-4 px-4 rounded-xl border-2 border-dashed flex items-center justify-center gap-2 transition-colors ${
                    uploading
                      ? "border-[var(--border)] bg-gray-100 dark:bg-gray-800 text-[var(--text-muted)] cursor-not-allowed"
                      : "border-[var(--border)] hover:border-[var(--primary)]/50 hover:bg-[var(--primary-light)]/10 text-[var(--text-muted)] hover:text-[var(--primary)] cursor-pointer"
                  }`}
                >
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".pdf,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.csv,.txt,.md"
                    multiple
                    className="absolute inset-0 w-full h-full opacity-0 cursor-pointer disabled:cursor-not-allowed disabled:pointer-events-none"
                    style={{ zIndex: 10 }}
                    onChange={handleFileChange}
                    disabled={uploading}
                    tabIndex={0}
                    aria-label="选择要上传的文档"
                  />
                  <span className="pointer-events-none flex items-center justify-center gap-2 text-center">
                    <IconPaperclip className="w-5 h-5 flex-shrink-0" />
                    <span>点击选择或拖拽文件到此处（PDF/Word/PPT/Excel/CSV/TXT/MD）</span>
                  </span>
                </div>
                <p className="mt-2 text-xs text-[var(--text-muted)]">
                  {files.length > 0 ? `已选 ${files.length} 个文件` : "未选择文件"}
                  {!uploading && (
                    <>
                      {" · "}
                      <button
                        type="button"
                        onClick={() => fileInputRef.current?.click()}
                        className="text-[var(--primary)] hover:underline"
                      >
                        点此选择文件
                      </button>
                    </>
                  )}
                </p>
                {files.length > 0 && (
                  <ul className="mt-3 space-y-2 max-h-40 overflow-y-auto">
                    {files.map((f, i) => (
                      <li
                        key={`${f.name}-${i}`}
                        className="flex items-center justify-between text-sm bg-[var(--bg)] rounded-lg px-3 py-2"
                      >
                        <span className="truncate flex-1">{f.name}</span>
                        <button
                          type="button"
                          onClick={() => setFiles((prev) => prev.filter((_, j) => j !== i))}
                          disabled={uploading}
                          className="text-rose-500 hover:underline text-xs ml-2"
                        >
                          移除
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              {uploadProgress && (
                <p className="text-sm text-[var(--primary)]">{uploadProgress}</p>
              )}
            </div>
            <div className="flex justify-end gap-3 px-5 py-4 border-t border-[var(--border)]">
              <button
                type="button"
                onClick={() => !uploading && setAddDocOpen(false)}
                className="px-4 py-2 text-sm text-[var(--text-secondary)] border border-[var(--border)] rounded-xl hover:bg-gray-50 dark:hover:bg-gray-700"
              >
                取消
              </button>
              <button
                type="button"
                onClick={handleUpload}
                disabled={uploading || files.length === 0}
                className="px-4 py-2 text-sm bg-[var(--primary)] text-white rounded-xl hover:bg-[var(--primary-dark)] disabled:opacity-50 flex items-center gap-2"
              >
                {uploading ? <IconLoader className="w-4 h-4 animate-spin" /> : <IconPlus className="w-4 h-4" />}
                {uploading ? "上传中…" : "上传并同步"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
