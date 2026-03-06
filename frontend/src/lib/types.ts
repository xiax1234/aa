import { ApiError, type ChartData, type ExecutionStep, type SessionInfo } from "@/lib/api";

export { ApiError };
export type { ChartData, ExecutionStep, SessionInfo };

export interface Message {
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
  /** 本次请求的路由依据，用于路由解释面板 */
  route_explanation?: Record<string, unknown> | null;
}

export interface PendingFile {
  file: File;
  preview?: string;
}

export type CrudConfirmationPayload = {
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

export function extractCrudConfirmation(agentResults: Record<string, unknown> | undefined): CrudConfirmationPayload | null {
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

export const ALLOWED_ATTACHMENT_EXTS = new Set([
  "png", "jpg", "jpeg", "gif", "webp",
  "pdf",
  "doc", "docx",
  "ppt", "pptx",
  "xls", "xlsx",
  "csv",
  "txt", "md",
  "json",
]);

export function getFileExt(name: string): string {
  const idx = name.lastIndexOf(".");
  if (idx < 0) return "";
  return name.slice(idx + 1).toLowerCase();
}

export function isAllowedAttachment(file: File): boolean {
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

export function formatTime(isoStr: string): string {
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

export function hasMarkdownTable(content: string): boolean {
  if (!content) return false;
  return /\|.+\|\n\|[\s:-]+\|/m.test(content);
}

export function dedupeChartsAgainstContent(content: string, charts: ChartData[] | undefined): ChartData[] {
  const list = Array.isArray(charts) ? charts : [];
  if (list.length === 0) return [];
  if (!hasMarkdownTable(content)) return list;
  return list.filter((c) => c?.chart_type !== "table");
}

export const stageText: Record<NonNullable<Message["stage"]>, string> = {
  planning: "正在规划执行路径...",
  executing: "智能体执行中...",
  merging: "正在整合结果...",
  done: "已完成",
  error: "执行失败",
};

export const mapPhaseToStage = (phase?: string): Message["stage"] => {
  if (!phase) return "executing";
  if (phase === "intent" || phase === "planning") return "planning";
  if (phase === "execute" || phase === "vision") return "executing";
  if (phase === "merge" || phase === "quality_check") return "merging";
  return "executing";
};

export const toActionableError = (err: unknown): string => {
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
