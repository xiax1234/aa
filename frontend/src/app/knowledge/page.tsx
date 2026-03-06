"use client";
import { useEffect, useState, useRef } from "react";
import { getKnowledgeBases, uploadKnowledge, deleteKnowledge, deleteKnowledgeSource, downloadKnowledgeSource } from "@/lib/api";
import { IconBook, IconPlus, IconLoader, IconChevronRight, IconDownload, IconRefresh } from "@/components/icons";
import { SkeletonKnowledgeCard } from "@/components/Skeleton";
import { ConfigBackLink } from "@/components/ConfigBackLink";
import EmptyState from "@/components/EmptyState";

interface CollectionDetail {
  name: string;
  total_chunks: number;
  sources: Record<string, number>;
}

export default function KnowledgePage() {
  const [details, setDetails] = useState<CollectionDetail[]>([]);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState("");
  const [collectionName, setCollectionName] = useState("default");
  const [textInput, setTextInput] = useState("");
  const [expanded, setExpanded] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const updateFileRef = useRef<HTMLInputElement>(null);
  const [updateTarget, setUpdateTarget] = useState<{ collection: string; source: string } | null>(null);

  const load = () => {
    getKnowledgeBases()
      .then((d) => setDetails(d.details || []))
      .catch(() => {})
      .finally(() => setLoading(false));
  };
  useEffect(load, []);

  const handleUpload = async (file?: File) => {
    if (!file && !textInput.trim()) return;
    setUploading(true);
    try {
      const res = await uploadKnowledge(collectionName, file, textInput || undefined);
      alert(`\u2705 \u4e0a\u4f20\u6210\u529f\uff01\u5171 ${res.chunks} \u4e2a\u6587\u672c\u5757`);
      setTextInput("");
      load();
    } catch (err: any) {
      alert(`\u274c \u4e0a\u4f20\u5931\u8d25: ${err.message}`);
    }
    setUploading(false);
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files || files.length === 0) return;

    if (files.length === 1) {
      handleUpload(files[0]);
    } else {
      setUploading(true);
      const results: { name: string; ok: boolean; chunks?: number; error?: string }[] = [];
      const uploadWithRetry = async (collection: string, file: File) => {
        try {
          return await uploadKnowledge(collection, file);
        } catch (err: any) {
          const code = String(err?.errorCode || "");
          if (code === "NETWORK_ERROR" || code === "TIMEOUT") {
            return await uploadKnowledge(collection, file);
          }
          throw err;
        }
      };
      for (let i = 0; i < files.length; i++) {
        const file = files[i];
        setUploadProgress(`\u6b63\u5728\u4e0a\u4f20 ${i + 1}/${files.length}: ${file.name}`);
        try {
          const res = await uploadWithRetry(collectionName, file);
          results.push({ name: file.name, ok: true, chunks: res.chunks });
        } catch (err: any) {
          results.push({ name: file.name, ok: false, error: err.message });
        }
      }
      setUploadProgress("");
      setUploading(false);
      load();

      const ok = results.filter((r) => r.ok);
      const fail = results.filter((r) => !r.ok);
      const totalChunks = ok.reduce((s, r) => s + (r.chunks || 0), 0);
      let msg = `\u2705 \u6279\u91cf\u4e0a\u4f20\u5b8c\u6210\uff1a${ok.length}/${files.length} \u6210\u529f\uff0c\u5171 ${totalChunks} \u4e2a\u6587\u672c\u5757`;
      if (fail.length > 0) msg += `\n\n\u274c \u5931\u8d25\u6587\u4ef6\uff1a\n${fail.map((r) => `${r.name}: ${r.error}`).join("\n")}`;
      alert(msg);
    }
    e.target.value = "";
  };

  const handleDeleteCollection = async (name: string) => {
    if (!confirm(`\u786e\u5b9a\u5220\u9664\u6574\u4e2a\u77e5\u8bc6\u5e93\u300c${name}\u300d\uff1f\u6240\u6709\u6587\u6863\u5c06\u88ab\u6c38\u4e45\u5220\u9664\u3002`)) return;
    try {
      await deleteKnowledge(name);
      if (expanded === name) setExpanded(null);
      load();
    } catch (err: any) {
      alert(`\u5220\u9664\u5931\u8d25: ${err.message}`);
    }
  };

  const handleDeleteSource = async (collection: string, source: string, chunks: number) => {
    if (!confirm(`\u786e\u5b9a\u4ece\u300c${collection}\u300d\u4e2d\u5220\u9664\u300c${source}\u300d\uff1f\u5c06\u5220\u9664 ${chunks} \u4e2a\u6587\u672c\u5757\u3002`)) return;
    try {
      await deleteKnowledgeSource(collection, source);
      load();
    } catch (err: any) {
      alert(`\u5220\u9664\u5931\u8d25: ${err.message}`);
    }
  };

  const handleDownloadSource = async (collection: string, source: string) => {
    try {
      const result = await downloadKnowledgeSource(collection, source);
      if (result.downloaded) return; // 已以原格式下载
      const content = result.content ?? "";
      const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      const fallbackName = result.source ?? source;
      // 文本回退时：若原名已是 .txt/.md 则保留，否则取主文件名加 .txt（避免 xxx.docx.txt）
      const base = fallbackName.replace(/\.[^.]+$/, "");
      a.download = fallbackName.endsWith(".txt") || fallbackName.endsWith(".md") ? fallbackName : `${base || fallbackName}.txt`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch (err: any) {
      alert(`\u4e0b\u8f7d\u5931\u8d25: ${err.message}`);
    }
  };

  const handleUpdateSource = (collection: string, source: string) => {
    setUpdateTarget({ collection, source });
    updateFileRef.current?.click();
  };

  const handleUpdateFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !updateTarget) return;
    const { collection, source } = updateTarget;
    setUpdateTarget(null);
    setUploading(true);
    try {
      const res = await uploadKnowledge(collection, file, undefined, source);
      alert(`\u2705 \u66f4\u65b0\u6210\u529f\uff01\u5df2\u66f4\u65b0\u6587\u6863\u300c${source}\u300d\uff0c\u5171 ${res.chunks} \u4e2a\u6587\u672c\u5757`);
      load();
    } catch (err: any) {
      alert(`\u274c \u66f4\u65b0\u5931\u8d25: ${err.message}`);
    }
    setUploading(false);
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
        <ConfigBackLink />
        <div className="mb-6">
          <h1 className="text-xl font-bold text-[var(--text-primary)] flex items-center gap-2">
            <IconBook className="w-5 h-5 text-[var(--primary)]" /> 知识库管理
          </h1>
          <p className="text-sm text-[var(--text-secondary)] mt-1">上传文档到知识库，支持批量上传多个文件</p>
        </div>

        {/* Upload Section */}
        <div className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-6 mb-6">
          <h3 className="font-medium text-sm mb-4">上传文档</h3>
          <div className="flex items-center gap-3 mb-4">
            <label className="text-xs text-[var(--text-secondary)]">知识库:</label>
            <input value={collectionName} onChange={(e) => setCollectionName(e.target.value)} className="px-3 py-1.5 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)] w-48" />
          </div>

          {/* File Upload */}
          <div
            onClick={() => !uploading && fileRef.current?.click()}
            className={`border-2 border-dashed border-[var(--border)] rounded-xl p-8 text-center transition-all mb-4 ${uploading ? "opacity-60 cursor-not-allowed" : "cursor-pointer hover:border-[var(--primary)]/40 hover:bg-[var(--primary-light)]/30"}`}
          >
            <input ref={fileRef} type="file" className="hidden" onChange={handleFileChange} multiple accept=".pdf,.docx,.doc,.pptx,.ppt,.xlsx,.xls,.csv,.txt,.md" />
            <input ref={updateFileRef} type="file" className="hidden" onChange={handleUpdateFileChange} accept=".pdf,.docx,.doc,.pptx,.ppt,.xlsx,.xls,.csv,.txt,.md" />
            {uploading && uploadProgress ? (
              <>
                <IconLoader className="w-8 h-8 text-[var(--primary)] mx-auto mb-2" />
                <p className="text-sm text-[var(--primary)] font-medium">{uploadProgress}</p>
              </>
            ) : (
              <>
                <div className="text-3xl mb-2">📄</div>
                <p className="text-sm text-[var(--text-secondary)]">点击选择文件上传（支持多选）</p>
                <p className="text-xs text-[var(--text-muted)] mt-1">支持 PDF、Word、PowerPoint、Excel、CSV、TXT、Markdown，最大 500MB</p>
              </>
            )}
          </div>

          {/* Text Input */}
          <div className="mb-3">
            <label className="text-xs text-[var(--text-secondary)] block mb-1.5">或直接输入文本内容：</label>
            <textarea
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              rows={4}
              placeholder="在此粘贴要上传的文本内容..."
              className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)] resize-none"
            />
          </div>
          <button onClick={() => handleUpload()} disabled={uploading || !textInput.trim()} className="px-4 py-2 bg-[var(--primary)] text-white text-sm rounded-lg hover:bg-[var(--primary-dark)] disabled:opacity-50 flex items-center gap-1.5">
            {uploading ? <><IconLoader className="w-4 h-4" /> 上传中...</> : <><IconPlus className="w-4 h-4" /> 上传文本</>}
          </button>
        </div>

        {/* Collections */}
        <div className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-6">
          <h3 className="font-medium text-sm mb-4">已有知识库</h3>
          {loading ? (
            <div className="space-y-3">
              {Array.from({ length: 3 }).map((_, i) => (
                <SkeletonKnowledgeCard key={i} />
              ))}
            </div>
          ) : details.length === 0 ? (
            <EmptyState
              icon="📚"
              title="还没有知识库"
              description="上传文档或输入文本，系统会自动创建知识库供智能体检索使用。"
              actions={[
                { label: "上传文档", onClick: () => fileRef.current?.click(), primary: true },
              ]}
            />
          ) : (
            <div className="space-y-3">
              {details.map((col) => (
                <div key={col.name} className="border border-[var(--border)] rounded-lg overflow-hidden">
                  {/* Collection Header */}
                  <div className="flex items-center gap-3 px-4 py-3 bg-gray-50 dark:bg-gray-700">
                    <button
                      onClick={() => setExpanded(expanded === col.name ? null : col.name)}
                      className="flex items-center gap-2 flex-1 text-left"
                    >
                      <IconChevronRight className={`w-4 h-4 text-[var(--text-muted)] transition-transform ${expanded === col.name ? "rotate-90" : ""}`} />
                      <span className="text-lg">📚</span>
                      <span className="font-medium text-sm">{col.name}</span>
                      <span className="text-xs text-[var(--text-muted)] ml-2">
                        {col.total_chunks} 块 · {Object.keys(col.sources).length} 个文档
                      </span>
                    </button>
                    <button
                      onClick={() => {
                        setCollectionName(col.name);
                        fileRef.current?.click();
                      }}
                      disabled={uploading}
                      className="px-2 py-1 text-xs text-[var(--primary)] hover:bg-[var(--primary-light)]/30 rounded transition-colors flex items-center gap-1"
                      title="上传文档到此知识库"
                    >
                      <IconPlus className="w-3.5 h-3.5" /> 上传
                    </button>
                    <button
                      onClick={() => handleDeleteCollection(col.name)}
                      className="px-2 py-1 text-xs text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 rounded transition-colors"
                      title="删除整个知识库"
                    >
                      删除
                    </button>
                  </div>

                  {/* Expanded: Source List */}
                  {expanded === col.name && (
                    <div className="px-4 py-2 space-y-1">
                      {Object.entries(col.sources).length === 0 ? (
                        <p className="text-xs text-[var(--text-muted)] py-2">空知识库</p>
                      ) : (
                        Object.entries(col.sources).map(([source, chunks]) => (
                            <div key={source} className="flex items-center justify-between py-2 px-3 rounded hover:bg-gray-50 dark:hover:bg-gray-700/50 group">
                            <div className="flex items-center gap-2 min-w-0">
                              <span className="text-sm">📄</span>
                              <span className="text-sm text-[var(--text-primary)] truncate" title={source}>{source}</span>
                              <span className="text-xs text-[var(--text-muted)] whitespace-nowrap">{chunks} 块</span>
                            </div>
                            <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-all">
                              <button
                                onClick={() => handleUpdateSource(col.name, source)}
                                disabled={uploading}
                                className="px-2 py-0.5 text-xs text-[var(--primary)] hover:bg-[var(--primary-light)]/30 rounded flex items-center gap-1 disabled:opacity-50"
                                title="更新文档（选择新文件替换原内容）"
                              >
                                <IconRefresh className="w-3.5 h-3.5" /> 更新
                              </button>
                              <button
                                onClick={() => void handleDownloadSource(col.name, source)}
                                className="px-2 py-0.5 text-xs text-[var(--primary)] hover:bg-[var(--primary-light)]/30 rounded flex items-center gap-1"
                                title="下载文档"
                              >
                                <IconDownload className="w-3.5 h-3.5" /> 下载
                              </button>
                              <button
                                onClick={() => handleDeleteSource(col.name, source, chunks)}
                                className="px-2 py-0.5 text-xs text-red-400 hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-900/20 rounded"
                              >
                                删除
                              </button>
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
