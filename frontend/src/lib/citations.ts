/** 知识库引用：用于把 [文档N] 渲染为可点击/下载原文档 */
export type CitationItem = { index: number; label: string; source: string; content?: string; collection?: string };

/**
 * 点击引用文档时直接下载原文档，与知识库页面的下载逻辑一致。
 * 有 collection + source 时调用下载 API；否则提示无法下载。
 */
export async function downloadCitation(
  citation: CitationItem,
  onSuccess?: (msg: string) => void,
  onError?: (msg: string) => void
): Promise<void> {
  if (!citation.collection || !citation.source) {
    onError?.("无法下载：缺少知识库信息");
    return;
  }
  try {
    const { downloadKnowledgeSource } = await import("@/lib/api");
    const result = await downloadKnowledgeSource(citation.collection, citation.source);
    if (result.downloaded) {
      onSuccess?.("已下载");
    } else {
      // 无原始文件时返回文本，触发文本下载
      const content = result.content ?? "";
      const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      const fallbackName = result.source ?? citation.source;
      const base = fallbackName.replace(/\.[^.]+$/, "");
      a.download =
        fallbackName.endsWith(".txt") || fallbackName.endsWith(".md")
          ? fallbackName
          : `${base || fallbackName}.txt`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      onSuccess?.("已下载");
    }
  } catch (e: unknown) {
    const msg = e instanceof Error ? e.message : String(e);
    onError?.(`下载失败：${msg}`);
  }
}

/** 从 agent_results 中提取 RAG 引用列表，用于将 [文档N] 渲染为可点击链接 */
export function extractCitationsFromAgentResults(
  agentResults: Record<string, unknown> | undefined
): CitationItem[] {
  if (!agentResults || typeof agentResults !== "object") return [];
  for (const value of Object.values(agentResults)) {
    if (!value || typeof value !== "object") continue;
    const item = value as Record<string, unknown>;
    const data =
      item.data && typeof item.data === "object" ? (item.data as Record<string, unknown>) : null;
    const metadata =
      item.metadata && typeof item.metadata === "object" ? (item.metadata as Record<string, unknown>) : null;
    if (!data || !Array.isArray(data.references)) continue;
    const refs = data.references as Array<{
      source?: string;
      score?: number;
      content?: string;
      collection?: string;
    }>;
    const fallbackCollection =
      typeof metadata?.collection === "string" ? metadata.collection : undefined;
    return refs.map((ref, i) => ({
      index: i + 1,
      label: `文档${i + 1}`,
      source: typeof ref.source === "string" ? ref.source : `文档${i + 1}`,
      content: typeof ref.content === "string" ? ref.content : undefined,
      collection:
        typeof ref.collection === "string" ? ref.collection : fallbackCollection,
    }));
  }
  return [];
}
