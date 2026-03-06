"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { getDataSources, addDataSource, testDataSource, deleteDataSource, getDataSourceTables, updateDataSourceTables, importExcelDatasource, getDataSourceSchema, type DataSourceSchemaTable } from "@/lib/api";
import { IconDatabase, IconPlus, IconLoader, IconFileSpreadsheet } from "@/components/icons";
import { SkeletonTable } from "@/components/Skeleton";
import { ConfigBackLink } from "@/components/ConfigBackLink";
import EmptyState from "@/components/EmptyState";

const EMPTY_FORM = { id: "", name: "", type: "mysql", connection_url: "", description: "" };
type DataSourceItem = {
  id: string;
  name: string;
  type: string;
  connection_url: string;
  description?: string;
  included_tables?: string[];
};

export default function DataSourcesPage() {
  const searchParams = useSearchParams();
  const focus = (searchParams.get("focus") || "").trim();
  const excelRef = useRef<HTMLDivElement | null>(null);
  const excelInputRef = useRef<HTMLInputElement | null>(null);

  const [datasources, setDatasources] = useState<DataSourceItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [testing, setTesting] = useState<string | null>(null);
  const [formMode, setFormMode] = useState<"hidden" | "add" | "edit">("hidden");
  const [form, setForm] = useState({ ...EMPTY_FORM });
  const [editingId, setEditingId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [excelImporting, setExcelImporting] = useState(false);
  const [excelJobs, setExcelJobs] = useState<Array<{ file: string; status: "pending" | "done" | "error"; message?: string; datasource_id?: string }>>([]);
  const [excelTargetMysql, setExcelTargetMysql] = useState<string>("");

  // 表配置状态
  const [tableConfigId, setTableConfigId] = useState<string | null>(null);
  const [allTables, setAllTables] = useState<{ name: string; comment: string; columns: number }[]>([]);
  const [selectedTables, setSelectedTables] = useState<Set<string>>(new Set());
  const [tablesLoading, setTablesLoading] = useState(false);
  const [tablesSaving, setTablesSaving] = useState(false);
  const [tableSearch, setTableSearch] = useState("");
  const [schemaViewerDsId, setSchemaViewerDsId] = useState<string | null>(null);
  const [schemaLoading, setSchemaLoading] = useState(false);
  const [schemaSearch, setSchemaSearch] = useState("");
  const [schemaTables, setSchemaTables] = useState<DataSourceSchemaTable[]>([]);
  const [schemaSelectedTable, setSchemaSelectedTable] = useState<string>("");

  const load = () => {
    getDataSources().then((d) => setDatasources(d.datasources)).catch(() => {}).finally(() => setLoading(false));
  };
  useEffect(load, []);

  useEffect(() => {
    if (focus !== "excel") return;
    // 等页面渲染后滚动到 Excel 导入区域
    const t = setTimeout(() => {
      excelRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 50);
    return () => clearTimeout(t);
  }, [focus]);

  const openAdd = () => { setForm({ ...EMPTY_FORM }); setEditingId(null); setFormMode("add"); };
  const openEdit = (ds: DataSourceItem) => {
    setForm({ id: ds.id, name: ds.name, type: ds.type, connection_url: ds.connection_url, description: ds.description || "" });
    setEditingId(ds.id);
    setFormMode("edit");
  };
  const closeForm = () => { setFormMode("hidden"); setForm({ ...EMPTY_FORM }); setEditingId(null); };

  const handleSave = async () => {
    if (!form.id || !form.name || !form.connection_url) { alert("请填写 ID、名称和连接字符串"); return; }
    setSaving(true);
    try {
      if (formMode === "edit" && editingId) await deleteDataSource(editingId);
      await addDataSource(form);
      closeForm();
      load();
    } catch (err: unknown) { alert(err instanceof Error ? err.message : "保存失败"); }
    setSaving(false);
  };

  const handleTest = async (id: string) => {
    setTesting(id);
    try {
      const res = await testDataSource(id);
      alert(res.connected ? "连接成功" : "连接失败");
    } catch { alert("测试失败"); }
    setTesting(null);
  };

  const handleDelete = async (id: string, name: string) => {
    if (!confirm(`确定删除数据源「${name}」？`)) return;
    await deleteDataSource(id);
    load();
  };

  const triggerExcelPick = () => excelInputRef.current?.click();

  const mysqlTargets = useMemo(() => {
    // 目标：选择一个“基础 MySQL 数据源”作为落库位置，避免选择 excel_ 这种派生数据源。
    return (datasources || []).filter((ds) => String(ds?.type || "") === "mysql" && !String(ds?.id || "").startsWith("excel_"));
  }, [datasources]);

  useEffect(() => {
    if (excelTargetMysql) return;
    if (mysqlTargets.length === 1) setExcelTargetMysql(mysqlTargets[0].id);
  }, [excelTargetMysql, mysqlTargets]);

  const handleExcelPicked = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    if (!excelTargetMysql) {
      alert("请先选择一个 MySQL 数据源作为 Excel 落库位置（需要具备建表/写入权限）");
      return;
    }
    const list = Array.from(files);
    setExcelJobs(list.map((f) => ({ file: f.name, status: "pending" as const })));
    setExcelImporting(true);
    try {
      for (let i = 0; i < list.length; i += 1) {
        const f = list[i];
        try {
          const res = await importExcelDatasource(f, { target_datasource_id: excelTargetMysql });
          setExcelJobs((prev) => prev.map((j) => j.file === f.name ? { ...j, status: "done", message: res.message, datasource_id: res.datasource_id } : j));
        } catch (e: unknown) {
          const message = e instanceof Error ? e.message : "导入失败";
          setExcelJobs((prev) => prev.map((j) => j.file === f.name ? { ...j, status: "error", message } : j));
        }
      }
      load();
    } finally {
      setExcelImporting(false);
      if (excelInputRef.current) excelInputRef.current.value = "";
    }
  };

  // === 表配置 ===
  const openTableConfig = async (dsId: string) => {
    setTableConfigId(dsId);
    setTablesLoading(true);
    setTableSearch("");
    try {
      const data = await getDataSourceTables(dsId);
      setAllTables(data.tables);
      setSelectedTables(new Set(data.included_tables.length > 0 ? data.included_tables : data.tables.map(t => t.name)));
    } catch (err: unknown) {
      alert(`获取表列表失败：${err instanceof Error ? err.message : "未知错误"}`);
      setTableConfigId(null);
    }
    setTablesLoading(false);
  };

  const toggleTable = (name: string) => {
    setSelectedTables(prev => {
      const next = new Set(prev);
      if (next.has(name)) next.delete(name); else next.add(name);
      return next;
    });
  };

  const selectAll = () => setSelectedTables(new Set(allTables.map(t => t.name)));
  const selectNone = () => setSelectedTables(new Set());

  const saveTableConfig = async () => {
    if (!tableConfigId) return;
    setTablesSaving(true);
    try {
      // 全选 = 传空列表（代表不过滤）
      const tables = selectedTables.size === allTables.length ? [] : Array.from(selectedTables);
      await updateDataSourceTables(tableConfigId, tables);
      setTableConfigId(null);
      load();
    } catch (err: unknown) { alert(err instanceof Error ? err.message : "保存失败"); }
    setTablesSaving(false);
  };

  const filteredTables = allTables.filter(t =>
    !tableSearch || t.name.toLowerCase().includes(tableSearch.toLowerCase()) || (t.comment || "").includes(tableSearch)
  );

  const openSchemaViewer = async (dsId: string) => {
    setSchemaViewerDsId(dsId);
    setSchemaLoading(true);
    setSchemaSearch("");
    setSchemaSelectedTable("");
    setSchemaTables([]);
    try {
      const res = await getDataSourceSchema(dsId);
      const tables = res.tables || [];
      setSchemaTables(tables);
      if (tables.length > 0) {
        setSchemaSelectedTable(tables[0].name);
      }
    } catch (err: unknown) {
      alert(`加载 Schema 失败：${err instanceof Error ? err.message : "未知错误"}`);
      setSchemaViewerDsId(null);
    } finally {
      setSchemaLoading(false);
    }
  };

  const filteredSchemaTables = useMemo(() => {
    return (schemaTables || []).filter((t) => {
      if (!schemaSearch.trim()) return true;
      const q = schemaSearch.trim().toLowerCase();
      return (
        (t.name || "").toLowerCase().includes(q)
        || (t.display_name || "").toLowerCase().includes(q)
        || (t.comment || "").toLowerCase().includes(q)
      );
    });
  }, [schemaTables, schemaSearch]);

  const activeSchemaTable = useMemo(
    () => schemaTables.find((t) => t.name === schemaSelectedTable) || filteredSchemaTables[0] || null,
    [schemaTables, schemaSelectedTable, filteredSchemaTables],
  );

  const copySchemaText = async (table: DataSourceSchemaTable | null) => {
    if (!table) return;
    const lines = [
      `表名: ${table.name}`,
      table.display_name ? `显示名: ${table.display_name}` : "",
      table.comment ? `注释: ${table.comment}` : "",
      "字段:",
      ...(table.columns || []).map((c) => {
        const pk = (table.primary_keys || []).includes(c.name) ? " PK" : "";
        const nullable = c.nullable ? "NULL" : "NOT NULL";
        return `- ${c.name} ${c.type} ${nullable}${pk}${c.comment ? ` -- ${c.comment}` : ""}`;
      }),
    ].filter(Boolean);
    try {
      await navigator.clipboard.writeText(lines.join("\n"));
      alert("已复制表 Schema");
    } catch {
      alert("复制失败");
    }
  };

  const excelImportedCount = useMemo(() => {
    return (datasources || []).filter((ds) =>
      String(ds?.id || "").startsWith("excel_") || String(ds?.description || "").startsWith("Excel 导入:")
    ).length;
  }, [datasources]);

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
        <ConfigBackLink />
        {/* Header */}
        <div className="flex items-center justify-between mb-6">
          <div>
            <h1 className="text-xl font-bold text-[var(--text-primary)] flex items-center gap-2">
              <IconDatabase className="w-5 h-5 text-[var(--primary)]" /> 数据源管理
            </h1>
            <p className="text-sm text-[var(--text-secondary)] mt-1">管理数据库连接，配置接入的表</p>
          </div>
          <div className="flex items-center gap-2">
            <button onClick={triggerExcelPick} className="flex items-center gap-1.5 px-4 py-2 border border-[var(--border)] text-sm rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors">
              <IconFileSpreadsheet className="w-4 h-4 text-[var(--primary)]" /> 导入 Excel
            </button>
            <button onClick={openAdd} className="flex items-center gap-1.5 px-4 py-2 bg-[var(--primary)] text-white text-sm rounded-lg hover:bg-[var(--primary-dark)] transition-colors">
              <IconPlus className="w-4 h-4" /> 添加数据源
            </button>
          </div>
        </div>

        {/* Excel Import */}
        <div ref={excelRef} className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-6 mb-6">
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0">
              <h2 className="text-sm font-semibold text-[var(--text-primary)] flex items-center gap-2">
                <IconFileSpreadsheet className="w-5 h-5 text-[var(--primary)]" />
                导入 Excel（精准查询）
                <span className="text-xs text-[var(--text-muted)] font-normal">已导入 {excelImportedCount} 个</span>
              </h2>
              <p className="text-xs text-[var(--text-muted)] mt-1">
                上传一个或多个 `.xlsx/.xlsm`，系统会写入你选择的 MySQL 数据源（每个 Sheet 一张表），并自动生成一个“仅包含这些表”的数据源，供智能体绑定后做精准查询和分析。
              </p>
              <div className="mt-3 flex items-center gap-2 flex-wrap">
                <label className="text-xs text-[var(--text-muted)]">落库到 MySQL 数据源</label>
                <select
                  value={excelTargetMysql}
                  onChange={(e) => setExcelTargetMysql(e.target.value)}
                  className="px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-[var(--bg)] min-w-[220px]"
                >
                  <option value="">请选择…</option>
                  {mysqlTargets.map((ds) => (
                    <option key={ds.id} value={ds.id}>{ds.name}（{ds.id}）</option>
                  ))}
                </select>
                {mysqlTargets.length === 0 && (
                  <span className="text-xs text-red-500">
                    当前没有可用的 MySQL 数据源。请先在下方“添加数据源”里新增一个 MySQL（需具备建表/写入权限）。
                  </span>
                )}
              </div>
            </div>
            <button
              onClick={triggerExcelPick}
              disabled={excelImporting || !excelTargetMysql}
              className="flex items-center gap-1.5 px-4 py-2 bg-[var(--primary)] text-white text-sm rounded-lg hover:bg-[var(--primary-dark)] disabled:opacity-50 transition-colors"
            >
              {excelImporting ? <IconLoader className="w-4 h-4" /> : <IconPlus className="w-4 h-4" />}
              {excelImporting ? "导入中…" : "选择 Excel"}
            </button>
            <input
              ref={excelInputRef}
              type="file"
              accept=".xlsx,.xlsm"
              multiple
              className="hidden"
              onChange={(e) => handleExcelPicked(e.target.files)}
            />
          </div>

          {excelJobs.length > 0 && (
            <div className="mt-4 space-y-2">
              {excelJobs.map((j) => (
                <div key={j.file} className="flex items-center justify-between gap-3 px-3 py-2 rounded-lg border border-[var(--border)] bg-[var(--bg)]">
                  <div className="min-w-0">
                    <div className="text-sm text-[var(--text-primary)] truncate">{j.file}</div>
                    {j.message && <div className="text-xs text-[var(--text-muted)] truncate">{j.message}</div>}
                  </div>
                  <div className="flex-shrink-0 text-xs">
                    {j.status === "pending" && <span className="text-[var(--text-muted)]">排队</span>}
                    {j.status === "done" && <span className="text-green-600">完成{j.datasource_id ? ` · ${j.datasource_id}` : ""}</span>}
                    {j.status === "error" && <span className="text-red-500">失败</span>}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Add/Edit Form */}
        {formMode !== "hidden" && (
          <div className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-6 mb-6 animate-fade-in">
            <h3 className="font-medium text-sm mb-4">{formMode === "edit" ? `编辑: ${editingId}` : "添加新数据源"}</h3>
            <div className="grid grid-cols-2 gap-4">
              <div><label className="block text-xs text-[var(--text-muted)] mb-1">数据源 ID *</label>
                <input value={form.id} onChange={(e) => setForm({ ...form, id: e.target.value })} disabled={formMode === "edit"} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)] disabled:bg-gray-50 dark:disabled:bg-gray-700" /></div>
              <div><label className="block text-xs text-[var(--text-muted)] mb-1">名称 *</label>
                <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]" /></div>
              <div><label className="block text-xs text-[var(--text-muted)] mb-1">类型</label>
                <select value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]">
                  <option value="mysql">MySQL</option><option value="postgresql">PostgreSQL</option><option value="oracle">Oracle</option><option value="sqlserver">SQL Server</option><option value="sqlite">SQLite</option>
                </select></div>
              <div><label className="block text-xs text-[var(--text-muted)] mb-1">描述</label>
                <input value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)]" /></div>
              <div className="col-span-2"><label className="block text-xs text-[var(--text-muted)] mb-1">连接字符串 *</label>
                <input value={form.connection_url} onChange={(e) => setForm({ ...form, connection_url: e.target.value })} placeholder="mysql+pymysql://user:pass@host:port/db" className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)] font-mono text-xs" /></div>
            </div>
            <div className="flex justify-end gap-2 mt-5">
              <button onClick={closeForm} className="px-4 py-2 text-sm text-[var(--text-secondary)] hover:bg-gray-50 dark:hover:bg-gray-700 rounded-lg">取消</button>
              <button onClick={handleSave} disabled={saving} className="px-5 py-2 bg-[var(--primary)] text-white text-sm rounded-lg hover:bg-[var(--primary-dark)] disabled:opacity-50">{saving ? "保存中..." : formMode === "edit" ? "保存修改" : "确认添加"}</button>
            </div>
          </div>
        )}

        {/* Table Configuration Panel */}
        {tableConfigId && (
          <div className="bg-white dark:bg-gray-800 rounded-xl border-2 border-[var(--primary)]/30 p-6 mb-6 animate-fade-in">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h3 className="font-medium text-sm">配置接入的表</h3>
                <p className="text-xs text-[var(--text-muted)] mt-0.5">
                  数据源: {datasources.find(d => d.id === tableConfigId)?.name} · 
                  已选 {selectedTables.size}/{allTables.length} 张表
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button onClick={selectAll} className="text-xs text-[var(--primary)] hover:underline">全选</button>
                <span className="text-xs text-[var(--text-muted)]">|</span>
                <button onClick={selectNone} className="text-xs text-[var(--text-muted)] hover:underline">全不选</button>
              </div>
            </div>

            {/* Search */}
            <input
              value={tableSearch}
              onChange={(e) => setTableSearch(e.target.value)}
              placeholder="搜索表名..."
              className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)] mb-3"
            />

            {tablesLoading ? (
              <div className="flex justify-center py-8"><IconLoader className="w-5 h-5 text-[var(--primary)]" /></div>
            ) : (
              <div className="max-h-80 overflow-y-auto border border-[var(--border)] rounded-lg">
                {filteredTables.map((t) => (
                  <label
                    key={t.name}
                    className={`flex items-center gap-3 px-4 py-2.5 border-b border-gray-50 dark:border-gray-700 cursor-pointer hover:bg-gray-50/50 dark:hover:bg-gray-700/50 transition-colors ${
                      selectedTables.has(t.name) ? "" : "opacity-50"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={selectedTables.has(t.name)}
                      onChange={() => toggleTable(t.name)}
                      className="w-4 h-4 rounded border-gray-300 text-[var(--primary)] focus:ring-[var(--primary)]"
                    />
                    <div className="flex-1 min-w-0">
                      <span className="text-sm font-mono">{t.name}</span>
                      {t.comment && <span className="text-xs text-[var(--text-muted)] ml-2">{t.comment}</span>}
                    </div>
                    <span className="text-[10px] text-[var(--text-muted)]">{t.columns} 列</span>
                  </label>
                ))}
                {filteredTables.length === 0 && (
                  <div className="text-center py-6 text-xs text-[var(--text-muted)]">无匹配的表</div>
                )}
              </div>
            )}

            <div className="flex justify-between items-center mt-4">
              <p className="text-[10px] text-[var(--text-muted)]">
                {selectedTables.size === allTables.length ? "全部表接入（Agent 可查询所有表）" : `仅接入 ${selectedTables.size} 张表，其余表 Agent 不可见`}
              </p>
              <div className="flex gap-2">
                <button onClick={() => setTableConfigId(null)} className="px-4 py-2 text-sm text-[var(--text-secondary)] hover:bg-gray-50 dark:hover:bg-gray-700 rounded-lg">取消</button>
                <button onClick={saveTableConfig} disabled={tablesSaving} className="px-5 py-2 bg-[var(--primary)] text-white text-sm rounded-lg hover:bg-[var(--primary-dark)] disabled:opacity-50">
                  {tablesSaving ? "保存中..." : "保存配置"}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Schema Browser Panel */}
        {schemaViewerDsId && (
          <div className="bg-white dark:bg-gray-800 rounded-xl border-2 border-[var(--primary)]/30 p-6 mb-6 animate-fade-in">
            <div className="flex items-center justify-between mb-3 gap-3">
              <div>
                <h3 className="font-medium text-sm">Schema 浏览</h3>
                <p className="text-xs text-[var(--text-muted)] mt-0.5">
                  数据源: {datasources.find((d) => d.id === schemaViewerDsId)?.name || schemaViewerDsId}
                </p>
              </div>
              <button onClick={() => setSchemaViewerDsId(null)} className="px-3 py-1.5 text-xs text-[var(--text-secondary)] border border-[var(--border)] rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700">关闭</button>
            </div>
            {schemaLoading ? (
              <div className="flex justify-center py-10"><IconLoader className="w-5 h-5 text-[var(--primary)] animate-spin" /></div>
            ) : (
              <div className="grid grid-cols-1 lg:grid-cols-[320px_minmax(0,1fr)] gap-3">
                <div className="rounded-lg border border-[var(--border)] p-2">
                  <input
                    value={schemaSearch}
                    onChange={(e) => setSchemaSearch(e.target.value)}
                    placeholder="搜索表名/显示名..."
                    className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm outline-none focus:border-[var(--primary)] mb-2"
                  />
                  <div className="max-h-[420px] overflow-y-auto space-y-1">
                    {filteredSchemaTables.map((t) => (
                      <button
                        key={t.name}
                        onClick={() => setSchemaSelectedTable(t.name)}
                        className={`w-full text-left px-3 py-2 rounded-md border ${
                          activeSchemaTable?.name === t.name
                            ? "border-[var(--primary)] bg-[var(--primary-light)]"
                            : "border-transparent hover:border-[var(--border)] hover:bg-gray-50 dark:hover:bg-gray-700/50"
                        }`}
                      >
                        <div className="text-sm font-medium text-[var(--text-primary)] truncate">{t.name}</div>
                        <div className="text-xs text-[var(--text-muted)] truncate">
                          {t.display_name || t.comment || "无注释"} · {(t.columns || []).length} 列
                        </div>
                      </button>
                    ))}
                    {filteredSchemaTables.length === 0 && (
                      <div className="text-xs text-[var(--text-muted)] text-center py-6">无匹配表</div>
                    )}
                  </div>
                </div>
                <div className="rounded-lg border border-[var(--border)] p-3">
                  {!activeSchemaTable ? (
                    <div className="text-sm text-[var(--text-muted)] py-10 text-center">请选择表查看字段详情</div>
                  ) : (
                    <>
                      <div className="flex items-center justify-between gap-2 mb-2">
                        <div className="min-w-0">
                          <div className="text-sm font-semibold text-[var(--text-primary)] truncate">{activeSchemaTable.name}</div>
                          <div className="text-xs text-[var(--text-muted)] truncate">{activeSchemaTable.display_name || activeSchemaTable.business_comment || activeSchemaTable.comment || "无业务注释"}</div>
                        </div>
                        <button
                          onClick={() => void copySchemaText(activeSchemaTable)}
                          className="px-2.5 py-1.5 text-xs border border-[var(--border)] rounded-md hover:bg-gray-50 dark:hover:bg-gray-700"
                        >
                          复制 Schema
                        </button>
                      </div>
                      <div className="max-h-[420px] overflow-y-auto border border-[var(--border)] rounded-lg">
                        {(activeSchemaTable.columns || []).map((col) => (
                          <div key={col.name} className="grid grid-cols-[1.2fr_1fr_auto_1.5fr] gap-2 px-3 py-2 border-b border-gray-50 dark:border-gray-700 text-xs">
                            <span className="font-mono text-[var(--text-primary)]">{col.name}</span>
                            <span className="text-[var(--text-secondary)]">{col.type}</span>
                            <span className={(activeSchemaTable.primary_keys || []).includes(col.name) ? "text-amber-600" : "text-[var(--text-muted)]"}>
                              {(activeSchemaTable.primary_keys || []).includes(col.name) ? "PK" : (col.nullable ? "NULL" : "NOT NULL")}
                            </span>
                            <span className="text-[var(--text-muted)]">{col.comment || "-"}</span>
                          </div>
                        ))}
                      </div>
                    </>
                  )}
                </div>
              </div>
            )}
          </div>
        )}

        {/* Datasource List */}
        {loading ? (
          <SkeletonTable rows={3} />
        ) : datasources.length === 0 ? (
          <EmptyState
            icon="🗄️"
            title="还没有数据源"
            description="添加数据库连接或导入 Excel，让智能体能够查询和分析你的数据。"
            actions={[
              { label: "导入 Excel", onClick: triggerExcelPick },
              { label: "添加数据源", onClick: openAdd, primary: true },
            ]}
          />
        ) : (
          <div className="space-y-3">
            {datasources.map((ds) => {
              const hasFilter = ds.included_tables && ds.included_tables.length > 0;
              const isExcel = String(ds?.id || "").startsWith("excel_") || String(ds?.description || "").startsWith("Excel 导入:");
              return (
                <div key={ds.id} className="bg-white dark:bg-gray-800 rounded-xl border border-[var(--border)] p-5 hover:shadow-sm transition-shadow">
                  <div className="flex items-start gap-4">
                    <div className="w-10 h-10 rounded-lg bg-blue-50 dark:bg-blue-900/30 flex items-center justify-center text-blue-500 font-medium text-sm flex-shrink-0">
                      {ds.type?.slice(0, 2).toUpperCase()}
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-sm">{ds.name}</span>
                        <span className="px-1.5 py-0.5 text-[10px] bg-gray-100 dark:bg-gray-700 text-[var(--text-muted)] rounded">{ds.id}</span>
                        <span className="px-1.5 py-0.5 text-[10px] bg-blue-50 dark:bg-blue-900/30 text-blue-500 dark:text-blue-400 rounded">{ds.type}</span>
                        {isExcel && (
                          <span className="px-1.5 py-0.5 text-[10px] bg-emerald-50 text-emerald-700 rounded">Excel</span>
                        )}
                        {hasFilter && (
                          <span className="px-1.5 py-0.5 text-[10px] bg-amber-50 text-amber-600 rounded">
                            {ds.included_tables?.length || 0} 张表
                          </span>
                        )}
                        {!hasFilter && (
                          <span className="px-1.5 py-0.5 text-[10px] bg-green-50 text-green-600 rounded">全部表</span>
                        )}
                      </div>
                      {ds.description && <div className="text-xs text-[var(--text-secondary)] mt-1">{ds.description}</div>}
                      <div className="text-[10px] text-[var(--text-muted)] mt-1 font-mono truncate">{ds.connection_url?.replace(/:[^:@]+@/, ':***@')}</div>
                    </div>
                    <div className="flex items-center gap-1.5 flex-shrink-0">
                      <button onClick={() => openTableConfig(ds.id)} className="px-3 py-1.5 text-xs text-amber-600 border border-amber-200 rounded-lg hover:bg-amber-50 transition-colors">
                        配置表
                      </button>
                      <button onClick={() => void openSchemaViewer(ds.id)} className="px-3 py-1.5 text-xs text-indigo-600 border border-indigo-200 rounded-lg hover:bg-indigo-50 transition-colors">
                        浏览 Schema
                      </button>
                      <button onClick={() => handleTest(ds.id)} disabled={testing === ds.id} className="px-3 py-1.5 text-xs border border-[var(--border)] rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700 disabled:opacity-50">
                        {testing === ds.id ? "测试中..." : "测试"}
                      </button>
                      <button onClick={() => openEdit(ds)} className="px-3 py-1.5 text-xs text-[var(--primary)] border border-[var(--primary)]/30 rounded-lg hover:bg-[var(--primary-light)]">编辑</button>
                      <button onClick={() => handleDelete(ds.id, ds.name)} className="px-3 py-1.5 text-xs text-red-500 border border-red-200 rounded-lg hover:bg-red-50">删除</button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
