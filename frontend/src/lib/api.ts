function trimTrailingSlash(value: string): string {
  return value.replace(/\/+$/, "");
}

function resolveApiBase(): string {
  const envBase = (process.env.NEXT_PUBLIC_API_URL || "").trim();
  if (envBase) return trimTrailingSlash(envBase);

  if (typeof window !== "undefined") {
    const { protocol, hostname, port, origin } = window.location;
    // 开发态前端通常跑在 3000，后端跑在 8000。
    // 无论是 localhost 还是局域网 IP，都优先直连同 host 的 8000。
    if (port === "3000") {
      return `${protocol}//${hostname}:8000`;
    }
    if (hostname === "localhost" || hostname === "127.0.0.1") {
      return `${protocol}//${hostname}:8000`;
    }
    return trimTrailingSlash(origin);
  }

  return "http://localhost:8000";
}

export function getApiBase(): string {
  return resolveApiBase();
}

export function withApiBase(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${getApiBase()}${normalizedPath}`;
}

export class ApiError extends Error {
  status: number;
  code?: string;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

type RequestOptions = RequestInit & {
  timeoutMs?: number;
  retry?: number;
  retryDelayMs?: number;
};

const DEFAULT_REQUEST_TIMEOUT_MS = 30000;
const RETRYABLE_HTTP_STATUS = new Set([408, 429, 500, 502, 503, 504]);

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

// ============================================================
// Token 管理
// ============================================================

let _accessToken: string | null = null;

export function setAccessToken(token: string | null) {
  _accessToken = token;
  if (typeof window !== "undefined") {
    if (token) {
      localStorage.setItem("marsagent_token", token);
    } else {
      localStorage.removeItem("marsagent_token");
    }
  }
}

export function getAccessToken(): string | null {
  if (_accessToken) return _accessToken;
  if (typeof window !== "undefined") {
    _accessToken = localStorage.getItem("marsagent_token");
  }
  return _accessToken;
}

export function clearAuth() {
  _accessToken = null;
  if (typeof window !== "undefined") {
    localStorage.removeItem("marsagent_token");
    localStorage.removeItem("marsagent_user");
  }
}

export function isLoggedIn(): boolean {
  return !!getAccessToken();
}

export function getSavedUser(): UserInfo | null {
  if (typeof window === "undefined") return null;
  const raw = localStorage.getItem("marsagent_user");
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

export function saveUser(user: UserInfo) {
  if (typeof window !== "undefined") {
    localStorage.setItem("marsagent_user", JSON.stringify(user));
  }
}

// ============================================================
// 通用请求
// ============================================================

async function request<T>(path: string, options?: RequestOptions): Promise<T> {
  const { timeoutMs = DEFAULT_REQUEST_TIMEOUT_MS, retry = 0, retryDelayMs = 700, ...fetchOptions } = options || {};
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(fetchOptions?.headers as Record<string, string>),
  };

  // 自动注入 Authorization header
  const token = getAccessToken();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  for (let attempt = 0; ; attempt += 1) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), timeoutMs);
    let res: Response;
    try {
      res = await fetch(withApiBase(path), {
        ...fetchOptions,
        headers,
        signal: controller.signal,
      });
    } catch (err: any) {
      const isTimeout = err?.name === "AbortError";
      const canRetry = attempt < retry;
      if (canRetry) {
        await wait(retryDelayMs * (attempt + 1));
        continue;
      }
      throw new ApiError(
        isTimeout ? `请求超时（>${Math.round(timeoutMs / 1000)}s）` : `网络异常：${err?.message || "请求失败"}`,
        0,
        isTimeout ? "TIMEOUT" : "NETWORK_ERROR",
      );
    } finally {
      clearTimeout(timeout);
    }

    // Token 过期，清除登录状态
    if (res.status === 401) {
      clearAuth();
      if (typeof window !== "undefined" && !window.location.pathname.includes("/login")) {
        window.location.href = "/login";
      }
      throw new ApiError("登录已过期，请重新登录", 401, "AUTH_EXPIRED");
    }

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      const canRetry = attempt < retry && RETRYABLE_HTTP_STATUS.has(res.status);
      if (canRetry) {
        await wait(retryDelayMs * (attempt + 1));
        continue;
      }
      throw new ApiError(err.detail || `HTTP ${res.status}`, res.status, err.error_code);
    }
    return res.json();
  }
}

// ============================================================
// 认证接口
// ============================================================

export interface UserInfo {
  id: number;
  username: string;
  display_name: string;
  email: string | null;
  role: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: UserInfo;
}

export async function login(username: string, password: string): Promise<LoginResponse> {
  const data = await request<LoginResponse>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
  setAccessToken(data.access_token);
  saveUser(data.user);
  return data;
}

export async function register(username: string, password: string, displayName?: string, email?: string) {
  return request<{ message: string; user: UserInfo }>("/api/v1/auth/register", {
    method: "POST",
    body: JSON.stringify({ username, password, display_name: displayName || "", email }),
  });
}

export async function getProfile(): Promise<{ user: UserInfo }> {
  return request("/api/v1/auth/profile");
}

export async function listUsers(): Promise<{ users: UserInfo[] }> {
  return request("/api/v1/auth/users");
}

export async function updateUser(userId: number, data: Record<string, any>) {
  return request(`/api/v1/auth/users/${userId}`, {
    method: "PUT",
    body: JSON.stringify(data),
  });
}

export async function deleteUser(userId: number) {
  return request(`/api/v1/auth/users/${userId}`, { method: "DELETE" });
}

export function logout() {
  clearAuth();
  if (typeof window !== "undefined") {
    window.location.href = "/login";
  }
}

// ---- Chat ----
export interface ExecutionStep {
  id: number;
  phase: string;
  title: string;
  detail: string;
  status: string;
  agent: string;
  data: Record<string, any>;
  timestamp: number;
}

export interface ChatResponse {
  session_id: string;
  response: string;
  trace_id: string;
  error_code: string | null;
  replan_count: number;
  final_source: "primary" | "supplement" | "fallback" | "none";
  charts: ChartData[];
  attachments: string[];
  intent: string;
  execution_steps: ExecutionStep[];
  agent_results: Record<string, any>;
  actions?: Array<{
    type: string;
    url: string;
    label?: string;
    title?: string;
    auto_open?: boolean;
  }>;
  /** 本次请求的路由依据（选路原因、绑定与过滤条件摘要），用于路由解释面板 */
  route_explanation?: Record<string, unknown> | null;
}

export interface ChartData {
  chart_type: string;
  title: string;
  data: any;
  x_label?: string;
  y_label?: string;
}

export async function uploadFile(file: File): Promise<{ url: string; filename: string; size: number; content_type: string }> {
  const formData = new FormData();
  formData.append("file", file);
  const headers: Record<string, string> = {};
  const token = getAccessToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(withApiBase("/api/v1/upload"), { method: "POST", body: formData, headers });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new ApiError(err.detail || `HTTP ${res.status}`, res.status, err.error_code || "UPLOAD_FAILED");
  }
  return res.json();
}

/** 带进度回调的文件上传（使用 XMLHttpRequest） */
export function uploadFileWithProgress(
  file: File,
  onProgress?: (loaded: number, total: number) => void,
): { promise: Promise<{ url: string; filename: string; size: number; content_type: string }>; abort: () => void } {
  const formData = new FormData();
  formData.append("file", file);
  const xhr = new XMLHttpRequest();
  const promise = new Promise<{ url: string; filename: string; size: number; content_type: string }>((resolve, reject) => {
    xhr.upload.addEventListener("progress", (e) => {
      if (e.lengthComputable && onProgress) onProgress(e.loaded, e.total);
    });
    xhr.addEventListener("load", () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try { resolve(JSON.parse(xhr.responseText)); } catch { reject(new ApiError("响应解析失败", xhr.status, "UPLOAD_FAILED")); }
      } else {
        let detail = `HTTP ${xhr.status}`;
        try { const err = JSON.parse(xhr.responseText); detail = err.detail || detail; } catch {}
        reject(new ApiError(detail, xhr.status, "UPLOAD_FAILED"));
      }
    });
    xhr.addEventListener("error", () => reject(new ApiError("网络错误", 0, "NETWORK_ERROR")));
    xhr.addEventListener("abort", () => reject(new ApiError("上传已取消", 0, "UPLOAD_ABORTED")));
    xhr.open("POST", withApiBase("/api/v1/upload"));
    const token = getAccessToken();
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.send(formData);
  });
  return { promise, abort: () => xhr.abort() };
}

export async function transcribeAudio(file: File): Promise<{ text: string; model?: string }> {
  const formData = new FormData();
  formData.append("file", file);
  const headers: Record<string, string> = {};
  const token = getAccessToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(withApiBase("/api/v1/speech/transcribe"), { method: "POST", body: formData, headers });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new ApiError(err.detail || `HTTP ${res.status}`, res.status, err.error_code || "TRANSCRIBE_FAILED");
  }
  return res.json();
}

export async function sendMessage(
  message: string,
  sessionId?: string,
  attachments?: string[],
  agentInstanceId?: string,
): Promise<ChatResponse> {
  const body: Record<string, unknown> = { message, session_id: sessionId, attachments: attachments || [] };
  if (agentInstanceId) body.agent_instance_id = agentInstanceId;
  return request("/api/v1/chat", {
    method: "POST",
    body: JSON.stringify(body),
    timeoutMs: 120000,
    retry: 1,
    retryDelayMs: 900,
  });
}

export interface SessionInfo {
  session_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface ListSessionsOptions {
  limit?: number;
  keyword?: string;
  start_date?: string;
  end_date?: string;
}

export async function listSessions(opts: ListSessionsOptions | number = 50): Promise<{ sessions: SessionInfo[] }> {
  const limit = typeof opts === "number" ? opts : opts?.limit ?? 50;
  const params = new URLSearchParams({ limit: String(limit) });
  if (typeof opts === "object" && opts) {
    if (opts.keyword?.trim()) params.set("keyword", opts.keyword.trim());
    if (opts.start_date?.trim()) params.set("start_date", opts.start_date.trim());
    if (opts.end_date?.trim()) params.set("end_date", opts.end_date.trim());
  }
  return request(`/api/v1/chat/sessions?${params.toString()}`);
}

export async function getChatHistory(sessionId: string) {
  return request<{ session_id: string; messages: any[] }>(`/api/v1/chat/${sessionId}`);
}

export async function deleteChat(sessionId: string) {
  return request(`/api/v1/chat/${sessionId}`, { method: "DELETE" });
}

export async function updateChatTitle(sessionId: string, title: string) {
  const q = encodeURIComponent(title);
  return request(`/api/v1/chat/${sessionId}/title?title=${q}`, { method: "PUT" });
}

export async function exportChatMarkdown(sessionId: string): Promise<void> {
  const token = getAccessToken();
  const headers: Record<string, string> = {
    Accept: "text/markdown",
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const res = await fetch(withApiBase(`/api/v1/chat/${sessionId}/export/markdown`), {
    method: "GET",
    headers,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
    throw new ApiError(err.detail || `HTTP ${res.status}`, res.status, err.error_code || "EXPORT_FAILED");
  }
  const blob = await res.blob();
  let filename = `${sessionId}.md`;
  const cd = res.headers.get("content-disposition") || "";
  const m = cd.match(/filename\*=UTF-8''([^;]+)/i);
  if (m?.[1]) {
    try {
      filename = decodeURIComponent(m[1]);
    } catch {
      filename = m[1];
    }
  }
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// ---- Agents ----
export interface AgentInfo {
  name: string;
  description: string;
  status: string;
  capabilities: { name: string; description: string; keywords: string[] }[];
  total_executions: number;
  success_rate: number;
  avg_execution_time: number;
}

export async function getAgents(): Promise<{ agents: AgentInfo[] }> {
  return request("/api/v1/agents");
}

export async function getAgentHealth(name: string) {
  return request<{ agent: string; healthy: boolean }>(`/api/v1/agents/${name}/health`);
}

export interface AgentConfig {
  /** 模板变量：{{数据源列表}} / {{aPaaS系统}} / {{当前用户}} */
  system_prompt?: string;
  persona?: string;
  avatar?: string;
  llm_model_id?: string;
  llm_multimodal_enabled?: boolean;
  /** 开场白文案（调试预览首次展示） */
  opening_message?: string;
  /** 开场白预设问题（可点击发送） */
  opening_questions?: string[];
  /** 技能绑定能力：数据源/aPaaS/MCP/知识库/老系统 */
  skills?: Array<
    | string
    | {
        name: string;
        description?: string;
        instructions?: string;
        examples?: Array<{ user: string; assistant: string }>;
        bindings?: Array<{ type: string; id: string }>;
      }
  >;
  datasource_notes?: Record<string, string>;
  bound_datasources: string[];
  bound_apaas: string[];
  /** 实例级 aPaaS 菜单白名单：{ system_id: [menuName...] } */
  bound_apaas_menus?: Record<string, string[]>;
  /** 实例级技能白名单：skill id 列表；空=全部可用 */
  bound_skills?: string[];
  bound_mcp: string[];
  bound_browser: string[];
  bound_openclaw?: string[];
  bound_knowledge: string[];
  /** 会话悬浮窗是否默认打开本实例（全局仅一个可为 true，最新配置覆盖其他） */
  embed_default?: boolean;
}

export async function getAgentConfig(agentName: string): Promise<AgentConfig> {
  return request(`/api/v1/agents/${agentName}/config`);
}

export async function updateAgentConfig(agentName: string, config: Partial<AgentConfig>) {
  return request<AgentConfig>(`/api/v1/agents/${agentName}/config`, {
    method: "PUT",
    body: JSON.stringify(config),
  });
}

// ---- 智能体实例（可配置、可发布、多实例） ----
export interface AgentInstance {
  id: string;
  name: string;
  description: string;
  responsibility?: string;
  agent_type: string;
  config: AgentConfig;
  created_by: string;
  published: boolean;
  enabled: boolean;
  execution_count?: number;
  last_executed_at?: string | null;
  created_at: string;
  updated_at: string;
}

export async function listAgentInstances(scope: "my" | "published" | "all" = "my") {
  return request<{ instances: AgentInstance[] }>(`/api/v1/agent-instances?scope=${scope}`);
}

export async function createAgentInstance(data: { name: string; description?: string; responsibility?: string; agent_type: string; config?: Partial<AgentConfig> }) {
  return request<AgentInstance>("/api/v1/agent-instances", { method: "POST", body: JSON.stringify(data) });
}

export async function getAgentInstance(id: string) {
  return request<AgentInstance>(`/api/v1/agent-instances/${id}`);
}

export async function updateAgentInstance(id: string, data: Partial<Pick<AgentInstance, "name" | "description" | "responsibility" | "config" | "published" | "enabled">>) {
  return request<AgentInstance>(`/api/v1/agent-instances/${id}`, { method: "PUT", body: JSON.stringify(data) });
}

export async function deleteAgentInstance(id: string) {
  return request<{ message: string }>(`/api/v1/agent-instances/${id}`, { method: "DELETE" });
}

/** 会话悬浮窗默认打开的实例 id，无则 null。供 embed 脚本使用。 */
export async function getEmbedDefaultInstanceId(): Promise<{ instance_id: string | null }> {
  return request("/api/v1/embed-default-instance");
}

export interface AgentTypeAllowedBindings {
  agent_type: string;
  allowed_bindings: string[];
  supports_composite: boolean;
}

export async function getAgentTypeAllowedBindings(agentType: string): Promise<AgentTypeAllowedBindings> {
  return request(`/api/v1/agent-types/${encodeURIComponent(agentType)}/allowed-bindings`);
}

export async function getSystemHealth() {
  return request<{ status: string; agents: Record<string, boolean>; agent_count: number }>("/api/v1/system/health");
}

export async function getSystemMetrics() {
  return request<Record<string, any>>("/api/v1/system/metrics");
}

export interface ModelTypeInfo {
  label: string;
  description: string;
  icon: string;
}

export interface SystemModel {
  model_id: string;
  provider: string;
  model_name: string;
  model?: string;
  base_url?: string;
  api_key_masked?: string;
  max_tokens?: number;
  temperature?: number;
  supports_multimodal?: boolean;
  model_type?: string;
  status?: string;
  is_active_for_type?: boolean;
}

export interface ModelUsageAuditItem {
  created_at: string;
  model_id: string;
  model_name?: string;
  provider?: string;
  base_url?: string;
  session_id?: string;
  trace_id?: string;
  channel?: string;
  user_id?: string;
  username?: string;
  agent_name?: string;
  success: boolean;
  latency_ms?: number;
  prompt_chars?: number;
  response_chars?: number;
  prompt_tokens?: number;
  completion_tokens?: number;
  total_tokens?: number;
  error_code?: string;
  sensitive_input?: boolean;
  sensitive_output?: boolean;
  sensitive_types?: string[];
}

export async function getSystemModels(): Promise<{
  active_model_id: string;
  active_model_ids_by_type?: Record<string, string>;
  models: SystemModel[];
}> {
  return request("/api/v1/system/models");
}

export async function getModelTypes(): Promise<{ model_types: Record<string, ModelTypeInfo> }> {
  return request("/api/v1/system/model-types");
}

export interface LLMModelCreatePayload {
  model_id: string;
  model_name: string;
  base_url: string;
  api_key?: string;
  provider?: string;
  model?: string;
  max_tokens?: number;
  temperature?: number;
  supports_multimodal?: boolean;
  model_type?: string;
  status?: string;
}

export async function addOrUpdateLLMModel(payload: LLMModelCreatePayload): Promise<SystemModel & { api_key_masked?: string }> {
  return request("/api/v1/system/models", { method: "POST", body: JSON.stringify(payload) });
}

export async function deleteLLMModel(modelId: string): Promise<{ message: string }> {
  return request(`/api/v1/system/models/${encodeURIComponent(modelId)}`, { method: "DELETE" });
}

export async function testLLMModel(modelId: string): Promise<{
  ok: boolean;
  message: string;
  error_code?: string | null;
  fix_suggestion?: string | null;
}> {
  return request("/api/v1/system/models/test", { method: "POST", body: JSON.stringify({ model_id: modelId }) });
}

export async function setSystemActiveModel(modelId: string): Promise<{
  active_model_id: string;
  active_model_ids_by_type?: Record<string, string>;
}> {
  return request("/api/v1/system/models/active", { method: "POST", body: JSON.stringify({ model_id: modelId }) });
}

export async function getModelUsageAudit(params?: {
  limit?: number;
  model_id?: string;
  username?: string;
  trace_id?: string;
  session_id?: string;
  sensitive_only?: boolean;
  success?: string;
}): Promise<{ items: ModelUsageAuditItem[] }> {
  const qs = new URLSearchParams();
  if (params?.limit) qs.set("limit", String(params.limit));
  if (params?.model_id) qs.set("model_id", params.model_id);
  if (params?.username) qs.set("username", params.username);
  if (params?.trace_id) qs.set("trace_id", params.trace_id);
  if (params?.session_id) qs.set("session_id", params.session_id);
  if (params?.sensitive_only) qs.set("sensitive_only", "true");
  if (params?.success) qs.set("success", params.success);
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return request(`/api/v1/system/model-usage${suffix}`);
}

export async function getModelUsageSummary(params?: { hours?: number; model_id?: string }): Promise<{
  window_hours: number;
  total_calls: number;
  success_rate: number;
  sensitive_hit_rate: number;
  total_tokens: number;
  top_models: Array<{ model_id: string; calls: number }>;
}> {
  const qs = new URLSearchParams();
  if (params?.hours) qs.set("hours", String(params.hours));
  if (params?.model_id) qs.set("model_id", params.model_id);
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return request(`/api/v1/system/model-usage/summary${suffix}`);
}

export interface SystemCapabilities {
  datasources: { id: string; name: string; type: string; excel_imported?: boolean }[];
  mcp_services: { id: string; name: string; description: string }[];
  browser_systems: { id: string; name: string }[];
  openclaw_systems?: { id: string; name: string; enabled: boolean }[];
  apaas_systems: { id: string; name: string; enabled: boolean }[];
  knowledge_bases: { name: string }[];
}

export async function getSystemCapabilities(): Promise<SystemCapabilities> {
  return request("/api/v1/system/capabilities");
}

/** 统一依赖健康检查：单条结果 */
export interface DependencyHealthItem {
  id: string;
  ok: boolean;
  message: string;
  fix_suggestion?: string;
  detail?: Record<string, unknown>;
}

export interface DependencyHealthResponse {
  results: {
    llm?: DependencyHealthItem[];
    mcp?: DependencyHealthItem[];
    apaas?: DependencyHealthItem[];
    db?: DependencyHealthItem[];
  };
  summary: { ok_count: number; fail_count: number };
}

export async function runDependencyHealthCheck(types?: string[]): Promise<DependencyHealthResponse> {
  return request("/api/v1/system/dependency-health", {
    method: "POST",
    body: JSON.stringify({ types: types ?? null }),
  });
}

// ---- Skills Center ----
export interface SkillCenterItem {
  id: string;
  name: string;
  description?: string;
  category?: string;
  tags?: string[];
  agent_types?: string[];
  operations?: string[];
  intent_scope?: string[];
  operation_mode?: "read" | "write";
  requires_confirmation?: boolean;
  risk_level?: string;
  bindings?: Array<Record<string, any>>;
  enabled?: boolean;
  meta?: Record<string, any>;
  version?: number;
  created_by?: string;
  updated_by?: string;
  created_at?: string;
  updated_at?: string;
}

export interface SkillCenterUsageItem {
  id: string;
  name: string;
  enabled: boolean;
  agent_configs_ref_count: number;
  agent_instances_ref_count: number;
  total_ref_count: number;
}

export interface SkillCenterUsageResponse {
  count: number;
  items: SkillCenterUsageItem[];
  summary: {
    skills: number;
    used_skills: number;
  };
}

export async function listSkills(params?: {
  q?: string;
  category?: string;
  enabled?: boolean;
}) {
  const qs = new URLSearchParams();
  if (params?.q) qs.set("q", params.q);
  if (params?.category) qs.set("category", params.category);
  if (typeof params?.enabled === "boolean") qs.set("enabled", params.enabled ? "true" : "false");
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return request<{ count: number; items: SkillCenterItem[] }>(`/api/v1/skills${suffix}`);
}

export async function getSkillUsage() {
  return request<SkillCenterUsageResponse>("/api/v1/skills/usage");
}

export async function migrateExistingSkills(payload?: { dry_run?: boolean; overwrite?: boolean }) {
  return request<{
    ok: boolean;
    dry_run: boolean;
    overwrite: boolean;
    candidates: number;
    created: number;
    updated: number;
    skipped: number;
    errors: number;
    by_source: Record<string, number>;
    items: Array<{ id: string; name: string; result: string; error?: string }>;
  }>("/api/v1/skills/migrate-existing", {
    method: "POST",
    body: JSON.stringify({
      dry_run: !!payload?.dry_run,
      overwrite: !!payload?.overwrite,
    }),
  });
}

export async function deduplicateSkills(payload?: { dry_run?: boolean }) {
  return request<{
    ok: boolean;
    dry_run: boolean;
    groups: number;
    updated: number;
    removed: number;
    errors: number;
    items: Array<{ keep_id: string; remove_ids: string[]; result: string; error?: string }>;
  }>("/api/v1/skills/deduplicate", {
    method: "POST",
    body: JSON.stringify({
      dry_run: !!payload?.dry_run,
    }),
  });
}

export async function getSkill(skillId: string) {
  return request<SkillCenterItem>(`/api/v1/skills/${encodeURIComponent(skillId)}`);
}

export async function createSkill(payload: Partial<SkillCenterItem>) {
  return request<SkillCenterItem>("/api/v1/skills", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updateSkill(skillId: string, payload: Partial<SkillCenterItem>) {
  return request<SkillCenterItem>(`/api/v1/skills/${encodeURIComponent(skillId)}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export async function deleteSkill(skillId: string) {
  return request<{ ok: boolean; skill_id: string }>(`/api/v1/skills/${encodeURIComponent(skillId)}`, {
    method: "DELETE",
  });
}

export interface AgentMainRule {
  id: string;
  enabled: boolean;
  priority: number;
  intent: string;
  target_agent_type: string;
  target_instance_id?: string;
  preferred_model_id?: string;
  multimodal_enabled?: boolean;
  trigger_all_keywords: string[];
  trigger_examples?: string[];
  semantic_threshold?: number;
  required_fields: string[];
  required_fields_hint: Record<string, string>;
  menu_hint?: string;
  date_field_hint?: string;
  summary_instruction?: string;
  instruction_template?: string;
  default_parameters?: Record<string, any>;
}

export interface AgentMainRuleWarning {
  level: "error" | "warning" | "info";
  type:
    | "duplicate_id"
    | "duplicate_intent"
    | "duplicate_keywords"
    | "keyword_subset"
    | "missing_keywords"
    | "missing_examples"
    | string;
  message: string;
  rule_indices: number[];
}

export interface AgentMainRulesHealthCheck {
  rule_count: number;
  enabled_count: number;
  warning_count: number;
  warnings: AgentMainRuleWarning[];
}

export async function getAgentMainRules(): Promise<{ rules_file: string; rules: AgentMainRule[] }> {
  return request("/api/v1/system/agent-main-rules");
}

export async function updateAgentMainRules(rules: AgentMainRule[]) {
  return request<{ rules_file: string; rules: AgentMainRule[] }>("/api/v1/system/agent-main-rules", {
    method: "PUT",
    body: JSON.stringify({ rules }),
  });
}

export async function checkAgentMainRules() {
  return request<AgentMainRulesHealthCheck>("/api/v1/system/agent-main-rules/check");
}

export interface PlannerSettings {
  no_rule_mode: "llm_dispatch" | "ask_user" | "fallback_reply";
  no_rule_fallback_reply: string;
  no_rule_clarification_question: string;
  execution_failure_mode: "auto_retry" | "degrade_other_instance" | "notify_user";
  execution_retry_count: number;
  global_timeout_sec: number;
  default_rule_timeout_sec: number;
}

export async function getPlannerSettings(): Promise<{ settings: PlannerSettings }> {
  return request("/api/v1/system/planner-settings");
}

export async function updatePlannerSettings(settings: Partial<PlannerSettings>): Promise<{ settings: PlannerSettings }> {
  return request("/api/v1/system/planner-settings", {
    method: "PUT",
    body: JSON.stringify(settings),
  });
}

export interface TraceRecord {
  trace_id: string;
  session_id?: string;
  created_at?: string;
  updated_at?: string;
  channel?: string;
  request?: {
    message?: string;
    attachments?: string[];
    agent_instance_id?: string;
  };
  result?: {
    response?: string;
    error_code?: string | null;
    intent?: string;
    execution_steps?: Array<Record<string, unknown>>;
  };
}

// ---- Trace Detail ----
export interface TraceSpan {
  span_id: string;
  agent_name: string;
  status: "running" | "success" | "done" | "error" | "failed";
  start_time: number;       // epoch ms
  duration_ms: number;
  input_summary?: string;
  output_summary?: string;
  input?: unknown;
  output?: unknown;
  error?: string;
}

export interface TraceDetail {
  trace_id: string;
  session_id?: string;
  created_at?: string;
  spans: TraceSpan[];
}

export async function getTraceDetail(traceId: string): Promise<TraceDetail> {
  return request(`/api/v1/traces/${encodeURIComponent(traceId)}`);
}

export interface ExecutionTimelineItem {
  ts: string;
  trace_id: string;
  phase: string;
  step: string;
  status: string;
  elapsed_ms: number;
  error_code?: string;
  session_id?: string;
  intent?: string;
  agent_name?: string;
  service_id?: string;
  tool_name?: string;
  message?: string;
  metadata?: Record<string, unknown>;
}

export interface ExecutionTimelineResponse {
  trace_id: string;
  total: number;
  page: number;
  page_size: number;
  items: ExecutionTimelineItem[];
  summary?: Record<string, unknown> | null;
}

export async function getExecutionTimeline(traceId: string, opts?: { page?: number; pageSize?: number }) {
  const q = new URLSearchParams();
  if (opts?.page) q.set("page", String(opts.page));
  if (opts?.pageSize) q.set("page_size", String(opts.pageSize));
  const suffix = q.toString() ? `?${q.toString()}` : "";
  return request<ExecutionTimelineResponse>(`/api/v1/execution-timeline/${encodeURIComponent(traceId)}${suffix}`);
}

export async function listTraces(opts?: { limit?: number; sessionId?: string; instanceId?: string }) {
  const q = new URLSearchParams();
  q.set("limit", String(Math.max(1, Math.min(opts?.limit || 50, 200))));
  if (opts?.sessionId) q.set("session_id", opts.sessionId);
  if (opts?.instanceId) q.set("instance_id", opts.instanceId);
  return request<{ traces: TraceRecord[] }>(`/api/v1/traces?${q.toString()}`);
}

export async function replayTrace(traceId: string, rerun = false) {
  return request<{ trace: TraceRecord; replay?: Record<string, unknown>; compare?: Record<string, unknown> }>(
    `/api/v1/traces/${encodeURIComponent(traceId)}/replay?rerun=${rerun ? "true" : "false"}`
  );
}

// ---- Data Sources ----
export async function getDataSources() {
  return request<{ datasources: any[] }>("/api/v1/datasources");
}

export async function addDataSource(data: any) {
  return request("/api/v1/datasources", { method: "POST", body: JSON.stringify(data) });
}

export async function testDataSource(id: string) {
  return request<{ datasource_id: string; connected: boolean }>(`/api/v1/datasources/${id}/test`, { method: "POST" });
}

export async function deleteDataSource(id: string) {
  return request(`/api/v1/datasources/${id}`, { method: "DELETE" });
}

export async function getDataSourceTables(id: string) {
  return request<{ datasource_id: string; tables: { name: string; comment: string; columns: number }[]; included_tables: string[]; total_tables: number }>(`/api/v1/datasources/${id}/tables`);
}

export interface DataSourceSchemaColumn {
  name: string;
  type: string;
  nullable: boolean;
  comment: string;
}

export interface DataSourceSchemaTable {
  name: string;
  comment: string;
  display_name?: string;
  business_comment?: string;
  columns: DataSourceSchemaColumn[];
  primary_keys: string[];
}

export interface DataSourceSchemaResponse {
  datasource_id: string;
  datasource_name: string;
  database: string;
  table_count: number;
  tables: DataSourceSchemaTable[];
}

export async function getDataSourceSchema(id: string) {
  return request<DataSourceSchemaResponse>(`/api/v1/datasources/${id}/schema`);
}

export async function updateDataSourceTables(id: string, tables: string[]) {
  return request(`/api/v1/datasources/${id}/tables`, { method: "PUT", body: JSON.stringify(tables) });
}

export async function importExcelDatasource(
  file: File,
  opts?: { ds_id?: string; name?: string; description?: string; target_datasource_id?: string },
): Promise<{
  message: string;
  datasource_id: string;
  name: string;
  type: string;
  connection_url: string;
  tables: { table: string; sheet: string; rows: number; cols: number }[];
}> {
  const formData = new FormData();
  formData.append("file", file);
  if (opts?.ds_id) formData.append("ds_id", opts.ds_id);
  if (opts?.name) formData.append("name", opts.name);
  if (opts?.description) formData.append("description", opts.description);
  if (opts?.target_datasource_id) formData.append("target_datasource_id", opts.target_datasource_id);

  const headers: Record<string, string> = {};
  const token = getAccessToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const res = await fetch(withApiBase("/api/v1/datasources/import-excel"), {
    method: "POST",
    body: formData,
    headers,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new ApiError(err.detail || `HTTP ${res.status}`, res.status, err.error_code || "IMPORT_EXCEL_FAILED");
  }
  return res.json();
}

// ---- MCP Catalog ----
export interface MCPCatalogFieldOption {
  value: string;
  label: string;
}

export interface MCPCatalogField {
  key: string;
  label: string;
  placeholder: string;
  required: boolean;
  type: string;
  options?: MCPCatalogFieldOption[];
}

export interface MCPCatalogItem {
  id: string;
  name: string;
  provider: string;
  category: string;
  description: string;
  logo_color: string;
  logo_text: string;
  url_template: string;
  transport: string;
  config_fields: MCPCatalogField[];
  docs_url: string;
  apply_url: string;
}

export async function getMCPCatalog() {
  return request<{ catalog: MCPCatalogItem[]; categories: string[] }>("/api/v1/mcp-catalog");
}

// ---- MCP Services ----
export async function getMCPServices() {
  return request<{ services: any[] }>("/api/v1/mcp-services");
}

export async function addMCPService(data: any) {
  return request("/api/v1/mcp-services", { method: "POST", body: JSON.stringify(data) });
}

export async function updateMCPService(serviceId: string, data: any) {
  return request(`/api/v1/mcp-services/${serviceId}`, { method: "PUT", body: JSON.stringify(data) });
}

export async function deleteMCPService(serviceId: string) {
  return request(`/api/v1/mcp-services/${serviceId}`, { method: "DELETE" });
}

export interface MCPServiceTestResult {
  service_id: string;
  service_name: string;
  transport: string;
  ok: boolean;
  tools_count: number;
  tools: string[];
  status: "success" | "failed";
  stage: "connect" | "discover_tools" | "invoke_smoke";
  suggestion?: string;
  raw?: Record<string, any> | null;
  connectivity?: Record<string, any>;
  authentication?: Record<string, any>;
  tool_discovery?: Record<string, any>;
  sample_call?: Record<string, any>;
  repair_actions?: string[];
  trace_id?: string;
  error_code?: string | null;
  message: string;
  sample_call_ok?: boolean;
  sample_call_preview?: string;
}

export async function testMCPService(serviceId: string) {
  return request<MCPServiceTestResult>(`/api/v1/mcp-services/${serviceId}/test`, { method: "POST", timeoutMs: 30000 });
}

// ---- Knowledge ----
export async function getKnowledgeBases() {
  return request<{ collections: string[]; details: { name: string; total_chunks: number; sources: Record<string, number> }[] }>("/api/v1/knowledge");
}

export async function getKnowledgeDetail(collection: string) {
  return request<{ name: string; total_chunks: number; sources: Record<string, number> }>(`/api/v1/knowledge/${encodeURIComponent(collection)}`);
}

export async function deleteKnowledge(collection: string) {
  return request<{ message: string }>(`/api/v1/knowledge/${encodeURIComponent(collection)}`, { method: "DELETE" });
}

export async function deleteKnowledgeSource(collection: string, source: string) {
  return request<{ message: string; deleted_chunks: number }>(`/api/v1/knowledge/${encodeURIComponent(collection)}/source/${encodeURIComponent(source)}`, { method: "DELETE" });
}

/** 从 Content-Disposition 解析文件名 */
function parseContentDispositionFilename(header: string | null): string | null {
  if (!header) return null;
  const match = header.match(/filename\*?=(?:UTF-8'')?["']?([^"';]+)["']?/i) ?? header.match(/filename=["']?([^"';]+)["']?/i);
  return match ? decodeURIComponent(match[1].trim()) : null;
}

/**
 * 获取知识库文档的完整内容，用于 doc/view 页面展示。
 * format='rich' 时返回带内嵌图片的 Markdown（docx/pdf/pptx 等）；'text' 仅返回合并文本。
 */
export async function getKnowledgeSourceContent(
  collection: string,
  source: string,
  options?: { format?: "text" | "rich" }
): Promise<{ content: string; source: string }> {
  const format = options?.format ?? "text";
  const url = `${withApiBase(`/api/v1/knowledge/${encodeURIComponent(collection)}/source/${encodeURIComponent(source)}`)}?format=${format}`;
  const headers: Record<string, string> = {};
  const token = getAccessToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(url, { headers });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    const msg = typeof err === "object" && err?.message ? err.message : String(err?.detail ?? res.statusText);
    throw new ApiError(msg, res.status);
  }
  const data = await res.json();
  return { content: data.content ?? "", source: data.source ?? source };
}

/**
 * 获取知识库文档的预览 HTML（与知识库下载使用同一套转换，供新窗口直接展示，图片可正常显示）。
 */
export async function getKnowledgeSourcePreviewHtml(
  collection: string,
  source: string
): Promise<string> {
  const path = `/api/v1/knowledge/${encodeURIComponent(collection)}/source/${encodeURIComponent(source)}?preview=1`;
  const url = withApiBase(path);
  const headers: Record<string, string> = {};
  const token = getAccessToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(url, { headers });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    const msg = typeof err === "object" && err?.message ? err.message : String(err?.detail ?? res.statusText);
    throw new ApiError(msg, res.status);
  }
  return res.text();
}

/**
 * 下载知识库文档。有原始文件时返回原格式并触发下载，否则返回 { content, source } 供文本下载。
 * 后端会优先返回原始二进制文件（保留上传时的格式），仅无原始文件时返回提取的文本。
 */
export async function downloadKnowledgeSource(
  collection: string,
  source: string
): Promise<{ content?: string; source?: string; downloaded?: boolean }> {
  const path = `/api/v1/knowledge/${encodeURIComponent(collection)}/source/${encodeURIComponent(source)}`;
  const url = withApiBase(path);
  const headers: Record<string, string> = {};
  const token = getAccessToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 120000);
  let res: Response;
  try {
    res = await fetch(url, { headers, signal: controller.signal });
  } catch (e: any) {
    clearTimeout(timeoutId);
    if (e?.name === "AbortError") throw new ApiError("下载超时（>120s）", 0, "TIMEOUT");
    throw new ApiError(e?.message || "下载失败: Failed to fetch", 0, "NETWORK_ERROR");
  }
  clearTimeout(timeoutId);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    const msg = typeof err === "object" && err?.message ? err.message : String(err?.detail ?? res.statusText);
    throw new ApiError(msg, res.status);
  }
  const ct = (res.headers.get("content-type") || "").split(";")[0].trim().toLowerCase();
  const isJson = ct === "application/json";
  if (isJson) {
    const data = await res.json();
    return { content: data.content, source: data.source };
  }
  const blob = await res.blob();
  let filename = parseContentDispositionFilename(res.headers.get("content-disposition"));
  if (!filename) {
    filename = source.includes(".") ? source : `${source}.bin`;
  }
  const objectUrl = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = objectUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(objectUrl);
  return { downloaded: true };
}

/** 知识库单次上传超时（秒），大文件或解析慢时可适当调大 */
const KNOWLEDGE_UPLOAD_TIMEOUT_MS = 120000;

export async function uploadKnowledge(collection: string, file?: File, text?: string, replaceSource?: string) {
  const formData = new FormData();
  if (file) formData.append("file", file);
  if (text) formData.append("text", text);
  const params = new URLSearchParams({ collection });
  if (replaceSource) params.set("replace_source", replaceSource);
  const headers: Record<string, string> = {};
  const token = getAccessToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), KNOWLEDGE_UPLOAD_TIMEOUT_MS);
  let res: Response;
  try {
    res = await fetch(withApiBase(`/api/v1/knowledge/upload?${params.toString()}`), {
      method: "POST",
      body: formData,
      headers,
      signal: controller.signal,
    });
  } catch (err: any) {
    clearTimeout(timeoutId);
    const msg = err?.message || "请求失败";
    if (err?.name === "AbortError") {
      throw new ApiError("上传超时：文件较大或网络较慢，请稍后重试", 0, "TIMEOUT");
    }
    const hint =
      msg === "Failed to fetch"
        ? "请检查网络连通性、后端服务地址（NEXT_PUBLIC_API_URL）和后端进程是否可用。"
        : "";
    throw new ApiError(`网络异常：${msg}${hint ? `。${hint}` : ""}`, 0, "NETWORK_ERROR");
  }
  clearTimeout(timeoutId);

  const payload = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = (payload as any).detail;
    const msg = typeof detail === "string" ? detail : String(detail?.message || `HTTP ${res.status}`);
    let code = (payload as any).error_code || detail?.error_code;
    if (!code && (res.status === 401 || res.status === 403)) {
      code = "AUTH_ERROR";
    }
    if (!code && res.status === 413) {
      code = "FILE_TOO_LARGE";
    }
    const suggestion = typeof detail === "object" ? String(detail?.suggestion || "") : "";
    const requestId = typeof detail === "object" ? String(detail?.request_id || "") : "";
    const fullMsg = `${suggestion ? `${msg}。${suggestion}` : msg}${requestId ? `（请求ID: ${requestId}）` : ""}`;
    throw new ApiError(fullMsg, res.status, code);
  }
  return payload as { message: string; chunks: number; source: string; replaced: boolean; request_id?: string };
}

// ---- Browser Systems ----
export async function getBrowserSystems() {
  return request<{ systems: any[] }>("/api/v1/browser-systems");
}

export async function addBrowserSystem(data: any) {
  return request("/api/v1/browser-systems", { method: "POST", body: JSON.stringify(data) });
}

// ---- aPaaS Systems ----
export async function getAPaaSSystems() {
  return request<{ systems: APaaSSystemView[] }>("/api/v1/apaas-systems");
}

export interface APaaSMenuItem {
  id: string;
  menuName: string;
  menuType: string;
  formId: string;
  path: string;
}

export interface APaaSSkillItem {
  id: string;
  name: string;
  description: string;
  category: string;
  operations: string[];
  openapi_refs?: Array<{ section: string; method: string; path: string; domain_type?: string }>;
  required_fields?: string[];
  default_query?: Record<string, string | number>;
  risk_level?: string;
  requires_confirmation?: boolean;
  scope_menus: Array<{ id: string; name: string; path: string; menu_type: string }>;
}

export interface APaaSSystemView {
  id: string;
  name: string;
  url: string;
  auth_type?: string;
  client_id?: string;
  client_secret_ref?: string;
  token_url?: string;
  scope?: string;
  credential_active?: boolean;
  has_client_secret?: boolean;
  auth_mode?: "legacy" | "hybrid" | "sso_only";
  username?: string;
  username_masked?: string;
  password?: string;
  has_password?: boolean;
  description?: string;
  enabled?: boolean;
  allowed_menus?: APaaSMenuItem[];
  suggested_skills?: APaaSSkillItem[];
}

export async function getAPaaSSystemMenus(systemId: string) {
  return request<{ system_id: string; menus: APaaSMenuItem[]; suggested_skills?: APaaSSkillItem[] }>(`/api/v1/apaas-systems/${systemId}/menus`);
}

export async function previewAPaaSSystemMenus(data: any) {
  return request<{ menus: APaaSMenuItem[]; suggested_skills?: APaaSSkillItem[] }>("/api/v1/apaas-systems/preview-menus", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function addAPaaSSystem(data: any) {
  return request("/api/v1/apaas-systems", { method: "POST", body: JSON.stringify(data) });
}

export async function updateAPaaSSystem(systemId: string, data: any) {
  return request(`/api/v1/apaas-systems/${systemId}`, { method: "PUT", body: JSON.stringify(data) });
}

/** 仅切换启用/停用，无需完整表单 */
export async function setAPaaSSystemEnabled(systemId: string, enabled: boolean) {
  return request<{ message: string; enabled: boolean }>(`/api/v1/apaas-systems/${systemId}/enabled`, {
    method: "PATCH",
    body: JSON.stringify({ enabled }),
  });
}

export async function deleteAPaaSSystem(systemId: string) {
  return request(`/api/v1/apaas-systems/${systemId}`, { method: "DELETE" });
}

export async function testAPaaSSystem(systemId: string) {
  return request<{
    system_id: string;
    connected: boolean;
    mode?: string;
    checks?: Array<Record<string, unknown>>;
    error?: string;
  }>(`/api/v1/apaas-systems/${systemId}/test`, { method: "POST" });
}

export async function testOpenClawSystem(systemId: string) {
  return request<{
    system_id: string;
    status?: string;
    checks?: Record<string, any>;
    suggestion?: string;
    detail?: string;
  }>(`/api/v1/openclaw-systems/${encodeURIComponent(systemId)}/health-check`, { method: "POST" });
}

export interface APaaSCredentialPayload {
  auth_type: string;
  client_id: string;
  client_secret?: string;
  token_url: string;
  scope?: string;
  is_active?: boolean;
}

export async function upsertAPaaSSystemCredentials(systemId: string, payload: APaaSCredentialPayload) {
  return request<{ system_id: string; saved: boolean; credential_active: boolean; has_client_secret: boolean }>(
    `/api/v1/apaas-systems/${encodeURIComponent(systemId)}/credentials`,
    { method: "PUT", body: JSON.stringify(payload) },
  );
}

export async function testAPaaSSystemCredentials(systemId: string) {
  return request<{ system_id: string; ok: boolean; error?: string; credential_active?: boolean }>(
    `/api/v1/apaas-systems/${encodeURIComponent(systemId)}/credentials/test`,
    { method: "POST" },
  );
}

export interface APaaSBindingItem {
  id: string;
  tenant_id: string;
  system_id: string;
  mars_user_id: string;
  apaas_user_id: string;
  apaas_user_name?: string;
  bind_source?: string;
  is_active: boolean;
  allowed_menu_ids?: string[];
  allowed_operations?: string[];
  created_at?: string;
  updated_at?: string;
}

export async function listAPaaSBindings(params?: { tenant_id?: string; system_id?: string; mars_user_id?: string; limit?: number }) {
  const q = new URLSearchParams();
  if (params?.tenant_id) q.set("tenant_id", params.tenant_id);
  if (params?.system_id) q.set("system_id", params.system_id);
  if (params?.mars_user_id) q.set("mars_user_id", params.mars_user_id);
  if (typeof params?.limit === "number") q.set("limit", String(params.limit));
  const suffix = q.toString() ? `?${q.toString()}` : "";
  return request<{ items: APaaSBindingItem[] }>(`/api/v1/apaas/bindings${suffix}`);
}

export async function manualBindAPaaS(payload: {
  tenant_id?: string;
  system_id: string;
  mars_user_id: string;
  apaas_user_id: string;
  apaas_user_name?: string;
  is_active?: boolean;
  allowed_menu_ids?: string[];
  allowed_operations?: string[];
}) {
  return request<{ binding: APaaSBindingItem }>("/api/v1/apaas/bindings/manual", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export interface APaaSOnboardingDraft {
  system: {
    id: string;
    name: string;
    url: string;
    username: string;
    password_masked: string;
    password_provided: boolean;
    business_line: string;
  };
  instance_draft: {
    name: string;
    description: string;
    agent_type: string;
    published: boolean;
  };
  rule_draft: {
    id: string;
    enabled: boolean;
    intent: string;
    target_agent_type: string;
  };
}

export interface APaaSOnboardingPreviewResponse {
  draft: APaaSOnboardingDraft;
  missing_required: string[];
  ready_to_apply: boolean;
  requires_confirmation: boolean;
  draft_id: string;
  confirmation_token: string;
  expires_at: number;
  apply_hint?: string;
}

export interface APaaSOnboardingApplyResponse {
  ok: boolean;
  requires_confirmation?: boolean;
  rolled_back?: boolean;
  reason?: string;
  system_id?: string;
  instance_id?: string;
  rule_id?: string;
  menus_count?: number;
  allowed_menus_count?: number;
  warnings?: string[];
  smoke_checks?: { name: string; ok: boolean; detail: string }[];
  smoke_passed?: boolean;
  message?: string;
}

export async function previewAPaaSOnboarding(data: any) {
  return request<APaaSOnboardingPreviewResponse>("/api/v1/onboarding/apaas/preview", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function applyAPaaSOnboarding(data: any) {
  return request<APaaSOnboardingApplyResponse>("/api/v1/onboarding/apaas/apply", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

// ---- WebSocket ----
export function createChatWS(sessionId: string) {
  const api = new URL(getApiBase());
  api.protocol = api.protocol === "https:" ? "wss:" : "ws:";
  return new WebSocket(`${api.origin}/ws/v1/chat/${sessionId}`);
}

export interface FeedbackRecord {
  id: string;
  session_id: string;
  trace_id: string;
  message_index: number;
  rating: number;
  comment?: string;
  username?: string;
  created_at?: string;
  doc_updated?: boolean;
}

export interface SubmitFeedbackPayload {
  session_id: string;
  trace_id?: string;
  message_index: number;
  rating: -1 | 0 | 1;
  comment?: string;
}

export async function submitFeedback(payload: SubmitFeedbackPayload) {
  return request<{ feedback: FeedbackRecord }>("/api/v1/feedback", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function getSessionFeedback(sessionId: string, limit = 100) {
  const q = new URLSearchParams({ limit: String(limit) });
  return request<{ session_id: string; feedbacks: FeedbackRecord[] }>(`/api/v1/feedback/session/${encodeURIComponent(sessionId)}?${q.toString()}`);
}

export async function getFeedbackStats() {
  return request<{ total: number; positive: number; negative: number }>("/api/v1/feedback/stats");
}

export async function listFeedback(opts?: { rating?: -1 | 0 | 1; limit?: number }) {
  const q = new URLSearchParams();
  if (typeof opts?.rating === "number") q.set("rating", String(opts.rating));
  q.set("limit", String(opts?.limit ?? 100));
  return request<{ feedbacks: FeedbackRecord[] }>(`/api/v1/feedback?${q.toString()}`);
}

export async function updateFeedback(feedbackId: string, patch: { doc_updated?: boolean }) {
  return request<{ message: string }>(`/api/v1/feedback/${encodeURIComponent(feedbackId)}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export const API_BASE = getApiBase();
