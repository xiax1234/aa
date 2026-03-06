"use client";

import { useEffect, useState, useCallback } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import {
  getAgents,
  getAgentConfig,
  updateAgentConfig,
  getDataSources,
  getAPaaSSystems,
  getBrowserSystems,
  getMCPServices,
  getKnowledgeBases,
  type AgentInfo,
  type AgentConfig,
} from "@/lib/api";
import { IconSettings, IconLoader, IconChat, IconChevronRight } from "@/components/icons";
import { useToast } from "@/components/Toast";

const AGENT_LABELS: Record<string, string> = {
  db_agent: "数据库智能体",
  apaas_agent: "aPaaS 智能体",
  browser_agent: "浏览器智能体",
  mcp_agent: "MCP 智能体",
  rag_agent: "RAG 知识库智能体",
  file_agent: "文件智能体",
  sandbox_agent: "沙箱智能体",
  api_agent: "API 智能体",
  data_clean_agent: "数据清洗智能体",
  report_agent: "报告智能体",
  notification_agent: "通知智能体",
  lowcode_builder_agent: "低代码搭建智能体",
  image_gen_agent: "文生图智能体",
  video_gen_agent: "文生视频智能体",
};

export default function AgentConfigPage() {
  const params = useParams();
  const router = useRouter();
  const { toast } = useToast();
  const agentId = (params?.agentId as string) || "";

  const [agent, setAgent] = useState<AgentInfo | null>(null);
  const [config, setConfig] = useState<AgentConfig | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [datasources, setDatasources] = useState<{ id: string; name: string }[]>([]);
  const [apaasSystems, setApaasSystems] = useState<{ id: string; name: string }[]>([]);
  const [browserSystems, setBrowserSystems] = useState<{ id: string; name: string }[]>([]);
  const [mcpServices, setMcpServices] = useState<{ id: string; name: string }[]>([]);
  const [knowledgeCollections, setKnowledgeCollections] = useState<string[]>([]);

  const [systemPrompt, setSystemPrompt] = useState("");
  const [boundDatasources, setBoundDatasources] = useState<Set<string>>(new Set());
  const [boundApaas, setBoundApaas] = useState<Set<string>>(new Set());
  const [boundBrowser, setBoundBrowser] = useState<Set<string>>(new Set());
  const [boundMcp, setBoundMcp] = useState<Set<string>>(new Set());
  const [boundKnowledge, setBoundKnowledge] = useState<Set<string>>(new Set());

  const load = useCallback(async () => {
    if (!agentId) return;
    setLoading(true);
    try {
      const [agentsRes, configRes, dsRes, apaasRes, browserRes, mcpRes, kbRes] = await Promise.all([
        getAgents(),
        getAgentConfig(agentId),
        getDataSources().catch(() => ({ datasources: [] })),
        getAPaaSSystems().catch(() => ({ systems: [] })),
        getBrowserSystems().catch(() => ({ systems: [] })),
        getMCPServices().catch(() => ({ services: [] })),
        getKnowledgeBases().catch(() => ({ collections: [] })),
      ]);
      const a = agentsRes.agents.find((x) => x.name === agentId);
      setAgent(a || null);
      setConfig(configRes);
      setSystemPrompt(configRes.system_prompt || "");
      setBoundDatasources(new Set(configRes.bound_datasources || []));
      setBoundApaas(new Set(configRes.bound_apaas || []));
      setBoundBrowser(new Set(configRes.bound_browser || []));
      setBoundMcp(new Set(configRes.bound_mcp || []));
      setBoundKnowledge(new Set(configRes.bound_knowledge || []));
      setDatasources((dsRes as any).datasources?.map((d: any) => ({ id: d.id, name: d.name || d.id })) || []);
      setApaasSystems((apaasRes as any).systems?.map((s: any) => ({ id: s.id, name: s.name || s.id })) || []);
      setBrowserSystems((browserRes as any).systems?.map((s: any) => ({ id: s.id, name: s.name || s.id })) || []);
      setMcpServices((mcpRes as any).services?.map((s: any) => ({ id: s.id || s.service_id, name: s.name || s.id || s.service_id })) || []);
      setKnowledgeCollections((kbRes as any).collections || []);
    } catch (e: any) {
      toast(e.message || "加载失败", "error");
      router.replace("/");
    } finally {
      setLoading(false);
    }
  }, [agentId, router, toast]);

  useEffect(() => {
    load();
  }, [load]);

  const handleSave = async () => {
    if (!agentId) return;
    setSaving(true);
    try {
      await updateAgentConfig(agentId, {
        system_prompt: systemPrompt,
        bound_datasources: Array.from(boundDatasources),
        bound_apaas: Array.from(boundApaas),
        bound_browser: Array.from(boundBrowser),
        bound_mcp: Array.from(boundMcp),
        bound_knowledge: Array.from(boundKnowledge),
      });
      toast("配置已保存", "success");
      load();
    } catch (e: any) {
      toast(e.message || "保存失败", "error");
    } finally {
      setSaving(false);
    }
  };

  const toggleSet = (setter: React.Dispatch<React.SetStateAction<Set<string>>>, id: string) => {
    setter((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  if (loading || !agent) {
    return (
      <div className="h-full flex items-center justify-center">
        <IconLoader className="w-8 h-8 text-[var(--primary)] animate-spin" />
      </div>
    );
  }

  const label = AGENT_LABELS[agentId] || agentId.replace(/_/g, " ");

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-6xl mx-auto px-6 py-6">
        <div className="flex items-center justify-between mb-6">
          <div>
            <h1 className="text-xl font-bold text-[var(--text-primary)] flex items-center gap-2">
              <IconSettings className="w-5 h-5 text-[var(--primary)]" />
              {label} · 编排配置
            </h1>
            <p className="text-sm text-[var(--text-secondary)] mt-1">{agent.description}</p>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handleSave}
              disabled={saving}
              className="px-4 py-2 rounded-lg bg-[var(--primary)] text-white text-sm font-medium hover:bg-[var(--primary-dark)] disabled:opacity-50"
            >
              {saving ? "保存中..." : "保存"}
            </button>
            <Link
              href={`/chat?agent=${agentId}`}
              className="flex items-center gap-1.5 px-4 py-2 rounded-lg border border-[var(--primary)] text-[var(--primary)] text-sm font-medium hover:bg-[var(--primary-light)]"
            >
              <IconChat className="w-4 h-4" /> 调试对话
              <IconChevronRight className="w-4 h-4" />
            </Link>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* 左侧：编排设置 */}
          <div className="lg:col-span-2 space-y-5">
            <section className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-5">
              <h3 className="text-sm font-medium text-[var(--text-primary)] mb-3">人设 / 系统提示词</h3>
              <p className="text-xs text-[var(--text-muted)] mb-2">可选。补充该智能体的专属指令，会在执行时并入上下文。</p>
              <textarea
                value={systemPrompt}
                onChange={(e) => setSystemPrompt(e.target.value)}
                placeholder="例如：仅使用 demo_sqlite 数据源；或：回答时优先引用知识库文档。"
                rows={4}
                className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-[var(--bg)] text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:ring-2 focus:ring-[var(--primary)]"
              />
            </section>

            <section className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-5">
              <h3 className="text-sm font-medium text-[var(--text-primary)] mb-2">数据</h3>
              <p className="text-xs text-[var(--text-muted)] mb-3">绑定后，该智能体仅使用所选数据源（不选则无此能力）。</p>
              <div className="flex flex-wrap gap-2">
                {datasources.length === 0 ? (
                  <span className="text-xs text-[var(--text-muted)]">暂无数据源，请先在「数据源」中添加</span>
                ) : (
                  datasources.map((d) => (
                    <label key={d.id} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--border)] cursor-pointer hover:bg-[var(--primary-light)]/30">
                      <input
                        type="checkbox"
                        checked={boundDatasources.has(d.id)}
                        onChange={() => toggleSet(setBoundDatasources, d.id)}
                        className="rounded"
                      />
                      <span className="text-sm">{d.name}</span>
                    </label>
                  ))
                )}
              </div>
            </section>

            <section className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-5">
              <h3 className="text-sm font-medium text-[var(--text-primary)] mb-2">知识</h3>
              <p className="text-xs text-[var(--text-muted)] mb-3">绑定知识库后，RAG 智能体可限定使用的文档集合（不选则无此能力）。</p>
              <div className="flex flex-wrap gap-2">
                {knowledgeCollections.length === 0 ? (
                  <span className="text-xs text-[var(--text-muted)]">暂无知识库，请先在「知识库」中上传</span>
                ) : (
                  knowledgeCollections.map((name) => (
                    <label key={name} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--border)] cursor-pointer hover:bg-[var(--primary-light)]/30">
                      <input
                        type="checkbox"
                        checked={boundKnowledge.has(name)}
                        onChange={() => toggleSet(setBoundKnowledge, name)}
                        className="rounded"
                      />
                      <span className="text-sm">{name}</span>
                    </label>
                  ))
                )}
              </div>
            </section>

            <section className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-5">
              <h3 className="text-sm font-medium text-[var(--text-primary)] mb-2">技能</h3>
              <p className="text-xs text-[var(--text-muted)] mb-3">绑定 aPaaS 系统、老系统、MCP 服务后，仅在这些范围内调用（不选则无此能力）。</p>
              <div className="space-y-3">
                <div>
                  <span className="text-xs text-[var(--text-muted)] block mb-1">aPaaS 系统</span>
                  <div className="flex flex-wrap gap-2">
                    {apaasSystems.length === 0 ? (
                      <span className="text-xs text-[var(--text-muted)]">暂无，请在「aPaaS 系统」中添加</span>
                    ) : (
                      apaasSystems.map((s) => (
                        <label key={s.id} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--border)] cursor-pointer hover:bg-[var(--primary-light)]/30">
                          <input type="checkbox" checked={boundApaas.has(s.id)} onChange={() => toggleSet(setBoundApaas, s.id)} className="rounded" />
                          <span className="text-sm">{s.name}</span>
                        </label>
                      ))
                    )}
                  </div>
                </div>
                <div>
                  <span className="text-xs text-[var(--text-muted)] block mb-1">老系统</span>
                  <div className="flex flex-wrap gap-2">
                    {browserSystems.length === 0 ? (
                      <span className="text-xs text-[var(--text-muted)]">暂无，请在「老系统」中添加</span>
                    ) : (
                      browserSystems.map((s) => (
                        <label key={s.id} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--border)] cursor-pointer hover:bg-[var(--primary-light)]/30">
                          <input type="checkbox" checked={boundBrowser.has(s.id)} onChange={() => toggleSet(setBoundBrowser, s.id)} className="rounded" />
                          <span className="text-sm">{s.name}</span>
                        </label>
                      ))
                    )}
                  </div>
                </div>
                <div>
                  <span className="text-xs text-[var(--text-muted)] block mb-1">MCP 服务</span>
                  <div className="flex flex-wrap gap-2">
                    {mcpServices.length === 0 ? (
                      <span className="text-xs text-[var(--text-muted)]">暂无，请在「MCP 服务」中添加</span>
                    ) : (
                      mcpServices.map((s) => (
                        <label key={s.id} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--border)] cursor-pointer hover:bg-[var(--primary-light)]/30">
                          <input type="checkbox" checked={boundMcp.has(s.id)} onChange={() => toggleSet(setBoundMcp, s.id)} className="rounded" />
                          <span className="text-sm">{s.name}</span>
                        </label>
                      ))
                    )}
                  </div>
                </div>
              </div>
            </section>
          </div>

          {/* 右侧：调试与预览 */}
          <div className="lg:col-span-1">
            <div className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-5 sticky top-6">
              <h3 className="text-sm font-medium text-[var(--text-primary)] mb-2">调试与预览</h3>
              <p className="text-xs text-[var(--text-muted)] mb-4">保存配置后，可在此直接与该智能体对话验证效果。</p>
              <Link
                href={`/chat?agent=${agentId}`}
                className="flex items-center justify-center gap-2 w-full py-3 rounded-lg bg-[var(--primary)] text-white text-sm font-medium hover:bg-[var(--primary-dark)] transition-colors"
              >
                <IconChat className="w-5 h-5" />
                开始对话
              </Link>
              <Link href="/" className="block mt-3 text-center text-sm text-[var(--text-muted)] hover:text-[var(--primary)]">
                返回工作台
              </Link>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
