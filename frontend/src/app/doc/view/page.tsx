"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { CitationItem } from "@/lib/citations";
import { getKnowledgeSourcePreviewHtml } from "@/lib/api";

const STORAGE_PREFIX = "citation_view_";

/** 按图片 markdown 拆分内容，文本用 markdown 渲染，图片直接渲染，避免超长 base64 被解析器截断 */
function splitContentWithImages(content: string): Array<{ type: "markdown"; text: string } | { type: "image"; src: string; alt: string }> {
  const parts: Array<{ type: "markdown"; text: string } | { type: "image"; src: string; alt: string }> = [];
  // 匹配 ![alt](data:image/xxx;base64,...)，允许 ] 与 ( 间有空白；base64 段用 [^)]+ 匹配到括号结束
  const re = /!\[([^\]]*)\]\s*\((data:image\/[^;]+;base64,[^)]+)\)/g;
  let lastEnd = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(content)) !== null) {
    if (m.index > lastEnd) {
      parts.push({ type: "markdown", text: content.slice(lastEnd, m.index) });
    }
    parts.push({ type: "image", src: m[2], alt: m[1] || "image" });
    lastEnd = m.index + m[0].length;
  }
  if (lastEnd < content.length) {
    parts.push({ type: "markdown", text: content.slice(lastEnd) });
  }
  return parts.length ? parts : [{ type: "markdown", text: content }];
}

/**
 * 将 HTML 中的 data:image URL 替换为 blob: URL，解决 iframe 内图片无法加载的问题。
 * 部分浏览器对 iframe/sandbox 内超长 data URL 有限制或兼容性问题。
 * 返回 { html, blobUrls } 供调用方在卸载时 revoke blobUrls。
 */
function replaceDataUrlsWithBlobUrls(html: string): { html: string; blobUrls: string[] } {
  const blobUrls: string[] = [];
  // 匹配 src="data:image/..." 或 src='data:image/...'，兼容后端输出的不同格式
  const newHtml = html.replace(
    /src=["'](data:image\/[^;]+;base64,[^"']+)["']/gi,
    (_match, dataUrl: string) => {
      const blobUrl = dataUrlToBlobUrl(dataUrl);
      if (blobUrl) {
        blobUrls.push(blobUrl);
        return `src="${blobUrl}"`;
      }
      return _match;
    }
  );
  return { html: newHtml, blobUrls };
}

/**
 * 将 data URL 转为 Blob URL，避免超长 data URL 在部分浏览器无法加载。
 * base64 解码前去掉空白字符，兼容接口可能返回的换行等。
 */
function dataUrlToBlobUrl(dataUrl: string): string | null {
  try {
    const comma = dataUrl.indexOf(",");
    if (comma === -1) {
      console.error("[DocView] dataUrl 缺少逗号");
      return null;
    }
    const header = dataUrl.slice(0, comma);
    let base64 = dataUrl.slice(comma + 1);
    base64 = base64.replace(/\s/g, "");
    if (!base64) {
      console.error("[DocView] base64 为空");
      return null;
    }
    const mimeMatch = header.match(/^data:([^;,]+)/i);
    const mime = mimeMatch ? mimeMatch[1].trim() : "image/png";
    const binary = atob(base64);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    const blob = new Blob([bytes], { type: mime });
    return URL.createObjectURL(blob);
  } catch (e) {
    console.error("[DocView] dataUrlToBlobUrl 失败:", e);
    return null;
  }
}

function DocImage({ dataUrl, alt }: { dataUrl: string; alt: string }) {
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string>("");

  useEffect(() => {
    let objectUrl: string | null = null;

    if (!dataUrl || typeof dataUrl !== "string") {
      setErrorMsg("dataUrl 为空或非字符串");
      setError(true);
      setLoading(false);
      return;
    }
    if (!dataUrl.startsWith("data:image")) {
      setErrorMsg(`dataUrl 格式错误，应以 data:image 开头，前 60 字符: ${dataUrl.substring(0, 60)}`);
      setError(true);
      setLoading(false);
      return;
    }

    try {
      objectUrl = dataUrlToBlobUrl(dataUrl);
      if (objectUrl) {
        setBlobUrl(objectUrl);
        setError(false);
        setErrorMsg("");
      } else {
        setErrorMsg("dataUrlToBlobUrl 返回 null");
        setError(true);
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setErrorMsg(`转换异常: ${msg}`);
      setError(true);
    } finally {
      setLoading(false);
    }

    return () => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [dataUrl]);

  if (loading) {
    return (
      <span className="block my-3 text-xs text-gray-400">
        加载中…
      </span>
    );
  }

  if (error || !blobUrl) {
    return (
      <span className="block my-3 text-xs text-amber-600 dark:text-amber-400" title={errorMsg}>
        [图片加载失败] {errorMsg ? `(${errorMsg})` : ""}
      </span>
    );
  }

  return (
    <span className="block my-3">
      <img
        src={blobUrl}
        alt={alt}
        className="max-w-full h-auto rounded-lg border border-gray-200 dark:border-gray-700"
        loading="lazy"
        onError={() => {
          setError(true);
          setErrorMsg("img onError");
        }}
      />
    </span>
  );
}

function DocViewContent() {
  const searchParams = useSearchParams();
  const token = searchParams.get("t") ?? "";
  const [citation, setCitation] = useState<CitationItem | null | undefined>(undefined);
  const [displayContent, setDisplayContent] = useState<string | null>(null);
  const [richLoadFailed, setRichLoadFailed] = useState(false);
  const loadedRef = useRef(false);
  const contentParts = useMemo(() => {
    if (!displayContent) return [];
    return splitContentWithImages(displayContent);
  }, [displayContent]);

  useEffect(() => {
    if (typeof window === "undefined" || !token) {
      setCitation(null);
      return;
    }
    try {
      const raw = localStorage.getItem(`${STORAGE_PREFIX}${token}`);
      if (!raw) {
        if (!loadedRef.current) setCitation(null);
        return;
      }
      const data = JSON.parse(raw) as CitationItem;
      loadedRef.current = true;
      setCitation(data);
      if (!data.collection || !data.source) {
        setDisplayContent(data.content ?? null);
      }
      // 延迟清除，避免新窗口加载慢或刷新时数据已丢失（临时链接保留 30 秒）
      const id = setTimeout(() => {
        try {
          localStorage.removeItem(`${STORAGE_PREFIX}${token}`);
        } catch {}
      }, 30_000);
      return () => clearTimeout(id);
    } catch (e) {
      console.error("[DocView] 读取 citation 失败:", e);
      setCitation(null);
    }
  }, [token]);

  // 有 collection + source 时，使用后端预览 HTML 在 iframe 中展示。
  // 将 data:image URL 转为 blob: URL，解决 iframe 内图片无法加载的问题。
  const [iframeBlobUrl, setIframeBlobUrl] = useState<string | null>(null);
  const imageBlobUrlsRef = useRef<string[]>([]);
  const iframeBlobUrlRef = useRef<string | null>(null);
  useEffect(() => {
    if (!citation) {
      setDisplayContent(null);
      if (iframeBlobUrlRef.current) {
        URL.revokeObjectURL(iframeBlobUrlRef.current);
        iframeBlobUrlRef.current = null;
      }
      setIframeBlobUrl(null);
      imageBlobUrlsRef.current.forEach((u) => URL.revokeObjectURL(u));
      imageBlobUrlsRef.current = [];
      return;
    }
    if (!citation.collection || !citation.source) {
      setDisplayContent(citation.content ?? null);
      if (iframeBlobUrlRef.current) {
        URL.revokeObjectURL(iframeBlobUrlRef.current);
        iframeBlobUrlRef.current = null;
      }
      setIframeBlobUrl(null);
      imageBlobUrlsRef.current.forEach((u) => URL.revokeObjectURL(u));
      imageBlobUrlsRef.current = [];
      return;
    }
    setRichLoadFailed(false);
    setDisplayContent(null);
    getKnowledgeSourcePreviewHtml(citation.collection, citation.source)
      .then((rawHtml) => {
        const { html, blobUrls } = replaceDataUrlsWithBlobUrls(rawHtml);
        imageBlobUrlsRef.current = blobUrls;
        const blob = new Blob([html], { type: "text/html;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        if (iframeBlobUrlRef.current) {
          URL.revokeObjectURL(iframeBlobUrlRef.current);
        }
        iframeBlobUrlRef.current = url;
        setIframeBlobUrl(url);
      })
      .catch((e) => {
        console.error("[DocView] 预览 HTML 加载失败:", e);
        setRichLoadFailed(true);
        setDisplayContent(citation.content ?? null);
        setIframeBlobUrl(null);
        iframeBlobUrlRef.current = null;
        imageBlobUrlsRef.current.forEach((u) => URL.revokeObjectURL(u));
        imageBlobUrlsRef.current = [];
      });
    return () => {
      if (iframeBlobUrlRef.current) {
        URL.revokeObjectURL(iframeBlobUrlRef.current);
        iframeBlobUrlRef.current = null;
      }
      imageBlobUrlsRef.current.forEach((u) => URL.revokeObjectURL(u));
      imageBlobUrlsRef.current = [];
    };
  }, [citation]);

  const loadingFullDoc = citation?.collection && citation?.source && displayContent === null && !iframeBlobUrl;
  if (citation === undefined || loadingFullDoc) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-gray-50 dark:bg-gray-900">
        <p className="text-sm text-gray-500">加载中...</p>
      </div>
    );
  }

  if (!citation) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-gray-50 dark:bg-gray-900">
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-6 py-4 text-center dark:border-amber-800 dark:bg-amber-950/30">
          <p className="text-sm font-medium text-amber-800 dark:text-amber-200">链接已失效或已过期</p>
          <p className="mt-1 text-xs text-amber-700 dark:text-amber-300">请返回对话页重新点击文档引用打开。</p>
        </div>
      </div>
    );
  }

  // 有 Blob URL 时用 iframe 展示完整 HTML（含图片）
  if (iframeBlobUrl) {
    return (
      <div className="min-h-screen bg-white dark:bg-gray-900">
        <iframe
          src={iframeBlobUrl}
          title={citation.label}
          className="w-full min-h-screen border-0"
          sandbox="allow-same-origin"
        />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-white dark:bg-gray-900 text-gray-900 dark:text-gray-100 overflow-y-auto">
      <article className="mx-auto max-w-3xl px-4 py-8 pb-16">
        {richLoadFailed && (
          <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-2 text-sm text-amber-800 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200">
            完整文档（含图片）加载失败，当前显示为引用片段。请到「知识库管理」中打开该文档查看完整内容。
          </div>
        )}
        <header className="border-b border-gray-200 dark:border-gray-700 pb-4 mb-6">
          <h1 className="text-xl font-semibold text-gray-900 dark:text-gray-100">
            {citation.label} · {citation.source}
          </h1>
        </header>
        <div className="prose prose-sm dark:prose-invert max-w-none prose-p:my-2 prose-ul:my-2 prose-ol:my-2 prose-li:my-1 prose-headings:my-3 prose-headings:text-gray-900 dark:prose-headings:text-gray-100 prose-strong:text-gray-900 dark:prose-strong:text-gray-100 prose-img:rounded-lg prose-img:max-w-full prose-img:h-auto break-words overflow-visible">
          {displayContent ? (
            <>
              {contentParts.map((part, i) =>
                part.type === "markdown" ? (
                  <ReactMarkdown
                    key={`md-${i}`}
                    remarkPlugins={[remarkGfm]}
                    components={{
                      img: ({ src, alt }) => {
                        const srcStr = typeof src === "string" ? src : "";
                        return srcStr.startsWith("data:image") ? (
                          <DocImage key={`md-img-${i}-${alt ?? ""}`} dataUrl={srcStr} alt={alt ?? "image"} />
                        ) : (
                          <img src={srcStr} alt={alt ?? ""} className="max-w-full h-auto rounded-lg" loading="lazy" />
                        );
                      },
                    }}
                  >
                    {part.text}
                  </ReactMarkdown>
                ) : (
                  <DocImage key={`img-${i}`} dataUrl={part.src} alt={part.alt} />
                )
              )}
            </>
          ) : (
            <p className="text-sm text-gray-500 dark:text-gray-400">暂无文档内容，可在知识库管理中查看该文档。</p>
          )}
        </div>
      </article>
    </div>
  );
}

export default function DocViewPage() {
  return (
    <React.Suspense fallback={<div className="flex min-h-screen items-center justify-center bg-gray-50 dark:bg-gray-900"><p className="text-sm text-gray-500">加载中...</p></div>}>
      <DocViewContent />
    </React.Suspense>
  );
}
