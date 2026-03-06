"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import {
  createAgentInstance,
  updateAgentInstance,
  getDataSources,
  getDataSourceTables,
  getDataSourceSchema,
  getAPaaSSystems,
  getAPaaSSystemMenus,
  getBrowserSystems,
  getMCPServices,
  getKnowledgeBases,
  getSystemModels,
  getAgentTypeAllowedBindings,
  getSystemCapabilities,
  sendMessage,
  type AgentInstance,
  type AgentConfig,
  type AgentTypeAllowedBindings,
  type APaaSMenuItem,
  type APaaSSkillItem,
  type DataSourceSchemaTable,
  type SystemModel,
} from "@/lib/api";
import { IconSend, IconLoader, IconCopy, IconPaperclip, IconPlus, IconChevronUp, IconChat, IconChevronLeft } from "@/components/icons";
import { useToast } from "@/components/Toast";
import MessageContent from "@/components/MessageContent";

const AGENT_TYPE_LABELS: Record<string, string> = {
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
  openclaw_agent: "OpenClaw 智能体",
  composite_agent: "综合型智能体",
};

const ALL_BINDING_FIELDS = [
  "bound_datasources",
  "bound_apaas",
  "bound_apaas_menus",
  "bound_skills",
  "bound_mcp",
  "bound_browser",
  "bound_openclaw",
  "bound_knowledge",
] as const;
type BindingField = (typeof ALL_BINDING_FIELDS)[number];

/** 与后端 AGENT_TYPE_ALLOWED_BINDINGS 一致的兜底白名单，仅当 allowed-bindings 接口不可用时使用，禁止全开放。 */
const LOCAL_ALLOWED_BINDINGS_BY_TYPE: Record<string, BindingField[]> = {
  db_agent: ["bound_datasources"],
  apaas_agent: ["bound_apaas", "bound_apaas_menus", "bound_skills"],
  rag_agent: ["bound_knowledge"],
  browser_agent: ["bound_browser"],
  mcp_agent: ["bound_mcp"],
  openclaw_agent: ["bound_openclaw"],
  report_agent: ["bound_datasources"],
  data_clean_agent: ["bound_datasources"],
  composite_agent: [
    "bound_datasources",
    "bound_apaas",
    "bound_apaas_menus",
    "bound_skills",
    "bound_mcp",
    "bound_browser",
    "bound_openclaw",
    "bound_knowledge",
  ],
  file_agent: [],
  sandbox_agent: [],
  api_agent: [],
  notification_agent: [],
  lowcode_builder_agent: [
    "bound_knowledge",
    "bound_apaas",
    "bound_apaas_menus",
    "bound_skills",
  ],
  image_gen_agent: [],
  video_gen_agent: [],
};

type SkillBinding = { type: string; id: string };
type SkillExample = { user: string; assistant: string };
type SkillItem = {
  name: string;
  description?: string;
  instructions?: string;
  examples?: SkillExample[];
  bindings?: SkillBinding[];
};

function buildSkillScopedPrompt(skill: SkillItem, userInput: string): string {
  const examples = (skill.examples || [])
    .filter((x) => (x.user || "").trim() && (x.assistant || "").trim())
    .slice(0, 3)
    .map((x, i) => `示例${i + 1}\n用户: ${x.user}\n助手: ${x.assistant}`)
    .join("\n\n");
  const bindings = (skill.bindings || [])
    .map((b) => `${b.type}:${b.id}`)
    .join(", ");
  const instruction = (skill.instructions || "").trim();
  return [
    "【Skill 测试模式】仅用于调试，请严格优先按下方技能执行。",
    `技能名称: ${(skill.name || "").trim() || "未命名技能"}`,
    instruction ? `操作手册:\n${instruction}` : "",
    bindings ? `优先能力: ${bindings}` : "",
    examples ? `参考示例:\n${examples}` : "",
    `用户请求: ${userInput}`,
  ]
    .filter(Boolean)
    .join("\n\n");
}

const PROMPT_VARIABLES = ["{{数据源列表}}", "{{aPaaS系统}}", "{{当前用户}}"];

const APAAS_SKILL_CATEGORY_LABEL: Record<string, string> = {
  form_crud: "表单 CRUD",
  todo: "待办管理",
  process_query: "流程操作",
  system: "平台管理",
};

const SKILL_TEMPLATES: Array<{
  id: string;
  label: string;
  value: SkillItem;
}> = [
  {
    id: "query",
    label: "数据查询",
    value: {
      name: "数据查询",
      description: "按条件查询并返回结构化明细",
      instructions:
        "1. 先确认数据来源与时间范围\\n2. 优先使用绑定能力执行查询\\n3. 返回表格前先说明过滤条件\\n4. 保留关键字段与口径说明",
      examples: [
        { user: "查本月已开票项目", assistant: "优先查付款状态=已开票，并按本月时间范围返回明细。" },
      ],
      bindings: [],
    },
  },
  {
    id: "summary",
    label: "数据汇总",
    value: {
      name: "数据汇总",
      description: "对查询结果做分组统计与占比分析",
      instructions:
        "1. 先复用已有查询结果\\n2. 按用户指定维度分组\\n3. 给出总量、占比、TOP项\\n4. 结尾附口径说明",
      examples: [
        { user: "按区域汇总开票金额", assistant: "按区域 group by 汇总并给出占比与排名。" },
      ],
      bindings: [],
    },
  },
  {
    id: "chart",
    label: "图表生成",
    value: {
      name: "图表生成",
      description: "把结果转为图表并解释洞察",
      instructions:
        "1. 先确认维度和指标\\n2. 选择合适图表类型\\n3. 输出图表同时给出3条洞察\\n4. 若样本过小提醒风险",
      examples: [
        { user: "给我做趋势图", assistant: "按日期聚合并输出折线图，说明波动原因与异常点。" },
      ],
      bindings: [],
    },
  },
  {
    id: "report",
    label: "报告输出",
    value: {
      name: "报告输出",
      description: "按固定结构输出业务分析报告",
      instructions:
        "1. 输出：背景-方法-结果-建议\\n2. 每段控制在3~5条要点\\n3. 关键结论必须给数据支撑\\n4. 缺失数据需明确说明",
      examples: [
        { user: "整理一份经营周报", assistant: "按周报结构输出摘要、指标、问题与建议。" },
      ],
      bindings: [],
    },
  },
  {
    id: "api",
    label: "API调用",
    value: {
      name: "API调用",
      description: "调用外部接口并转换成业务结果",
      instructions:
        "1. 先确认接口参数\\n2. 调用失败自动重试一次\\n3. 返回字段映射为业务术语\\n4. 结果附调用状态与时间",
      examples: [
        { user: "调用审批状态接口", assistant: "按工单号调用API并返回状态、处理人、更新时间。" },
      ],
      bindings: [],
    },
  },
];

const EMPTY_CONFIG: AgentConfig = {
  system_prompt: "",
  persona: "",
  avatar: "",
  llm_model_id: "",
  llm_multimodal_enabled: false,
  opening_message: "",
  opening_questions: [],
  skills: [] as SkillItem[],
  datasource_notes: {},
  bound_datasources: [],
  bound_apaas: [],
  bound_apaas_menus: {},
  bound_skills: [],
  bound_mcp: [],
  bound_browser: [],
  bound_openclaw: [],
  bound_knowledge: [],
  embed_default: false,
};

function CapabilitySection({
  title,
  summary,
  open,
  onToggle,
  children,
}: {
  title: string;
  summary: string;
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  return (
    <section className="rounded-xl border border-[var(--border)] overflow-hidden">
      <button
        type="button"
        onClick={onToggle}
        className="w-full px-3 py-2 flex items-center justify-between gap-2 bg-[var(--bg)] hover:bg-gray-50 dark:hover:bg-gray-700/40"
      >
        <span className="text-sm font-medium text-[var(--text-primary)]">{title}</span>
        <span className="inline-flex items-center gap-1 text-xs text-[var(--text-muted)]">
          {summary}
          <IconChevronUp className={`w-3.5 h-3.5 transition-transform ${open ? "" : "rotate-180"}`} />
        </span>
      </button>
      {open && <div className="p-3">{children}</div>}
    </section>
  );
}

export interface AgentConfigFormProps {
  mode: "create" | "edit";
  instance?: AgentInstance | null;
  /** 新建时默认智能体类型（如从工作台 type= 传入） */
  initialType?: string;
  onSuccess?: (instance: AgentInstance) => void;
  onCancel: () => void;
  onReset?: () => void;
  onPublish?: () => void;
}

export function AgentConfigForm({ mode, instance, initialType, onSuccess, onCancel, onReset, onPublish }: AgentConfigFormProps) {
  const { toast } = useToast();
  const isEdit = mode === "edit";

  const [formName, setFormName] = useState("");
  const [formDesc, setFormDesc] = useState("");
  const [formResponsibility, setFormResponsibility] = useState("");
  const [formType, setFormType] = useState(initialType || "db_agent");
  const [formConfig, setFormConfig] = useState<AgentConfig>({ ...EMPTY_CONFIG });
  const [saving, setSaving] = useState(false);
  const [newPresetQ, setNewPresetQ] = useState("");
  const [previewInput, setPreviewInput] = useState("");
  const [previewMessages, setPreviewMessages] = useState<{ role: "user" | "assistant"; content: string }[]>([]);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewSkillMode, setPreviewSkillMode] = useState<number | null>(null);

  const [datasources, setDatasources] = useState<{ id: string; name: string }[]>([]);
  const [apaas, setApaas] = useState<{ id: string; name: string }[]>([]);
  const [apaasMenusBySystem, setApaasMenusBySystem] = useState<Record<string, APaaSMenuItem[]>>({});
  const [apaasSkillsBySystem, setApaasSkillsBySystem] = useState<Record<string, APaaSSkillItem[]>>({});
  const [apaasLoadingBySystem, setApaasLoadingBySystem] = useState<Record<string, boolean>>({});
  const [apaasErrorBySystem, setApaasErrorBySystem] = useState<Record<string, string>>({});
  const [apaasPanelOpenBySystem, setApaasPanelOpenBySystem] = useState<Record<string, boolean>>({});
  const [apaasSkillExpandBySystem, setApaasSkillExpandBySystem] = useState<Record<string, boolean>>({});
  const [browser, setBrowser] = useState<{ id: string; name: string }[]>([]);
  const [openclaw, setOpenclaw] = useState<{ id: string; name: string }[]>([]);
  const [mcp, setMcp] = useState<{ id: string; name: string }[]>([]);
  const [knowledge, setKnowledge] = useState<string[]>([]);
  const [models, setModels] = useState<SystemModel[]>([]);
  const [activeModelId, setActiveModelId] = useState<string>("");
  const [datasourceSchemaSummary, setDatasourceSchemaSummary] = useState<Record<string, string>>({});
  const [datasourceSchemaTables, setDatasourceSchemaTables] = useState<Record<string, DataSourceSchemaTable[]>>({});
  const [datasourceSchemaLoading, setDatasourceSchemaLoading] = useState<Record<string, boolean>>({});
  const [datasourceSchemaOpen, setDatasourceSchemaOpen] = useState<Record<string, boolean>>({});
  const [datasourceSchemaTableOpen, setDatasourceSchemaTableOpen] = useState<Record<string, string>>({});
  const [expandMcp, setExpandMcp] = useState(false);
  const [expandData, setExpandData] = useState(false);
  const [expandKnowledge, setExpandKnowledge] = useState(false);
  const [expandApaas, setExpandApaas] = useState(false);
  const [expandBrowser, setExpandBrowser] = useState(false);
  const [expandOpenclaw, setExpandOpenclaw] = useState(false);
  const [openMcpSection, setOpenMcpSection] = useState(false);
  const [openOpenclawSection, setOpenOpenclawSection] = useState(false);
  const [openDataSection, setOpenDataSection] = useState(false);
  const [openKnowledgeSection, setOpenKnowledgeSection] = useState(false);
  const [openBrowserSection, setOpenBrowserSection] = useState(false);
  const [openSkillsSection, setOpenSkillsSection] = useState(true);
  const [openApaasSection, setOpenApaasSection] = useState(false);
  const [previewDrawerOpen, setPreviewDrawerOpen] = useState(false);
  const [expandedSkillIndex, setExpandedSkillIndex] = useState<number | null>(0);
  const [showSystemPromptPreview, setShowSystemPromptPreview] = useState(false);
  const [showSkillManualPreview, setShowSkillManualPreview] = useState(false);
  const [allowedBindingFields, setAllowedBindingFields] = useState<BindingField[] | null>(null);
  const [allowedBindingsLoading, setAllowedBindingsLoading] = useState(false);
  const [allowedBindingsError, setAllowedBindingsError] = useState("");
  const skillMdImportRef = useRef<HTMLInputElement | null>(null);
  const nameInputRef = useRef<HTMLInputElement | null>(null);
  /** 同步保存用户输入的名称，避免 React 批处理导致 save 时 formName 未更新 */
  const nameValueRef = useRef("");

  const normalizeSkills = (raw: AgentConfig["skills"]): SkillItem[] => {
    if (!raw || !Array.isArray(raw)) return [];
    return raw
      .map((s) =>
        typeof s === "string"
          ? { name: s, description: "", instructions: "", examples: [], bindings: [] }
          : {
              name: s?.name ?? "",
              description: s?.description ?? "",
              instructions: (s as any)?.instructions ?? "",
              examples: Array.isArray((s as any)?.examples) ? (s as any).examples : [],
              bindings: Array.isArray((s as any)?.bindings) ? (s as any).bindings : [],
            }
      )
      .filter((s) => s.name.trim() !== "");
  };

  const syncFromInstance = useCallback(() => {
    if (isEdit && instance) {
      const n = (instance.name || "").trim();
      setFormName(instance.name);
      nameValueRef.current = n;
      setFormDesc(instance.description || "");
      setFormResponsibility(instance.responsibility || "");
      setFormType(instance.agent_type);
      const merged = { ...EMPTY_CONFIG, ...(instance.config || {}) };
      merged.embed_default = !!(instance.config && (instance.config as unknown as Record<string, unknown>).embed_default);
      if (merged.skills && Array.isArray(merged.skills)) {
        merged.skills = normalizeSkills(merged.skills) as AgentConfig["skills"];
      }
      setFormConfig(merged);
      setNewPresetQ("");
      setPreviewInput("");
      setPreviewMessages([]);
      setPreviewDrawerOpen(false);
      setPreviewSkillMode(null);
      setExpandedSkillIndex(0);
      setShowSystemPromptPreview(false);
      setShowSkillManualPreview(false);
    } else {
      // 新建模式：仅首次挂载时初始化空表单，避免父组件重渲染时清空用户已填内容
      setFormName("");
      nameValueRef.current = "";
      setFormDesc("");
      setFormResponsibility("");
      setFormType(initialType || "db_agent");
      setFormConfig({ ...EMPTY_CONFIG });
      setNewPresetQ("");
      setPreviewInput("");
      setPreviewMessages([]);
      setPreviewDrawerOpen(false);
      setPreviewSkillMode(null);
      setExpandedSkillIndex(0);
      setShowSystemPromptPreview(false);
      setShowSkillManualPreview(false);
    }
  }, [isEdit, instance, initialType]);

  const isCreateMode = !isEdit;
  const hasInitializedCreateRef = useRef(false);

  useEffect(() => {
    if (isEdit && instance) {
      syncFromInstance();
    } else if (isCreateMode) {
      // 新建模式：只在首次挂载时执行一次初始化，之后不再清空表单
      if (!hasInitializedCreateRef.current) {
        hasInitializedCreateRef.current = true;
        syncFromInstance();
      }
    }
  }, [isEdit, isCreateMode, instance, syncFromInstance]);

  useEffect(() => {
    if (!previewDrawerOpen) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prev;
    };
  }, [previewDrawerOpen]);

  const loadResources = useCallback(() => {
    getDataSources().then((r) => setDatasources((r.datasources || []).map((d: any) => ({ id: d.id, name: d.name || d.id })))).catch(() => {});
    getAPaaSSystems().then((r) => setApaas((r.systems || []).map((s: any) => ({ id: s.id, name: s.name || s.id })))).catch(() => {});
    getBrowserSystems().then((r) => setBrowser((r.systems || []).map((s: any) => ({ id: s.id, name: s.name || s.id })))).catch(() => {});
    getSystemCapabilities().then((c) => setOpenclaw((c.openclaw_systems || []).map((s) => ({ id: s.id, name: s.name || s.id })))).catch(() => setOpenclaw([]));
    getMCPServices().then((r) => setMcp((r.services || []).map((s: any) => ({ id: s.id || s.service_id, name: s.name || s.id })))).catch(() => {});
    getKnowledgeBases().then((r) => setKnowledge(r.collections || [])).catch(() => {});
    getSystemModels().then((r) => {
      setModels(r.models || []);
      setActiveModelId(r.active_model_id || "");
    }).catch(() => {});
  }, []);
  useEffect(() => { loadResources(); }, [loadResources]);

  useEffect(() => {
    let active = true;
    setAllowedBindingsLoading(true);
    setAllowedBindingsError("");
    getAgentTypeAllowedBindings(formType)
      .then((res: AgentTypeAllowedBindings) => {
        if (!active) return;
        const allowed = (res.allowed_bindings || []).filter((x): x is BindingField =>
          (ALL_BINDING_FIELDS as readonly string[]).includes(x)
        );
        setAllowedBindingFields(allowed);
        setAllowedBindingsLoading(false);
      })
      .catch(() => {
        if (!active) return;
        setAllowedBindingFields(LOCAL_ALLOWED_BINDINGS_BY_TYPE[formType] || []);
        setAllowedBindingsLoading(false);
        setAllowedBindingsError("能力绑定规则接口暂不可用，已使用本地规则兜底。");
      });
    return () => {
      active = false;
    };
  }, [formType]);

  const loadApaasMenusAndSkills = useCallback(async (systemId: string) => {
    if (!systemId) return;
    setApaasLoadingBySystem((prev) => ({ ...prev, [systemId]: true }));
    setApaasErrorBySystem((prev) => ({ ...prev, [systemId]: "" }));
    try {
      const res = await getAPaaSSystemMenus(systemId);
      setApaasMenusBySystem((prev) => ({ ...prev, [systemId]: res.menus || [] }));
      setApaasSkillsBySystem((prev) => ({ ...prev, [systemId]: res.suggested_skills || [] }));
    } catch (e: any) {
      setApaasErrorBySystem((prev) => ({ ...prev, [systemId]: e?.message || "拉取菜单/技能失败" }));
      setApaasMenusBySystem((prev) => ({ ...prev, [systemId]: prev[systemId] || [] }));
      setApaasSkillsBySystem((prev) => ({ ...prev, [systemId]: prev[systemId] || [] }));
    } finally {
      setApaasLoadingBySystem((prev) => ({ ...prev, [systemId]: false }));
    }
  }, []);

  useEffect(() => {
    const bound = formConfig.bound_apaas || [];
    bound.forEach((sid) => {
      if (!apaasMenusBySystem[sid] && !apaasLoadingBySystem[sid]) {
        void loadApaasMenusAndSkills(sid);
      }
    });
  }, [formConfig.bound_apaas, apaasMenusBySystem, apaasLoadingBySystem, loadApaasMenusAndSkills]);

  useEffect(() => {
    setExpandData((formConfig.bound_datasources || []).length > 0 || formType === "db_agent");
    setExpandMcp((formConfig.bound_mcp || []).length > 0 || formType === "mcp_agent");
    setExpandKnowledge((formConfig.bound_knowledge || []).length > 0 || formType === "rag_agent");
    setExpandBrowser((formConfig.bound_browser || []).length > 0 || formType === "browser_agent");
    setExpandOpenclaw((formConfig.bound_openclaw || []).length > 0 || formType === "openclaw_agent");
    setExpandApaas((formConfig.bound_apaas || []).length > 0 || formType === "apaas_agent");
    setOpenDataSection((formConfig.bound_datasources || []).length > 0 || formType === "db_agent");
    setOpenMcpSection((formConfig.bound_mcp || []).length > 0 || formType === "mcp_agent");
    setOpenKnowledgeSection((formConfig.bound_knowledge || []).length > 0 || formType === "rag_agent");
    setOpenBrowserSection((formConfig.bound_browser || []).length > 0 || formType === "browser_agent");
    setOpenOpenclawSection((formConfig.bound_openclaw || []).length > 0 || formType === "openclaw_agent");
    setOpenApaasSection((formConfig.bound_apaas || []).length > 0 || formType === "apaas_agent");
    setOpenSkillsSection((formConfig.skills || []).length > 0);
  }, [
    formType,
    (formConfig.bound_datasources || []).length,
    (formConfig.bound_mcp || []).length,
    (formConfig.bound_knowledge || []).length,
    (formConfig.bound_browser || []).length,
    (formConfig.bound_openclaw || []).length,
    (formConfig.bound_apaas || []).length,
    (formConfig.skills || []).length,
  ]);

  useEffect(() => {
    const ids = formConfig.bound_datasources || [];
    ids.forEach((id) => {
      if (datasourceSchemaSummary[id]) return;
      getDataSourceTables(id)
        .then((r) => {
          const tables = (r.tables || []).slice(0, 6);
          const text = tables.length
            ? tables.map((t) => `${t.name}(${t.columns}列${t.comment ? `, ${t.comment}` : ""})`).join("；")
            : "无表信息";
          setDatasourceSchemaSummary((prev) => ({ ...prev, [id]: text }));
        })
        .catch(() => {
          setDatasourceSchemaSummary((prev) => ({ ...prev, [id]: "Schema 拉取失败" }));
        });
    });
  }, [formConfig.bound_datasources, datasourceSchemaSummary]);

  const supportsBinding = useCallback(
    (field: BindingField) => (allowedBindingFields ? allowedBindingFields.includes(field) : false),
    [allowedBindingFields]
  );

  const sanitizeConfigByAllowedBindings = useCallback(
    (cfg: AgentConfig): AgentConfig => {
      const next: AgentConfig = { ...cfg };
      if (!supportsBinding("bound_datasources")) {
        next.bound_datasources = [];
        next.datasource_notes = {};
      }
      if (!supportsBinding("bound_apaas")) {
        next.bound_apaas = [];
      }
      if (!supportsBinding("bound_apaas_menus")) {
        next.bound_apaas_menus = {};
      }
      if (!supportsBinding("bound_skills")) {
        next.bound_skills = [];
      }
      if (!supportsBinding("bound_mcp")) {
        next.bound_mcp = [];
      }
      if (!supportsBinding("bound_browser")) {
        next.bound_browser = [];
      }
      if (!supportsBinding("bound_openclaw")) {
        next.bound_openclaw = [];
      }
      if (!supportsBinding("bound_knowledge")) {
        next.bound_knowledge = [];
      }
      return next;
    },
    [supportsBinding]
  );

  const loadDataSourceSchema = async (dsId: string) => {
    if (!dsId) return;
    if (datasourceSchemaTables[dsId]) return;
    setDatasourceSchemaLoading((prev) => ({ ...prev, [dsId]: true }));
    try {
      const res = await getDataSourceSchema(dsId);
      const tables = res.tables || [];
      setDatasourceSchemaTables((prev) => ({ ...prev, [dsId]: tables }));
      if (tables.length > 0) {
        setDatasourceSchemaTableOpen((prev) => ({ ...prev, [dsId]: tables[0].name }));
      }
    } catch {
      setDatasourceSchemaTables((prev) => ({ ...prev, [dsId]: [] }));
      toast(`加载数据源 ${dsId} Schema 失败`, "error");
    } finally {
      setDatasourceSchemaLoading((prev) => ({ ...prev, [dsId]: false }));
    }
  };

  const copySchemaForDatasourceTable = async (table: DataSourceSchemaTable | undefined) => {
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
      toast("已复制表 Schema");
    } catch {
      toast("复制失败", "error");
    }
  };

  const save = async () => {
    // 优先用同步 ref（避免 React 批处理导致快速点击保存时 state 未更新），其次 state，最后 DOM
    const nameToSave = (nameValueRef.current || formName || nameInputRef.current?.value || "").trim();
    if (!nameToSave) {
      toast("请填写名称", "error");
      return;
    }
    if (formType === "db_agent" && supportsBinding("bound_datasources") && datasources.length > 0) {
      const bound = (formConfig.bound_datasources || []).length;
      if (bound === 0) {
        toast("数据库智能体请至少选择要接入的数据源", "error");
        return;
      }
    }
    if (formType === "mcp_agent" && supportsBinding("bound_mcp") && mcp.length > 0) {
      const bound = (formConfig.bound_mcp || []).length;
      if (bound === 0) {
        toast("MCP 智能体请至少选择要接入的 MCP 服务", "error");
        return;
      }
    }
    if (formType === "browser_agent" && supportsBinding("bound_browser") && browser.length > 0) {
      const bound = (formConfig.bound_browser || []).length;
      if (bound === 0) {
        toast("浏览器智能体请至少选择要操作的老系统", "error");
        return;
      }
    }
    if (formType === "apaas_agent" && supportsBinding("bound_apaas") && apaas.length > 0) {
      const bound = (formConfig.bound_apaas || []).length;
      if (bound === 0) {
        toast("aPaaS 智能体请至少选择要绑定的 aPaaS 系统", "error");
        return;
      }
    }
    if (formType === "rag_agent" && supportsBinding("bound_knowledge") && knowledge.length > 0) {
      const bound = (formConfig.bound_knowledge || []).length;
      if (bound === 0) {
        toast("RAG 知识库智能体请至少选择要使用的知识库", "error");
        return;
      }
    }
    const skillsToSave = skillsArr
      .filter((s) => (s.name || "").trim() !== "")
      .map((s) => ({
        name: (s.name || "").trim(),
        description: (s.description || "").trim() || undefined,
        instructions: (s.instructions || "").trim() || undefined,
        examples: (s.examples || [])
          .map((x) => ({ user: (x.user || "").trim(), assistant: (x.assistant || "").trim() }))
          .filter((x) => x.user || x.assistant),
        bindings: (s.bindings || []).filter((b) => (b.type || "").trim() && (b.id || "").trim()),
      }));
    const configToSave = sanitizeConfigByAllowedBindings({ ...formConfig, skills: skillsToSave });
    configToSave.embed_default = !!formConfig.embed_default;

    setSaving(true);
    try {
      if (isEdit && instance) {
        const updated = await updateAgentInstance(instance.id, {
          name: nameToSave,
          description: formDesc,
          responsibility: formResponsibility,
          config: configToSave,
        });
        toast("已保存");
        onSuccess?.(updated);
      } else {
        const created = await createAgentInstance({
          name: nameToSave,
          description: formDesc,
          responsibility: formResponsibility,
          agent_type: formType,
          config: configToSave,
        });
        toast("已创建");
        onSuccess?.(created);
      }
    } catch (e: any) {
      toast(e.message || "保存失败", "error");
    } finally {
      setSaving(false);
    }
  };

  const toggleBound = (key: keyof AgentConfig, id: string) => {
    const arr = (formConfig[key] as string[]) || [];
    const next = arr.includes(id) ? arr.filter((x) => x !== id) : [...arr, id];
    if (key === "bound_apaas") {
      const nextMenus = { ...(formConfig.bound_apaas_menus || {}) };
      Object.keys(nextMenus).forEach((sid) => {
        if (!next.includes(sid)) delete nextMenus[sid];
      });
      const allowedSkillIds = new Set<string>();
      next.forEach((sid) => (apaasSkillsBySystem[sid] || []).forEach((s) => allowedSkillIds.add(String(s.id))));
      const filteredSkills = (formConfig.bound_skills || []).filter((token) => {
        const t = String(token || "").trim();
        if (!t) return false;
        if (t.startsWith("name:") || t.startsWith("category:") || t.startsWith("suffix:")) return true;
        return allowedSkillIds.has(t);
      });
      setFormConfig({ ...formConfig, [key]: next, bound_apaas_menus: nextMenus, bound_skills: filteredSkills });
      return;
    }
    setFormConfig({ ...formConfig, [key]: next });
  };

  const toggleApaasMenuBinding = (systemId: string, menuName: string) => {
    const current = { ...(formConfig.bound_apaas_menus || {}) };
    const list = [...(current[systemId] || [])];
    const idx = list.indexOf(menuName);
    if (idx >= 0) list.splice(idx, 1);
    else list.push(menuName);
    if (list.length > 0) current[systemId] = list;
    else delete current[systemId];
    setFormConfig({ ...formConfig, bound_apaas_menus: current });
  };

  const clearApaasMenuBinding = (systemId: string) => {
    const current = { ...(formConfig.bound_apaas_menus || {}) };
    delete current[systemId];
    setFormConfig({ ...formConfig, bound_apaas_menus: current });
  };

  const toggleBoundSkill = (skillId: string) => {
    const list = [...(formConfig.bound_skills || [])];
    const idx = list.indexOf(skillId);
    if (idx >= 0) list.splice(idx, 1);
    else list.push(skillId);
    setFormConfig({ ...formConfig, bound_skills: list });
  };

  const toggleGlobalSkillByName = (skillName: string) => {
    const token = `name:${skillName}`;
    const list = [...(formConfig.bound_skills || [])];
    const idx = list.indexOf(token);
    if (idx >= 0) list.splice(idx, 1);
    else list.push(token);
    setFormConfig({ ...formConfig, bound_skills: list });
  };

  const isSkillBound = (skill: APaaSSkillItem): boolean => {
    const list = formConfig.bound_skills || [];
    if (list.includes(skill.id)) return true;
    if (skill.name && list.includes(`name:${skill.name}`)) return true;
    if (skill.category && list.includes(`category:${skill.category}`)) return true;
    return false;
  };

  const skillsArr: SkillItem[] = Array.isArray(formConfig.skills)
    ? (formConfig.skills as Array<string | SkillItem>).map((s) =>
        typeof s === "string"
          ? { name: s, description: "", instructions: "", examples: [], bindings: [] }
          : {
              name: s?.name ?? "",
              description: s?.description ?? "",
              instructions: s?.instructions ?? "",
              examples: Array.isArray(s?.examples) ? s.examples : [],
              bindings: Array.isArray(s?.bindings) ? s.bindings : [],
            }
      )
    : [];
  const addSkill = () => {
    const next = [...skillsArr, { name: "", description: "", instructions: "", examples: [], bindings: [] }];
    setFormConfig({ ...formConfig, skills: next });
    setExpandedSkillIndex(next.length - 1);
  };
  const removeSkill = (index: number) => {
    const next = skillsArr.filter((_, i) => i !== index);
    setFormConfig({ ...formConfig, skills: next });
    setExpandedSkillIndex((curr) => {
      if (curr === null) return null;
      if (curr === index) return next.length > 0 ? Math.min(index, next.length - 1) : null;
      if (curr > index) return curr - 1;
      return curr;
    });
  };
  const updateSkill = (index: number, field: "name" | "description" | "instructions", value: string) => {
    const next = skillsArr.map((s, i) => (i === index ? { ...s, [field]: value } : s));
    setFormConfig({ ...formConfig, skills: next });
  };
  const addSkillExample = (index: number) => {
    const next = skillsArr.map((s, i) =>
      i === index ? { ...s, examples: [...(s.examples || []), { user: "", assistant: "" }] } : s
    );
    setFormConfig({ ...formConfig, skills: next });
  };
  const updateSkillExample = (index: number, exIndex: number, field: "user" | "assistant", value: string) => {
    const next = skillsArr.map((s, i) => {
      if (i !== index) return s;
      const examples = [...(s.examples || [])];
      examples[exIndex] = { ...(examples[exIndex] || { user: "", assistant: "" }), [field]: value };
      return { ...s, examples };
    });
    setFormConfig({ ...formConfig, skills: next });
  };
  const removeSkillExample = (index: number, exIndex: number) => {
    const next = skillsArr.map((s, i) =>
      i === index ? { ...s, examples: (s.examples || []).filter((_, idx) => idx !== exIndex) } : s
    );
    setFormConfig({ ...formConfig, skills: next });
  };

  const capabilityBindingOptions = useMemo(
    () => [
      ...(formConfig.bound_datasources || []).map((id) => ({ type: "datasource", id, label: `数据源: ${datasources.find((d) => d.id === id)?.name || id}` })),
      ...(formConfig.bound_apaas || []).map((id) => ({ type: "apaas", id, label: `aPaaS: ${apaas.find((d) => d.id === id)?.name || id}` })),
      ...(formConfig.bound_mcp || []).map((id) => ({ type: "mcp", id, label: `MCP: ${mcp.find((d) => d.id === id)?.name || id}` })),
      ...(formConfig.bound_browser || []).map((id) => ({ type: "browser", id, label: `老系统: ${browser.find((d) => d.id === id)?.name || id}` })),
      ...(formConfig.bound_openclaw || []).map((id) => ({ type: "openclaw", id, label: `OpenClaw: ${openclaw.find((d) => d.id === id)?.name || id}` })),
      ...(formConfig.bound_knowledge || []).map((id) => ({ type: "knowledge", id, label: `知识库: ${id}` })),
    ],
    [formConfig, datasources, apaas, mcp, browser, openclaw, knowledge]
  );

  const apaasMergedSkills = useMemo(() => {
    const dedup = new Map<string, APaaSSkillItem>();
    (formConfig.bound_apaas || []).forEach((sid) => {
      (apaasSkillsBySystem[sid] || []).forEach((s) => {
        const id = String(s?.id || "").trim();
        if (!id || dedup.has(id)) return;
        dedup.set(id, s);
      });
    });
    return Array.from(dedup.values());
  }, [formConfig.bound_apaas, apaasSkillsBySystem]);

  const toggleSkillBinding = (index: number, binding: SkillBinding) => {
    const next = skillsArr.map((s, i) => {
      if (i !== index) return s;
      const list = [...(s.bindings || [])];
      const idx = list.findIndex((b) => b.type === binding.type && b.id === binding.id);
      if (idx >= 0) list.splice(idx, 1);
      else list.push(binding);
      return { ...s, bindings: list };
    });
    setFormConfig({ ...formConfig, skills: next });
  };

  const addSkillFromTemplate = (templateId: string) => {
    const tpl = SKILL_TEMPLATES.find((x) => x.id === templateId);
    if (!tpl) return;
    const next = [...skillsArr, { ...tpl.value, examples: [...(tpl.value.examples || [])], bindings: [...(tpl.value.bindings || [])] }];
    setFormConfig({ ...formConfig, skills: next });
    setExpandedSkillIndex(next.length - 1);
    toast(`已从模板创建：${tpl.label}`);
  };

  const insertPromptVariable = (field: "system_prompt" | "instructions", value: string) => {
    if (field === "system_prompt") {
      setFormConfig({ ...formConfig, system_prompt: `${formConfig.system_prompt || ""}${value}` });
      return;
    }
    if (activeSkillIndex !== null) updateSkill(activeSkillIndex, "instructions", `${activeSkill?.instructions || ""}${value}`);
  };

  const importSkillMarkdown = async (index: number, file: File | null) => {
    if (!file) return;
    const text = await file.text();
    updateSkill(index, "instructions", text);
    toast("已导入 Markdown 手册");
  };

  const importSkillFromMarkdown = async (file: File | null) => {
    if (!file) return;
    const text = await file.text();
    const baseName = (file.name || "导入技能").replace(/\.md$/i, "") || "导入技能";
    if (activeSkillIndex !== null && skillsArr[activeSkillIndex]) {
      updateSkill(activeSkillIndex, "instructions", text);
      if (!(skillsArr[activeSkillIndex].name || "").trim()) {
        updateSkill(activeSkillIndex, "name", baseName);
      }
      toast("已导入到当前技能");
      return;
    }
    const next = [...skillsArr, { name: baseName, description: "", instructions: text, examples: [], bindings: [] }];
    setFormConfig({ ...formConfig, skills: next });
    setExpandedSkillIndex(next.length - 1);
    setOpenSkillsSection(true);
    setShowSkillManualPreview(false);
    toast("已导入 Markdown 并创建技能");
  };

  const DB_AGENT_RECOMMENDED_SKILLS: Array<{ name: string; description: string }> = [
    { name: "单表/全表查询", description: "根据用户需求查询单张表的全部或部分数据，支持条件筛选、排序、分页。" },
    { name: "多表查询与联表分析", description: "支持多张表 JOIN 查询、关联分析、跨表统计与汇总。" },
    { name: "数据统计与简单分析", description: "对查询结果做聚合、趋势、对比等分析，并给出简洁中文总结或图表建议。" },
  ];
  const fillRecommendedForDbAgent = () => {
    const defaultSystemPrompt =
      "你是智能数字员工数据库查询助手。根据用户自然语言生成并执行 SQL，支持：单表/全表查询、多表 JOIN 联查、聚合统计与简单数据分析；对结果做中文总结或图表建议。只做 SELECT，不执行写操作。";
    setFormConfig({
      ...formConfig,
      skills: [...DB_AGENT_RECOMMENDED_SKILLS],
      system_prompt: formConfig.system_prompt?.trim() || defaultSystemPrompt,
      persona: formConfig.persona?.trim() || "智能数字员工数据库查询助手",
      opening_message:
        formConfig.opening_message?.trim() ||
        "我是您的数据库查询助手，可以帮您查表、多表联查、做简单统计分析。有什么想查的数据？",
    });
    setExpandedSkillIndex(0);
  };

  const BROWSER_AGENT_RECOMMENDED_SKILLS: Array<{ name: string; description: string }> = [
    { name: "打开老系统并登录（按系统ID）", description: "根据用户指令选择已绑定的老系统（建议显式写 system_id），自动登录并进入目标页面/模块。" },
    { name: "页面表格/列表抓取", description: "从页面中提取表格与列表为结构化数据，必要时自动翻页汇总。" },
    { name: "菜单导航与定位", description: "登录后根据指令在页面菜单中定位并进入指定模块，支持关键词查找与点击。" },
    { name: "截图与关键字段提取", description: "对关键页面进行截图留痕，并提取页面标题、关键文本与字段用于汇总说明。" },
  ];
  const fillRecommendedForBrowserAgent = () => {
    const defaultSystemPrompt =
      "你是浏览器流程助理，只能操作已绑定的老系统进行登录与数据抓取。禁止猜测/替换系统 URL；当系统不明确时先向用户确认系统ID（或列出可用系统ID供选择）。输出以结构化数据为主，必要时附截图与简短说明。";
    setFormConfig({
      ...formConfig,
      skills: [...BROWSER_AGENT_RECOMMENDED_SKILLS],
      system_prompt: formConfig.system_prompt?.trim() || defaultSystemPrompt,
      persona: formConfig.persona?.trim() || "网页流程助理（老系统登录与抓取）",
      opening_message:
        formConfig.opening_message?.trim() ||
        "我可以帮你自动登录已绑定的老系统并抓取页面数据。请告诉我：要操作哪个系统ID、进入哪个模块、需要哪些字段/表格。",
    });
    setExpandedSkillIndex(0);
  };

  const VIDEO_GEN_RECOMMENDED_SKILLS: Array<{ name: string; description: string }> = [
    { name: "需求澄清与补全", description: "确认视频目标、受众、时长、比例、风格、用途（商用/非商用）等关键信息。" },
    { name: "分镜与镜头脚本", description: "把创意拆分为可执行分镜：场景、主体、镜头运动、光影、节奏与转场。" },
    { name: "文生视频提示词优化", description: "为视频模型输出高质量结构化 Prompt，包含负面约束与质量控制项。" },
  ];
  const fillRecommendedForVideoGenAgent = () => {
    const defaultSystemPrompt =
      "你是专业的视频生成导演助手。你的任务是把用户的模糊创意，转成可直接用于文生视频模型的高质量结构化提示词。必须先澄清目标，再输出结果。输出格式固定为：1) 需求理解 2) 结构化视频Prompt 3) 参数建议（时长/比例/风格/镜头）4) 负面约束（避免内容）。禁止输出与用户目标无关内容。";
    setFormConfig({
      ...formConfig,
      skills: (formConfig.skills || []).length > 0 ? formConfig.skills : [...VIDEO_GEN_RECOMMENDED_SKILLS],
      system_prompt: formConfig.system_prompt?.trim() || defaultSystemPrompt,
      persona: formConfig.persona?.trim() || "AI 视频导演与提示词设计专家",
      opening_message:
        formConfig.opening_message?.trim() ||
        "我可以把你的创意转换为可直接用于文生视频模型的高质量 Prompt。先告诉我：用途、时长、风格方向、是否商用。",
      opening_questions:
        (formConfig.opening_questions || []).length > 0
          ? formConfig.opening_questions
          : [
              "帮我做一个 15 秒产品宣传视频 Prompt",
              "我想做电影感短片，帮我给出分镜和镜头语言",
              "把这个创意改成适配 Kling 的结构化文生视频提示词",
            ],
    });
    setExpandedSkillIndex(0);
  };

  const openingQuestions = formConfig.opening_questions || [];
  const activeSkillIndex =
    skillsArr.length === 0
      ? null
      : Math.min(Math.max(expandedSkillIndex ?? 0, 0), skillsArr.length - 1);
  const activeSkill = activeSkillIndex === null ? null : skillsArr[activeSkillIndex];
  const addPresetQuestion = (q: string) => {
    const t = (q || newPresetQ).trim();
    if (t && !openingQuestions.includes(t)) {
      setFormConfig({ ...formConfig, opening_questions: [...openingQuestions, t] });
      setNewPresetQ("");
    }
  };
  const removePresetQuestion = (q: string) =>
    setFormConfig({ ...formConfig, opening_questions: openingQuestions.filter((x) => x !== q) });

  const runPreview = async (content?: string) => {
    const text = (content || previewInput || "").trim();
    if (!instance?.id || !text) return;
    const skill = previewSkillMode !== null ? skillsArr[previewSkillMode] : null;
    const requestText = skill ? buildSkillScopedPrompt(skill, text) : text;
    if (!content) setPreviewInput("");
    setPreviewMessages((prev) => [...prev, { role: "user", content: text }]);
    setPreviewLoading(true);
    try {
      const res = await sendMessage(requestText, undefined, undefined, instance.id);
      setPreviewMessages((prev) => [...prev, { role: "assistant", content: res.response || "(无回复)" }]);
    } catch (e: any) {
      setPreviewMessages((prev) => [...prev, { role: "assistant", content: "错误: " + (e.message || "请求失败") }]);
    } finally {
      setPreviewLoading(false);
    }
  };

  const newConversation = () => setPreviewMessages([]);
  const enterSkillTest = (index: number) => {
    setPreviewDrawerOpen(true);
    setPreviewSkillMode(index);
    const skill = skillsArr[index];
    const firstExample = (skill?.examples || []).find((x) => (x.user || "").trim());
    if (firstExample?.user) setPreviewInput(firstExample.user);
  };
  const copyName = () => {
    try {
      navigator.clipboard.writeText(formName);
      toast("已复制名称");
    } catch {
      toast("复制失败", "error");
    }
  };

  const openingMessage = (formConfig.opening_message || "").trim();

  return (
    <div className="relative flex flex-col gap-4 pb-24">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 min-h-0 lg:items-start">
        <div className="flex flex-col min-w-0 space-y-4">
          <div className="rounded-xl border border-[var(--border)] bg-white dark:bg-gray-800 p-5 flex flex-col">
            <div className="flex items-center gap-2 mb-2">
              <input
                ref={nameInputRef}
                value={formName}
                onChange={(e) => {
                  const v = e.target.value;
                  nameValueRef.current = v;
                  setFormName(v);
                }}
                data-testid="agent-form-name"
                className="flex-1 min-w-0 text-base font-semibold text-[var(--text-primary)] bg-transparent border-none focus:ring-0 focus:outline-none px-0"
                placeholder="智能体名称"
              />
              <button type="button" onClick={copyName} className="p-1.5 rounded text-[var(--text-muted)] hover:bg-gray-100 dark:hover:bg-gray-700" title="复制名称"><IconCopy className="w-4 h-4" /></button>
            </div>
            <input
              value={formDesc}
              onChange={(e) => setFormDesc(e.target.value)}
              data-testid="agent-form-desc"
              className="w-full text-sm text-[var(--text-muted)] bg-transparent border-none focus:ring-0 focus:outline-none px-0 mb-4 placeholder-[var(--text-muted)]"
              placeholder="简短描述（可选）"
            />
            <input
              value={formResponsibility}
              onChange={(e) => setFormResponsibility(e.target.value)}
              className="w-full text-xs text-[var(--text-muted)] bg-transparent border border-[var(--border)] rounded-lg px-2 py-1.5 mb-4 placeholder-[var(--text-muted)]"
              placeholder="职责范围（可选，例如：仅负责规模化敏捷系统收入查询）"
            />

            <section className="mb-5">
              <div className="flex items-center justify-between gap-2 mb-2">
                <h3 className="text-sm font-medium text-[var(--text-primary)]">人设提示词</h3>
                <span className="text-xs text-[var(--text-muted)]">
                  {(formConfig.system_prompt || "").length} 字 · 约 {Math.ceil((formConfig.system_prompt || "").length / 4)} tokens
                </span>
              </div>
              <textarea
                value={formConfig.system_prompt || ""}
                onChange={(e) => setFormConfig({ ...formConfig, system_prompt: e.target.value })}
                data-testid="agent-form-system-prompt"
                rows={8}
                className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm resize-y bg-[var(--bg)]"
                placeholder="你是一位专业的智能体助手，负责…你具备以下能力：…"
              />
              <div className="mt-2 flex flex-wrap items-center gap-2">
                {PROMPT_VARIABLES.map((v) => (
                  <button
                    key={v}
                    type="button"
                    className="px-2 py-1 text-xs border border-[var(--border)] rounded hover:bg-gray-50 dark:hover:bg-gray-700"
                    onClick={() => insertPromptVariable("system_prompt", v)}
                  >
                    {v}
                  </button>
                ))}
                {!!(formConfig.system_prompt || "").trim() && (
                  <button
                    type="button"
                    className="px-2 py-1 text-xs border border-[var(--border)] rounded hover:bg-gray-50 dark:hover:bg-gray-700"
                    onClick={() => setShowSystemPromptPreview((v) => !v)}
                  >
                    {showSystemPromptPreview ? "收起预览" : "点击预览"}
                  </button>
                )}
                {formType === "video_gen_agent" && (
                  <button
                    type="button"
                    className="px-2 py-1 text-xs border border-[var(--primary)]/40 text-[var(--primary)] rounded hover:bg-[var(--primary)]/10"
                    onClick={fillRecommendedForVideoGenAgent}
                  >
                    一键填充文生视频模板
                  </button>
                )}
              </div>
              {!!(formConfig.system_prompt || "").trim() && showSystemPromptPreview && (
                <div className="mt-2 rounded border border-[var(--border)] bg-white dark:bg-gray-800 p-2">
                  <p className="text-xs text-[var(--text-muted)] mb-1">预览</p>
                  <MessageContent content={formConfig.system_prompt || ""} />
                </div>
              )}
            </section>

            <section className="mb-5">
              <h3 className="text-sm font-medium text-[var(--text-primary)] mb-2">对话交互</h3>
              <div className="mb-3">
                <label className="block text-xs text-[var(--text-muted)] mb-1">开场白文案</label>
                <textarea value={formConfig.opening_message || ""} onChange={(e) => setFormConfig({ ...formConfig, opening_message: e.target.value })} rows={3} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm resize-y" placeholder="我是你的智能助手，请问有什么可以帮您？" />
              </div>
              <div>
                <label className="block text-xs text-[var(--text-muted)] mb-1">开场白预设问题</label>
                <div className="flex flex-wrap gap-2 mb-2">
                  {openingQuestions.map((q) => (
                    <span key={q} className="inline-flex items-center gap-1 px-2 py-1 rounded bg-[var(--bg)] border border-[var(--border)] text-xs">
                      {q} <button type="button" onClick={() => removePresetQuestion(q)} className="hover:opacity-70" aria-label="移除">×</button>
                    </span>
                  ))}
                </div>
                <div className="flex gap-2">
                  <input value={newPresetQ} onChange={(e) => setNewPresetQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && (e.preventDefault(), addPresetQuestion(""))} className="flex-1 px-3 py-2 border border-[var(--border)] rounded-lg text-sm" placeholder="输入后回车添加" />
                  <button type="button" onClick={() => addPresetQuestion("")} className="flex items-center gap-1 px-3 py-2 text-sm border border-[var(--border)] rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700">
                    <IconPlus className="w-4 h-4" /> 添加
                  </button>
                </div>
              </div>
            </section>

            <section className="mb-5">
              <h3 className="text-sm font-medium text-[var(--text-primary)] mb-2">会话窗口</h3>
              <label className="inline-flex items-center gap-2 text-sm text-[var(--text-secondary)] cursor-pointer">
                <input
                  type="checkbox"
                  checked={!!formConfig.embed_default}
                  onChange={(e) => setFormConfig({ ...formConfig, embed_default: e.target.checked })}
                />
                默认打开：点击会话图标时默认打开本智能体对话
              </label>
              <p className="text-xs text-[var(--text-muted)] mt-1">仅一个实例可勾选，最新配置会覆盖其他实例的该项。</p>
            </section>

            <section>
              <h3 className="text-sm font-medium text-[var(--text-primary)] mb-2">人设形象</h3>
              <input value={formConfig.avatar || ""} onChange={(e) => setFormConfig({ ...formConfig, avatar: e.target.value })} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm mb-2" placeholder="图片链接，可选" />
              {(formConfig.avatar || "").trim() && (
                <img src={formConfig.avatar} alt="头像" className="w-14 h-14 rounded-full object-cover border border-[var(--border)]" onError={(e) => { (e.target as HTMLImageElement).style.display = "none"; }} />
              )}
            </section>
          </div>
        </div>

        <div className="flex flex-col min-w-0">
          <div className="rounded-xl border border-[var(--border)] bg-white dark:bg-gray-800 p-5">
            <h2 className="text-base font-semibold text-[var(--text-primary)] mb-4">编排设置</h2>
            <div className="space-y-5">
              {!!allowedBindingsError && !allowedBindingsLoading && (
                <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-600">
                  {allowedBindingsError}
                </div>
              )}
              <div>
                <label className="block text-sm text-[var(--text-secondary)] mb-2">类型</label>
                <select value={formType} onChange={(e) => setFormType(e.target.value)} disabled={isEdit} className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-[var(--bg)]">
                  {Object.entries(AGENT_TYPE_LABELS).map(([k, v]) => (
                    <option key={k} value={k}>{v}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-sm text-[var(--text-secondary)] mb-2">模型配置</label>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <select
                    value={formConfig.llm_model_id || ""}
                    onChange={(e) => setFormConfig({ ...formConfig, llm_model_id: e.target.value })}
                    className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-[var(--bg)]"
                  >
                    <option value="">默认模型（系统当前活动模型）</option>
                    {models.map((m) => (
                      <option key={m.model_id} value={m.model_id} title={m.model_name}>
                        {m.model_id} · {m.model_name}
                      </option>
                    ))}
                  </select>
                  {activeModelId && (() => {
                    const active = models.find((m) => m.model_id === activeModelId);
                    return active ? (
                      <p className="col-span-full text-xs text-[var(--text-muted)]" title={`当前活动模型: ${active.model_id} · ${active.model_name}`}>
                        当前活动模型: <span className="font-medium text-[var(--text-secondary)]">{active.model_id} · {active.model_name}</span>
                      </p>
                    ) : null;
                  })()}
                  <label className="inline-flex items-center gap-2 text-sm text-[var(--text-secondary)]">
                    <input
                      type="checkbox"
                      checked={!!formConfig.llm_multimodal_enabled}
                      onChange={(e) => setFormConfig({ ...formConfig, llm_multimodal_enabled: e.target.checked })}
                    />
                    启用多模态（图像/附件）
                  </label>
                </div>
                <p className="text-xs text-[var(--text-muted)] mt-1">
                  该配置会在执行本智能体时生效；若勾选多模态且当前模型不支持，会自动回退到支持多模态的模型。
                </p>
              </div>
              {supportsBinding("bound_mcp") && (
              <CapabilitySection
                title="MCP"
                summary={`已绑定 ${(formConfig.bound_mcp || []).length}`}
                open={openMcpSection}
                onToggle={() => setOpenMcpSection((v) => !v)}
              >
                <div>
                <div className="flex items-center justify-between gap-2 mb-2">
                  <label className="text-sm text-[var(--text-secondary)]">接入 MCP（已绑定 {(formConfig.bound_mcp || []).length}）</label>
                  {mcp.length > 3 && (
                    <button type="button" onClick={() => setExpandMcp((e) => !e)} className="flex items-center gap-1 text-xs text-[var(--primary)] hover:underline">
                      {expandMcp ? <><IconChevronUp className="w-3.5 h-3.5" /> 收起</> : <><IconPlus className="w-3.5 h-3.5" /> 选择</>}
                    </button>
                  )}
                </div>
                {expandMcp || mcp.length <= 3 ? (
                  <div className="max-h-28 overflow-y-auto flex flex-wrap gap-2">
                    {mcp.map((s) => (
                      <label key={s.id} className="inline-flex items-center gap-2 px-2.5 py-1.5 rounded-lg border border-[var(--border)] cursor-pointer text-sm hover:bg-gray-50 dark:hover:bg-gray-700/50 flex-shrink-0">
                        <input type="checkbox" checked={(formConfig.bound_mcp || []).includes(s.id)} onChange={() => toggleBound("bound_mcp", s.id)} />
                        {s.name}
                      </label>
                    ))}
                  </div>
                ) : (
                  <p className="text-sm text-[var(--text-muted)]">已选 {(formConfig.bound_mcp || []).length} 个，共 {mcp.length} 项 · 点击「选择」展开</p>
                )}
                {mcp.length === 0 && <span className="text-sm text-[var(--text-muted)]">暂无 MCP 服务</span>}
                <div className="mt-1.5 flex items-center gap-3 flex-wrap">
                  <Link href="/mcp" className="inline-flex items-center gap-1 text-xs text-[var(--primary)] hover:underline">
                    <IconPlus className="w-3.5 h-3.5" /> 添加 MCP 服务
                  </Link>
                  <button type="button" onClick={loadResources} className="text-xs text-[var(--text-muted)] hover:text-[var(--primary)] hover:underline">
                    刷新列表
                  </button>
                  <span className="text-xs text-[var(--text-muted)]">（在 MCP 服务页接入后，此处可选）</span>
                </div>
                {formType === "mcp_agent" && mcp.length > 0 && (
                  <p className="text-xs text-[var(--text-muted)] mt-1">当前为 MCP 智能体，请至少选择要使用的 MCP 服务。</p>
                )}
                </div>
              </CapabilitySection>
              )}
              {supportsBinding("bound_datasources") && (
              <CapabilitySection
                title="数据源"
                summary={`已绑定 ${(formConfig.bound_datasources || []).length}`}
                open={openDataSection}
                onToggle={() => setOpenDataSection((v) => !v)}
              >
                <div>
                <div className="flex items-center justify-between gap-2 mb-2">
                  <label className="text-sm text-[var(--text-secondary)]">数据（已绑定 {(formConfig.bound_datasources || []).length}）</label>
                  {datasources.length > 3 && (
                    <button type="button" onClick={() => setExpandData((e) => !e)} className="flex items-center gap-1 text-xs text-[var(--primary)] hover:underline">
                      {expandData ? <><IconChevronUp className="w-3.5 h-3.5" /> 收起</> : <><IconPlus className="w-3.5 h-3.5" /> 选择</>}
                    </button>
                  )}
                </div>
                {expandData || datasources.length <= 3 ? (
                  <div className="max-h-28 overflow-y-auto flex flex-wrap gap-2">
                    {datasources.map((d) => (
                      <label key={d.id} className="inline-flex items-center gap-2 px-2.5 py-1.5 rounded-lg border border-[var(--border)] cursor-pointer text-sm hover:bg-gray-50 dark:hover:bg-gray-700/50 flex-shrink-0">
                        <input type="checkbox" checked={(formConfig.bound_datasources || []).includes(d.id)} onChange={() => toggleBound("bound_datasources", d.id)} />
                        {d.name}
                      </label>
                    ))}
                  </div>
                ) : (
                  <p className="text-sm text-[var(--text-muted)]">已选 {(formConfig.bound_datasources || []).length} 个，共 {datasources.length} 项 · 点击「选择」展开</p>
                )}
                {datasources.length === 0 && <span className="text-sm text-[var(--text-muted)]">暂无数据源</span>}
                {(formConfig.bound_datasources || []).length > 0 && (
                  <div className="mt-2 space-y-2">
                    {(formConfig.bound_datasources || []).map((dsId) => (
                      <div key={dsId} className="rounded border border-[var(--border)] p-2">
                        <p className="text-xs font-medium text-[var(--text-secondary)]">
                          {datasources.find((d) => d.id === dsId)?.name || dsId}
                        </p>
                        <p className="text-xs text-[var(--text-muted)] mt-1">
                          Schema 摘要：{datasourceSchemaSummary[dsId] || "加载中..."}
                        </p>
                        <textarea
                          value={(formConfig.datasource_notes || {})[dsId] || ""}
                          onChange={(e) =>
                            setFormConfig({
                              ...formConfig,
                              datasource_notes: {
                                ...(formConfig.datasource_notes || {}),
                                [dsId]: e.target.value,
                              },
                            })
                          }
                          rows={2}
                          className="mt-1 w-full px-2 py-1.5 border border-[var(--border)] rounded text-xs resize-y"
                          placeholder="该数据源使用说明（会注入 prompt）"
                        />
                        <div className="mt-2">
                          <button
                            type="button"
                            onClick={() => {
                              const nextOpen = !datasourceSchemaOpen[dsId];
                              setDatasourceSchemaOpen((prev) => ({ ...prev, [dsId]: nextOpen }));
                              if (nextOpen) void loadDataSourceSchema(dsId);
                            }}
                            className="px-2 py-1 text-xs border border-[var(--border)] rounded hover:bg-gray-50 dark:hover:bg-gray-700"
                          >
                            {datasourceSchemaOpen[dsId] ? "收起 Schema" : "查看 Schema"}
                          </button>
                        </div>
                        {datasourceSchemaOpen[dsId] && (
                          <div className="mt-2 rounded border border-[var(--border)] p-2">
                            {datasourceSchemaLoading[dsId] ? (
                              <p className="text-xs text-[var(--text-muted)]">Schema 加载中...</p>
                            ) : (datasourceSchemaTables[dsId] || []).length === 0 ? (
                              <p className="text-xs text-[var(--text-muted)]">无可用表结构</p>
                            ) : (
                              <div className="grid grid-cols-1 lg:grid-cols-[220px_minmax(0,1fr)] gap-2">
                                <div className="max-h-48 overflow-y-auto space-y-1">
                                  {(datasourceSchemaTables[dsId] || []).map((table) => (
                                    <button
                                      key={table.name}
                                      type="button"
                                      onClick={() => setDatasourceSchemaTableOpen((prev) => ({ ...prev, [dsId]: table.name }))}
                                      className={`w-full text-left px-2 py-1.5 rounded border ${
                                        datasourceSchemaTableOpen[dsId] === table.name
                                          ? "border-[var(--primary)] bg-[var(--primary)]/10"
                                          : "border-transparent hover:border-[var(--border)]"
                                      }`}
                                    >
                                      <p className="text-xs font-mono text-[var(--text-primary)] truncate">{table.name}</p>
                                      <p className="text-[10px] text-[var(--text-muted)]">{(table.columns || []).length} 列</p>
                                    </button>
                                  ))}
                                </div>
                                <div className="min-w-0">
                                  {(() => {
                                    const activeName = datasourceSchemaTableOpen[dsId];
                                    const activeTable = (datasourceSchemaTables[dsId] || []).find((t) => t.name === activeName) || (datasourceSchemaTables[dsId] || [])[0];
                                    if (!activeTable) return null;
                                    return (
                                      <div>
                                        <div className="flex items-center justify-between gap-2 mb-1">
                                          <p className="text-xs font-medium text-[var(--text-secondary)] truncate">{activeTable.name}</p>
                                          <button
                                            type="button"
                                            onClick={() => void copySchemaForDatasourceTable(activeTable)}
                                            className="px-2 py-1 text-[10px] border border-[var(--border)] rounded"
                                          >
                                            复制
                                          </button>
                                        </div>
                                        <div className="max-h-48 overflow-y-auto border border-[var(--border)] rounded">
                                          {(activeTable.columns || []).map((col) => (
                                            <div key={col.name} className="grid grid-cols-[1fr_1fr_auto] gap-2 px-2 py-1 border-b border-gray-50 dark:border-gray-700 text-[10px]">
                                              <span className="font-mono text-[var(--text-primary)] truncate">{col.name}</span>
                                              <span className="text-[var(--text-secondary)] truncate">{col.type}</span>
                                              <span className="text-[var(--text-muted)]">{col.nullable ? "NULL" : "NOT NULL"}{(activeTable.primary_keys || []).includes(col.name) ? " · PK" : ""}</span>
                                            </div>
                                          ))}
                                        </div>
                                      </div>
                                    );
                                  })()}
                                </div>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
                </div>
              </CapabilitySection>
              )}
              {supportsBinding("bound_knowledge") && (
              <CapabilitySection
                title="知识库"
                summary={`已绑定 ${(formConfig.bound_knowledge || []).length}`}
                open={openKnowledgeSection}
                onToggle={() => setOpenKnowledgeSection((v) => !v)}
              >
                <div>
                <div className="flex items-center justify-between gap-2 mb-2">
                  <label className="text-sm text-[var(--text-secondary)]">知识（已绑定 {(formConfig.bound_knowledge || []).length}）</label>
                  {knowledge.length > 3 && (
                    <button type="button" onClick={() => setExpandKnowledge((e) => !e)} className="flex items-center gap-1 text-xs text-[var(--primary)] hover:underline">
                      {expandKnowledge ? <><IconChevronUp className="w-3.5 h-3.5" /> 收起</> : <><IconPlus className="w-3.5 h-3.5" /> 选择</>}
                    </button>
                  )}
                </div>
                {expandKnowledge || knowledge.length <= 3 ? (
                  <div className="max-h-28 overflow-y-auto flex flex-wrap gap-2">
                    {knowledge.map((k) => (
                      <label key={k} className="inline-flex items-center gap-2 px-2.5 py-1.5 rounded-lg border border-[var(--border)] cursor-pointer text-sm hover:bg-gray-50 dark:hover:bg-gray-700/50 flex-shrink-0">
                        <input type="checkbox" checked={(formConfig.bound_knowledge || []).includes(k)} onChange={() => toggleBound("bound_knowledge", k)} />
                        {k}
                      </label>
                    ))}
                  </div>
                ) : (
                  <p className="text-sm text-[var(--text-muted)]">已选 {(formConfig.bound_knowledge || []).length} 个，共 {knowledge.length} 项 · 点击「选择」展开</p>
                )}
                {knowledge.length === 0 && <span className="text-sm text-[var(--text-muted)]">暂无知识库</span>}
                </div>
              </CapabilitySection>
              )}
              {supportsBinding("bound_browser") && (
              <CapabilitySection
                title="老系统"
                summary={`已绑定 ${(formConfig.bound_browser || []).length}`}
                open={openBrowserSection}
                onToggle={() => setOpenBrowserSection((v) => !v)}
              >
                <div>
                <div className="flex items-center justify-between gap-2 mb-2">
                  <label className="text-sm text-[var(--text-secondary)]">绑定老系统（已绑定 {(formConfig.bound_browser || []).length}）</label>
                  {browser.length > 3 && (
                    <button type="button" onClick={() => setExpandBrowser((e) => !e)} className="flex items-center gap-1 text-xs text-[var(--primary)] hover:underline">
                      {expandBrowser ? <><IconChevronUp className="w-3.5 h-3.5" /> 收起</> : <><IconPlus className="w-3.5 h-3.5" /> 选择</>}
                    </button>
                  )}
                </div>
                {expandBrowser || browser.length <= 3 ? (
                  <div className="max-h-28 overflow-y-auto flex flex-wrap gap-2">
                    {browser.map((s) => (
                      <label key={s.id} className="inline-flex items-center gap-2 px-2.5 py-1.5 rounded-lg border border-[var(--border)] cursor-pointer text-sm hover:bg-gray-50 dark:hover:bg-gray-700/50 flex-shrink-0">
                        <input type="checkbox" checked={(formConfig.bound_browser || []).includes(s.id)} onChange={() => toggleBound("bound_browser", s.id)} />
                        {s.name}
                      </label>
                    ))}
                  </div>
                ) : (
                  <p className="text-sm text-[var(--text-muted)]">已选 {(formConfig.bound_browser || []).length} 个，共 {browser.length} 项 · 点击「选择」展开</p>
                )}
                {browser.length === 0 && <span className="text-sm text-[var(--text-muted)]">暂无老系统</span>}
                <div className="mt-1.5 flex items-center gap-3 flex-wrap">
                  <Link href="/browser-systems" className="inline-flex items-center gap-1 text-xs text-[var(--primary)] hover:underline">
                    <IconPlus className="w-3.5 h-3.5" /> 添加老系统
                  </Link>
                  <button type="button" onClick={loadResources} className="text-xs text-[var(--text-muted)] hover:text-[var(--primary)] hover:underline">
                    刷新列表
                  </button>
                  <span className="text-xs text-[var(--text-muted)]">（在「老系统」页接入后，此处可选）</span>
                </div>
                {formType === "browser_agent" && browser.length > 0 && (
                  <p className="text-xs text-[var(--text-muted)] mt-1">当前为浏览器智能体，请至少选择要操作的老系统。</p>
                )}
                </div>
              </CapabilitySection>
              )}
              {supportsBinding("bound_openclaw") && (
              <CapabilitySection
                title="OpenClaw"
                summary={`已绑定 ${(formConfig.bound_openclaw || []).length}`}
                open={openOpenclawSection}
                onToggle={() => setOpenOpenclawSection((v) => !v)}
              >
                <div>
                <div className="flex items-center justify-between gap-2 mb-2">
                  <label className="text-sm text-[var(--text-secondary)]">OpenClaw 系统（已绑定 {(formConfig.bound_openclaw || []).length}）</label>
                  {openclaw.length > 3 && (
                    <button type="button" onClick={() => setExpandOpenclaw((e) => !e)} className="flex items-center gap-1 text-xs text-[var(--primary)] hover:underline">
                      {expandOpenclaw ? <><IconChevronUp className="w-3.5 h-3.5" /> 收起</> : <><IconPlus className="w-3.5 h-3.5" /> 选择</>}
                    </button>
                  )}
                </div>
                {expandOpenclaw || openclaw.length <= 3 ? (
                  <div className="max-h-28 overflow-y-auto flex flex-wrap gap-2">
                    {openclaw.map((s) => (
                      <label key={s.id} className="inline-flex items-center gap-2 px-2.5 py-1.5 rounded-lg border border-[var(--border)] cursor-pointer text-sm hover:bg-gray-50 dark:hover:bg-gray-700/50 flex-shrink-0">
                        <input type="checkbox" checked={(formConfig.bound_openclaw || []).includes(s.id)} onChange={() => toggleBound("bound_openclaw", s.id)} />
                        {s.name}
                      </label>
                    ))}
                  </div>
                ) : (
                  <p className="text-sm text-[var(--text-muted)]">已选 {(formConfig.bound_openclaw || []).length} 个，共 {openclaw.length} 项 · 点击「选择」展开</p>
                )}
                {openclaw.length === 0 && <span className="text-sm text-[var(--text-muted)]">暂无 OpenClaw 系统</span>}
                <div className="mt-1.5 flex items-center gap-3 flex-wrap">
                  <button type="button" onClick={loadResources} className="text-xs text-[var(--text-muted)] hover:text-[var(--primary)] hover:underline">
                    刷新列表
                  </button>
                </div>
                </div>
              </CapabilitySection>
              )}
              <CapabilitySection
                title="技能"
                summary={`已配置 ${skillsArr.length}`}
                open={openSkillsSection}
                onToggle={() => setOpenSkillsSection((v) => !v)}
              >
                <div>
                <label className="block text-sm text-[var(--text-secondary)] mb-2">技能（Skills）</label>
                <p className="text-xs text-[var(--text-muted)] mb-2">支持名称、描述、操作手册、示例对话和关联能力。技能命中时会注入执行提示。</p>
                <div className="flex items-center justify-between gap-2 flex-wrap mb-2">
                  <span className="text-xs text-[var(--text-muted)]">已配置 {skillsArr.length} 个技能</span>
                  <div className="flex items-center gap-2 flex-wrap">
                    <input
                      ref={skillMdImportRef}
                      type="file"
                      accept=".md,text/markdown"
                      className="hidden"
                      onChange={(e) => {
                        importSkillFromMarkdown(e.target.files?.[0] || null);
                        e.currentTarget.value = "";
                      }}
                    />
                    <button
                      type="button"
                      onClick={() => skillMdImportRef.current?.click()}
                      className="px-2.5 py-2 text-xs border border-[var(--border)] rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700"
                    >
                      导入 .md
                    </button>
                    {formType === "db_agent" && skillsArr.length === 0 && (
                      <button type="button" onClick={fillRecommendedForDbAgent} className="flex items-center gap-1 px-3 py-2 text-sm bg-[var(--primary)]/10 text-[var(--primary)] border border-[var(--primary)]/30 rounded-lg hover:bg-[var(--primary)]/20">
                        一键填充推荐（查表 / 多表联查 / 分析）
                      </button>
                    )}
                    {formType === "browser_agent" && skillsArr.length === 0 && (
                      <button type="button" onClick={fillRecommendedForBrowserAgent} className="flex items-center gap-1 px-3 py-2 text-sm bg-[var(--primary)]/10 text-[var(--primary)] border border-[var(--primary)]/30 rounded-lg hover:bg-[var(--primary)]/20">
                        一键填充推荐（打开系统 / 抓取 / 导航）
                      </button>
                    )}
                    <select
                      className="px-2.5 py-2 text-xs border border-[var(--border)] rounded-lg bg-[var(--bg)]"
                      defaultValue=""
                      onChange={(e) => {
                        if (e.target.value) {
                          addSkillFromTemplate(e.target.value);
                          e.target.value = "";
                        }
                      }}
                    >
                      <option value="">从模板创建</option>
                      {SKILL_TEMPLATES.map((t) => (
                        <option key={t.id} value={t.id}>{t.label}</option>
                      ))}
                    </select>
                  </div>
                </div>
                <div className="rounded-xl border border-[var(--border)] bg-[var(--bg)] mb-2">
                  {skillsArr.length === 0 ? (
                    <div className="p-4 text-sm text-[var(--text-muted)]">暂无技能，点击下方「添加技能」开始配置。</div>
                  ) : (
                    <div className="grid grid-cols-1 lg:grid-cols-[280px_minmax(0,1fr)]">
                      <div className="border-b lg:border-b-0 lg:border-r border-[var(--border)]">
                        <div className="max-h-80 overflow-y-auto p-2 space-y-1">
                          {skillsArr.map((s, index) => {
                            const summary = (s.description || "").trim();
                            const isActive = index === activeSkillIndex;
                            return (
                              <div
                                key={index}
                                className={`w-full text-left p-2.5 rounded-lg border transition-colors ${
                                  isActive
                                    ? "border-[var(--primary)]/60 bg-[var(--primary)]/10"
                                    : "border-transparent hover:border-[var(--border)] hover:bg-gray-50 dark:hover:bg-gray-700/40"
                                }`}
                              >
                                <div className="flex items-start justify-between gap-2">
                                  <button
                                    type="button"
                                    onClick={() => setExpandedSkillIndex(index)}
                                    className="min-w-0 flex-1 text-left"
                                  >
                                    <p className="text-sm font-medium text-[var(--text-primary)] truncate">{s.name || `未命名技能 ${index + 1}`}</p>
                                    <p className="mt-1 text-xs text-[var(--text-muted)] line-clamp-2">{summary || "暂无描述"}</p>
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => enterSkillTest(index)}
                                    className="px-1.5 py-1 text-[10px] rounded border border-[var(--border)] text-[var(--text-muted)] hover:text-[var(--primary)]"
                                  >
                                    测试
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => removeSkill(index)}
                                    className="p-1.5 text-[var(--text-muted)] hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 rounded"
                                    aria-label="移除技能"
                                  >
                                    ×
                                  </button>
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                      <div className="p-3 space-y-2">
                        <label className="block text-xs text-[var(--text-muted)]">技能名称</label>
                        <input
                          type="text"
                          value={activeSkill?.name || ""}
                          onChange={(e) => activeSkillIndex !== null && updateSkill(activeSkillIndex, "name", e.target.value)}
                          placeholder="技能名称（必填）"
                          className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm"
                        />
                        <label className="block text-xs text-[var(--text-muted)] mt-2">技能描述</label>
                        <textarea
                          value={activeSkill?.description ?? ""}
                          onChange={(e) => activeSkillIndex !== null && updateSkill(activeSkillIndex, "description", e.target.value)}
                          placeholder="技能描述（选填，如：可查询驾车、公交、步行路线，支持多城市）"
                          rows={6}
                          className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm resize-y"
                        />
                        <div className="mt-2 flex items-center justify-between gap-2">
                          <label className="block text-xs text-[var(--text-muted)]">操作手册（Markdown）</label>
                          <div className="flex items-center gap-2">
                            <input
                              type="file"
                              accept=".md,text/markdown"
                              className="text-xs"
                              onChange={(e) => activeSkillIndex !== null && importSkillMarkdown(activeSkillIndex, e.target.files?.[0] || null)}
                            />
                            <button
                              type="button"
                              className="text-xs text-[var(--primary)] hover:underline"
                              onClick={() => insertPromptVariable("instructions", "{{数据源列表}}")}
                            >
                              插入变量
                            </button>
                          </div>
                        </div>
                        <textarea
                          value={activeSkill?.instructions ?? ""}
                          onChange={(e) => activeSkillIndex !== null && updateSkill(activeSkillIndex, "instructions", e.target.value)}
                          placeholder={"示例：\n1. 先到 {{数据源列表}} 查询\n2. 过滤后按字段映射输出"}
                          rows={8}
                          className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm resize-y font-mono"
                        />
                        <div className="flex flex-wrap items-center gap-2">
                          {PROMPT_VARIABLES.map((v) => (
                            <button
                              key={v}
                              type="button"
                              className="px-2 py-1 text-xs border border-[var(--border)] rounded hover:bg-gray-50 dark:hover:bg-gray-700"
                              onClick={() => insertPromptVariable("instructions", v)}
                            >
                              {v}
                            </button>
                          ))}
                          {!!(activeSkill?.instructions || "").trim() && (
                            <button
                              type="button"
                              className="px-2 py-1 text-xs border border-[var(--border)] rounded hover:bg-gray-50 dark:hover:bg-gray-700"
                              onClick={() => setShowSkillManualPreview((v) => !v)}
                            >
                              {showSkillManualPreview ? "收起预览" : "点击预览"}
                            </button>
                          )}
                        </div>
                        {!!(activeSkill?.instructions || "").trim() && showSkillManualPreview && (
                          <div className="rounded border border-[var(--border)] bg-white dark:bg-gray-800 p-2">
                            <p className="text-xs text-[var(--text-muted)] mb-1">手册预览</p>
                            <MessageContent content={activeSkill?.instructions || ""} />
                          </div>
                        )}

                        <div className="mt-3">
                          <div className="flex items-center justify-between">
                            <label className="block text-xs text-[var(--text-muted)]">示例对话（Few-shot）</label>
                            <button
                              type="button"
                              className="text-xs text-[var(--primary)] hover:underline"
                              onClick={() => activeSkillIndex !== null && addSkillExample(activeSkillIndex)}
                            >
                              + 添加示例
                            </button>
                          </div>
                          <div className="mt-2 space-y-2">
                            {(activeSkill?.examples || []).map((ex, exIndex) => (
                              <div key={exIndex} className="rounded border border-[var(--border)] p-2 space-y-2">
                                <input
                                  value={ex.user || ""}
                                  onChange={(e) => activeSkillIndex !== null && updateSkillExample(activeSkillIndex, exIndex, "user", e.target.value)}
                                  placeholder="用户输入"
                                  className="w-full px-2 py-1.5 border border-[var(--border)] rounded text-xs"
                                />
                                <textarea
                                  value={ex.assistant || ""}
                                  onChange={(e) => activeSkillIndex !== null && updateSkillExample(activeSkillIndex, exIndex, "assistant", e.target.value)}
                                  placeholder="期望行为/输出"
                                  rows={2}
                                  className="w-full px-2 py-1.5 border border-[var(--border)] rounded text-xs resize-y"
                                />
                                <button
                                  type="button"
                                  className="text-xs text-red-500 hover:underline"
                                  onClick={() => activeSkillIndex !== null && removeSkillExample(activeSkillIndex, exIndex)}
                                >
                                  删除示例
                                </button>
                              </div>
                            ))}
                          </div>
                        </div>

                        <div className="mt-3">
                          <label className="block text-xs text-[var(--text-muted)] mb-1">关联能力（优先使用）</label>
                          {capabilityBindingOptions.length === 0 ? (
                            <p className="text-xs text-[var(--text-muted)]">请先在上方绑定能力后再关联到技能。</p>
                          ) : (
                            <div className="flex flex-wrap gap-2">
                              {capabilityBindingOptions.map((b) => {
                                const checked = !!(activeSkill?.bindings || []).find((x) => x.type === b.type && x.id === b.id);
                                return (
                                  <label key={`${b.type}:${b.id}`} className="inline-flex items-center gap-1.5 px-2 py-1 rounded border border-[var(--border)] text-xs">
                                    <input
                                      type="checkbox"
                                      checked={checked}
                                      onChange={() => activeSkillIndex !== null && toggleSkillBinding(activeSkillIndex, { type: b.type, id: b.id })}
                                    />
                                    {b.label}
                                  </label>
                                );
                              })}
                            </div>
                          )}
                        </div>
                      </div>
                    </div>
                  )}
                </div>
                <div className="flex items-center gap-2 flex-wrap">
                  <button type="button" onClick={addSkill} className="flex items-center gap-1 px-3 py-2 text-sm border border-[var(--border)] rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700">
                    <IconPlus className="w-4 h-4" /> 添加技能
                  </button>
                </div>
                </div>
              </CapabilitySection>
              {supportsBinding("bound_apaas") && (
              <CapabilitySection
                title="aPaaS"
                summary={`已绑定 ${(formConfig.bound_apaas || []).length}`}
                open={openApaasSection}
                onToggle={() => setOpenApaasSection((v) => !v)}
              >
                <div>
                <div className="flex items-center justify-between gap-2 mb-2">
                  <label className="text-sm text-[var(--text-secondary)]">绑定 aPaaS（已绑定 {(formConfig.bound_apaas || []).length}）</label>
                  {apaas.length > 3 && (
                    <button type="button" onClick={() => setExpandApaas((e) => !e)} className="flex items-center gap-1 text-xs text-[var(--primary)] hover:underline">
                      {expandApaas ? <><IconChevronUp className="w-3.5 h-3.5" /> 收起</> : <><IconPlus className="w-3.5 h-3.5" /> 选择</>}
                    </button>
                  )}
                </div>
                {expandApaas || apaas.length <= 3 ? (
                  <div className="max-h-40 overflow-y-auto flex flex-wrap gap-2">
                    {apaas.map((s) => (
                      <label key={s.id} className="inline-flex items-center gap-2 px-2.5 py-1.5 rounded-lg border border-[var(--border)] cursor-pointer text-sm hover:bg-gray-50 dark:hover:bg-gray-700/50 flex-shrink-0">
                        <input type="checkbox" checked={(formConfig.bound_apaas || []).includes(s.id)} onChange={() => toggleBound("bound_apaas", s.id)} />
                        {s.name}
                      </label>
                    ))}
                  </div>
                ) : (
                  <p className="text-sm text-[var(--text-muted)]">已选 {(formConfig.bound_apaas || []).length} 个，共 {apaas.length} 项 · 点击「选择」展开</p>
                )}
                {apaas.length === 0 && <span className="text-sm text-[var(--text-muted)]">暂无 aPaaS 系统</span>}
                <div className="mt-1.5 flex items-center gap-3 flex-wrap">
                  <Link href="/apaas-systems" className="inline-flex items-center gap-1 text-xs text-[var(--primary)] hover:underline">
                    <IconPlus className="w-3.5 h-3.5" /> 添加 aPaaS 系统
                  </Link>
                  <button type="button" onClick={loadResources} className="text-xs text-[var(--text-muted)] hover:text-[var(--primary)] hover:underline">
                    刷新列表
                  </button>
                </div>
                {(formConfig.bound_apaas || []).length > 1 && apaasMergedSkills.length > 0 && (
                  <div className="mt-3 rounded-lg border border-[var(--border)] p-3 bg-[var(--bg)]">
                    <p className="text-xs font-medium text-[var(--text-secondary)]">全局 Skill 选择（一次配置，多系统生效）</p>
                    <p className="text-[10px] text-[var(--text-muted)] mt-1">按技能名称全局限制，适用于所有已绑定 aPaaS 系统。未勾选=全部可用。</p>
                    <div className="mt-2 max-h-36 overflow-y-auto flex flex-wrap gap-2">
                      {Array.from(new Set(apaasMergedSkills.map((s) => String(s.name || "").trim()).filter(Boolean))).map((name) => {
                        const checked = (formConfig.bound_skills || []).includes(`name:${name}`);
                        return (
                          <label key={`global-skill-${name}`} className="inline-flex items-center gap-1.5 px-2 py-1 rounded border border-[var(--border)] text-xs cursor-pointer hover:bg-gray-50 dark:hover:bg-gray-700/40">
                            <input type="checkbox" checked={checked} onChange={() => toggleGlobalSkillByName(name)} />
                            <span>{name}</span>
                            <span className="text-[10px] text-[var(--text-muted)]">全局</span>
                          </label>
                        );
                      })}
                    </div>
                  </div>
                )}
                {(formConfig.bound_apaas || []).length > 0 && (
                  <div className="mt-3 space-y-3">
                    {(formConfig.bound_apaas || []).map((sid) => {
                      const system = apaas.find((x) => x.id === sid);
                      const menus = apaasMenusBySystem[sid] || [];
                      const skills = apaasSkillsBySystem[sid] || [];
                      const boundMenus = (formConfig.bound_apaas_menus || {})[sid] || [];
                      const displayMenus: APaaSMenuItem[] =
                        menus.length > 0
                          ? menus
                          : boundMenus.map((name, idx) => ({
                              id: `saved-${sid}-${idx}`,
                              menuName: name,
                              menuType: "SAVED",
                              formId: "",
                              path: name,
                            }));
                      const categories = skills.reduce<Record<string, APaaSSkillItem[]>>((acc, s) => {
                        const key = String(s.category || "other");
                        if (!acc[key]) acc[key] = [];
                        acc[key].push(s);
                        return acc;
                      }, {});
                      const panelOpen = apaasPanelOpenBySystem[sid] ?? true;
                      const skillExpanded = apaasSkillExpandBySystem[sid] ?? true;
                      return (
                        <div key={sid} className="rounded-lg border border-[var(--border)] p-3 bg-[var(--bg)]">
                          <div className="flex items-center justify-between gap-2">
                            <div>
                              <p className="text-sm font-medium text-[var(--text-primary)]">{system?.name || sid}</p>
                              <p className="text-xs text-[var(--text-muted)]">{sid}</p>
                            </div>
                            <div className="flex items-center gap-2">
                              <button
                                type="button"
                                onClick={() => void loadApaasMenusAndSkills(sid)}
                                className="px-2 py-1 text-xs border border-[var(--border)] rounded hover:bg-gray-50 dark:hover:bg-gray-700"
                              >
                                刷新菜单/技能
                              </button>
                              <button
                                type="button"
                                onClick={() => setApaasPanelOpenBySystem((prev) => ({ ...prev, [sid]: !panelOpen }))}
                                className="px-2 py-1 text-xs border border-[var(--border)] rounded hover:bg-gray-50 dark:hover:bg-gray-700"
                              >
                                {panelOpen ? "收起" : "展开"}
                              </button>
                            </div>
                          </div>
                          {apaasLoadingBySystem[sid] && (
                            <p className="mt-2 text-xs text-[var(--text-muted)]">加载中...</p>
                          )}
                          {apaasErrorBySystem[sid] && (
                            <p className="mt-2 text-xs text-red-500">
                              {apaasErrorBySystem[sid]}
                              {boundMenus.length > 0 ? "（当前显示的是已保存菜单快照）" : ""}
                            </p>
                          )}
                          {panelOpen && (
                            <div className="mt-3 space-y-3">
                              <div>
                                <div className="flex items-center justify-between gap-2 mb-1">
                                  <p className="text-xs font-medium text-[var(--text-secondary)]">菜单白名单（实例级）</p>
                                  <button
                                    type="button"
                                    onClick={() => clearApaasMenuBinding(sid)}
                                    className="text-[10px] text-[var(--text-muted)] hover:text-[var(--primary)] hover:underline"
                                  >
                                    使用系统默认
                                  </button>
                                </div>
                                <p className="text-[10px] text-[var(--text-muted)] mb-1">
                                  {boundMenus.length > 0 ? `已选择 ${boundMenus.length} 个菜单` : "未选择菜单时将使用系统默认 allowed_menus"}
                                </p>
                                {displayMenus.length === 0 ? (
                                  <p className="text-xs text-[var(--text-muted)]">暂无菜单数据</p>
                                ) : (
                                  <div className="max-h-48 overflow-y-auto rounded border border-[var(--border)] divide-y divide-gray-50 dark:divide-gray-700">
                                    {displayMenus.map((m) => {
                                      const name = String(m.menuName || "").trim();
                                      if (!name) return null;
                                      const depth = Math.max(0, String(m.path || "").split("/").filter(Boolean).length - 1);
                                      const checked = boundMenus.includes(name);
                                      return (
                                        <label
                                          key={`${sid}:${m.id}:${name}`}
                                          className="flex items-center gap-2 px-2 py-1.5 text-xs cursor-pointer hover:bg-gray-50 dark:hover:bg-gray-700/40"
                                          style={{ paddingLeft: `${8 + depth * 14}px` }}
                                        >
                                          <input
                                            type="checkbox"
                                            checked={checked}
                                            onChange={() => toggleApaasMenuBinding(sid, name)}
                                          />
                                          <span className="font-medium text-[var(--text-primary)]">{name}</span>
                                          <span className="px-1 py-0.5 rounded bg-[var(--bg-white)] border border-[var(--border)] text-[10px] text-[var(--text-muted)]">
                                            {m.menuType || "UNKNOWN"}
                                          </span>
                                        </label>
                                      );
                                    })}
                                  </div>
                                )}
                              </div>
                              <div>
                                <div className="flex items-center justify-between gap-2 mb-1">
                                  <p className="text-xs font-medium text-[var(--text-secondary)]">Skill 白名单（实例级）</p>
                                  <button
                                    type="button"
                                    onClick={() => setApaasSkillExpandBySystem((prev) => ({ ...prev, [sid]: !skillExpanded }))}
                                    className="text-[10px] text-[var(--text-muted)] hover:text-[var(--primary)] hover:underline"
                                  >
                                    {skillExpanded ? "收起列表" : "展开列表"}
                                  </button>
                                </div>
                                <p className="text-[10px] text-[var(--text-muted)] mb-1">
                                  不勾选任何 Skill = 默认全部可用
                                </p>
                                {skillExpanded && (
                                  <>
                                    {skills.length === 0 ? (
                                      <p className="text-xs text-[var(--text-muted)]">暂无技能数据</p>
                                    ) : (
                                      <div className="space-y-2">
                                        {Object.entries(categories).map(([cat, items]) => (
                                          <div key={`${sid}:${cat}`} className="rounded border border-[var(--border)]">
                                            <div className="px-2 py-1 text-[10px] font-medium text-[var(--text-secondary)] bg-[var(--bg)]">
                                              {APAAS_SKILL_CATEGORY_LABEL[cat] || cat}
                                            </div>
                                            <div className="divide-y divide-gray-50 dark:divide-gray-700">
                                              {items.map((s) => {
                                                const checked = isSkillBound(s);
                                                return (
                                                  <label key={s.id} className="block px-2 py-1.5 cursor-pointer hover:bg-gray-50 dark:hover:bg-gray-700/40">
                                                    <div className="flex items-start gap-2">
                                                      <input
                                                        type="checkbox"
                                                        className="mt-0.5"
                                                        checked={checked}
                                                        onChange={() => toggleBoundSkill(s.id)}
                                                      />
                                                      <div className="min-w-0">
                                                        <div className="flex items-center gap-1.5 flex-wrap">
                                                          <span className="text-xs font-medium text-[var(--text-primary)]">{s.name || s.id}</span>
                                                          {(s.operations || []).map((op) => (
                                                            <span key={`${s.id}:${op}`} className="px-1 py-0.5 rounded text-[10px] bg-[var(--bg)] border border-[var(--border)] text-[var(--text-muted)]">
                                                              {op}
                                                            </span>
                                                          ))}
                                                          {String(s.risk_level || "").toLowerCase() === "high" && (
                                                            <span className="px-1 py-0.5 rounded text-[10px] bg-red-50 border border-red-200 text-red-600">
                                                              高风险
                                                            </span>
                                                          )}
                                                        </div>
                                                        {s.description && (
                                                          <p className="text-[10px] text-[var(--text-muted)] mt-0.5">{s.description}</p>
                                                        )}
                                                      </div>
                                                    </div>
                                                  </label>
                                                );
                                              })}
                                            </div>
                                          </div>
                                        ))}
                                      </div>
                                    )}
                                  </>
                                )}
                              </div>
                            </div>
                          )}
                        </div>
                      );
                    })}
                    <div className="rounded border border-[var(--border)] p-2 text-xs text-[var(--text-muted)]">
                      当前实例级 Skill 选择：{(formConfig.bound_skills || []).length > 0 ? `${(formConfig.bound_skills || []).length} 个` : "全部可用（未限制）"}
                      {apaasMergedSkills.length > 0 && (
                        <span className="ml-2">（候选总数 {apaasMergedSkills.length}）</span>
                      )}
                    </div>
                  </div>
                )}
                {formType === "apaas_agent" && apaas.length > 0 && (
                  <p className="text-xs text-[var(--text-muted)] mt-1">当前为 aPaaS 智能体，请至少选择要使用的 aPaaS 系统。</p>
                )}
                </div>
              </CapabilitySection>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="sticky bottom-0 z-30">
        <div className="rounded-xl border border-[var(--border)] bg-[var(--bg)]/95 backdrop-blur supports-[backdrop-filter]:bg-[var(--bg)]/82 px-4 py-3">
          <div className="flex items-center justify-between gap-3 flex-wrap">
            <button
              type="button"
              onClick={() => setPreviewDrawerOpen(true)}
              className="inline-flex items-center gap-2 px-3 py-2 text-sm border border-[var(--border)] rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700"
            >
              <IconChat className="w-4 h-4" />
              {previewDrawerOpen ? "调试抽屉已打开" : "打开调试与预览"}
            </button>
            <div className="flex items-center justify-end gap-2 flex-wrap">
            {isEdit && onReset && (
              <button type="button" onClick={onReset} className="px-4 py-2 text-sm text-[var(--text-secondary)] border border-[var(--border)] rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700">
                重置
              </button>
            )}
            <button type="button" onClick={onCancel} className="px-4 py-2 text-sm text-[var(--text-secondary)] border border-[var(--border)] rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700">
              取消
            </button>
            <button
              type="button"
              onClick={save}
              disabled={saving}
              data-testid="agent-form-save"
              className="px-4 py-2 text-sm bg-[var(--primary)] text-white rounded-lg disabled:opacity-50 flex items-center gap-2"
            >
              {saving && <IconLoader className="w-4 h-4" />}
              {saving ? "保存中…" : "保存"}
            </button>
            {isEdit && onPublish && (
              <button type="button" onClick={onPublish} className="px-4 py-2 text-sm bg-green-600 text-white rounded-lg hover:bg-green-700">
                发布
              </button>
            )}
            </div>
          </div>
        </div>
      </div>

      {previewDrawerOpen && (
        <>
          <button
            type="button"
            aria-label="关闭调试抽屉"
            onClick={() => setPreviewDrawerOpen(false)}
            className="fixed inset-0 z-40 bg-slate-950/45"
          />
          <aside className="fixed inset-y-0 right-0 z-50 w-full max-w-[460px] p-4">
            <div className="h-full rounded-2xl border border-[var(--border)] bg-white dark:bg-gray-800 shadow-2xl flex flex-col min-h-0">
              <div className="flex items-center justify-between p-4 border-b border-[var(--border)] flex-shrink-0">
                <h2 className="text-base font-semibold text-[var(--text-primary)]">调试与预览</h2>
                <div className="flex items-center gap-3">
                  {previewSkillMode !== null && (
                    <button
                      type="button"
                      onClick={() => setPreviewSkillMode(null)}
                      className="text-sm text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                    >
                      退出技能限定
                    </button>
                  )}
                  {isEdit && instance && (
                    <button type="button" onClick={newConversation} className="text-sm text-[var(--primary)] hover:underline">新对话</button>
                  )}
                  <button
                    type="button"
                    onClick={() => setPreviewDrawerOpen(false)}
                    className="inline-flex items-center gap-1 text-sm text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  >
                    <IconChevronLeft className="w-4 h-4" /> 收起
                  </button>
                </div>
              </div>
              {isEdit && instance ? (
                <>
                  <div className="flex-1 min-h-0 overflow-y-auto p-4 space-y-3">
                    {formType === "apaas_agent" && (formConfig.bound_apaas || []).length > 0 && (
                      <p className="text-xs text-amber-600 dark:text-amber-400 bg-amber-50 dark:bg-amber-900/20 rounded-lg px-3 py-2">
                        调试使用<strong>已保存</strong>的配置。若刚修改了 aPaaS 绑定或菜单，请先点击「保存」后再试，否则可能报「未绑定可用的 aPaaS 系统」。
                      </p>
                    )}
                    {previewSkillMode !== null && (
                      <div className="rounded-lg border border-[var(--primary)]/40 bg-[var(--primary)]/8 p-2">
                        <p className="text-xs text-[var(--primary)]">
                          当前仅测试技能：{skillsArr[previewSkillMode]?.name || `技能 ${previewSkillMode + 1}`}
                        </p>
                        {(skillsArr[previewSkillMode]?.examples || []).length > 0 && (
                          <div className="mt-2 flex flex-wrap gap-2">
                            {(skillsArr[previewSkillMode]?.examples || [])
                              .filter((x) => (x.user || "").trim())
                              .slice(0, 4)
                              .map((x, idx) => (
                                <button
                                  key={`skill-ex-${idx}`}
                                  type="button"
                                  onClick={() => runPreview(x.user)}
                                  className="px-2 py-1 rounded border border-[var(--primary)]/30 text-xs text-[var(--primary)] hover:bg-[var(--primary)]/10"
                                >
                                  {x.user}
                                </button>
                              ))}
                          </div>
                        )}
                      </div>
                    )}
                    {previewMessages.length === 0 ? (
                      <>
                        {openingMessage && (
                          <div className="flex gap-3">
                            {(formConfig.avatar || "").trim() ? (
                              <img src={formConfig.avatar} alt="" className="w-9 h-9 rounded-full object-cover border border-[var(--border)] flex-shrink-0" />
                            ) : (
                              <div className="w-9 h-9 rounded-full bg-[var(--primary)]/20 flex items-center justify-center flex-shrink-0" />
                            )}
                            <div className="flex-1 min-w-0 px-3 py-2 rounded-lg bg-[var(--bg)] border border-[var(--border)] text-sm text-[var(--text-primary)]">
                              <MessageContent content={openingMessage} />
                            </div>
                          </div>
                        )}
                        {openingQuestions.length > 0 && (
                          <div className="flex flex-wrap gap-2">
                            {openingQuestions.map((q) => (
                              <button key={q} type="button" onClick={() => runPreview(q)} className="px-3 py-1.5 rounded-lg border border-[var(--primary)] text-[var(--primary)] text-sm hover:bg-[var(--primary)]/10">
                                {q}
                              </button>
                            ))}
                          </div>
                        )}
                        {!openingMessage && openingQuestions.length === 0 && (
                          <p className="text-sm text-[var(--text-muted)]">配置开场白或预设问题后，将在此展示。也可直接输入消息试聊。</p>
                        )}
                      </>
                    ) : null}
                    {previewMessages.map((m, i) => (
                      <div key={i} className={m.role === "user" ? "flex justify-end" : "flex justify-start"}>
                        <div className={`max-w-[85%] px-3 py-2 rounded-lg text-sm ${m.role === "user" ? "bg-[var(--primary)] text-white whitespace-pre-wrap" : "bg-[var(--bg)] border border-[var(--border)] text-[var(--text-primary)]"}`}>
                          {m.role === "assistant" ? <MessageContent content={m.content} /> : m.content}
                        </div>
                      </div>
                    ))}
                    {previewLoading && (
                      <div className="flex justify-start">
                        <div className="px-3 py-2 rounded-lg text-sm text-[var(--text-muted)] bg-[var(--bg)] border border-[var(--border)]">思考中…</div>
                      </div>
                    )}
                  </div>
                  <div className="p-4 pt-2 flex gap-2 flex-shrink-0 border-t border-[var(--border)]">
                    <input value={previewInput} onChange={(e) => setPreviewInput(e.target.value)} onKeyDown={(e) => e.key === "Enter" && !e.shiftKey && runPreview()} className="flex-1 px-4 py-2.5 border border-[var(--border)] rounded-lg text-sm" placeholder="有问题尽管问我~输入@引用文件" />
                    <button type="button" className="p-2.5 border border-[var(--border)] rounded-lg text-[var(--text-muted)] hover:bg-gray-50 dark:hover:bg-gray-700" title="附件"><IconPaperclip className="w-4 h-4" /></button>
                    <button type="button" onClick={() => runPreview()} disabled={previewLoading || !previewInput.trim()} className="px-4 py-2.5 bg-[var(--primary)] text-white rounded-lg flex items-center justify-center disabled:opacity-50" title="发送">
                      <IconSend className="w-4 h-4" />
                    </button>
                  </div>
                </>
              ) : (
                <div className="flex-1 p-4 flex flex-col justify-center gap-4">
                  <div className="space-y-3">
                    <div className="flex justify-start">
                      <div className="max-w-[85%] px-3 py-2 rounded-lg text-sm bg-[var(--bg)] border border-[var(--border)] text-[var(--text-primary)]">
                        你好，我是你的智能体助手。你可以先让我自我介绍一下能力边界。
                      </div>
                    </div>
                    <div className="flex justify-end">
                      <div className="max-w-[85%] px-3 py-2 rounded-lg text-sm bg-[var(--primary)]/15 text-[var(--text-primary)]">
                        帮我试一条开场欢迎语
                      </div>
                    </div>
                  </div>
                  <p className="text-sm text-[var(--text-muted)]">
                    保存创建后，可在这里实时调试回复风格、开场白和预设问题。
                  </p>
                </div>
              )}
            </div>
          </aside>
        </>
      )}
    </div>
  );
}
