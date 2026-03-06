"use client";
import { useState } from "react";

/** 本次请求的路由依据（选路原因、绑定与过滤条件摘要） */
export interface RouteExplanationPayload {
  llm_route_reason?: string;
  route_explain?: {
    selected?: { instance_id?: string; name?: string; agent_type?: string; reason?: string; used_bindings?: Record<string, unknown> };
    alternatives?: Array<{ instance_id?: string; name?: string; agent_type?: string; not_selected_reason?: string }>;
  };
  decision_trace?: {
    chosen_route?: { instance_id?: string; name?: string; agent_type?: string; score?: number; reason?: string };
    route_candidates?: Array<{ instance_id?: string; name?: string; agent_type?: string; score?: number }>;
    rejected_reasons?: Array<{ instance_id?: string; name?: string; reason?: string }>;
  };
  step_title?: string;
  step_agent?: string;
}

export default function RouteExplanationPanel({ explanation }: { explanation: RouteExplanationPayload | Record<string, unknown> }) {
  const [expanded, setExpanded] = useState(true);
  const ex = explanation as RouteExplanationPayload;
  const hasReason = !!(ex.llm_route_reason && String(ex.llm_route_reason).trim());
  const re = ex.route_explain;
  const dt = ex.decision_trace;
  const hasSelected = re?.selected && (re.selected.name || re.selected.instance_id || re.selected.agent_type);
  const alternatives = Array.isArray(re?.alternatives) ? re.alternatives : [];
  const usedBindings = re?.selected?.used_bindings as Record<string, unknown> | undefined;
  const menus = Array.isArray(usedBindings?.available_menus) ? (usedBindings.available_menus as unknown[]) : [];
  const skills = Array.isArray(usedBindings?.skills) ? (usedBindings.skills as unknown[]) : [];
  const boundKnowledge = Array.isArray(usedBindings?.bound_knowledge) ? (usedBindings.bound_knowledge as unknown[]) : [];
  const chosen = dt?.chosen_route;
  const candidates = Array.isArray(dt?.route_candidates) ? dt.route_candidates : [];
  const rejected = Array.isArray(dt?.rejected_reasons) ? dt.rejected_reasons : [];

  if (!hasReason && !hasSelected && !chosen && alternatives.length === 0 && candidates.length === 0 && rejected.length === 0) {
    return null;
  }

  return (
    <div className="overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--bg-white)]">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center gap-2 px-4 py-2.5 text-xs font-medium text-[var(--text-secondary)] transition-colors hover:bg-gray-50 dark:hover:bg-gray-700"
      >
        <span className="text-[10px] transition-transform" style={{ transform: expanded ? "rotate(90deg)" : "rotate(0deg)" }}>▶</span>
        <span>路由解释</span>
        <span className="text-[var(--text-muted)]">（为什么选了该智能体、用了哪些绑定）</span>
      </button>
      <div className={`overflow-hidden transition-[max-height,opacity] duration-300 ${expanded ? "max-h-[600px] opacity-100" : "max-h-0 opacity-0"}`}>
        <div className="border-t border-[var(--border)] px-4 pb-3 pt-2">
          <div className="rounded-md border border-[var(--border)] bg-[var(--bg)] p-2 text-[10px] text-[var(--text-secondary)]">
            {hasReason && (
              <div className="font-medium text-[var(--text-primary)]">选择原因</div>
            )}
            {hasReason && (
              <div className="mt-1">{ex.llm_route_reason}</div>
            )}
            {hasSelected && (
              <div className="mt-2 space-y-1">
                <div>
                  已选：{String(re!.selected!.name || re!.selected!.instance_id || "未知")}
                  {re!.selected!.agent_type && `（${re!.selected!.agent_type}）`}
                </div>
                {menus.length > 0 && (
                  <div>菜单约束：{menus.slice(0, 6).map((x) => String(x)).join("、")}</div>
                )}
                {skills.length > 0 && (
                  <div>技能：{skills.slice(0, 6).map((x) => String(x)).join("、")}</div>
                )}
                {boundKnowledge.length > 0 && (
                  <div>知识库：{boundKnowledge.slice(0, 4).map((x) => String(x)).join("、")}</div>
                )}
                {alternatives.length > 0 && (
                  <div>
                    未选候选：{alternatives.slice(0, 4).map((x) => `${String(x.name || x.instance_id || "未知")}（${String(x.not_selected_reason || "相关性较低")}）`).join("；")}
                  </div>
                )}
              </div>
            )}
            {(chosen || candidates.length > 0 || rejected.length > 0) && (
              <div className="mt-2 space-y-1 border-t border-[var(--border)] pt-2">
                {chosen && (
                  <div>
                    决策命中：{String(chosen.name || chosen.instance_id || "未知")}
                    {chosen.score !== undefined && `（score=${chosen.score}）`}
                  </div>
                )}
                {candidates.length > 0 && (
                  <div>
                    候选链路：{candidates.slice(0, 5).map((x) => `${String(x.name || x.instance_id || "未知")}(${String(x.score ?? "-")})`).join("、")}
                  </div>
                )}
                {rejected.length > 0 && (
                  <div>
                    拒绝原因：{rejected.slice(0, 5).map((x) => `${String(x.name || x.instance_id || "未知")}（${String(x.reason || "未命中")}）`).join("；")}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
