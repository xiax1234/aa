"use client";
import { extractCrudConfirmation } from "@/lib/types";
import type { Message, CrudConfirmationPayload } from "@/lib/types";

export interface CrudConfirmationCardProps {
  msg: Message;
  onSend: (text: string) => void;
}

export default function CrudConfirmationCard({ msg, onSend }: CrudConfirmationCardProps) {
  const confirm = extractCrudConfirmation(msg.agent_results);
  if (!confirm) return null;

  const opLabel = confirm.crud_intent === "create" ? "新增" : confirm.crud_intent === "update" ? "更新" : "删除";
  const result = confirm.crud_result;
  const createdEntries = Object.entries(confirm.created_fields || {});
  const updatedEntries = Object.entries(confirm.updated_fields || {});
  const prefillEntries = Object.entries(confirm.prefill_fields || {});
  const shouldShowLegacy = !result && !confirm.needs_more_info && !confirm.needs_confirm;
  const fallbackUrl = confirm.page_url;
  const detailUrl = confirm.detail_url;

  const sendUpdateChoice = (index: number) => {
    void onSend(`更新第${index + 1}条`);
  };

  const shouldShowIframe = (!!fallbackUrl && (confirm.needs_more_info || shouldShowLegacy))
    || (!!detailUrl && result === "success")
    || (!!confirm.page_url && !result && !confirm.needs_more_info && !confirm.needs_confirm);
  const iframeUrl = detailUrl || fallbackUrl || confirm.page_url;

  return (
    <div className="space-y-3">
      {result === "success" && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-sm">
          <p className="font-medium text-emerald-800">✅ {opLabel}成功</p>
          <p className="mt-1 text-xs text-emerald-700">目标菜单：{confirm.menu_name || "未识别菜单"}</p>
          {createdEntries.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {createdEntries.map(([k, v]) => (
                <span key={`created-${k}`} className="inline-flex items-center rounded-md bg-emerald-100 px-2 py-0.5 text-xs text-emerald-800">
                  {k}：{v}
                </span>
              ))}
            </div>
          )}
          {updatedEntries.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {updatedEntries.map(([k, v]) => (
                <span key={`updated-${k}`} className="inline-flex items-center rounded-md bg-emerald-100 px-2 py-0.5 text-xs text-emerald-800">
                  {k}：{v}
                </span>
              ))}
            </div>
          )}
          {confirm.crud_intent === "delete" && (
            <p className="mt-2 text-xs text-emerald-700">
              已删除 {confirm.deleted_count ?? 0} 条记录。⚠️ 删除不可恢复。
            </p>
          )}
          {detailUrl && (
            <button
              type="button"
              onClick={() => window.open(detailUrl, "_blank")}
              className="mt-2 rounded-lg border border-emerald-400/60 px-2.5 py-1 text-xs text-emerald-700 hover:bg-emerald-100"
            >
              查看详情 ↗
            </button>
          )}
        </div>
      )}

      {result === "failed" && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm">
          <p className="font-medium text-rose-800">❌ {opLabel}失败</p>
          <p className="mt-1 text-xs text-rose-700">{confirm.error_detail || "执行失败，请重试。"}</p>
          {fallbackUrl && (
            <button
              type="button"
              onClick={() => window.open(fallbackUrl, "_blank")}
              className="mt-2 rounded-lg border border-rose-400/60 px-2.5 py-1 text-xs text-rose-700 hover:bg-rose-100"
            >
              手动操作 ↗
            </button>
          )}
        </div>
      )}

      {result === "not_found" && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm">
          <p className="font-medium text-amber-800">⚠️ 未找到匹配记录</p>
          <p className="mt-1 text-xs text-amber-700">请换一个关键词，或补充更具体的筛选条件。</p>
        </div>
      )}

      {confirm.needs_more_info && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm">
          <p className="font-medium text-amber-800">🟡 还需要补充信息才能继续{opLabel}</p>
          {confirm.fields.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {confirm.fields.map((f) => (
                <span key={f} className="inline-flex items-center rounded-md bg-amber-100 px-2 py-0.5 text-xs text-amber-800">
                  {f}
                </span>
              ))}
            </div>
          )}
          <p className="mt-2 text-xs text-amber-700">
            示例：{opLabel}记录，字段1=值1，字段2=值2
          </p>
          {fallbackUrl && (
            <button
              type="button"
              onClick={() => window.open(fallbackUrl, "_blank")}
              className="mt-2 rounded-lg border border-amber-400/60 px-2.5 py-1 text-xs text-amber-700 hover:bg-amber-100"
            >
              手动填写 ↗
            </button>
          )}
        </div>
      )}

      {confirm.needs_confirm && (
        <div className="rounded-xl border border-blue-200 bg-blue-50 p-3 text-sm">
          <p className="font-medium text-blue-800">🔵 找到多条匹配记录，请确认目标</p>
          <div className="mt-2 space-y-1.5">
            {(confirm.matches_preview || []).map((name, index) => (
              <div key={`${name}-${index}`} className="flex items-center justify-between gap-2 rounded-md bg-blue-100 px-2 py-1">
                <span className="truncate text-xs text-blue-800">
                  {index + 1}. {name}
                </span>
                <button
                  type="button"
                  onClick={() => sendUpdateChoice(index)}
                  className="shrink-0 rounded border border-blue-400/60 px-2 py-0.5 text-xs text-blue-700 hover:bg-blue-200"
                >
                  选择此条
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {shouldShowLegacy && prefillEntries.length > 0 && (
        <div className="rounded-xl border border-blue-200 bg-blue-50 p-3 space-y-1.5">
          <p className="text-sm font-medium text-blue-800">📋 已识别的{opLabel}信息</p>
          <p className="text-xs text-blue-600">目标菜单：{confirm.menu_name || "未识别"}</p>
          <div className="mt-1 flex flex-wrap gap-1.5">
            {prefillEntries.map(([k, v]) => (
              <span key={k} className="inline-flex items-center rounded-md bg-blue-100 px-2 py-0.5 text-xs text-blue-800">
                {k}：{v}
              </span>
            ))}
          </div>
          <p className="mt-1 text-xs text-blue-500">
            请在下方页面中点击「{confirm.crud_intent === "create" ? "新增" : "编辑"}」按钮，参考以上信息填写表单
          </p>
        </div>
      )}

      {shouldShowIframe && iframeUrl && (
        <div className="border border-[var(--border)] rounded-xl overflow-hidden shadow-sm">
          <div className="flex items-center justify-between bg-[var(--bg-secondary)] px-3 py-2 border-b border-[var(--border)]">
            <span className="text-xs text-[var(--text-muted)] truncate">📄 {confirm.menu_name}</span>
            <button
              type="button"
              onClick={() => window.open(iframeUrl, "_blank")}
              className="text-xs text-[var(--primary)] hover:underline shrink-0 ml-2"
            >
              新窗口打开 ↗
            </button>
          </div>
          <iframe
            src={iframeUrl}
            className="w-full border-0"
            style={{ height: "520px" }}
            sandbox="allow-same-origin allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox"
          />
        </div>
      )}
    </div>
  );
}
