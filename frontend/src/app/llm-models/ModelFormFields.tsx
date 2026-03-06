"use client";

import { type LLMModelCreatePayload } from "@/lib/api";

export const MODEL_TYPE_OPTIONS = [
  { value: "chat", label: "对话模型" },
  { value: "vision", label: "视觉模型" },
  { value: "image", label: "文生图模型" },
  { value: "video", label: "文生视频模型" },
  { value: "coding", label: "编码模型" },
  { value: "embedding", label: "向量模型" },
  { value: "stt", label: "语音转文字" },
  { value: "tts", label: "文字转语音" },
];

type Props = {
  form: LLMModelCreatePayload;
  mode: "add" | "edit";
  onChange: (patch: Partial<LLMModelCreatePayload>) => void;
};

export function ModelFormFields({ form, mode, onChange }: Props) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
      <div>
        <label className="block text-xs text-[var(--text-muted)] mb-1">Model ID（唯一标识）</label>
        <input
          type="text"
          value={form.model_id}
          onChange={(e) => onChange({ model_id: e.target.value })}
          disabled={mode === "edit"}
          className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-[var(--bg)] disabled:opacity-60"
          placeholder="如 jiekou-opus46"
        />
      </div>
      <div>
        <label className="block text-xs text-[var(--text-muted)] mb-1">显示名称</label>
        <input
          type="text"
          value={form.model_name}
          onChange={(e) => onChange({ model_name: e.target.value })}
          className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-[var(--bg)]"
          placeholder="如 Claude Opus 4.6 (接口AI)"
        />
      </div>
      <div className="sm:col-span-2">
        <label className="block text-xs text-[var(--text-muted)] mb-1">Base URL</label>
        <input
          type="url"
          value={form.base_url}
          onChange={(e) => onChange({ base_url: e.target.value })}
          className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-[var(--bg)]"
          placeholder="https://api.jiekou.ai/openai/v1"
        />
      </div>
      <div>
        <label className="block text-xs text-[var(--text-muted)] mb-1">API Key（留空则保留原值）</label>
        <input
          type="password"
          value={form.api_key || ""}
          onChange={(e) => onChange({ api_key: e.target.value })}
          className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-[var(--bg)]"
          placeholder="sk-..."
        />
      </div>
      <div>
        <label className="block text-xs text-[var(--text-muted)] mb-1">API 模型名（请求时用）</label>
        <input
          type="text"
          value={form.model || ""}
          onChange={(e) => onChange({ model: e.target.value })}
          className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-[var(--bg)]"
          placeholder="如 claude-opus-4-6"
        />
      </div>
      <div>
        <label className="block text-xs text-[var(--text-muted)] mb-1">Provider</label>
        <input
          type="text"
          value={form.provider || "openai"}
          onChange={(e) => onChange({ provider: e.target.value })}
          className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-[var(--bg)]"
          placeholder="openai"
        />
      </div>
      <div>
        <label className="block text-xs text-[var(--text-muted)] mb-1">模型类型</label>
        <select
          value={form.model_type || "chat"}
          onChange={(e) => onChange({ model_type: e.target.value })}
          className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-[var(--bg)]"
        >
          {MODEL_TYPE_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      </div>
      <div>
        <label className="block text-xs text-[var(--text-muted)] mb-1">状态</label>
        <select
          value={form.status || "active"}
          onChange={(e) => onChange({ status: e.target.value })}
          className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-[var(--bg)]"
        >
          <option value="active">active</option>
          <option value="inactive">inactive</option>
        </select>
      </div>
      <div>
        <label className="block text-xs text-[var(--text-muted)] mb-1">max_tokens</label>
        <input
          type="number"
          value={form.max_tokens ?? 4096}
          onChange={(e) => onChange({ max_tokens: Number(e.target.value || 0) })}
          className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-[var(--bg)]"
          min={1}
          step={1}
        />
      </div>
      <div>
        <label className="block text-xs text-[var(--text-muted)] mb-1">temperature</label>
        <input
          type="number"
          value={form.temperature ?? 0.1}
          onChange={(e) => onChange({ temperature: Number(e.target.value || 0) })}
          className="w-full px-3 py-2 border border-[var(--border)] rounded-lg text-sm bg-[var(--bg)]"
          min={0}
          max={2}
          step={0.1}
        />
      </div>
      <div className="sm:col-span-2">
        <label className="inline-flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={form.supports_multimodal ?? true}
            onChange={(e) => onChange({ supports_multimodal: e.target.checked })}
          />
          支持多模态
        </label>
      </div>
    </div>
  );
}
