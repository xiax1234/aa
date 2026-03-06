"use client";
import { useEffect, useState } from "react";
import {
  getMCPCatalog,
  getMCPServices,
  addMCPService,
  updateMCPService,
  deleteMCPService,
  getSystemMetrics,
  testMCPService,
  type MCPServiceTestResult,
  type MCPCatalogItem,
} from "@/lib/api";
import { IconPlug, IconPlus, IconLoader } from "@/components/icons";
import { ConfigBackLink } from "@/components/ConfigBackLink";

const EMPTY_FORM = { id: "", name: "", url: "", description: "", auth_token: "" };

// ============================================================
// 主页面
// ============================================================
export default function MCPPage() {
  const [tab, setTab] = useState<"market" | "connected">("market");
  const [catalog, setCatalog] = useState<MCPCatalogItem[]>([]);
  const [categories, setCategories] = useState<string[]>([]);
  const [services, setServices] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  // 弹窗状态
  const [modalItem, setModalItem] = useState<MCPCatalogItem | null>(null);
  const [fieldValues, setFieldValues] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);

  // 编辑已有服务
  const [editForm, setEditForm] = useState({ ...EMPTY_FORM });
  const [editingId, setEditingId] = useState<string | null>(null);
  const [showEditForm, setShowEditForm] = useState(false);
  const [editSaving, setEditSaving] = useState(false);
  const [testingServiceId, setTestingServiceId] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<Record<string, MCPServiceTestResult>>({});
  const [mcpMetrics, setMcpMetrics] = useState<Record<string, any>>({});

  // 分类筛选
  const [activeCat, setActiveCat] = useState("全部");

  const loadAll = async () => {
    setLoading(true);
    try {
      const [catRes, svcRes] = await Promise.all([getMCPCatalog(), getMCPServices()]);
      setCatalog(catRes.catalog);
      setCategories(catRes.categories);
      setServices(svcRes.services);
      const metrics = await getSystemMetrics().catch(() => ({}));
      setMcpMetrics((metrics as any)?.mcp?.services || {});
    } catch {
      // ignore
    }
    setLoading(false);
  };

  useEffect(() => {
    loadAll();
  }, []);

  // 已接入的服务 ID 集合
  const connectedIds = new Set(services.map((s) => s.id));

  // 按分类筛选（排除自定义占位）
  const filteredCatalog = catalog
    .filter((item) => item.id !== "__custom__")
    .filter((item) => activeCat === "全部" || item.category === activeCat);

  // ---------- 从目录接入 ----------
  const openCatalogModal = (item: MCPCatalogItem) => {
    setModalItem(item);
    const defaults: Record<string, string> = {};
    item.config_fields.forEach((f) => (defaults[f.key] = ""));
    setFieldValues(defaults);
  };

  const closeCatalogModal = () => {
    setModalItem(null);
    setFieldValues({});
  };

  const handleCatalogSubmit = async () => {
    if (!modalItem) return;

    // 校验必填
    for (const f of modalItem.config_fields) {
      if (f.required && !fieldValues[f.key]?.trim()) {
        alert(`请填写「${f.label}」`);
        return;
      }
    }

    // 用模板填充 URL
    let url = modalItem.url_template;
    for (const [k, v] of Object.entries(fieldValues)) {
      url = url.replace(`{${k}}`, encodeURIComponent(v.trim()));
    }

    // 如果有 select 字段（如百度 AI 的服务选择），用选项生成更具体的 ID 和名称
    let serviceId = modalItem.id;
    let serviceName = modalItem.name;
    const selectField = modalItem.config_fields.find((f) => f.type === "select");
    if (selectField && fieldValues[selectField.key]) {
      const selectedOpt = selectField.options?.find((o) => o.value === fieldValues[selectField.key]);
      serviceId = `${modalItem.id}-${fieldValues[selectField.key]}`;
      serviceName = selectedOpt ? `${modalItem.name} · ${selectedOpt.label.split("（")[0]}` : serviceName;
    }

    setSaving(true);
    try {
      await addMCPService({
        id: serviceId,
        name: serviceName,
        url,
        transport: modalItem.transport,
        description: modalItem.description,
      });
      closeCatalogModal();
      await loadAll();
    } catch (err: any) {
      alert(err.message);
    }
    setSaving(false);
  };

  // ---------- 手动添加 ----------
  const openManualAdd = () => {
    setEditForm({ ...EMPTY_FORM });
    setEditingId(null);
    setShowEditForm(true);
  };

  const openEdit = (svc: any) => {
    setEditForm({
      id: svc.id,
      name: svc.name,
      url: svc.url,
      description: svc.description || "",
      auth_token: svc.auth_token || "",
    });
    setEditingId(svc.id);
    setShowEditForm(true);
  };

  const closeEditForm = () => {
    setShowEditForm(false);
    setEditForm({ ...EMPTY_FORM });
    setEditingId(null);
  };

  const handleEditSave = async () => {
    if (!editForm.id || !editForm.name || !editForm.url) {
      alert("请填写服务 ID、名称和 URL");
      return;
    }
    setEditSaving(true);
    try {
      if (editingId) {
        await updateMCPService(editingId, editForm);
      } else {
        await addMCPService(editForm);
      }
      closeEditForm();
      await loadAll();
    } catch (err: any) {
      alert(err.message);
    }
    setEditSaving(false);
  };

  const handleDelete = async (id: string, name: string) => {
    if (!confirm(`确定删除 MCP 服务「${name}」？`)) return;
    try {
      await deleteMCPService(id);
      await loadAll();
    } catch (err: any) {
      alert(err.message);
    }
  };

  const handleTestService = async (serviceId: string) => {
    setTestingServiceId(serviceId);
    try {
      const result = await testMCPService(serviceId);
      setTestResults((prev) => ({ ...prev, [serviceId]: result }));
      if (result.ok) {
        alert(`测试成功：${result.message}（发现 ${result.tools_count} 个工具）`);
      } else {
        alert(`测试失败：${result.message}`);
      }
    } catch (err: any) {
      alert(`测试失败：${err?.message || "未知错误"}`);
    } finally {
      setTestingServiceId(null);
    }
  };

  const handleCopyDiagnostics = async (serviceId: string) => {
    const result = testResults[serviceId];
    if (!result) return;
    const payload = {
      service_id: result.service_id,
      status: result.status,
      stage: result.stage,
      error_code: result.error_code || null,
      message: result.message,
      suggestion: result.suggestion || "",
      trace_id: result.trace_id || "",
      raw: result.raw || {},
      connectivity: result.connectivity || {},
      authentication: result.authentication || {},
      tool_discovery: result.tool_discovery || {},
      sample_call: result.sample_call || {},
    };
    try {
      await navigator.clipboard.writeText(JSON.stringify(payload, null, 2));
      alert("诊断信息已复制");
    } catch {
      alert("复制失败，请手动复制控制台信息");
    }
  };

  // ============================================================
  // Render
  // ============================================================
  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
        <ConfigBackLink />
        {/* Header */}
        <div className="flex items-center justify-between mb-6">
          <div>
            <h1 className="text-xl font-bold text-[var(--text-primary)] flex items-center gap-2">
              <IconPlug className="w-5 h-5 text-[var(--primary)]" /> MCP 服务管理
            </h1>
            <p className="text-sm text-[var(--text-secondary)] mt-1">
              从服务市场一键接入主流平台，或手动配置自定义 MCP 服务
            </p>
          </div>
        </div>

        {/* Tabs */}
        <div className="flex items-center gap-1 mb-6 border-b border-[var(--border)]">
          <button
            onClick={() => setTab("market")}
            className={`px-4 py-2.5 text-sm font-medium border-b-2 transition-colors ${
              tab === "market"
                ? "border-[var(--primary)] text-[var(--primary)]"
                : "border-transparent text-[var(--text-muted)] hover:text-[var(--text-secondary)]"
            }`}
          >
            服务市场
          </button>
          <button
            onClick={() => setTab("connected")}
            className={`px-4 py-2.5 text-sm font-medium border-b-2 transition-colors flex items-center gap-1.5 ${
              tab === "connected"
                ? "border-[var(--primary)] text-[var(--primary)]"
                : "border-transparent text-[var(--text-muted)] hover:text-[var(--text-secondary)]"
            }`}
          >
            已接入服务
            {services.length > 0 && (
              <span className="px-1.5 py-0.5 text-[10px] bg-[var(--primary)] text-white rounded-full min-w-[18px] text-center">
                {services.length}
              </span>
            )}
          </button>
        </div>

        {loading ? (
          <div className="flex justify-center py-20">
            <IconLoader className="w-6 h-6 text-[var(--primary)]" />
          </div>
        ) : tab === "market" ? (
          /* ============ 服务市场 ============ */
          <div>
            {/* 分类筛选 */}
            <div className="flex items-center gap-2 mb-5 flex-wrap">
              {categories.map((cat) => (
                <button
                  key={cat}
                  onClick={() => setActiveCat(cat)}
                  className={`px-3 py-1.5 text-xs rounded-full border transition-colors ${
                    activeCat === cat
                      ? "bg-[var(--primary)] text-white border-[var(--primary)]"
                      : "bg-white dark:bg-gray-800 text-[var(--text-secondary)] border-[var(--border)] hover:border-[var(--primary)] hover:text-[var(--primary)]"
                  }`}
                >
                  {cat}
                </button>
              ))}
            </div>

            {/* 目录卡片网格 */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {filteredCatalog.map((item) => {
                const isConnected = connectedIds.has(item.id);
                return (
                  <div
                    key={item.id}
                    className={`relative bg-white dark:bg-gray-800 rounded-xl border p-5 transition-all hover:shadow-md ${
                      isConnected ? "border-green-200 dark:border-green-800 bg-green-50/30 dark:bg-green-900/20" : "border-[var(--border)]"
                    }`}
                  >
                    {/* 已接入标记 */}
                    {isConnected && (
                      <div className="absolute top-3 right-3 px-2 py-0.5 text-[10px] bg-green-100 text-green-600 rounded-full font-medium">
                        已接入
                      </div>
                    )}

                    {/* Logo + 信息 */}
                    <div className="flex items-start gap-3 mb-3">
                      <div
                        className="w-10 h-10 rounded-lg flex items-center justify-center flex-shrink-0 text-white text-xs font-bold"
                        style={{ backgroundColor: item.logo_color }}
                      >
                        {item.logo_text.slice(0, 2)}
                      </div>
                      <div className="flex-1 min-w-0">
                        <div className="font-medium text-sm text-[var(--text-primary)]">{item.name}</div>
                        <div className="text-[11px] text-[var(--text-muted)]">{item.provider}</div>
                      </div>
                    </div>

                    {/* 描述 */}
                    <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4 line-clamp-2">
                      {item.description}
                    </p>

                    {/* 底部操作 */}
                    <div className="flex items-center justify-between">
                      <span className="text-[10px] px-2 py-0.5 bg-gray-100 dark:bg-gray-700 text-[var(--text-muted)] rounded-full">
                        {item.category}
                      </span>
                      {isConnected ? (
                        <span className="text-xs text-green-600 font-medium flex items-center gap-1">
                          <svg className="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
                            <path d="M20 6L9 17l-5-5" strokeLinecap="round" strokeLinejoin="round" />
                          </svg>
                          运行中
                        </span>
                      ) : (
                        <button
                          onClick={() => openCatalogModal(item)}
                          className="px-3 py-1.5 text-xs bg-[var(--primary)] text-white rounded-lg hover:bg-[var(--primary-dark)] transition-colors"
                        >
                          接入
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}

              {/* 自定义服务卡片 */}
              <div
                onClick={() => {
                  setTab("connected");
                  setTimeout(openManualAdd, 100);
                }}
                className="bg-white dark:bg-gray-800 rounded-xl border border-dashed border-[var(--border)] p-5 flex flex-col items-center justify-center gap-2 cursor-pointer hover:border-[var(--primary)] hover:bg-[var(--primary-light)]/30 transition-all min-h-[170px]"
              >
                <div className="w-10 h-10 rounded-lg bg-gray-100 dark:bg-gray-700 flex items-center justify-center">
                  <IconPlus className="w-5 h-5 text-[var(--text-muted)]" />
                </div>
                <span className="text-sm text-[var(--text-muted)]">自定义接入</span>
                <span className="text-[11px] text-[var(--text-muted)]">手动配置 MCP 服务</span>
              </div>
            </div>
          </div>
        ) : (
          /* ============ 已接入服务 ============ */
          <div>
            {/* 顶部操作栏 */}
            <div className="flex items-center justify-between mb-4">
              <p className="text-sm text-[var(--text-secondary)]">
                已接入 {services.length} 个 MCP 服务
              </p>
              <button
                onClick={openManualAdd}
                className="flex items-center gap-1.5 px-4 py-2 bg-[var(--primary)] text-white text-sm rounded-lg hover:bg-[var(--primary-dark)] transition-colors"
              >
                <IconPlus className="w-4 h-4" /> 手动添加
              </button>
            </div>

            {/* 手动添加/编辑表单 */}
            {showEditForm && (
              <div className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-6 mb-4 animate-fade-in">
                <h3 className="font-medium text-sm mb-4">
                  {editingId ? `编辑服务: ${editingId}` : "手动添加 MCP 服务"}
                </h3>
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs text-[var(--text-muted)] mb-1">服务 ID *</label>
                    <input
                      placeholder="如 amap-maps"
                      value={editForm.id}
                      onChange={(e) => setEditForm({ ...editForm, id: e.target.value })}
                      disabled={!!editingId}
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)] disabled:bg-gray-50 dark:disabled:bg-gray-700 disabled:text-[var(--text-muted)]"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-[var(--text-muted)] mb-1">服务名称 *</label>
                    <input
                      placeholder="如 高德地图"
                      value={editForm.name}
                      onChange={(e) => setEditForm({ ...editForm, name: e.target.value })}
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]"
                    />
                  </div>
                  <div className="col-span-2">
                    <label className="block text-xs text-[var(--text-muted)] mb-1">服务 URL *</label>
                    <input
                      placeholder="如 https://mcp.amap.com/sse?key=xxx"
                      value={editForm.url}
                      onChange={(e) => setEditForm({ ...editForm, url: e.target.value })}
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-[var(--text-muted)] mb-1">描述</label>
                    <input
                      placeholder="服务功能说明"
                      value={editForm.description}
                      onChange={(e) => setEditForm({ ...editForm, description: e.target.value })}
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-[var(--text-muted)] mb-1">Auth Token</label>
                    <input
                      placeholder="可选"
                      type="password"
                      value={editForm.auth_token}
                      onChange={(e) => setEditForm({ ...editForm, auth_token: e.target.value })}
                      className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]"
                    />
                  </div>
                </div>
                <div className="flex justify-end gap-2 mt-5">
                  <button
                    onClick={closeEditForm}
                    className="px-4 py-2 text-sm text-[var(--text-secondary)] hover:bg-gray-50 dark:hover:bg-gray-700 rounded-lg transition-colors"
                  >
                    取消
                  </button>
                  <button
                    onClick={handleEditSave}
                    disabled={editSaving}
                    className="px-5 py-2 bg-[var(--primary)] text-white text-sm rounded-lg hover:bg-[var(--primary-dark)] disabled:opacity-50 transition-colors"
                  >
                    {editSaving ? "保存中..." : editingId ? "保存修改" : "确认添加"}
                  </button>
                </div>
              </div>
            )}

            {/* 服务列表 */}
            {services.length === 0 ? (
              <div className="text-center py-16">
                <div className="text-4xl mb-3">🔌</div>
                <p className="text-[var(--text-muted)] text-sm mb-4">
                  尚未接入任何 MCP 服务
                </p>
                <button
                  onClick={() => setTab("market")}
                  className="px-4 py-2 text-sm text-[var(--primary)] border border-[var(--primary)]/30 rounded-lg hover:bg-[var(--primary-light)] transition-colors"
                >
                  前往服务市场
                </button>
              </div>
            ) : (
              <div className="space-y-3">
                {services.map((svc) => {
                  // 尝试匹配目录项以获取 logo
                  const catalogMatch = catalog.find((c) => c.id === svc.id);
                  return (
                    <div
                      key={svc.id}
                      className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-5 hover:shadow-sm transition-shadow"
                    >
                      <div className="flex items-start gap-4">
                        {catalogMatch ? (
                          <div
                            className="w-10 h-10 rounded-lg flex items-center justify-center flex-shrink-0 text-white text-xs font-bold"
                            style={{ backgroundColor: catalogMatch.logo_color }}
                          >
                            {catalogMatch.logo_text.slice(0, 2)}
                          </div>
                        ) : (
                          <div className="w-10 h-10 rounded-lg bg-cyan-50 dark:bg-cyan-900/30 flex items-center justify-center flex-shrink-0">
                            <IconPlug className="w-5 h-5 text-cyan-500" />
                          </div>
                        )}
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="font-medium text-sm">{svc.name}</span>
                            <span className="px-1.5 py-0.5 text-[10px] bg-gray-100 dark:bg-gray-700 text-[var(--text-muted)] rounded">
                              {svc.id}
                            </span>
                            <span
                              className={`px-2 py-0.5 text-[10px] rounded-full ${
                                svc.enabled !== false
                                  ? "bg-green-50 text-green-600"
                                  : "bg-gray-100 text-[var(--text-muted)]"
                              }`}
                            >
                              {svc.enabled !== false ? "启用" : "禁用"}
                            </span>
                          </div>
                          <div className="text-xs text-[var(--text-muted)] truncate mt-1">{svc.url}</div>
                          {svc.description && (
                            <div className="text-xs text-[var(--text-secondary)] mt-1">{svc.description}</div>
                          )}
                          {testResults[svc.id] && (
                            <div className="mt-2">
                              <div className={`text-xs ${testResults[svc.id].ok ? "text-green-600" : "text-red-500"}`}>
                                最近测试：{testResults[svc.id].message}
                              </div>
                              <div className={`mt-2 rounded-lg border px-3 py-2 text-xs ${
                                testResults[svc.id].ok
                                  ? "border-green-200 bg-green-50/60 text-green-700"
                                  : "border-red-200 bg-red-50/60 text-red-700"
                              }`}>
                                <div>阶段：{testResults[svc.id].stage}</div>
                                {testResults[svc.id].error_code && <div>错误码：{testResults[svc.id].error_code}</div>}
                                {testResults[svc.id].suggestion && <div>建议：{testResults[svc.id].suggestion}</div>}
                                <button
                                  onClick={() => handleCopyDiagnostics(svc.id)}
                                  className="mt-2 px-2 py-1 text-[11px] rounded border border-[var(--border)] hover:bg-white/70 transition-colors"
                                >
                                  复制调试信息
                                </button>
                              </div>
                            </div>
                          )}
                          {mcpMetrics[svc.id] && (
                            <div className="mt-2 text-xs text-[var(--text-muted)]">
                              24h 成功率：{Math.round(((mcpMetrics[svc.id].success_rate || 0) as number) * 100)}%
                              · 平均时延：{mcpMetrics[svc.id].avg_latency_ms || 0}ms
                              {mcpMetrics[svc.id].last_error?.trace_id ? (
                                <span> · 最近错误 trace: {mcpMetrics[svc.id].last_error.trace_id}</span>
                              ) : null}
                            </div>
                          )}
                        </div>
                        <div className="flex items-center gap-1.5 flex-shrink-0">
                          <button
                            onClick={() => handleTestService(svc.id)}
                            disabled={testingServiceId === svc.id}
                            className="px-3 py-1.5 text-xs text-green-600 border border-green-200 rounded-lg hover:bg-green-50 disabled:opacity-50 transition-colors"
                          >
                            {testingServiceId === svc.id ? "测试中..." : "测试"}
                          </button>
                          <button
                            onClick={() => openEdit(svc)}
                            className="px-3 py-1.5 text-xs text-[var(--primary)] border border-[var(--primary)]/30 rounded-lg hover:bg-[var(--primary-light)] transition-colors"
                          >
                            编辑
                          </button>
                          <button
                            onClick={() => handleDelete(svc.id, svc.name)}
                            className="px-3 py-1.5 text-xs text-red-500 border border-red-200 rounded-lg hover:bg-red-50 transition-colors"
                          >
                            删除
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>

      {/* ============ 接入弹窗（从目录接入） ============ */}
      {modalItem && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40" onClick={closeCatalogModal}>
          <div
            className="bg-white dark:bg-gray-800 rounded-2xl shadow-xl w-full max-w-lg mx-4 overflow-hidden animate-fade-in"
            onClick={(e) => e.stopPropagation()}
          >
            {/* 弹窗头部 */}
            <div className="px-6 pt-6 pb-4 border-b border-[var(--border)]">
              <div className="flex items-center gap-3">
                <div
                  className="w-11 h-11 rounded-lg flex items-center justify-center text-white text-sm font-bold"
                  style={{ backgroundColor: modalItem.logo_color }}
                >
                  {modalItem.logo_text.slice(0, 2)}
                </div>
                <div>
                  <h3 className="font-semibold text-base text-[var(--text-primary)]">
                    接入 {modalItem.name}
                  </h3>
                  <p className="text-xs text-[var(--text-muted)]">{modalItem.provider} · {modalItem.category}</p>
                </div>
              </div>
              <p className="text-sm text-[var(--text-secondary)] mt-3">{modalItem.description}</p>
            </div>

            {/* 配置表单 */}
            <div className="px-6 py-5 space-y-4">
              {modalItem.config_fields.map((field) => (
                <div key={field.key}>
                  <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1.5">
                    {field.label} {field.required && <span className="text-red-400">*</span>}
                  </label>
                  {field.type === "select" && field.options ? (
                    <select
                      value={fieldValues[field.key] || ""}
                      onChange={(e) => setFieldValues({ ...fieldValues, [field.key]: e.target.value })}
                      className="w-full px-3 py-2.5 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)] focus:ring-1 focus:ring-[var(--primary)]/20 bg-white"
                    >
                      <option value="">{field.placeholder || "请选择"}</option>
                      {field.options.map((opt) => (
                        <option key={opt.value} value={opt.value}>{opt.label}</option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type={field.type === "password" ? "password" : "text"}
                      placeholder={field.placeholder}
                      value={fieldValues[field.key] || ""}
                      onChange={(e) => setFieldValues({ ...fieldValues, [field.key]: e.target.value })}
                      className="w-full px-3 py-2.5 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)] focus:ring-1 focus:ring-[var(--primary)]/20"
                    />
                  )}
                </div>
              ))}

              {/* 帮助链接 */}
              <div className="flex items-center gap-4 pt-1">
                {modalItem.apply_url && (
                  <a
                    href={modalItem.apply_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-xs text-[var(--primary)] hover:underline flex items-center gap-1"
                  >
                    <svg className="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M18 13v6a2 2 0 01-2 2H5a2 2 0 01-2-2V8a2 2 0 012-2h6" strokeLinecap="round" strokeLinejoin="round" />
                      <polyline points="15 3 21 3 21 9" strokeLinecap="round" strokeLinejoin="round" />
                      <line x1="10" y1="14" x2="21" y2="3" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                    申请密钥
                  </a>
                )}
                {modalItem.docs_url && (
                  <a
                    href={modalItem.docs_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-xs text-[var(--text-muted)] hover:text-[var(--primary)] hover:underline flex items-center gap-1"
                  >
                    <svg className="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M4 19.5A2.5 2.5 0 016.5 17H20" strokeLinecap="round" strokeLinejoin="round" />
                      <path d="M6.5 2H20v20H6.5A2.5 2.5 0 014 19.5v-15A2.5 2.5 0 016.5 2z" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                    接入文档
                  </a>
                )}
              </div>
            </div>

            {/* 弹窗底部 */}
            <div className="px-6 py-4 bg-gray-50 dark:bg-gray-900 flex justify-end gap-2">
              <button
                onClick={closeCatalogModal}
                className="px-4 py-2 text-sm text-[var(--text-secondary)] hover:bg-gray-200 dark:hover:bg-gray-700 rounded-lg transition-colors"
              >
                取消
              </button>
              <button
                onClick={handleCatalogSubmit}
                disabled={saving}
                className="px-6 py-2 bg-[var(--primary)] text-white text-sm rounded-lg hover:bg-[var(--primary-dark)] disabled:opacity-50 transition-colors"
              >
                {saving ? "接入中..." : "确认接入"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
