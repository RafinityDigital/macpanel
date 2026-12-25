import { useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import { errText, get, post } from "../../api";
import { currentLang, useT } from "../../i18n";
import { Alert, Card, Field, State, useLoad } from "../../ui";
import { ActionNote } from "../ui/ActionNote";
import { useNoteExpire } from "../ui/useExpire";
import { changed, isDefault, parseNum, THR_FIELDS, thrError, type Thr } from "./thresholds";

// SlidersHorizontal icon: this card is about thresholds that are adjusted, so it matches the content.
// The default thresholds are educated guesses; this card shows the default next to the active value so they are easy to compare.

interface Resp {
  thresholds: Thr;
  defaults: Thr;
  can_edit: boolean;
}

type Note = { tone: "ok" | "bad"; text: string } | null;

export default function ThresholdsCard() {
  const t = useT();
  const q = useLoad(() => get<Resp>("/api/hw/thresholds"));
  // Only the fields that were touched; the rest is read from the server, so Reload does not overwrite what is being typed.
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note>(null);
  const r = q.data;

  useNoteExpire(note, () => setNote(null));
  const num = (v: number) => (currentLang() === "id" ? String(v).replace(".", ",") : String(v));
  const draft: Record<string, string> = r ? Object.fromEntries(THR_FIELDS.map((f) => [f.key, edits[f.key] ?? num(r.thresholds[f.key])])) : {};

  const parsed = r ? (Object.fromEntries(THR_FIELDS.map((f) => [f.key, parseNum(draft[f.key] ?? "")])) as unknown as Thr) : null;
  const err = parsed ? thrError(parsed) : "";
  const diff = r && parsed ? changed(parsed, r.thresholds) : {};
  const dirty = Object.keys(diff).length > 0;

  const run = async (body: unknown, done: string) => {
    setBusy(true);
    setNote(null);
    try {
      await post("/api/hw/thresholds", body);
      await q.reload();
      setEdits({});
      setNote({ tone: "ok", text: done });
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title={<><SlidersHorizontal size={18} className="icon" aria-hidden="true" /> {t("system.thr.title")}</>}>
      <State loading={q.loading && !r} error={q.error} stale={!!r} onRetry={q.reload}>
        {r && parsed && (
          <div className="stack">
            <ActionNote note={note} />
            <p className="small muted">
              {t("system.thr.hint")}
            </p>
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                if (!err && dirty) run(diff, t("system.thr.saved"));
              }}
            >
              {THR_FIELDS.map((f) => (
                <Field key={f.key} label={t("system.thr.fieldLabel", { label: f.label, unit: f.unit })} hint={t("system.thr.default", { v: num(r.defaults[f.key]), unit: f.unit })}>
                  {(id, dd) => (
                    <input id={id} aria-describedby={dd} placeholder={num(r.defaults[f.key])} inputMode="decimal" value={draft[f.key] ?? ""} disabled={!r.can_edit || busy} aria-invalid={!!err && !Number.isFinite(parsed[f.key])} onChange={(e) => setEdits((c) => ({ ...c, [f.key]: e.target.value }))} />
                  )}
                </Field>
              ))}
              {err && dirty && <Alert tone="bad">{err}</Alert>}
              {r.can_edit ? (
                <div className="row-end">
                  <button type="button" className="btn btn-ghost" disabled={busy || isDefault(r.thresholds, r.defaults)} onClick={() => run({ reset: true }, t("system.thr.resetDone"))}>
                    {t("system.thr.reset")}
                  </button>
                  <button className="btn btn-primary" disabled={busy || !dirty || !!err}>
                    {busy ? t("system.thr.saving") : t("system.thr.save")}
                  </button>
                </div>
              ) : (
                <p className="small muted">{t("system.thr.adminOnly")}</p>
              )}
            </form>
          </div>
        )}
      </State>
    </Card>
  );
}
