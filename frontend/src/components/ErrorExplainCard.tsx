"use client";

type Props = {
  source: "mcp" | "apaas" | "db" | "generic";
  errorCode: string;
  message: string;
  traceId?: string;
};

const TPL: Record<string, { reason: string; suggestion: string; fallback: string }> = {
  mcp: {
    reason: "MCP 工具调用失败或上游服务不可用。",
    suggestion: "检查服务鉴权/网络连通性，并重试一次。",
    fallback: "可切换到数据库或知识库路径获取替代结果。",
  },
  apaas: {
    reason: "aPaaS 菜单命中或接口调用失败。",
    suggestion: "确认菜单绑定范围、查询条件与账号权限。",
    fallback: "可先给出菜单名称和时间范围缩小路由。",
  },
  db: {
    reason: "数据库查询执行失败或 SQL 约束冲突。",
    suggestion: "检查数据源可用性、SQL 条件与字段名。",
    fallback: "可先请求表结构或样例数据再重试分析。",
  },
  generic: {
    reason: "工具执行发生异常。",
    suggestion: "重试并附带更明确的输入参数。",
    fallback: "可改走低成本路径（仅摘要回答）。",
  },
};

export default function ErrorExplainCard({ source, errorCode, message, traceId }: Props) {
  const cfg = TPL[source] || TPL.generic;
  return (
    <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
      <div className="font-medium">执行失败解释</div>
      <div className="mt-1">原因：{cfg.reason}</div>
      <div>错误码：{errorCode || "UNKNOWN_ERROR"}</div>
      {message ? <div>详情：{message}</div> : null}
      <div className="mt-1">建议：{cfg.suggestion}</div>
      <div>替代路线：{cfg.fallback}</div>
      {traceId ? (
        <button
          type="button"
          onClick={() => navigator.clipboard?.writeText(traceId)}
          className="mt-2 rounded border border-rose-300 bg-white px-2 py-1 text-[10px] text-rose-700 hover:bg-rose-100"
        >
          复制 trace_id
        </button>
      ) : null}
    </div>
  );
}
