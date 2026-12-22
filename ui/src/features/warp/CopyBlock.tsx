import { useState } from "react";
import { Check, Copy } from "lucide-react";
import { get } from "../../api";
import { currentLang, useT } from "../../i18n";
import { State, useLoad } from "../../ui";
import type { VpsScript } from "./egressModel";

// Ikon: Copy/Check = salin perintah dan tandanya bila sudah tersalin.

/** Perintah panjang yang bisa dibaca (digulir, juga dengan papan ketik) dan disalin utuh. */
export function CopyBlock({ label, text, button, primary }: { label: string; text: string; button: string; primary?: boolean }) {
  const t = useT();
  const [state, setState] = useState<"" | "ok" | "fail">("");
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setState("ok");
    } catch {
      setState("fail");
    }
  };
  return (
    <div className="vps-cmd">
      <pre className="logbox" tabIndex={0} role="region" aria-label={label}>{text}</pre>
      <div className="row">
        <button type="button" className={`btn ${primary ? "btn-primary" : ""}`} onClick={() => void copy()}>
          {state === "ok" ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}
          {button}
        </button>
        <span className="small muted" role="status">{state === "ok" ? t("vps.copied") : state === "fail" ? t("system.clipFail") : ""}</span>
      </div>
    </div>
  );
}

/** Perintah pembatalan untuk sumber yang dibuat lewat panduan (dipakai di dialog hapus). */
export function UndoCommand({ id }: { id: string }) {
  const t = useT();
  const q = useLoad(() => get<VpsScript>(`/api/egress-vps/${id}?lang=${currentLang()}`), [id]);
  return (
    <State loading={q.loading && !q.data} error={q.error} onRetry={q.reload}>
      {q.data && <CopyBlock label={t("vps.undo.label")} text={q.data.undo} button={t("vps.undo.copy")} />}
    </State>
  );
}
