"use client";

import { IconLoader } from "@/components/icons";
import { type SystemModel } from "@/lib/api";

type Props = {
  models: SystemModel[];
  activeByType: Record<string, string>;
  testingId: string;
  onTest: (modelId: string) => void;
  onSetActive: (modelId: string) => void;
  onEdit: (model: SystemModel) => void;
  onDelete: (modelId: string) => void;
};

const TYPE_LABELS: Record<string, string> = {
  chat: "对话模型",
  vision: "视觉模型",
  image: "文生图模型",
  video: "文生视频模型",
  coding: "编码模型",
  embedding: "向量模型",
  stt: "语音转文字",
  tts: "文字转语音",
};

function groupByType(models: SystemModel[]): Array<{ type: string; items: SystemModel[] }> {
  const map = new Map<string, SystemModel[]>();
  for (const model of models) {
    const t = (model.model_type || "chat").trim() || "chat";
    const list = map.get(t) || [];
    list.push(model);
    map.set(t, list);
  }
  return Array.from(map.entries()).map(([type, items]) => ({ type, items }));
}

export function ModelList(props: Props) {
  const { models, activeByType, testingId, onTest, onSetActive, onEdit, onDelete } = props;
  const groups = groupByType(models);

  return (
    <div className="space-y-5">
      {groups.map((group) => {
        const activeId = activeByType[group.type] || "";
        const activeModel = group.items.find((x) => x.model_id === activeId);
        return (
          <section key={group.type} className="rounded-xl border border-[var(--border)] p-3 bg-[var(--bg)]">
            <div className="flex items-center justify-between mb-3 gap-2 flex-wrap">
              <h3 className="text-sm font-semibold">{TYPE_LABELS[group.type] || group.type}</h3>
              <p className="text-xs text-[var(--text-muted)]">
                当前活动：<span className="font-medium text-[var(--text-primary)]">{activeModel?.model_name || "—"}</span>
              </p>
            </div>
            <div className="space-y-3">
              {group.items.map((m) => {
                const activeForType = activeByType[group.type] === m.model_id;
                return (
                  <div
                    key={m.model_id}
                    className="p-4 rounded-xl border border-[var(--border)] bg-[var(--bg-elevated)] flex flex-wrap items-center justify-between gap-3"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="font-medium">{m.model_name}</span>
                        <span className="text-xs text-[var(--text-muted)]">({m.model_id})</span>
                        {activeForType && (
                          <span className="px-2 py-0.5 text-xs bg-green-100 dark:bg-green-900/30 text-green-600 dark:text-green-400 rounded">
                            当前活动
                          </span>
                        )}
                      </div>
                      {m.base_url && <p className="text-xs text-[var(--text-muted)] mt-1 truncate">{m.base_url}</p>}
                    </div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <button
                        type="button"
                        onClick={() => onTest(m.model_id)}
                        disabled={testingId === m.model_id}
                        className="px-3 py-1.5 text-xs border border-[var(--border)] rounded-lg hover:bg-[var(--bg)] disabled:opacity-50 flex items-center gap-1"
                      >
                        {testingId === m.model_id ? <IconLoader className="w-3 h-3 animate-spin" /> : null}
                        测试联通
                      </button>
                      {!activeForType && (
                        <button
                          type="button"
                          onClick={() => onSetActive(m.model_id)}
                          className="px-3 py-1.5 text-xs bg-[var(--primary)] text-white rounded-lg hover:opacity-90"
                        >
                          设为活动
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => onEdit(m)}
                        className="px-3 py-1.5 text-xs border border-[var(--border)] rounded-lg hover:bg-[var(--bg)]"
                      >
                        编辑
                      </button>
                      <button
                        type="button"
                        onClick={() => onDelete(m.model_id)}
                        className="px-3 py-1.5 text-xs border border-red-200 dark:border-red-800 text-red-600 dark:text-red-400 rounded-lg hover:bg-red-50 dark:hover:bg-red-900/20"
                      >
                        删除
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        );
      })}
    </div>
  );
}

