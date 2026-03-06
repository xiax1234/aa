"use client";

import { useRef, useEffect, useState, Component, type ReactNode } from "react";
import type { ChartData } from "@/lib/api";
import { ResultErrorCard } from "@/components/ResultErrorCard";
import { useToast } from "@/components/Toast";
import { IconCopy } from "@/components/icons";

/** 捕获图表渲染抛错，展示可读错误卡片，避免整条消息白屏 */
class ChartErrorBoundary extends Component<{ children: ReactNode; chartSummary?: string }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  render() {
    if (this.state.error) {
      return (
        <ResultErrorCard
          title="图表渲染异常"
          detail={this.state.error.message}
          rawSummary={this.props.chartSummary}
        />
      );
    }
    return this.props.children;
  }
}

// 动态导入 ECharts 以避免 SSR 问题
let echarts: any = null;

interface ChartThemeTokens {
  isDark: boolean;
  textPrimary: string;
  textSecondary: string;
  border: string;
  bg: string;
  primary: string;
}

function toNumber(v: unknown): number | null {
  if (typeof v === "number" && Number.isFinite(v)) return v;
  if (typeof v === "string") {
    const n = Number(v.replace(/,/g, "").trim());
    if (Number.isFinite(n)) return n;
  }
  return null;
}

function normalizeCartesianData(data: any): { categories: string[]; series: Array<{ name: string; data: number[] }> } {
  if (data == null || typeof data !== "object") {
    return { categories: [], series: [] };
  }
  const rawCategories = Array.isArray(data.categories) ? data.categories : [];
  const rawSeries = Array.isArray(data.series) ? data.series : [];

  // 兼容 data.items=[{name,value}] 的简化结构
  if (rawSeries.length === 0 && Array.isArray(data.items)) {
    const categories = data.items.map((x: any) => String(x?.name ?? ""));
    const values = data.items.map((x: any) => toNumber(x?.value) ?? 0);
    return { categories, series: [{ name: "数量", data: values }] };
  }

  let categories = rawCategories.map((x: any) => String(x ?? ""));
  const series: Array<{ name: string; data: number[] }> = rawSeries.map((s: any, idx: number) => {
    const name = String(s?.name ?? `系列${idx + 1}`);
    const rawData = s?.data;
    if (Array.isArray(rawData)) {
      return { name, data: rawData.map((v: any) => toNumber(v) ?? 0) };
    }
    // 兼容 data 为对象映射：{A: 10, B: 20}
    if (rawData && typeof rawData === "object") {
      const keys: string[] = Object.keys(rawData as Record<string, unknown>);
      if (categories.length === 0) categories = keys;
      const vals = (categories.length > 0 ? categories : keys).map((k: string) => toNumber(rawData[k]) ?? 0);
      return { name, data: vals };
    }
    const n = toNumber(rawData);
    return { name, data: n === null ? [] : [n] };
  });

  if (categories.length === 0 && series.length > 0) {
    const maxLen = Math.max(...series.map((s) => s.data.length), 0);
    categories = Array.from({ length: maxLen }, (_, i) => `#${i + 1}`);
  }

  return { categories, series };
}

function getCssVar(name: string, fallback: string): string {
  if (typeof window === "undefined") return fallback;
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

function getChartTokens(isDark: boolean): ChartThemeTokens {
  return {
    isDark,
    textPrimary: getCssVar("--text-primary", isDark ? "#f1f5f9" : "#0f172a"),
    textSecondary: getCssVar("--text-secondary", isDark ? "#94a3b8" : "#475569"),
    border: getCssVar("--border", isDark ? "#334155" : "#e2e8f0"),
    bg: getCssVar("--bg-white", isDark ? "#1e293b" : "#ffffff"),
    primary: getCssVar("--primary", isDark ? "#6b8aff" : "#4f6ef7"),
  };
}

function getEchartsOption(chart: ChartData, tokens: ChartThemeTokens): any {
  const { chart_type, title, data, x_label, y_label } = chart;
  const palette = tokens.isDark
    ? ["#7c93ff", "#8fd17a", "#f6ad55", "#63b3ed", "#f687b3", "#9f7aea"]
    : ["#4f6ef7", "#7cc56e", "#f59e0b", "#06b6d4", "#ec4899", "#8b5cf6"];

  const baseOption = {
    backgroundColor: "transparent",
    color: palette,
    animationDuration: 260,
    title: {
      text: title,
      left: "center",
      textStyle: { fontSize: 14, color: tokens.textPrimary, fontWeight: 600 },
    },
    textStyle: {
      color: tokens.textSecondary,
    },
    tooltip: { trigger: chart_type === "pie" ? "item" : "axis" },
    grid: { left: "8%", right: "8%", bottom: "14%", top: "18%", containLabel: true },
  };

  if (chart_type === "bar" || chart_type === "line") {
    const normalized = normalizeCartesianData(data);
    const categories = normalized.categories || [];
    const hasManyCategories = categories.length > 8;
    const series = normalized.series.map((s: any) => ({
      name: s.name || "数量",
      type: chart_type,
      data: s.data,
      ...(chart_type === "bar" ? { barMaxWidth: 40 } : { smooth: true, symbol: "circle", symbolSize: 6 }),
    }));

    return {
      ...baseOption,
      legend: {
        bottom: 0,
        type: "scroll",
        textStyle: { color: tokens.textSecondary },
        pageIconColor: tokens.primary,
        pageTextStyle: { color: tokens.textSecondary },
      },
      xAxis: {
        type: "category",
        data: categories,
        name: x_label || "",
        nameTextStyle: { color: tokens.textSecondary },
        axisLine: { lineStyle: { color: tokens.border } },
        axisTick: { lineStyle: { color: tokens.border } },
        axisLabel: {
          rotate: categories.length > 8 ? 30 : 0,
          fontSize: 11,
          color: tokens.textSecondary,
          formatter: (v: string) => (v === null || v === undefined || v === "" || v === "None" ? "未填写" : String(v)),
        },
      },
      yAxis: {
        type: "value",
        name: y_label || "",
        nameTextStyle: { color: tokens.textSecondary },
        axisLine: { lineStyle: { color: tokens.border } },
        axisLabel: { color: tokens.textSecondary },
        splitLine: { lineStyle: { color: tokens.border, opacity: tokens.isDark ? 0.6 : 0.8 } },
      },
      dataZoom: [
        {
          type: "inside",
          xAxisIndex: [0],
          filterMode: "filter",
          zoomOnMouseWheel: true,
          moveOnMouseMove: true,
          moveOnMouseWheel: true,
        },
        ...(hasManyCategories
          ? [{
              type: "slider",
              xAxisIndex: [0],
              bottom: 28,
              height: 14,
              borderColor: tokens.border,
              fillerColor: `${tokens.primary}44`,
              backgroundColor: tokens.isDark ? "#0b1220" : "#f8fafc",
              dataBackground: {
                lineStyle: { color: tokens.textSecondary, opacity: 0.7 },
                areaStyle: { color: tokens.border, opacity: 0.5 },
              },
            }]
          : []),
      ],
      series,
      toolbox: {
        right: 10,
        iconStyle: { borderColor: tokens.textSecondary },
        emphasis: { iconStyle: { borderColor: tokens.primary } },
        feature: {
          saveAsImage: { title: "保存图片" },
          dataZoom: {
            title: { zoom: "区域缩放", back: "还原" },
            xAxisIndex: [0],
            yAxisIndex: "none",
          },
          restore: { title: "还原" },
        },
      },
    };
  }

  if (chart_type === "pie") {
    const items = Array.isArray(data?.items) ? data.items : [];
    return {
      ...baseOption,
      tooltip: { trigger: "item", formatter: "{b}: {c} ({d}%)" },
      legend: {
        orient: "vertical",
        left: "left",
        top: "middle",
        type: "scroll",
        textStyle: { color: tokens.textSecondary },
      },
      series: [
        {
          type: "pie",
          radius: ["35%", "65%"],
          center: ["55%", "50%"],
          data: items.map((item: any) => ({ name: String(item?.name ?? ""), value: toNumber(item?.value) ?? 0 })),
          emphasis: { itemStyle: { shadowBlur: 10, shadowOffsetX: 0, shadowColor: "rgba(0,0,0,0.3)" } },
          label: { formatter: "{b}\n{d}%", fontSize: 11, color: tokens.textSecondary },
          labelLine: { lineStyle: { color: tokens.border } },
          avoidLabelOverlap: true,
        },
      ],
      toolbox: {
        right: 10,
        iconStyle: { borderColor: tokens.textSecondary },
        emphasis: { iconStyle: { borderColor: tokens.primary } },
        feature: { saveAsImage: { title: "保存图片" } },
      },
    };
  }

  if (chart_type === "scatter") {
    const series = (data?.series || []).map((s: any) => ({
      name: s.name,
      type: "scatter",
      data: Array.isArray(s?.data)
        ? s.data
            .map((p: any) => (Array.isArray(p) ? [toNumber(p[0]) ?? 0, toNumber(p[1]) ?? 0] : null))
            .filter(Boolean)
        : [],
      symbolSize: 8,
    }));
    return {
      ...baseOption,
      xAxis: {
        type: "value",
        name: x_label || "",
        nameTextStyle: { color: tokens.textSecondary },
        axisLine: { lineStyle: { color: tokens.border } },
        axisLabel: { color: tokens.textSecondary },
        splitLine: { lineStyle: { color: tokens.border, opacity: tokens.isDark ? 0.6 : 0.8 } },
      },
      yAxis: {
        type: "value",
        name: y_label || "",
        nameTextStyle: { color: tokens.textSecondary },
        axisLine: { lineStyle: { color: tokens.border } },
        axisLabel: { color: tokens.textSecondary },
        splitLine: { lineStyle: { color: tokens.border, opacity: tokens.isDark ? 0.6 : 0.8 } },
      },
      dataZoom: [
        {
          type: "inside",
          xAxisIndex: [0],
          yAxisIndex: [0],
          filterMode: "none",
          zoomOnMouseWheel: true,
          moveOnMouseMove: true,
          moveOnMouseWheel: true,
        },
      ],
      series,
      toolbox: {
        right: 10,
        iconStyle: { borderColor: tokens.textSecondary },
        emphasis: { iconStyle: { borderColor: tokens.primary } },
        feature: {
          saveAsImage: { title: "保存图片" },
          dataZoom: { title: { zoom: "区域缩放", back: "还原" }, xAxisIndex: [0], yAxisIndex: [0] },
          restore: { title: "还原" },
        },
      },
    };
  }

  return null;
}

interface EChartRendererProps {
  chart: ChartData;
  height?: number;
  onOpenDetail?: (url: string, label: string) => void;
}

function EChartRenderer({ chart, height = 360, onOpenDetail }: EChartRendererProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartInstanceRef = useRef<any>(null);
  const [isDark, setIsDark] = useState(false);
  const [initError, setInitError] = useState<string | null>(null);

  useEffect(() => {
    const root = document.documentElement;
    const syncTheme = () => setIsDark(root.classList.contains("dark"));
    syncTheme();
    const observer = new MutationObserver(syncTheme);
    observer.observe(root, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    setInitError(null);
    let mounted = true;
    let resizeObserver: ResizeObserver | null = null;
    async function init() {
      if (!echarts) {
        try {
          const mod = await import("echarts");
          echarts = (mod as any).default || mod;
        } catch (e) {
          if (mounted) setInitError(e instanceof Error ? e.message : "ECharts 加载失败");
          return;
        }
      }
      if (!mounted || !containerRef.current) return;

      let option: any;
      try {
        const tokens = getChartTokens(isDark);
        option = getEchartsOption(chart, tokens);
      } catch (e) {
        if (mounted) setInitError(e instanceof Error ? e.message : String(e));
        return;
      }
      if (!option) {
        if (mounted) setInitError("不支持的图表类型或数据为空");
        return;
      }

      if (chartInstanceRef.current) {
        chartInstanceRef.current.dispose();
      }
      const instance = echarts.init(containerRef.current, null, { renderer: "canvas" });
      instance.setOption(option, true);

      const detailUrlMap =
        chart?.data && typeof chart.data === "object" && !Array.isArray(chart.data)
          ? ((chart.data as Record<string, unknown>).detail_url_by_category as Record<string, string> | undefined)
          : undefined;
      const hasClickableDetails = !!detailUrlMap && Object.keys(detailUrlMap).length > 0;
      if (containerRef.current) {
        containerRef.current.style.cursor = hasClickableDetails ? "pointer" : "default";
      }
      if (hasClickableDetails) {
        instance.on("click", (params: any) => {
          const rawLabel = params?.name ?? params?.axisValue ?? "";
          const label = String(rawLabel || "").trim();
          const detailUrl = label ? String(detailUrlMap?.[label] || "").trim() : "";
          if (detailUrl) onOpenDetail?.(detailUrl, label);
        });
      }
      chartInstanceRef.current = instance;

      // 自适应
      resizeObserver = new ResizeObserver(() => {
        instance.resize();
      });
      resizeObserver.observe(containerRef.current);
    }
    init();
    return () => {
      mounted = false;
      resizeObserver?.disconnect();
      if (chartInstanceRef.current) {
        chartInstanceRef.current.dispose();
        chartInstanceRef.current = null;
      }
    };
  }, [chart, isDark]);

  if (initError) {
    return (
      <ResultErrorCard
        title="图表渲染失败"
        detail={initError}
        rawSummary={chart?.data != null ? JSON.stringify(chart.data).slice(0, 200) : undefined}
      />
    );
  }
  return <div ref={containerRef} style={{ width: "100%", height }} />;
}

interface TableRendererProps {
  chart: ChartData;
}

function normalizeTableData(rawColumns: any, rawRows: any): { columns: string[]; rows: any[][] } {
  const rowsArray = Array.isArray(rawRows) ? rawRows : [];

  let columns: string[] = Array.isArray(rawColumns)
    ? rawColumns.map((x) => String(x ?? "")).filter((x) => x.trim())
    : [];

  if (columns.length === 0) {
    const firstObj = rowsArray.find((r) => r && typeof r === "object" && !Array.isArray(r));
    if (firstObj) columns = Object.keys(firstObj as Record<string, any>).filter((k) => !String(k).startsWith("__"));
  }

  const normalizedRows: any[][] = [];
  for (let i = 0; i < rowsArray.length; i++) {
    const row = rowsArray[i];
    let cells: any[];
    if (Array.isArray(row)) {
      cells = row.map((cell) => (cell === undefined ? null : cell));
    } else if (row && typeof row === "object") {
      const obj = row as Record<string, any>;
      cells = columns.length > 0 ? columns.map((col) => obj[col]) : Object.values(obj);
    } else {
      cells = [row];
    }
    normalizedRows.push(cells);
  }

  return { columns, rows: normalizedRows };
}

function TableRenderer({ chart }: TableRendererProps) {
  const [expanded, setExpanded] = useState(false);
  const [copied, setCopied] = useState(false);
  const { toast } = useToast();

  if (!chart?.data || (!Array.isArray(chart.data?.rows) && !Array.isArray((chart.data as any)?.items))) {
    return (
      <ResultErrorCard
        title="表格数据异常"
        detail="缺少可用的 rows 数据，已跳过渲染。"
        rawSummary={chart?.data ? JSON.stringify(chart.data).slice(0, 200) : undefined}
      />
    );
  }

  let columns: string[] = [];
  let rows: any[][] = [];
  let parseError: string | null = null;
  try {
    const out = normalizeTableData(chart.data?.columns, chart.data?.rows);
    columns = Array.isArray(out.columns) ? out.columns : [];
    rows = Array.isArray(out.rows) ? out.rows.filter((r) => Array.isArray(r)) : [];
  } catch (e) {
    parseError = e instanceof Error ? e.message : String(e);
  }

  if (parseError) {
    return (
      <ResultErrorCard
        title="表格解析失败"
        detail={parseError}
        rawSummary={chart?.data ? JSON.stringify(chart.data).slice(0, 200) : undefined}
      />
    );
  }

  const displayRows = expanded ? rows : rows.slice(0, 10);
  const colCount = columns.length || 1;

  const copyTable = async () => {
    const tsv =
      [columns.join("\t"), ...rows.map((r) => (Array.isArray(r) ? r : []).slice(0, colCount).map((c) => String(c ?? "")).join("\t"))].join(
        "\n"
      );
    try {
      await navigator.clipboard.writeText(tsv);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
      toast("已复制", "success");
    } catch {
      toast("复制失败", "error");
    }
  };

  return (
    <div className="overflow-x-auto relative group/table">
      <button
        type="button"
        onClick={copyTable}
        className="absolute right-0 top-0 z-10 inline-flex items-center gap-1 rounded-md border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 px-2 py-1 text-[10px] text-gray-500 dark:text-gray-400 opacity-0 transition-opacity hover:bg-gray-50 dark:hover:bg-gray-800 hover:text-gray-700 dark:hover:text-gray-300 group-hover/table:opacity-100"
        title="复制表格"
      >
        <IconCopy className="h-3.5 w-3.5" />
        {copied ? "已复制" : "复制"}
      </button>
      <table className="w-full text-sm border-collapse">
        <thead>
          <tr className="bg-gray-50 dark:bg-gray-800">
            {columns.map((col: string, i: number) => (
              <th key={i} className="px-3 py-2 text-left font-medium text-gray-600 dark:text-gray-300 border-b border-gray-200 dark:border-gray-700 whitespace-nowrap">
                {col}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {displayRows.map((row: any[], rowIdx: number) => (
            <tr key={rowIdx} className="hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors">
              {(Array.isArray(row) ? row : []).slice(0, colCount).map((cell: any, cellIdx: number) => (
                <td key={cellIdx} className="px-3 py-1.5 border-b border-gray-100 dark:border-gray-800 text-gray-700 dark:text-gray-300 whitespace-nowrap max-w-xs truncate">
                  {cell === null || cell === undefined ? <span className="text-gray-400">-</span> : String(cell)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > 10 && (
        <button
          onClick={() => setExpanded(!expanded)}
          className="mt-2 text-xs text-blue-600 dark:text-blue-400 hover:underline"
        >
          {expanded ? "收起" : `展开全部 ${rows.length} 行`}
        </button>
      )}
    </div>
  );
}

interface ChartContainerProps {
  charts: ChartData[];
}

function ChartCard({ chart }: { chart: ChartData }) {
  const [detailPreview, setDetailPreview] = useState<{ url: string; label: string } | null>(null);
  const onOpenDetail = (url: string, label: string) => setDetailPreview({ url, label });

  if (!chart || typeof chart !== "object" || typeof chart.chart_type !== "string") {
    return (
      <div className="border border-gray-200 dark:border-gray-700 rounded-lg overflow-hidden bg-white dark:bg-gray-900 p-3">
        <ResultErrorCard
          title="图表数据结构异常"
          detail="无法渲染该图表。"
          rawSummary={chart != null ? JSON.stringify(chart).slice(0, 200) : undefined}
        />
      </div>
    );
  }

  return (
    <div className="border border-gray-200 dark:border-gray-700 rounded-lg overflow-hidden bg-white dark:bg-gray-900" data-chart-title={chart.title ?? undefined}>
      {chart.chart_type === "table" ? (
        <div className="p-3">
          {chart.title && <div className="text-sm font-medium text-gray-600 dark:text-gray-300 mb-2">{chart.title}</div>}
          <TableRenderer chart={chart} />
        </div>
      ) : chart.chart_type === "image" && chart.data?.image_base64 ? (
        <div className="p-3">
          {chart.title && <div className="text-sm font-medium text-gray-600 dark:text-gray-300 mb-2">{chart.title}</div>}
          <img
            src={chart.data.image_base64}
            alt={chart.title || "分析图表"}
            className="max-w-full h-auto rounded-lg border border-gray-200 dark:border-gray-600"
          />
        </div>
      ) : (
        <div className="p-3">
          <EChartRenderer chart={chart} onOpenDetail={onOpenDetail} />
          {detailPreview && (
            <div className="mt-3 border border-blue-200 rounded-lg overflow-hidden bg-blue-50/50 dark:bg-slate-900">
              <div className="px-3 py-2 flex items-center justify-between border-b border-blue-100 dark:border-slate-700">
                <div className="text-xs text-blue-700 dark:text-blue-300">
                  已打开「{detailPreview.label}」详情预览
                </div>
                <button
                  type="button"
                  onClick={() => window.open(detailPreview.url, "_blank")}
                  className="text-xs px-2 py-1 rounded border border-blue-300 text-blue-700 hover:bg-blue-100 dark:border-blue-700 dark:text-blue-300 dark:hover:bg-slate-800"
                >
                  新窗口打开 ↗
                </button>
              </div>
              <iframe
                src={detailPreview.url}
                className="w-full"
                style={{ height: 600 }}
                title={`detail-preview-${detailPreview.label}`}
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function ChartContainer({ charts }: ChartContainerProps) {
  const list = Array.isArray(charts) ? charts : [];
  if (list.length === 0) return null;

  return (
    <div className="space-y-4 mt-3">
      {list.map((chart, idx) => (
        <ChartErrorBoundary key={idx} chartSummary={chart != null ? JSON.stringify(chart).slice(0, 200) : undefined}>
          <ChartCard chart={chart} />
        </ChartErrorBoundary>
      ))}
    </div>
  );
}
