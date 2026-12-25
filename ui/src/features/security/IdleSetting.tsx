import { useId, useRef, useState } from "react";
import { errText, post } from "../../api";
import { Alert, Field } from "../../ui";
import { useT } from "../../i18n";
import { useNoteExpire } from "../ui/useExpire";
import { idleSpan } from "./model";

/** Idle time before the panel signs out by itself (admin). The choices come from the server; an unsaved one survives a refresh of the data. */
export default function IdleSetting({ minutes, choices, onSaved }: { minutes: number; choices: number[]; onSaved: () => Promise<void> }) {
  const t = useT();
  const hint = useId();
  const select = useRef<HTMLSelectElement>(null);
  const [draft, setDraft] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const value = draft ?? minutes;
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy || value === minutes) return;
    setBusy(true);
    setNote(null);
    try {
      await post("/api/security/session-idle", { minutes: value });
      await onSaved();
      setDraft(null);
      setNote({ tone: "ok", text: t("sec.idle.saved", { span: idleSpan(value) }) });
      select.current?.focus(); // the button is disabled again as soon as it is saved
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="stack-tight sec-idle" onSubmit={save}>
      <div className="row-form">
        <Field label={t("sec.idle.label")}>
          {(id) => (
            <select id={id} ref={select} aria-describedby={hint} value={value} onChange={(e) => setDraft(Number(e.target.value))}>
              {choices.map((m) => <option key={m} value={m}>{idleSpan(m)}</option>)}
            </select>
          )}
        </Field>
        <button className="btn btn-primary" disabled={value === minutes} aria-disabled={busy}>{busy ? t("settings.saving") : t("common.save")}</button>
      </div>
      <p id={hint} className="small muted">{t("sec.idle.hint")}</p>
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
    </form>
  );
}
