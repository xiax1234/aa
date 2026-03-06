"use client";
import { useState, useRef, useEffect, useCallback, Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { sendMessage, uploadFile, uploadFileWithProgress, transcribeAudio, listSessions, getChatHistory, deleteChat, updateChatTitle, exportChatMarkdown, createChatWS, getSystemCapabilities, getAgentInstance, listAgentInstances, getApiBase, ApiError, getSessionFeedback, submitFeedback, type ChartData, type ExecutionStep, type SessionInfo, type SystemCapabilities } from "@/lib/api";
import { IconSend, IconRobot, IconLoader, IconStop, IconPlus, IconChat, IconMenu, IconClose, IconPaperclip, IconMic, IconCopy } from "@/components/icons";
import { SkeletonChat } from "@/components/Skeleton";
import ExecutionSteps from "@/components/ExecutionSteps";
import ChartContainer from "@/components/Chart";
import MessageContent from "@/components/MessageContent";
import { extractCitationsFromAgentResults } from "@/lib/citations";
import ThinkingIndicator from "@/components/ThinkingIndicator";
import { useToast } from "@/components/Toast";
import { useHotkeys } from "@/lib/useHotkeys";
import { ShortcutBadge } from "@/components/ShortcutHint";
import ServiceHealthBadges from "@/components/ServiceHealthBadges";
import { useTypewriter } from "@/hooks/useTypewriter";
import { useAutoScroll } from "@/hooks/useAutoScroll";

interface Message {
  id: string;
  role: "user" | "assistant" | "thinking";
  content: string;
  charts?: ChartData[];
  steps?: ExecutionStep[];
  stage?: "planning" | "executing" | "merging" | "done" | "error";
  intent?: string;
  attachments?: string[];
  actions?: Array<{
    type: string;
    url: string;
    label?: string;
    title?: string;
    auto_open?: boolean;
  }>;
  trace_id?: string;
  agent_results?: Record<string, unknown>;
  message_index?: number;
  timestamp: Date;
}

interface PendingFile {
  file: File;
  preview?: string;
  /** 上传进度 0-100，undefined 表示尚未开始上传 */
  progress?: number;
  /** 上传状态 */
  status?: "pending" | "uploading" | "done" | "error";
  /** 上传失败时的错误信息 */
  errorMsg?: string;
  /** 上传开始时间戳（用于计算剩余时间） */
  uploadStartedAt?: number;
  /** 预估剩余秒数 */
  eta?: number;
}

const ALLOWED_ATTACHMENT_EXTS = new Set([
  "png", "jpg", "jpeg", "gif", "webp",
  "pdf",
  "doc", "docx",
  "ppt", "pptx",
  "xls", "xlsx",
  "csv",
  "txt", "md",
  "json",
]);

function getFileExt(name: string): string {
  const idx = name.lastIndexOf(".");
  if (idx < 0) return "";
  return name.slice(idx + 1).toLowerCase();
}

function isAllowedAttachment(file: File): boolean {
  if (file.type.startsWith("image/")) return true;
  const allowedMime = new Set([
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-powerpoint",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "text/plain",
    "text/markdown",
    "text/csv",
    "application/json",
  ]);
  if (file.type && allowedMime.has(file.type)) return true;
  return ALLOWED_ATTACHMENT_EXTS.has(getFileExt(file.name));
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatEta(seconds: number | undefined): string {
  if (!seconds || seconds <= 0) return "";
  if (seconds < 60) return `约 ${Math.ceil(seconds)} 秒`;
  return `约 ${Math.ceil(seconds / 60)} 分钟`;
}

/** 文件类型对应的图标 emoji */
function fileTypeIcon(file: File): string {
  const ext = getFileExt(file.name);
  if (file.type.startsWith("image/")) return "🖼️";
  if (ext === "pdf") return "📄";
  if (["doc", "docx"].includes(ext)) return "📝";
  if (["ppt", "pptx"].includes(ext)) return "📊";
  if (["xls", "xlsx", "csv"].includes(ext)) return "📈";
  if (["txt", "md"].includes(ext)) return "📃";
  if (ext === "json") return "{ }";
  return "📎";
}

const DEFAULT_SUGGESTED_QUESTIONS = [
  "查询各区域的销售总额，按金额排序",
  "各部门的平均薪资是多少？哪个部门最高？",
  "哪些产品的库存低于安全库存线？",
  "用 Python 帮我做一个销售数据的趋势分析",
];

function readEnvMs(name: string, fallback: number): number {
  const raw = process.env[name];
  const n = Number(raw);
  return Number.isFinite(n) && n > 0 ? n : fallback;
}

const WS_IDLE_TIMEOUT_MS = readEnvMs("NEXT_PUBLIC_WS_IDLE_TIMEOUT_MS", 65000);
const WS_HARD_TIMEOUT_MS = readEnvMs("NEXT_PUBLIC_WS_HARD_TIMEOUT_MS", 300000);

function hasMarkdownTable(content: string): boolean {
  if (!content) return false;
  // 匹配典型 Markdown 表头+分隔线，避免把普通竖线文本误判为表格。
  return /\|.+\|\n\|[\s:-]+\|/m.test(content);
}

function dedupeChartsAgainstContent(content: string, charts: ChartData[] | undefined): ChartData[] {
  const list = Array.isArray(charts) ? charts : [];
  if (list.length === 0) return [];
  if (!hasMarkdownTable(content)) return list;
  return list.filter((c) => c?.chart_type !== "table");
}

type ExportTablePayload = {
  title: string;
  columns: string[];
  rows: Array<Array<string | number | null>>;
};

function _normalizeRows(columns: string[], rows: unknown[]): Array<Array<string | number | null>> {
  if (!Array.isArray(rows)) return [];
  return rows.map((row) => {
    if (Array.isArray(row)) {
      return row.map((cell) => (cell === undefined ? null : (cell as string | number | null)));
    }
    if (row && typeof row === "object") {
      const obj = row as Record<string, unknown>;
      return columns.map((c) => {
        const v = obj[c];
        if (v === undefined) return null;
        if (typeof v === "number" || typeof v === "string") return v;
        if (v === null) return null;
        return JSON.stringify(v);
      });
    }
    return [row as string | number | null];
  });
}

function extractExportTableFromMessage(msg: Message): ExportTablePayload | null {
  const charts = Array.isArray(msg.charts) ? msg.charts : [];
  for (const chart of charts) {
    if (!chart || chart.chart_type !== "table") continue;
    const columns = Array.isArray(chart.data?.columns) ? chart.data.columns.map((x: unknown) => String(x ?? "")).filter(Boolean) : [];
    const rawRows = Array.isArray(chart.data?.rows) ? chart.data.rows : [];
    const inferredColumns = columns.length > 0
      ? columns
      : (() => {
          const firstObj = rawRows.find((r: unknown) => r && typeof r === "object" && !Array.isArray(r)) as Record<string, unknown> | undefined;
          return firstObj ? Object.keys(firstObj).filter((k) => !k.startsWith("__")) : [];
        })();
    if (inferredColumns.length === 0 || rawRows.length === 0) continue;
    return {
      title: chart.title || "table_export",
      columns: inferredColumns,
      rows: _normalizeRows(inferredColumns, rawRows as unknown[]),
    };
  }

  const results = msg.agent_results;
  if (!results || typeof results !== "object") return null;
  for (const val of Object.values(results)) {
    if (!val || typeof val !== "object") continue;
    const vObj = val as Record<string, unknown>;
    const data = (vObj.data && typeof vObj.data === "object") ? (vObj.data as Record<string, unknown>) : null;
    if (!data) continue;

    if (Array.isArray(data.rows) && data.rows.length > 0) {
      const rows = data.rows as unknown[];
      let columns: string[] = [];
      const firstObj = rows.find((r) => r && typeof r === "object" && !Array.isArray(r)) as Record<string, unknown> | undefined;
      if (firstObj) columns = Object.keys(firstObj).filter((k) => !k.startsWith("__"));
      if (columns.length > 0) {
        return {
          title: String(data.title || vObj.menu_name || "table_export"),
          columns,
          rows: _normalizeRows(columns, rows),
        };
      }
    }

    if (Array.isArray(data.menus)) {
      for (const menu of data.menus as Array<Record<string, unknown>>) {
        if (!menu || typeof menu !== "object") continue;
        const menuRows = Array.isArray(menu.rows) ? (menu.rows as unknown[]) : [];
        if (menuRows.length === 0) continue;
        const firstObj = menuRows.find((r) => r && typeof r === "object" && !Array.isArray(r)) as Record<string, unknown> | undefined;
        if (!firstObj) continue;
        const columns = Object.keys(firstObj).filter((k) => !k.startsWith("__"));
        if (columns.length === 0) continue;
        return {
          title: String(menu.menu || menu.keyword || "table_export"),
          columns,
          rows: _normalizeRows(columns, menuRows),
        };
      }
    }
  }
  return null;
}

function _xmlEscape(v: unknown): string {
  return String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

function _xmlCell(v: unknown): string {
  if (v === null || v === undefined || v === "") {
    return "<Cell><Data ss:Type=\"String\"></Data></Cell>";
  }
  if (typeof v === "number" && Number.isFinite(v)) {
    return `<Cell><Data ss:Type="Number">${v}</Data></Cell>`;
  }
  const raw = String(v);
  const num = Number(raw.replace(/,/g, "").trim());
  if (raw.trim() && Number.isFinite(num) && /^-?\d+(\.\d+)?$/.test(raw.replace(/,/g, "").trim())) {
    return `<Cell><Data ss:Type="Number">${num}</Data></Cell>`;
  }
  return `<Cell><Data ss:Type="String">${_xmlEscape(raw)}</Data></Cell>`;
}

function _buildExcelXml(payload: ExportTablePayload): string {
  const header = payload.columns.map((c) => `<Cell><Data ss:Type="String">${_xmlEscape(c)}</Data></Cell>`).join("");
  const body = payload.rows
    .map((row) => `<Row>${payload.columns.map((_, i) => _xmlCell(row[i])).join("")}</Row>`)
    .join("");
  return `<?xml version="1.0"?>
<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"
 xmlns:o="urn:schemas-microsoft-com:office:office"
 xmlns:x="urn:schemas-microsoft-com:office:excel"
 xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet"
 xmlns:html="http://www.w3.org/TR/REC-html40">
 <Worksheet ss:Name="Sheet1">
  <Table>
   <Row>${header}</Row>
   ${body}
  </Table>
 </Worksheet>
</Workbook>`;
}

function _safeFileName(name: string): string {
  const base = String(name || "table_export").trim();
  const cleaned = base.replace(/[\\/:*?"<>|]/g, "_").replace(/\s+/g, "_");
  return cleaned || "table_export";
}

type CrudConfirmationPayload = {
  crud_intent: "create" | "update" | "delete";
  crud_result?: "success" | "failed" | "not_found";
  menu_name: string;
  fields: string[];
  page_url?: string;
  detail_url?: string;
  prefill_fields?: Record<string, string>;
  created_fields?: Record<string, string>;
  updated_fields?: Record<string, string>;
  deleted_count?: number;
  needs_more_info?: boolean;
  needs_confirm?: boolean;
  matches_preview?: string[];
  error_detail?: string;
  document_id?: string;
};

function extractCrudConfirmation(agentResults: Record<string, unknown> | undefined): CrudConfirmationPayload | null {
  if (!agentResults || typeof agentResults !== "object") return null;
  for (const value of Object.values(agentResults)) {
    if (!value || typeof value !== "object") continue;
    const item = value as Record<string, unknown>;
    const data = (item.data && typeof item.data === "object") ? (item.data as Record<string, unknown>) : null;
    if (!data) continue;
    const intent = String(data.crud_intent || "").trim();
    if (!intent || !["create", "update", "delete"].includes(intent)) continue;
    const normalizeRecord = (src: unknown): Record<string, string> | undefined => {
      if (!src || typeof src !== "object" || Array.isArray(src)) return undefined;
      const out: Record<string, string> = {};
      for (const [k, v] of Object.entries(src as Record<string, unknown>)) {
        out[String(k)] = String(v ?? "");
      }
      return out;
    };
    return {
      crud_intent: intent as CrudConfirmationPayload["crud_intent"],
      crud_result: (typeof data.crud_result === "string" ? data.crud_result : undefined) as CrudConfirmationPayload["crud_result"],
      menu_name: String(data.menu_name || "").trim(),
      fields: Array.isArray(data.fields) ? data.fields.map((x) => String(x)).filter(Boolean) : [],
      page_url: typeof data.page_url === "string" ? data.page_url : undefined,
      detail_url: typeof data.detail_url === "string" ? data.detail_url : undefined,
      prefill_fields: normalizeRecord(data.prefill_fields),
      created_fields: normalizeRecord(data.created_fields),
      updated_fields: normalizeRecord(data.updated_fields),
      deleted_count: typeof data.deleted_count === "number" ? data.deleted_count : undefined,
      needs_more_info: data.needs_more_info === true,
      needs_confirm: data.needs_confirm === true,
      matches_preview: Array.isArray(data.matches_preview) ? data.matches_preview.map((x) => String(x)).filter(Boolean) : undefined,
      error_detail: typeof data.error_detail === "string" ? data.error_detail : undefined,
      document_id: typeof data.document_id === "string" ? data.document_id : undefined,
    };
  }
  return null;
}

export default function ChatPageWrapper() {
  return (
    <Suspense fallback={<div className="h-full flex items-center justify-center"><IconLoader className="w-8 h-8 text-[var(--primary)]" /></div>}>
      <ChatPage />
    </Suspense>
  );
}

function ChatPage() {
  const searchParams = useSearchParams();
  const instanceId = searchParams.get("instance_id") || undefined;
  const { toast } = useToast();
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [sessionId, setSessionId] = useState<string>("");
  const [sessions, setSessions] = useState<SessionInfo[]>([]);
  const [sessionsLoading, setSessionsLoading] = useState(true);
  const [sessionLoadingHistory, setSessionLoadingHistory] = useState(false);
  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");
  const [renaming, setRenaming] = useState(false);
  const [exportingSessionId, setExportingSessionId] = useState<string | null>(null);
  const [pendingFiles, setPendingFiles] = useState<PendingFile[]>([]);
  const [uploading, setUploading] = useState(false);
  const [isRecording, setIsRecording] = useState(false);
  const [isTranscribing, setIsTranscribing] = useState(false);
  const [speechSupported, setSpeechSupported] = useState(true);
  const [currentInstance, setCurrentInstance] = useState<{ name: string; agent_type?: string } | null>(null);
  const [sessionPanelOpen, setSessionPanelOpen] = useState(false);
  const [isEmbed, setIsEmbed] = useState(false);
  const [sessionFilter, setSessionFilter] = useState("");
  const [debouncedSessionFilter, setDebouncedSessionFilter] = useState("");
  type SessionTimeRange = "all" | "7d" | "30d" | "custom";
  const [sessionTimeRange, setSessionTimeRange] = useState<SessionTimeRange>("all");
  const [customStartDate, setCustomStartDate] = useState("");
  const [customEndDate, setCustomEndDate] = useState("");
  const [showModeBanner, setShowModeBanner] = useState(true);
  const [showNoPublishedCta, setShowNoPublishedCta] = useState(false);
  const [feedbackByIndex, setFeedbackByIndex] = useState<Record<number, { rating: -1 | 0 | 1; comment?: string }>>({});
  const [feedbackSubmitting, setFeedbackSubmitting] = useState<string>("");
  const [copiedMsgId, setCopiedMsgId] = useState("");
  const [exportingMsgId, setExportingMsgId] = useState("");
  const [expandedThinkingByMsg, setExpandedThinkingByMsg] = useState<Record<string, boolean>>({});
  /** 差评时填写反馈意见的弹窗 */
  const [feedbackCommentModal, setFeedbackCommentModal] = useState<{ msg: Message; initialComment: string } | null>(null);
  const [feedbackCommentDraft, setFeedbackCommentDraft] = useState("");
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const openedActionKeysRef = useRef<Set<string>>(new Set());
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<BlobPart[]>([]);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  /** 当前对话的 WebSocket 与清理函数，用于「终止回答」 */
  const chatWsRef = useRef<{ ws: WebSocket; clearTimers: () => void } | null>(null);
  /** 用于发送区按钮/Enter：始终读取最新的「是否思考中」，避免闭包旧值 */
  const isThinkingRef = useRef(false);

  // 使用智能体实例时拉取名称并展示
  useEffect(() => {
    if (!instanceId) {
      setCurrentInstance(null);
      return;
    }
    getAgentInstance(instanceId)
      .then((inst) => setCurrentInstance({ name: inst.name, agent_type: inst.agent_type }))
      .catch(() => setCurrentInstance({ name: "未知智能体", agent_type: undefined }));
  }, [instanceId]);

  useEffect(() => {
    try {
      const v = localStorage.getItem("marsagent_hide_mode_banner");
      setShowModeBanner(v !== "1");
    } catch {}
  }, []);

  useEffect(() => {
    const supported = !!(window.MediaRecorder && navigator.mediaDevices?.getUserMedia);
    setSpeechSupported(supported);
  }, []);

  // 嵌入（悬浮对话框）内不显示会话列表按钮
  useEffect(() => {
    if (typeof window === "undefined") return;
    setIsEmbed(window.self !== window.top);
  }, []);

  const dismissModeBanner = () => {
    setShowModeBanner(false);
    try { localStorage.setItem("marsagent_hide_mode_banner", "1"); } catch {}
  };

  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, []);

  useEffect(() => { scrollToBottom(); }, [messages, scrollToBottom]);

  useEffect(() => {
    if (feedbackCommentModal) {
      setFeedbackCommentDraft(feedbackCommentModal.initialComment);
    }
  }, [feedbackCommentModal]);

  // 关键词防抖，减少请求频率
  useEffect(() => {
    const t = setTimeout(() => setDebouncedSessionFilter(sessionFilter), 300);
    return () => clearTimeout(t);
  }, [sessionFilter]);

  const filteredSessions = sessions;

  useEffect(() => {
    for (const msg of messages) {
      if (msg.role !== "assistant") continue;
      for (const action of msg.actions || []) {
        if (action.type !== "open_url" || !action.auto_open || !action.url) continue;
        const key = `${msg.id}|${action.type}|${action.url}`;
        if (openedActionKeysRef.current.has(key)) continue;
        openedActionKeysRef.current.add(key);
        window.open(action.url, "_blank");
      }
    }
  }, [messages]);

  // 根据时间范围计算 start_date / end_date（YYYY-MM-DD）
  const getTimeRangeParams = useCallback(() => {
    if (sessionTimeRange === "all") return { start_date: undefined as string | undefined, end_date: undefined as string | undefined };
    const now = new Date();
    const today = now.toISOString().slice(0, 10);
    if (sessionTimeRange === "7d") {
      const d = new Date(now); d.setDate(d.getDate() - 7);
      return { start_date: d.toISOString().slice(0, 10), end_date: today };
    }
    if (sessionTimeRange === "30d") {
      const d = new Date(now); d.setDate(d.getDate() - 30);
      return { start_date: d.toISOString().slice(0, 10), end_date: today };
    }
    if (sessionTimeRange === "custom") {
      const start = customStartDate.trim().slice(0, 10);
      const end = customEndDate.trim().slice(0, 10);
      return { start_date: start || undefined, end_date: end || undefined };
    }
    return { start_date: undefined, end_date: undefined };
  }, [sessionTimeRange, customStartDate, customEndDate]);

  // 加载会话列表（支持关键词与时间范围，由后端筛选）
  const loadSessions = useCallback(async () => {
    setSessionsLoading(true);
    try {
      const { start_date, end_date } = getTimeRangeParams();
      const keyword = debouncedSessionFilter.trim() || undefined;
      const data = await listSessions({
        limit: 50,
        keyword,
        start_date,
        end_date,
      });
      setSessions(data.sessions);
    } catch {
      setSessions([]);
    } finally {
      setSessionsLoading(false);
    }
  }, [debouncedSessionFilter, getTimeRangeParams]);

  useEffect(() => { loadSessions(); }, [loadSessions]);

  useEffect(() => {
    const agent = searchParams.get("agent");
    if (agent) {
      setInput(`使用 ${agent} `);
      inputRef.current?.focus();
    }
  }, [searchParams]);

  // 加载历史会话
  const loadSessionFeedback = useCallback(async (sid: string) => {
    if (!sid) {
      setFeedbackByIndex({});
      return;
    }
    try {
      const res = await getSessionFeedback(sid);
      const next: Record<number, { rating: -1 | 0 | 1; comment?: string }> = {};
      for (const fb of res.feedbacks || []) {
        const idx = Number(fb.message_index);
        if (!Number.isFinite(idx) || idx < 0) continue;
        if (next[idx]) continue;
        const rating = Number(fb.rating);
        if (rating === 1 || rating === 0 || rating === -1) {
          next[idx] = { rating: rating as -1 | 0 | 1, comment: fb.comment || "" };
        }
      }
      setFeedbackByIndex(next);
    } catch {
      setFeedbackByIndex({});
    }
  }, []);

  const loadSession = useCallback(async (sid: string) => {
    if (sid === sessionId) return;
    setSessionId(sid);
    setSessionPanelOpen(false);
    setMessages([]);
    setSessionLoadingHistory(true);
    try {
      const data = await getChatHistory(sid);
      let assistantIdx = 0;
      const msgs: Message[] = data.messages.map((m: Record<string, unknown>, i: number) => ({
        id: `hist_${i}`,
        role: m.role as "user" | "assistant",
        content: String(m.content ?? ""),
        charts: Array.isArray(m.charts) ? m.charts : [],
        steps: Array.isArray(m.execution_steps) ? m.execution_steps : (Array.isArray(m.steps) ? m.steps : []),
        agent_results: (m.agent_results && typeof m.agent_results === "object") ? (m.agent_results as Record<string, unknown>) : undefined,
        trace_id: String(m.trace_id || ""),
        route_explanation: (m.route_explanation && typeof m.route_explanation === "object") ? (m.route_explanation as Record<string, unknown>) : undefined,
        message_index:
          m.role === "assistant"
            ? (typeof m.message_index === "number" ? Number(m.message_index) : assistantIdx++)
            : undefined,
        stage: "done",
        timestamp: new Date(),
      }));
      setMessages(msgs);
      await loadSessionFeedback(sid);
      loadSessions();
    } catch {
      setMessages([]);
      toast("加载对话历史失败", "error");
    } finally {
      setSessionLoadingHistory(false);
    }
  }, [sessionId, loadSessionFeedback, loadSessions]);

  useEffect(() => {
    if (!sessionId) {
      setFeedbackByIndex({});
      return;
    }
    loadSessionFeedback(sessionId);
  }, [sessionId, loadSessionFeedback]);

  // 从 URL 的 session_id 加载对话历史（含从配置页「反馈」入口跳转过来的情况）
  const sessionIdFromUrl = (searchParams.get("session_id") || "").trim();
  useEffect(() => {
    const sid = sessionIdFromUrl || (typeof window !== "undefined" ? (new URLSearchParams(window.location.search).get("session_id") || "").trim() : "");
    if (!sid) return;
    if (sid === sessionId) return;
    void loadSession(sid);
  }, [sessionIdFromUrl, sessionId, loadSession]);

  const handleDeleteSession = async (sid: string, e: React.MouseEvent) => {
    e.stopPropagation();
    if (!confirm("确定删除此对话？")) return;
    await deleteChat(sid);
    if (sid === sessionId) {
      setSessionId("");
      setMessages([]);
    }
    loadSessions();
  };

  const startRenameSession = (s: SessionInfo, e: React.MouseEvent) => {
    e.stopPropagation();
    setEditingSessionId(s.session_id);
    setEditingTitle(s.title || "");
  };

  const cancelRenameSession = (e?: React.MouseEvent) => {
    e?.stopPropagation();
    setEditingSessionId(null);
    setEditingTitle("");
  };

  const submitRenameSession = async (sid: string, e?: React.MouseEvent) => {
    e?.stopPropagation();
    if (renaming) return;
    const title = editingTitle.trim();
    if (!title) {
      toast("会话名称不能为空", "error");
      return;
    }
    setRenaming(true);
    try {
      await updateChatTitle(sid, title);
      setSessions((prev) => prev.map((s) => (s.session_id === sid ? { ...s, title } : s)));
      setEditingSessionId(null);
      setEditingTitle("");
      toast("会话已重命名", "success");
    } catch (err: unknown) {
      toast(`改名失败：${toActionableError(err)}`, "error");
    } finally {
      setRenaming(false);
    }
  };

  const handleExportSession = async (sid: string, e?: React.MouseEvent) => {
    e?.stopPropagation();
    if (exportingSessionId) return;
    setExportingSessionId(sid);
    try {
      await exportChatMarkdown(sid);
      toast("会话已导出为 Markdown", "success");
    } catch (err: unknown) {
      toast(`导出失败：${toActionableError(err)}`, "error");
    } finally {
      setExportingSessionId(null);
    }
  };

  const handleInputChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setInput(e.target.value);
    e.target.style.height = "auto";
    e.target.style.height = Math.min(e.target.scrollHeight, 128) + "px";
  };

  // 添加文件到待上传列表
  const addFiles = (files: FileList | File[]) => {
    const validFiles = Array.from(files).filter((f) => isAllowedAttachment(f));
    if (!validFiles.length) {
      toast("仅支持图片、PDF、Word、PPT、Excel、CSV、TXT、MD、JSON 附件", "error");
      return;
    }
    const newItems = validFiles.map((file) => ({
      file,
      preview: file.type.startsWith("image/") ? URL.createObjectURL(file) : undefined,
    }));
    setPendingFiles((prev) => [...prev, ...newItems]);
  };

  const removePendingFile = (index: number) => {
    setPendingFiles((prev) => {
      if (prev[index]?.preview) URL.revokeObjectURL(prev[index].preview);
      return prev.filter((_, i) => i !== index);
    });
  };

  // 粘贴事件处理
  const handlePaste = (e: React.ClipboardEvent) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    const files: File[] = [];
    for (let i = 0; i < items.length; i++) {
      if (items[i].type.startsWith("image/")) {
        const file = items[i].getAsFile();
        if (file) files.push(file);
      }
    }
    if (files.length) {
      e.preventDefault();
      addFiles(files);
    }
  };

  // 拖拽事件处理
  const [isDragging, setIsDragging] = useState(false);
  const handleDragOver = (e: React.DragEvent) => { e.preventDefault(); setIsDragging(true); };
  const handleDragLeave = () => setIsDragging(false);
  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer?.files) addFiles(e.dataTransfer.files);
  };

  const appendInputText = (text: string) => {
    setInput((prev) => {
      const next = (prev ? `${prev.trimEnd()} ` : "") + text.trim();
      requestAnimationFrame(() => {
        if (inputRef.current) {
          inputRef.current.style.height = "auto";
          inputRef.current.style.height = Math.min(inputRef.current.scrollHeight, 128) + "px";
        }
      });
      return next;
    });
  };

  const handleToggleVoice = () => {
    if (loading || uploading || isTranscribing) return;
    if (isRecording) {
      mediaRecorderRef.current?.stop();
      return;
    }
    if (!speechSupported) {
      toast("当前浏览器不支持录音，请使用 Chrome", "error");
      return;
    }
    (async () => {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        mediaStreamRef.current = stream;
        const mimeType = MediaRecorder.isTypeSupported("audio/webm;codecs=opus") ? "audio/webm;codecs=opus" : "";
        const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
        mediaRecorderRef.current = recorder;
        audioChunksRef.current = [];
        recorder.ondataavailable = (event: BlobEvent) => {
          if (event.data && event.data.size > 0) {
            audioChunksRef.current.push(event.data);
          }
        };
        recorder.onerror = () => {
          toast("录音失败，请重试", "error");
          setIsRecording(false);
        };
        recorder.onstop = async () => {
          setIsRecording(false);
          mediaRecorderRef.current = null;
          mediaStreamRef.current?.getTracks().forEach((t) => t.stop());
          mediaStreamRef.current = null;
          const chunkType = audioChunksRef.current[0] instanceof Blob ? (audioChunksRef.current[0] as Blob).type : "audio/webm";
          const blob = new Blob(audioChunksRef.current, { type: chunkType || "audio/webm" });
          audioChunksRef.current = [];
          if (blob.size === 0) return;
          setIsTranscribing(true);
          try {
            const ext = (blob.type || "").includes("mp4") ? "m4a" : "webm";
            const file = new File([blob], `voice.${ext}`, { type: blob.type || "audio/webm" });
            const result = await transcribeAudio(file);
            if (result.text?.trim()) {
              appendInputText(result.text.trim());
            } else {
              toast("未识别到语音内容，请再说一遍", "error");
            }
          } catch (err: unknown) {
            toast(`语音转写失败：${toActionableError(err)}`, "error");
          } finally {
            setIsTranscribing(false);
          }
        };
        recorder.start();
        setIsRecording(true);
      } catch {
        toast("无法访问麦克风，请检查浏览器权限", "error");
        setIsRecording(false);
      }
    })().catch(() => {
      setIsRecording(false);
      toast("录音启动失败，请重试", "error");
    });
  };

  useEffect(() => {
    return () => {
      mediaRecorderRef.current?.stop();
      mediaStreamRef.current?.getTracks().forEach((t) => t.stop());
    };
  }, []);

  const handleSend = async (text?: string) => {
    const msg = text || input.trim();
    if ((!msg && pendingFiles.length === 0) || loading) return;
    if (msg.length > 10000) { toast("消息长度不能超过 10000 个字符", "error"); return; }
    setShowNoPublishedCta(false);

    // 先上传附件
    let attachmentUrls: string[] = [];
    const hasPdfAttachment = pendingFiles.some((pf) => pf.file.type === "application/pdf");
    if (pendingFiles.length > 0) {
      setUploading(true);
      try {
        const results = await Promise.all(pendingFiles.map((pf) => uploadFile(pf.file)));
        attachmentUrls = results.map((r) => `${getApiBase()}${r.url}`);
      } catch (err: unknown) {
        toast(`附件上传失败：${toActionableError(err)}（可重试）`, "error");
        setUploading(false);
        return;
      }
      setUploading(false);
    }

    const userMsg: Message = {
      id: Date.now().toString(),
      role: "user",
      content: msg || (attachmentUrls.length ? (hasPdfAttachment ? "请分析这份附件" : "请分析这张图片") : ""),
      attachments: attachmentUrls.length > 0 ? attachmentUrls : undefined,
      timestamp: new Date(),
    };
    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    // 清除待上传文件
    pendingFiles.forEach((pf) => { if (pf.preview) URL.revokeObjectURL(pf.preview); });
    setPendingFiles([]);
    setLoading(true);
    if (inputRef.current) inputRef.current.style.height = "auto";

    const assistantId = (Date.now() + 1).toString();
    const isInstanceChat = !!instanceId;
    // 先放一条 assistant 占位；使用智能体实例时显示「正在查询」避免长时间空白
    setMessages((prev) => {
      const assistantIndex = prev.filter((x) => x.role === "assistant").length;
      return [
        ...prev,
        {
          id: assistantId,
          role: "assistant",
          content: isInstanceChat ? "正在规划执行路径..." : "",
          stage: "planning",
          steps: [],
          message_index: assistantIndex,
          timestamp: new Date(),
        },
      ];
    });

    const sid = sessionId || `sess_${Date.now().toString(36)}`;
    if (!sessionId) setSessionId(sid);

    // WebSocket 实时通信
    try {
      const ws = createChatWS(sid);
      let resolved = false;
      let fallbackStarted = false;
      let hardTimeoutId: ReturnType<typeof setTimeout> | null = null;
      let idleTimeoutId: ReturnType<typeof setTimeout> | null = null;

      const clearTimers = () => {
        if (hardTimeoutId) clearTimeout(hardTimeoutId);
        if (idleTimeoutId) clearTimeout(idleTimeoutId);
      };

      chatWsRef.current = { ws, clearTimers };

      const startHttpFallback = (reason: string) => {
        if (resolved || fallbackStarted) return;
        fallbackStarted = true;
        chatWsRef.current = null;
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId
              ? { ...m, stage: "merging", content: `连接中断（${reason}），正在切换到稳定通道继续处理...` }
              : m
          )
        );
        try { ws.close(); } catch {}
        void httpFallback(userMsg.content, sid, assistantId, attachmentUrls, instanceId);
      };

      const resetIdleTimer = () => {
        if (idleTimeoutId) clearTimeout(idleTimeoutId);
        idleTimeoutId = setTimeout(() => {
          startHttpFallback("WebSocket 长时间无响应");
        }, WS_IDLE_TIMEOUT_MS);
      };

      ws.onopen = () => {
        ws.send(JSON.stringify({
          message: userMsg.content,
          attachments: attachmentUrls.length ? attachmentUrls : undefined,
          agent_instance_id: instanceId,
        }));
        resetIdleTimer();
      };

      ws.onmessage = (event) => {
        resetIdleTimer();
        try {
          const msg = JSON.parse(event.data);

          if (msg.type === "execution_step") {
            // 实时追加执行步骤
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, steps: [...(m.steps || []), msg.data] }
                  : m
              )
            );
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, stage: mapPhaseToStage(msg.data?.phase), content: m.content || stageText[mapPhaseToStage(msg.data?.phase) as NonNullable<Message["stage"]>] }
                  : m
              )
            );
          } else if (msg.type === "heartbeat") {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId && m.stage !== "done" && m.stage !== "error"
                  ? { ...m, stage: m.stage || "executing", content: m.content || "正在执行中..." }
                  : m
              )
            );
          } else if (msg.type === "final" || msg.type === "agent_result") {
            // 最终结果到达
            resolved = true;
            chatWsRef.current = null;
            clearTimers();
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      content: msg.content || "",
                      stage: "done",
                    charts: msg.data?.charts || [],
                    steps: msg.data?.execution_steps || m.steps || [],
                    actions: msg.data?.actions || [],
                    agent_results: msg.data?.agent_results || m.agent_results,
                    trace_id: String(msg.data?.trace_id || msg.trace_id || m.trace_id || ""),
                    route_explanation: msg.data?.route_explanation ?? undefined,
                  }
                : m
              )
            );
            setLoading(false);
            loadSessions();
            ws.close();
          } else if (msg.type === "error") {
            resolved = true;
            chatWsRef.current = null;
            clearTimers();
            if (msg.error_code === "NO_PUBLISHED_INSTANCE") {
              setShowNoPublishedCta(true);
            }
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, stage: "error", content: `请求失败：${msg.content || "请稍后重试"}` }
                  : m
              )
            );
            setLoading(false);
            ws.close();
          }
        } catch {}
      };

      ws.onerror = () => {
        startHttpFallback("WebSocket 错误");
      };
      ws.onclose = () => {
        if (!resolved) startHttpFallback("WebSocket 连接关闭");
      };

      // 长任务超时兜底（默认 5 分钟，可通过 NEXT_PUBLIC_WS_HARD_TIMEOUT_MS 调整）
      hardTimeoutId = setTimeout(() => {
        startHttpFallback("处理超时");
      }, WS_HARD_TIMEOUT_MS);
    } catch {
      chatWsRef.current = null;
      httpFallback(userMsg.content, sid, assistantId, attachmentUrls, instanceId);
    }
  };

  // HTTP 回退（WebSocket 不可用时）
  const httpFallback = async (
    text: string,
    sid: string,
    assistantId: string,
    attachments: string[],
    instanceId?: string,
  ) => {
    try {
      const res = await sendMessage(text, sid, attachments.length ? attachments : undefined, instanceId);
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? {
                ...m,
                stage: "done",
                content: res.response,
                charts: res.charts,
                steps: res.execution_steps,
                actions: res.actions || [],
                agent_results: res.agent_results || m.agent_results,
                trace_id: res.trace_id || m.trace_id || "",
                route_explanation: res.route_explanation ?? undefined,
              }
            : m
        )
      );
      loadSessions();
    } catch (err: unknown) {
      if (err instanceof ApiError && err.code === "NO_PUBLISHED_INSTANCE") {
        setShowNoPublishedCta(true);
      }
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId ? { ...m, stage: "error", content: `请求失败：${toActionableError(err)}` } : m
        )
      );
    } finally {
      setLoading(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key !== "Enter" || e.shiftKey) return;
    e.preventDefault();
    if (isThinkingRef.current) handleCancelResponse();
    else handleSend();
  };

  const handleNewChat = () => {
    setMessages([]);
    setSessionId("");
    setInput("");
    setFeedbackByIndex({});
    setSessionPanelOpen(false);
    inputRef.current?.focus();
  };

  /** 终止当前回答：关闭 WebSocket、清定时器并更新 UI（无进行中请求时仅更新最后一条消息为已取消） */
  const handleCancelResponse = useCallback(() => {
    const current = chatWsRef.current;
    if (current) {
      current.clearTimers();
      try {
        current.ws.close();
      } catch {}
      chatWsRef.current = null;
    }
    setLoading(false);
    setMessages((prev) => {
      const last = prev[prev.length - 1];
      if (last?.role === "assistant" && last.stage !== "done" && last.stage !== "error") {
        return prev.map((m) => (m.id === last.id ? { ...m, stage: "error" as const, content: "已取消请求" } : m));
      }
      return prev;
    });
  }, []);

  // ── 聊天页快捷键 ──
  useHotkeys([
    // Ctrl/Cmd + Enter — 发送消息（输入框内也生效）
    { mod: true, key: "Enter", enableInInput: true, handler: () => handleSend() },
    // Ctrl/Cmd + N — 新建对话
    { mod: true, key: "n", handler: () => handleNewChat() },
    // Ctrl/Cmd + Shift + S — 切换会话面板
    { mod: true, shift: true, key: "s", handler: () => setSessionPanelOpen((v) => !v) },
    // Escape — 取消当前请求（关闭 WebSocket 并停止 loading）
    { key: "Escape", enableInInput: true, handler: () => handleCancelResponse() },
    // Ctrl/Cmd + K — 聚焦输入框
    { mod: true, key: "k", handler: () => { inputRef.current?.focus(); } },
  ]);

  const handleFeedback = async (msg: Message, rating: 1 | -1) => {
    if (msg.role !== "assistant") return;
    const msgIndex = typeof msg.message_index === "number" ? msg.message_index : -1;
    if (msgIndex < 0) return;
    const existing = feedbackByIndex[msgIndex]?.rating || 0;
    const nextRating: -1 | 0 | 1 = existing === rating ? 0 : (rating as -1 | 1);
    const comment = feedbackByIndex[msgIndex]?.comment || "";
    if (nextRating === -1) {
      setFeedbackCommentModal({ msg, initialComment: comment });
      setFeedbackCommentDraft(comment);
      return;
    }
    const sid = sessionId;
    if (!sid) {
      toast("无法提交反馈：会话未就绪", "error");
      return;
    }
    const key = `${msg.id}:${nextRating}`;
    setFeedbackSubmitting(key);
    try {
      await submitFeedback({
        session_id: sid,
        trace_id: msg.trace_id || "",
        message_index: msgIndex,
        rating: nextRating,
        comment,
      });
      setFeedbackByIndex((prev) => ({ ...prev, [msgIndex]: { rating: nextRating, comment } }));
      if (nextRating === 0) {
        toast("反馈已取消", "success");
      } else {
        toast("感谢反馈", "success");
      }
    } catch (err) {
      toast(`提交反馈失败：${toActionableError(err)}`, "error");
    } finally {
      setFeedbackSubmitting("");
    }
  };

  const handleFeedbackCommentSubmit = async () => {
    const payload = feedbackCommentModal;
    if (!payload) return;
    if (!sessionId) {
      toast("无法提交：会话未就绪，请先发送一条消息", "error");
      return;
    }
    const msg = payload.msg;
    const msgIndex = Number(msg.message_index);
    if (!Number.isFinite(msgIndex) || msgIndex < 0) return;
    const comment = feedbackCommentDraft.trim();
    setFeedbackCommentModal(null);
    setFeedbackCommentDraft("");
    const key = `${msg.id}:-1`;
    setFeedbackSubmitting(key);
    try {
      await submitFeedback({
        session_id: sessionId,
        trace_id: msg.trace_id || "",
        message_index: msgIndex,
        rating: -1,
        comment,
      });
      setFeedbackByIndex((prev) => ({ ...prev, [msgIndex]: { rating: -1 as -1 | 0 | 1, comment } }));
      toast("感谢您的反馈，我们会根据您的意见进行持续的优化和改进", "success");
    } catch (err) {
      toast(`提交反馈失败：${toActionableError(err)}`, "error");
    } finally {
      setFeedbackSubmitting("");
    }
  };

  const copyToClipboard = async (text: string, msgId: string) => {
    try {
      await navigator.clipboard.writeText(text || "");
      setCopiedMsgId(msgId);
      setTimeout(() => setCopiedMsgId(""), 1500);
      toast("已复制", "success");
    } catch (err) {
      toast(`复制失败：${toActionableError(err)}`, "error");
    }
  };

  const handleExportMessageExcel = (msg: Message) => {
    if (exportingMsgId) return;
    const payload = extractExportTableFromMessage(msg);
    if (!payload || payload.columns.length === 0 || payload.rows.length === 0) {
      toast("当前消息没有可导出的表格数据", "error");
      return;
    }
    try {
      setExportingMsgId(msg.id);
      const xml = _buildExcelXml(payload);
      const blob = new Blob([xml], { type: "application/vnd.ms-excel;charset=utf-8;" });
      const link = document.createElement("a");
      const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-");
      link.href = URL.createObjectURL(blob);
      link.download = `${_safeFileName(payload.title)}_${stamp}.xls`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(link.href);
      toast("Excel 已导出", "success");
    } catch (err) {
      toast(`导出失败：${toActionableError(err)}`, "error");
    } finally {
      setTimeout(() => setExportingMsgId(""), 300);
    }
  };

  // 思考中：loading 为 true 或最后一条是助手且未结束（避免状态不同步时按钮不显示）
  const lastMsg = messages[messages.length - 1];
  const isThinking =
    loading ||
    (lastMsg?.role === "assistant" && lastMsg.stage !== "done" && lastMsg.stage !== "error");
  isThinkingRef.current = isThinking;

  return (
    <div className="relative h-full flex bg-[var(--bg)] overflow-hidden">
      {sessionPanelOpen && (
        <button
          type="button"
          className="md:hidden fixed inset-0 z-20 bg-slate-900/35"
          onClick={() => setSessionPanelOpen(false)}
          aria-label="关闭会话列表"
        />
      )}

      {/* ===== 左侧会话历史 ===== */}
      <div className={`fixed inset-y-0 left-0 z-30 w-[280px] md:w-[260px] h-full bg-[var(--bg-white)] border-r border-[var(--border)] flex flex-col flex-shrink-0 transition-transform duration-200 md:static md:translate-x-0 ${
        sessionPanelOpen ? "translate-x-0" : "-translate-x-full"
      }`}>
        <div className="p-3">
          <button
            onClick={handleNewChat}
            className="w-full flex items-center justify-center gap-2 px-4 py-2.5 bg-[var(--primary)] text-white text-sm font-medium rounded-xl hover:bg-[var(--primary-dark)] transition-colors"
          >
            <IconPlus className="w-4 h-4" />
            新建对话
          </button>
          <div className="relative mt-2.5">
            <input
              value={sessionFilter}
              onChange={(e) => setSessionFilter(e.target.value)}
              placeholder="按标题搜索对话..."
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
          <div className="mt-2">
            <span className="text-[10px] text-[var(--text-muted)] mr-1.5">时间范围：</span>
            <div className="flex flex-wrap gap-1 mt-1">
              {(["all", "7d", "30d"] as const).map((r) => (
                <button
                  key={r}
                  type="button"
                  onClick={() => setSessionTimeRange(r)}
                  className={`px-2 py-1 text-[10px] rounded border transition-colors ${
                    sessionTimeRange === r
                      ? "bg-[var(--primary)] text-white border-[var(--primary)]"
                      : "border-[var(--border)] text-[var(--text-secondary)] hover:bg-gray-100 dark:hover:bg-gray-800"
                  }`}
                >
                  {r === "all" ? "全部" : r === "7d" ? "近7天" : "近30天"}
                </button>
              ))}
              <button
                type="button"
                onClick={() => setSessionTimeRange("custom")}
                className={`px-2 py-1 text-[10px] rounded border transition-colors ${
                  sessionTimeRange === "custom"
                    ? "bg-[var(--primary)] text-white border-[var(--primary)]"
                    : "border-[var(--border)] text-[var(--text-secondary)] hover:bg-gray-100 dark:hover:bg-gray-800"
                }`}
              >
                自定义
              </button>
            </div>
            {sessionTimeRange === "custom" && (
              <div className="flex items-center gap-2 mt-1.5">
                <input
                  type="date"
                  value={customStartDate}
                  onChange={(e) => setCustomStartDate(e.target.value)}
                  className="flex-1 min-w-0 rounded border border-[var(--border)] bg-[var(--bg-white)] px-2 py-1 text-[10px] text-[var(--text-primary)]"
                />
                <span className="text-[10px] text-[var(--text-muted)]">至</span>
                <input
                  type="date"
                  value={customEndDate}
                  onChange={(e) => setCustomEndDate(e.target.value)}
                  className="flex-1 min-w-0 rounded border border-[var(--border)] bg-[var(--bg-white)] px-2 py-1 text-[10px] text-[var(--text-primary)]"
                />
              </div>
            )}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-2 pb-2">
          {sessionsLoading ? (
            <SkeletonChat lines={5} />
          ) : filteredSessions.length === 0 ? (
            <div className="text-center py-10">
              <IconChat className="w-8 h-8 text-gray-200 dark:text-gray-700 mx-auto mb-2" />
              <p className="text-xs text-[var(--text-muted)]">
                {debouncedSessionFilter || sessionTimeRange !== "all" ? "未找到相关对话" : "暂无对话记录"}
              </p>
            </div>
          ) : (
            <div className="space-y-0.5">
              {filteredSessions.map((s) => {
                const isActive = s.session_id === sessionId;
                const timeStr = formatTime(s.updated_at);
                return (
                  <div
                    key={s.session_id}
                    onClick={() => loadSession(s.session_id)}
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
                            if (e.key === "Enter") void submitRenameSession(s.session_id);
                            if (e.key === "Escape") cancelRenameSession();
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
                          onClick={(e) => void submitRenameSession(s.session_id, e)}
                          disabled={renaming}
                          className="text-green-500 hover:text-green-400 text-xs p-0.5 disabled:opacity-40"
                          title="保存"
                        >
                          ✓
                        </button>
                        <button
                          onClick={(e) => cancelRenameSession(e)}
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
                          onClick={(e) => startRenameSession(s, e)}
                          className="opacity-0 group-hover:opacity-100 text-[var(--text-muted)] hover:text-[var(--primary)] text-xs p-0.5 transition-opacity"
                          title="重命名"
                        >
                          ✎
                        </button>
                        <button
                          onClick={(e) => void handleExportSession(s.session_id, e)}
                          disabled={exportingSessionId === s.session_id}
                          className="opacity-0 group-hover:opacity-100 text-[var(--text-muted)] hover:text-emerald-500 text-xs p-0.5 transition-opacity disabled:opacity-40"
                          title="导出 Markdown"
                        >
                          {exportingSessionId === s.session_id ? "…" : "⭳"}
                        </button>
                        <button
                          onClick={(e) => handleDeleteSession(s.session_id, e)}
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

      {/* ===== 右侧对话区 ===== */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Header */}
        <header className="h-14 flex items-center justify-between px-4 md:px-6 bg-[var(--bg-white)] border-b border-[var(--border)] flex-shrink-0">
          <div className="flex items-center gap-2 min-w-0 flex-wrap sm:flex-nowrap">
            {!isEmbed && (
              <button
                type="button"
                className="md:hidden w-8 h-8 rounded-lg border border-[var(--border)] text-[var(--text-secondary)] flex items-center justify-center hover:bg-gray-50 dark:hover:bg-gray-800"
                onClick={() => setSessionPanelOpen((v) => !v)}
                aria-label={sessionPanelOpen ? "关闭会话列表" : "打开会话列表"}
              >
                {sessionPanelOpen ? <IconClose className="w-4 h-4" /> : <IconMenu className="w-4 h-4" />}
              </button>
            )}
            <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-[var(--primary)] to-[#6366f1] flex items-center justify-center">
              <IconRobot className="w-4 h-4 text-white" />
            </div>
            <span className="font-medium text-sm truncate max-w-[56vw] sm:max-w-[32vw]">
              {sessionId ? (sessions.find(s => s.session_id === sessionId)?.title || "对话中") : (instanceId ? "单实例对话" : "多智能体对话")}
            </span>
            {sessionId && (
              <span className="hidden sm:inline-flex text-[10px] text-[var(--text-muted)] bg-gray-100 dark:bg-gray-700 px-2 py-0.5 rounded-full">{sessionId.slice(5, 13)}</span>
            )}
            {currentInstance ? (
              <>
                <span className="inline-flex sm:hidden text-[10px] text-[var(--primary)] bg-[var(--primary-light)] px-2 py-0.5 rounded-full" title="当前为单智能体实例模式">
                  实例模式
                </span>
                <span data-testid="chat-current-instance" className="hidden sm:inline-flex text-xs text-[var(--primary)] bg-[var(--primary-light)] px-2.5 py-1 rounded-full" title="当前对话使用的智能体">
                  当前使用：{currentInstance.name}
                </span>
              </>
            ) : (
              <>
                <span className="inline-flex sm:hidden text-[10px] text-[var(--text-muted)] bg-gray-100 dark:bg-gray-800 px-2 py-0.5 rounded-full" title="由 Agent-Main 自动选择与调度智能体">
                  多智能体
                </span>
                <span className="hidden sm:inline text-xs text-[var(--text-muted)]" title="由 Agent-Main 自动选择与调度智能体">
                  多智能体模式 · 系统自动分派
                </span>
              </>
            )}
            <ServiceHealthBadges />
          </div>
        </header>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto px-3 md:px-6 py-4 md:py-6">
          <div className="max-w-3xl mx-auto space-y-5">
            {showModeBanner && (
              <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-white)] p-3 sm:p-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    {currentInstance ? (
                      <>
                        <p className="text-sm font-medium text-[var(--text-primary)]">当前为实例模式（单智能体）</p>
                        <p className="mt-1 text-xs text-[var(--text-muted)]">
                          该对话固定使用所选智能体实例，并且只能访问它绑定的能力范围。需要修改绑定能力/技能，请到{" "}
                          <Link href={`/my-agents/${searchParams.get("instance_id") || ""}`} className="text-[var(--primary)] hover:underline">
                            智能体中心
                          </Link>
                          。
                        </p>
                      </>
                    ) : (
                      <>
                        <p className="text-sm font-medium text-[var(--text-primary)]">当前为多智能体对话（不绑定实例）</p>
                        <p className="mt-1 text-xs text-[var(--text-muted)]">
                          你从工作台或侧栏进入的是多智能体对话，由 Agent‑Main 自动分派已开启「供 Main 使用」且「已启用」的实例。若要固定使用某一智能体，请到{" "}
                          <Link href="/my-agents" className="text-[var(--primary)] hover:underline">我的智能体</Link> 选择实例后点「单实例对话」。
                        </p>
                      </>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={dismissModeBanner}
                    className="flex-shrink-0 text-xs text-[var(--text-muted)] hover:text-[var(--text-primary)] px-2 py-1 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700"
                    aria-label="关闭提示"
                    title="关闭提示"
                  >
                    关闭
                  </button>
                </div>
              </div>
            )}
            {showNoPublishedCta && !currentInstance && (
              <div data-testid="chat-no-published-cta" className="rounded-xl border border-amber-200 dark:border-amber-900/50 bg-amber-50/60 dark:bg-amber-900/10 p-3 sm:p-4">
                <p className="text-sm font-medium text-amber-700 dark:text-amber-300">当前没有可用的已发布智能体实例</p>
                <p className="mt-1 text-xs text-amber-700/90 dark:text-amber-300/90">
                  先到智能体中心创建智能体并开启「供 Main 使用」（且实例为「已启用」），再回到智能对话即可由 Agent‑Main 自动分派。
                </p>
                <div className="mt-3 flex items-center gap-2 flex-wrap">
                  <Link href="/my-agents" className="px-3 py-1.5 text-xs rounded-lg border border-amber-300 dark:border-amber-700 text-amber-700 dark:text-amber-300 hover:bg-amber-100/60 dark:hover:bg-amber-900/20">
                    前往智能体中心
                  </Link>
                  <Link href="/my-agents/new" className="px-3 py-1.5 text-xs rounded-lg bg-[var(--primary)] text-white hover:bg-[var(--primary-dark)]">
                    创建智能体
                  </Link>
                </div>
              </div>
            )}

            {/* 加载对话历史 */}
            {sessionLoadingHistory && (
              <div className="flex items-center justify-center py-12 text-sm text-[var(--text-muted)]">
                <IconLoader className="w-5 h-5 animate-spin mr-2" />
                加载对话历史…
              </div>
            )}

            {/* Welcome */}
            {!sessionLoadingHistory && messages.length === 0 && (
              <WelcomePanel onSend={handleSend} instanceId={instanceId} />
            )}

            {/* Messages */}
            {messages.map((msg) => {
              if (msg.role === "thinking") {
                const open = expandedThinkingByMsg[msg.id] === true;
                const preview = (msg.content || "正在分析并调度智能体...").replace(/\s+/g, " ").slice(0, 50);
                return (
                  <div key={msg.id} className="flex gap-3 animate-fade-in">
                    <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-[var(--primary)] to-[#6366f1] flex items-center justify-center flex-shrink-0">
                      <IconRobot className="w-4 h-4 text-white" />
                    </div>
                    <div className="flex-1 min-w-0 bg-[var(--bg-white)] border border-[var(--border)] rounded-2xl rounded-tl-md px-4 py-3">
                      <button
                        type="button"
                        onClick={() => setExpandedThinkingByMsg((prev) => ({ ...prev, [msg.id]: !open }))}
                        className="w-full text-left text-xs text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                      >
                        🧠 思考过程（点击{open ? "折叠" : "展开"}）：{preview || "处理中..."}
                      </button>
                      <div className={`overflow-hidden transition-[max-height,opacity] duration-300 ${open ? "max-h-[500px] opacity-100 mt-2" : "max-h-0 opacity-0"}`}>
                        <div className="border-l-2 border-[var(--primary)]/45 pl-3 text-xs leading-relaxed whitespace-pre-wrap text-[var(--text-secondary)]">
                          {msg.content || "正在分析并调度智能体..."}
                        </div>
                      </div>
                    </div>
                  </div>
                );
              }

              if (msg.role === "user") {
                return (
                  <div key={msg.id} className="flex justify-end animate-fade-in">
                    <div className="max-w-[85%] md:max-w-[75%] space-y-2">
                      {Array.isArray(msg.attachments) && msg.attachments.length > 0 && (
                        <div className="flex justify-end gap-2 flex-wrap">
                          {msg.attachments.map((url, i) => (
                            /\.(png|jpe?g|gif|webp)(\?|$)/i.test(url) ? (
                              <img
                                key={i}
                                src={url}
                                alt={`附件 ${i + 1}`}
                                className="max-w-[240px] max-h-[180px] rounded-xl border border-white/20 shadow-sm object-cover cursor-pointer hover:opacity-90 transition-opacity"
                                onClick={() => window.open(url, "_blank")}
                              />
                            ) : (
                              <button
                                key={i}
                                onClick={() => window.open(url, "_blank")}
                                className="px-3 py-2 rounded-lg border border-white/30 bg-white/10 text-white text-xs hover:bg-white/20 transition-colors"
                              >
                                附件 {i + 1}
                              </button>
                            )
                          ))}
                        </div>
                      )}
                      {msg.content && (
                        <div className="bg-[var(--primary)] text-white px-4 py-3 rounded-2xl rounded-tr-md text-sm leading-relaxed whitespace-pre-wrap shadow-sm">
                          {msg.content}
                        </div>
                      )}
                    </div>
                  </div>
                );
              }

              return (
                <div
                  key={msg.id}
                  className="group flex gap-3 animate-fade-in"
                  data-testid={msg.role === "assistant" ? "chat-assistant-message" : undefined}
                >
                  <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-[var(--primary)] to-[#6366f1] flex items-center justify-center flex-shrink-0 mt-0.5">
                    <IconRobot className="w-4 h-4 text-white" />
                  </div>
                  <div className="flex-1 min-w-0 space-y-3">
                    {Array.isArray(msg.steps) && msg.steps.length > 0 && (
                      <ExecutionSteps steps={msg.steps} />
                    )}
                    {/* 正在执行中（仅对最后一条助手消息显示，并带终止按钮） */}
                    {(loading || (msg.stage !== "done" && msg.stage !== "error")) &&
                    messages[messages.length - 1]?.id === msg.id && (
                      <div className="bg-[var(--bg-white)] border border-[var(--border)] rounded-2xl rounded-tl-md px-4 py-3">
                        <div className="flex items-center justify-between gap-3 flex-wrap">
                          <div className="flex items-center gap-2">
                            <div className="flex items-center gap-1">
                              <div className="w-1.5 h-1.5 rounded-full bg-[var(--primary)] typing-dot" />
                              <div className="w-1.5 h-1.5 rounded-full bg-[var(--primary)] typing-dot" />
                              <div className="w-1.5 h-1.5 rounded-full bg-[var(--primary)] typing-dot" />
                            </div>
                            <span className="text-xs text-[var(--text-muted)]">
                              {stageText[(msg.stage || "planning") as NonNullable<Message["stage"]>]}
                            </span>
                          </div>
                          <button
                            type="button"
                            onClick={handleCancelResponse}
                            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium text-red-600 bg-red-50 dark:bg-red-900/20 hover:bg-red-100 dark:hover:bg-red-900/30 border border-red-200 dark:border-red-800"
                            title="终止当前回答（Esc）"
                          >
                            <IconStop className="w-3.5 h-3.5" />
                            终止回答
                          </button>
                        </div>
                      </div>
                    )}
                    {/* 最终回复 */}
                    {msg.content && (
                      (() => {
                        const exportable = extractExportTableFromMessage(msg);
                        return (
                          <div className="relative bg-[var(--bg-white)] border border-[var(--border)] rounded-2xl rounded-tl-md px-5 py-4 text-sm leading-relaxed shadow-sm">
                            <div className="absolute right-2 top-2 flex items-center gap-1 opacity-0 transition-opacity group-hover:opacity-100">
                              {exportable && (
                                <button
                                  type="button"
                                  onClick={() => handleExportMessageExcel(msg)}
                                  className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--bg-white)] px-2 py-1 text-[10px] text-[var(--text-muted)] hover:bg-[var(--bg)] hover:text-[var(--text-primary)]"
                                  title="导出 Excel"
                                  disabled={exportingMsgId === msg.id}
                                >
                                  {exportingMsgId === msg.id ? "导出中…" : "导出Excel"}
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => void copyToClipboard(msg.content, msg.id)}
                                className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--bg-white)] px-2 py-1 text-[10px] text-[var(--text-muted)] hover:bg-[var(--bg)] hover:text-[var(--text-primary)]"
                                title="复制回复"
                              >
                                <IconCopy className="h-3.5 w-3.5" />
                                {copiedMsgId === msg.id ? "已复制" : "复制"}
                              </button>
                            </div>
                            <MessageContent content={msg.content} citations={extractCitationsFromAgentResults(msg.agent_results)} />
                          </div>
                        );
                      })()
                    )}
                    {(() => {
                      const confirm = extractCrudConfirmation(msg.agent_results);
                      if (!confirm) return null;
                      const opLabel = confirm.crud_intent === "create" ? "新增" : confirm.crud_intent === "update" ? "更新" : "删除";
                      const result = confirm.crud_result;
                      const createdEntries = Object.entries(confirm.created_fields || {});
                      const updatedEntries = Object.entries(confirm.updated_fields || {});
                      const prefillEntries = Object.entries(confirm.prefill_fields || {});
                      const shouldShowLegacy = !result && !confirm.needs_more_info && !confirm.needs_confirm;
                      const fallbackUrl = confirm.page_url;
                      const detailUrl = confirm.detail_url;

                      const sendUpdateChoice = (index: number) => {
                        void handleSend(`更新第${index + 1}条`);
                      };

                      const shouldShowIframe = (!!fallbackUrl && (confirm.needs_more_info || shouldShowLegacy))
                        || (!!detailUrl && result === "success")
                        || (!!confirm.page_url && !result && !confirm.needs_more_info && !confirm.needs_confirm);
                      const iframeUrl = detailUrl || fallbackUrl || confirm.page_url;

                      return (
                        <div className="space-y-3">
                          {result === "success" && (
                            <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-sm">
                              <p className="font-medium text-emerald-800">✅ {opLabel}成功</p>
                              <p className="mt-1 text-xs text-emerald-700">目标菜单：{confirm.menu_name || "未识别菜单"}</p>
                              {createdEntries.length > 0 && (
                                <div className="mt-2 flex flex-wrap gap-1.5">
                                  {createdEntries.map(([k, v]) => (
                                    <span key={`created-${k}`} className="inline-flex items-center rounded-md bg-emerald-100 px-2 py-0.5 text-xs text-emerald-800">
                                      {k}：{v}
                                    </span>
                                  ))}
                                </div>
                              )}
                              {updatedEntries.length > 0 && (
                                <div className="mt-2 flex flex-wrap gap-1.5">
                                  {updatedEntries.map(([k, v]) => (
                                    <span key={`updated-${k}`} className="inline-flex items-center rounded-md bg-emerald-100 px-2 py-0.5 text-xs text-emerald-800">
                                      {k}：{v}
                                    </span>
                                  ))}
                                </div>
                              )}
                              {confirm.crud_intent === "delete" && (
                                <p className="mt-2 text-xs text-emerald-700">
                                  已删除 {confirm.deleted_count ?? 0} 条记录。⚠️ 删除不可恢复。
                                </p>
                              )}
                              {detailUrl && (
                                <button
                                  type="button"
                                  onClick={() => window.open(detailUrl, "_blank")}
                                  className="mt-2 rounded-lg border border-emerald-400/60 px-2.5 py-1 text-xs text-emerald-700 hover:bg-emerald-100"
                                >
                                  查看详情 ↗
                                </button>
                              )}
                            </div>
                          )}

                          {result === "failed" && (
                            <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm">
                              <p className="font-medium text-rose-800">❌ {opLabel}失败</p>
                              <p className="mt-1 text-xs text-rose-700">{confirm.error_detail || "执行失败，请重试。"}</p>
                              {fallbackUrl && (
                                <button
                                  type="button"
                                  onClick={() => window.open(fallbackUrl, "_blank")}
                                  className="mt-2 rounded-lg border border-rose-400/60 px-2.5 py-1 text-xs text-rose-700 hover:bg-rose-100"
                                >
                                  手动操作 ↗
                                </button>
                              )}
                            </div>
                          )}

                          {result === "not_found" && (
                            <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm">
                              <p className="font-medium text-amber-800">⚠️ 未找到匹配记录</p>
                              <p className="mt-1 text-xs text-amber-700">请换一个关键词，或补充更具体的筛选条件。</p>
                            </div>
                          )}

                          {confirm.needs_more_info && (
                            <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm">
                              <p className="font-medium text-amber-800">🟡 还需要补充信息才能继续{opLabel}</p>
                              {confirm.fields.length > 0 && (
                                <div className="mt-2 flex flex-wrap gap-1.5">
                                  {confirm.fields.map((f) => (
                                    <span key={f} className="inline-flex items-center rounded-md bg-amber-100 px-2 py-0.5 text-xs text-amber-800">
                                      {f}
                                    </span>
                                  ))}
                                </div>
                              )}
                              <p className="mt-2 text-xs text-amber-700">
                                示例：{opLabel}记录，字段1=值1，字段2=值2
                              </p>
                              {fallbackUrl && (
                                <button
                                  type="button"
                                  onClick={() => window.open(fallbackUrl, "_blank")}
                                  className="mt-2 rounded-lg border border-amber-400/60 px-2.5 py-1 text-xs text-amber-700 hover:bg-amber-100"
                                >
                                  手动填写 ↗
                                </button>
                              )}
                            </div>
                          )}

                          {confirm.needs_confirm && (
                            <div className="rounded-xl border border-blue-200 bg-blue-50 p-3 text-sm">
                              <p className="font-medium text-blue-800">🔵 找到多条匹配记录，请确认目标</p>
                              <div className="mt-2 space-y-1.5">
                                {(confirm.matches_preview || []).map((name, index) => (
                                  <div key={`${name}-${index}`} className="flex items-center justify-between gap-2 rounded-md bg-blue-100 px-2 py-1">
                                    <span className="truncate text-xs text-blue-800">
                                      {index + 1}. {name}
                                    </span>
                                    <button
                                      type="button"
                                      onClick={() => sendUpdateChoice(index)}
                                      className="shrink-0 rounded border border-blue-400/60 px-2 py-0.5 text-xs text-blue-700 hover:bg-blue-200"
                                    >
                                      选择此条
                                    </button>
                                  </div>
                                ))}
                              </div>
                            </div>
                          )}

                          {shouldShowLegacy && prefillEntries.length > 0 && (
                            <div className="rounded-xl border border-blue-200 bg-blue-50 p-3 space-y-1.5">
                              <p className="text-sm font-medium text-blue-800">📋 已识别的{opLabel}信息</p>
                              <p className="text-xs text-blue-600">目标菜单：{confirm.menu_name || "未识别"}</p>
                              <div className="mt-1 flex flex-wrap gap-1.5">
                                {prefillEntries.map(([k, v]) => (
                                  <span key={k} className="inline-flex items-center rounded-md bg-blue-100 px-2 py-0.5 text-xs text-blue-800">
                                    {k}：{v}
                                  </span>
                                ))}
                              </div>
                              <p className="mt-1 text-xs text-blue-500">
                                请在下方页面中点击「{confirm.crud_intent === "create" ? "新增" : "编辑"}」按钮，参考以上信息填写表单
                              </p>
                            </div>
                          )}

                          {shouldShowIframe && iframeUrl && (
                            <div className="border border-[var(--border)] rounded-xl overflow-hidden shadow-sm">
                              <div className="flex items-center justify-between bg-[var(--bg-secondary)] px-3 py-2 border-b border-[var(--border)]">
                                <span className="text-xs text-[var(--text-muted)] truncate">📄 {confirm.menu_name}</span>
                                <button
                                  type="button"
                                  onClick={() => window.open(iframeUrl, "_blank")}
                                  className="text-xs text-[var(--primary)] hover:underline shrink-0 ml-2"
                                >
                                  新窗口打开 ↗
                                </button>
                              </div>
                              <iframe
                                src={iframeUrl}
                                className="w-full border-0"
                                style={{ height: "520px" }}
                                sandbox="allow-same-origin allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox"
                              />
                            </div>
                          )}
                        </div>
                      );
                    })()}
                    {Array.isArray(msg.actions) && msg.actions.length > 0 && (
                      <div className="flex items-center gap-2 flex-wrap">
                        {msg.actions
                          .filter((a) => a && typeof a === "object" && a.type === "open_url" && !!a.url)
                          .map((a, i) => (
                            <button
                              key={`${msg.id}-action-${i}-${a.url}`}
                              type="button"
                              onClick={() => window.open(a.url, "_blank")}
                              className="px-3 py-1.5 text-xs rounded-lg border border-[var(--primary)] text-[var(--primary)] hover:bg-[var(--primary-light)]"
                              title={a.title || a.label || "打开链接"}
                            >
                              {a.label || a.title || "打开链接"}
                            </button>
                          ))}
                      </div>
                    )}
                    {(() => {
                      const visibleCharts = dedupeChartsAgainstContent(msg.content, msg.charts);
                      if (visibleCharts.length === 0) return null;
                      return <ChartContainer charts={visibleCharts} />;
                    })()}
                    {typeof msg.message_index === "number" && (
                      <div className="flex items-center gap-2 text-xs text-[var(--text-muted)]">
                        <button
                          type="button"
                          title={feedbackByIndex[msg.message_index]?.rating === 1 ? "已好评（点击可取消）" : "好评"}
                          disabled={!!feedbackSubmitting}
                          onClick={() => void handleFeedback(msg, 1)}
                          className={`px-2 py-1 rounded border transition-colors ${
                            feedbackByIndex[msg.message_index]?.rating === 1
                              ? "border-emerald-500 bg-emerald-50 text-emerald-600"
                              : "border-[var(--border)] hover:bg-gray-50 dark:hover:bg-gray-700 disabled:opacity-60"
                          }`}
                        >
                          👍
                        </button>
                        <button
                          type="button"
                          title={feedbackByIndex[msg.message_index]?.rating === -1 ? "已差评（点击可取消）" : "差评"}
                          disabled={!!feedbackSubmitting}
                          onClick={() => void handleFeedback(msg, -1)}
                          className={`px-2 py-1 rounded border transition-colors ${
                            feedbackByIndex[msg.message_index]?.rating === -1
                              ? "border-rose-500 bg-rose-50 text-rose-600"
                              : "border-[var(--border)] hover:bg-gray-50 dark:hover:bg-gray-700 disabled:opacity-60"
                          }`}
                        >
                          👎
                        </button>
                        {feedbackByIndex[msg.message_index]?.rating !== undefined && feedbackByIndex[msg.message_index]?.rating !== 0 && (
                          <span className="text-[var(--text-muted)]">已反馈</span>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
            <div ref={messagesEndRef} />
          </div>
        </div>

        {/* Input */}
        <div
          className={`flex-shrink-0 px-3 md:px-6 pb-4 md:pb-5 pt-2 transition-colors ${isDragging ? "bg-[var(--primary-light)]/50" : ""}`}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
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
                      onClick={() => removePendingFile(i)}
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
                onChange={(e) => { if (e.target.files) addFiles(e.target.files); e.target.value = ""; }}
              />
              {/* 语音按钮 */}
              <button
                onClick={handleToggleVoice}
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
                onChange={handleInputChange}
                onKeyDown={handleKeyDown}
                onPaste={handlePaste}
                placeholder="描述你的需求，支持语音、附件上传、粘贴或拖拽附件..."
                rows={1}
                data-testid="chat-input"
                className="flex-1 resize-none bg-transparent text-sm text-[var(--text-primary)] placeholder-[var(--text-muted)] outline-none max-h-32 leading-relaxed"
                style={{ minHeight: "24px" }}
                disabled={loading}
              />
              <button
                type="button"
                onClick={() => {
                  if (isThinkingRef.current) handleCancelResponse();
                  else handleSend();
                }}
                disabled={!isThinking && !input.trim() && pendingFiles.length === 0}
                className={`w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 transition-colors ${
                  isThinking
                    ? "bg-red-500 text-white hover:bg-red-600 cursor-pointer"
                    : "bg-[var(--primary)] text-white hover:bg-[var(--primary-dark)] disabled:opacity-30 disabled:cursor-not-allowed"
                }`}
                title={isThinking ? "终止回答（Esc / Enter）" : "发送"}
                aria-label={isThinking ? "终止回答" : "发送"}
                data-testid={isThinking ? "chat-stop" : "chat-send"}
              >
                {isThinking ? <IconStop className="w-4 h-4" /> : <IconSend className="w-4 h-4" />}
              </button>
            </div>
            <p className="text-center text-[10px] text-[var(--text-muted)] mt-2">Shift+Enter 换行 · Enter 发送 · 支持语音输入 · 附件上传（图片/PDF/Word/PPT/Excel/CSV/TXT/MD/JSON） · 粘贴/拖拽附件</p>
          </div>
        </div>
      </div>

      {/* 差评时填写反馈意见弹窗 */}
      {feedbackCommentModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50" onClick={() => setFeedbackCommentModal(null)}>
          <div className="bg-[var(--bg-white)] dark:bg-gray-800 rounded-xl shadow-xl border border-[var(--border)] w-full max-w-md" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between px-4 py-3 border-b border-[var(--border)]">
              <h3 className="text-sm font-semibold text-[var(--text-primary)]">填写反馈意见（差评）</h3>
              <button type="button" onClick={() => setFeedbackCommentModal(null)} className="p-1 rounded text-[var(--text-muted)] hover:bg-gray-100 dark:hover:bg-gray-700" aria-label="关闭">
                <IconClose className="w-4 h-4" />
              </button>
            </div>
            <div className="p-4">
              <p className="text-xs text-[var(--text-secondary)] mb-2">选填：告诉我们哪里不满意，便于我们改进。</p>
              <textarea
                value={feedbackCommentDraft}
                onChange={(e) => setFeedbackCommentDraft(e.target.value)}
                placeholder="例如：回答不准确、缺少某方面内容、希望补充文档等"
                rows={4}
                className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-[var(--bg)] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] resize-y"
              />
            </div>
            <div className="flex justify-end gap-2 px-4 py-3 border-t border-[var(--border)]">
              <button type="button" onClick={() => setFeedbackCommentModal(null)} className="px-3 py-1.5 text-sm text-[var(--text-secondary)] border border-[var(--border)] rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700">
                取消
              </button>
              <button type="button" onClick={() => void handleFeedbackCommentSubmit()} className="px-3 py-1.5 text-sm bg-[var(--primary)] text-white rounded-lg hover:bg-[var(--primary-dark)]">
                提交
              </button>
            </div>
          </div>
        </div>
      )}

    </div>
  );
}

function WelcomePanel({ onSend, instanceId }: { onSend: (text: string) => void; instanceId?: string }) {
  const [caps, setCaps] = useState<SystemCapabilities | null>(null);
  const [suggestedQuestions, setSuggestedQuestions] = useState<string[]>(DEFAULT_SUGGESTED_QUESTIONS);

  useEffect(() => {
    getSystemCapabilities().then(setCaps).catch(() => {});
  }, []);

  useEffect(() => {
    const unique = (items: string[]) => {
      const out: string[] = [];
      const seen = new Set<string>();
      for (const item of items) {
        const text = (item || "").trim();
        if (!text || seen.has(text)) continue;
        seen.add(text);
        out.push(text);
      }
      return out;
    };

    if (instanceId) {
      getAgentInstance(instanceId)
        .then((inst) => {
          const qs = unique(inst.config?.opening_questions || []).slice(0, 6);
          setSuggestedQuestions(qs.length > 0 ? qs : DEFAULT_SUGGESTED_QUESTIONS);
        })
        .catch(() => setSuggestedQuestions(DEFAULT_SUGGESTED_QUESTIONS));
      return;
    }

    listAgentInstances("published")
      .then((res) => {
        const merged = unique(
          (res.instances || []).flatMap((x) => (x.config?.opening_questions || []))
        ).slice(0, 8);
        setSuggestedQuestions(merged.length > 0 ? merged : DEFAULT_SUGGESTED_QUESTIONS);
      })
      .catch(() => setSuggestedQuestions(DEFAULT_SUGGESTED_QUESTIONS));
  }, [instanceId]);

  const hasAny = caps && (
    caps.datasources.length > 0
    || caps.mcp_services.length > 0
    || caps.browser_systems.length > 0
    || caps.knowledge_bases.length > 0
  );

  return (
    <div className="flex flex-col items-center pt-10 animate-fade-in">
      <div className="w-16 h-16 rounded-2xl bg-gradient-to-br from-[var(--primary)] to-[#6366f1] flex items-center justify-center mb-5 shadow-lg shadow-indigo-200 dark:shadow-indigo-900/30">
        <IconRobot className="w-9 h-9 text-white" />
      </div>
      <h2 className="text-xl font-semibold text-[var(--text-primary)] mb-1.5">你好，我是 低代码小助手</h2>
      <p className="text-sm text-[var(--text-secondary)] mb-6 text-center max-w-md">
        帮你查操作系统、常见问题处理等
      </p>

      {/* 已接入能力概览 */}
      {/* {hasAny && (
        // <div className="w-full max-w-lg bg-[var(--bg-white)] rounded-xl border border-[var(--border)] p-4 mb-6">
        //   <p className="text-xs font-medium text-[var(--text-secondary)] mb-3">已接入的数据源和服务：</p>
        //   <div className="flex flex-wrap gap-2">
        //     {caps!.datasources.map((ds) => (
        //       <span key={ds.id} onClick={() => onSend(`查询${ds.name}中有哪些数据`)} className="inline-flex items-center gap-1.5 px-2.5 py-1.5 bg-blue-50 text-blue-600 rounded-lg text-xs cursor-pointer hover:bg-blue-100 transition-colors">
        //         <span className="text-[10px] font-bold opacity-60">{ds.type.slice(0, 2).toUpperCase()}</span>
        //         {ds.name}
        //       </span>
        //     ))}
        //     {caps!.mcp_services.map((s) => (
        //       <span key={s.id} className="inline-flex items-center gap-1 px-2.5 py-1.5 bg-cyan-50 text-cyan-600 rounded-lg text-xs">
        //         <span>🔌</span> {s.name}
        //       </span>
        //     ))}
        //     {caps!.browser_systems.map((s) => (
        //       <span
        //         key={s.id}
        //         onClick={() => onSend(`使用老系统（ID:${s.id}）登录「${s.name}」，并告诉我登录后首页/菜单里有什么数据`)}
        //         className="inline-flex items-center gap-1 px-2.5 py-1.5 bg-purple-50 text-purple-600 rounded-lg text-xs cursor-pointer hover:bg-purple-100 transition-colors"
        //       >
        //         <span>🌐</span> {s.name}
        //       </span>
        //     ))}
        //     {caps!.knowledge_bases.map((kb) => (
        //       <span key={kb.name} className="inline-flex items-center gap-1 px-2.5 py-1.5 bg-green-50 text-green-600 rounded-lg text-xs">
        //         <span>📚</span> {kb.name}
        //       </span>
        //     ))}
        //   </div>
        // </div>
      )} */}

      {/* 推荐问题 */}
      <div className="w-full max-w-lg space-y-2">
        <p className="text-xs text-[var(--text-muted)] mb-2 font-medium">试试问我：</p>
        {suggestedQuestions.map((q, i) => (
          <button
            key={i}
            onClick={() => onSend(q)}
            className="w-full text-left px-4 py-3 bg-[var(--bg-white)] rounded-xl border border-[var(--border)] text-sm text-[var(--text-secondary)] hover:border-[var(--primary)]/40 hover:text-[var(--primary)] hover:bg-[var(--primary-light)]/50 transition-all group"
          >
            <span className="opacity-40 group-hover:opacity-100 mr-2">→</span>{q}
          </button>
        ))}
      </div>
    </div>
  );
}

function formatTime(isoStr: string): string {
  try {
    const date = new Date(isoStr);
    const now = new Date();
    const diff = now.getTime() - date.getTime();
    const mins = Math.floor(diff / 60000);
    if (mins < 1) return "刚刚";
    if (mins < 60) return `${mins} 分钟前`;
    const hours = Math.floor(mins / 60);
    if (hours < 24) return `${hours} 小时前`;
    const days = Math.floor(hours / 24);
    if (days < 7) return `${days} 天前`;
    return date.toLocaleDateString("zh-CN", { month: "short", day: "numeric" });
  } catch {
    return "";
  }
}
  const stageText: Record<NonNullable<Message["stage"]>, string> = {
    planning: "正在规划执行路径...",
    executing: "智能体执行中...",
    merging: "正在整合结果...",
    done: "已完成",
    error: "执行失败",
  };

  const mapPhaseToStage = (phase?: string): Message["stage"] => {
    if (!phase) return "executing";
    if (phase === "intent" || phase === "planning") return "planning";
    if (phase === "execute" || phase === "vision") return "executing";
    if (phase === "merge" || phase === "quality_check") return "merging";
    return "executing";
  };

  const toActionableError = (err: unknown): string => {
    const message = err instanceof Error ? err.message : "请求失败";
    if (err instanceof ApiError) {
      if (err.code === "TIMEOUT") {
        return "请求处理超时。建议缩小问题范围后重试。";
      }
      if (err.code === "NETWORK_ERROR") {
        return "网络连接异常。请确认服务在线后重试。";
      }
      if (err.status === 401 || err.code === "AUTH_EXPIRED") {
        return "登录已过期，请重新登录后重试。";
      }
      if (err.status === 404 && message.includes("智能体实例不存在")) {
        return "当前智能体实例已失效，请切换到其他实例后重试。";
      }
      if (err.code === "NO_PUBLISHED_INSTANCE") {
        return "当前没有可用的已发布智能体，请先到智能体中心发布后再试。";
      }
      if (err.code === "PLAN_SCHEMA_INVALID" || err.code === "PLAN_JSON_INVALID") {
        return "系统规划失败，已回退安全模式。建议换一种更明确的提问方式。";
      }
    }
    return message;
  };
