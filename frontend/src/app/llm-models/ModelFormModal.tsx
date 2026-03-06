"use client";

import { useEffect } from "react";
import { createPortal } from "react-dom";
import { IconLoader } from "@/components/icons";
import { type LLMModelCreatePayload } from "@/lib/api";
import { ModelFormFields } from "./ModelFormFields";

export type FormMode = "add" | "edit";

type Props = {
  open: boolean;
  mode: FormMode;
  form: LLMModelCreatePayload;
  saving: boolean;
  onChange: (patch: Partial<LLMModelCreatePayload>) => void;
  onClose: () => void;
  onSave: () => void;
};

export function ModelFormModal(props: Props) {
  const { open, mode, form, saving, onChange, onClose, onSave } = props;

  useEffect(() => {
    if (!open) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prev;
    };
  }, [open]);

  if (!open) return null;

  const modal = (
    <div className="fixed inset-0 z-[100]" role="dialog" aria-modal="true" aria-labelledby="llm-modal-title">
      <div
        className="absolute inset-0 bg-black/50"
        onClick={onClose}
        onKeyDown={(e) => e.key === "Escape" && onClose()}
        aria-hidden
      />
      <div className="absolute inset-0 flex items-start justify-center p-4 overflow-y-auto">
        <div
          className="relative w-full max-w-3xl my-8 rounded-xl border border-[var(--border)] bg-[var(--bg-white)] dark:bg-[var(--bg-elevated)] p-5 shadow-xl"
          onClick={(e) => e.stopPropagation()}
        >
          <h3 id="llm-modal-title" className="font-semibold text-[var(--text-primary)] mb-4">
            {mode === "edit" ? `编辑：${form.model_id}` : "添加大模型"}
          </h3>
          <div className="max-h-[70vh] overflow-y-auto pr-1 mb-4">
            <ModelFormFields form={form} mode={mode} onChange={onChange} />
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={onSave}
              disabled={saving}
              className="px-4 py-2 bg-[var(--primary)] text-white rounded-lg text-sm hover:opacity-90 disabled:opacity-50 flex items-center gap-2"
            >
              {saving && <IconLoader className="w-4 h-4 animate-spin" />}
              保存
            </button>
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 border border-[var(--border)] rounded-lg text-sm hover:bg-[var(--bg)]"
            >
              取消
            </button>
          </div>
        </div>
      </div>
    </div>
  );

  if (typeof document !== "undefined") {
    return createPortal(modal, document.body);
  }
  return modal;
}
