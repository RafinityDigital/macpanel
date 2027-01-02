import { useState } from "react";
import { errText, get, post } from "../../api";
import { MAX_STEPS } from "../../pages/Webhook";
import { can } from "../../role";
import { Alert, Card, State, useLoad } from "../../ui";
import { useT } from "../../i18n";
import { stepLabel } from "../manage/text";
import { Fold } from "../ui/Fold";
import { useNoteExpire } from "../ui/useExpire";
import type { Previews } from "./copies";

type Step = { id: string; label: string };
/** Part of every update of a copy, or without use for one. Same as WHENEVER in cli/labcli/previewrun.py. */
const ALWAYS = ["git_pull", "fpm_restart", "app_restart", "artisan_queue_restart", "workers_restart"];

/** The steps are read from the project only when somebody opens the list. */
function Steps({ name, saved, onSave }: { name: string; saved: string[]; onSave: (steps: string[]) => Promise<void> }) {
  const t = useT();
  const q = useLoad(() => get<{ steps: Step[] }>(`/api/sites/${name}/deploy`), [name]);
  const [sel, setSel] = useState<Set<string> | null>(null);
  const [busy, setBusy] = useState(false);
  const chosen = sel ?? new Set(saved);
  const steps = (q.data?.steps ?? []).filter((s) => !ALWAYS.includes(s.id));
  const picked = steps.map((s) => s.id).filter((i) => chosen.has(i));
  const toggle = (id: string) => {
    const n = new Set(chosen);
    if (!n.delete(id)) n.add(id);
    setSel(n);
  };
  return (
    <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
      <p className="small muted">{t("prv.steps.d")}</p>
      <ul className="list">
        {steps.map((s) => (
          <li key={s.id} className="list-row">
            <label className="check"><input type="checkbox" checked={chosen.has(s.id)} disabled={busy} onChange={() => toggle(s.id)} />{stepLabel(s)}</label>
          </li>
        ))}
      </ul>
      {picked.length > MAX_STEPS && <Alert tone="warn">{t("manage.dp.max")}</Alert>}
      <div className="row-end">
        <button type="button" className="btn" disabled={busy || !sel || picked.length === 0 || picked.length > MAX_STEPS} onClick={async () => { setBusy(true); await onSave(picked); setBusy(false); }}>{busy ? t("ops.saving") : t("common.save")}</button>
      </div>
    </State>
  );
}

/** What a push does to the copies of this site. */
export function AutoUpdate({ name, d, onSaved }: { name: string; d: Previews; onSaved: () => Promise<void> }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const save = async (body: { auto?: boolean; steps?: string[] }) => {
    setBusy(true);
    setNote(null);
    try {
      await post(`/api/sites/${name}/previews/settings`, body);
      await onSaved();
      setNote({ tone: "ok", text: t("ops.wh.saved") });
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  const repo = d.other_repo.trim();
  return (
    <Card
      title={<span id="prv-auto">{t("prv.auto.t")}</span>}
      action={
        <button type="button" role="switch" aria-checked={d.auto} aria-labelledby="prv-auto" aria-describedby="prv-auto-d" disabled={busy} className={`switch ${d.auto ? "on" : ""}`} onClick={() => void save({ auto: !d.auto })}>
          <span className="switch-knob" />
        </button>
      }
    >
      <p id="prv-auto-d" className="small muted">{t("prv.auto.on")} {can("hook") ? <>{t(d.hook ? "prv.auto.d" : "prv.auto.unset")} <a href={`#/website/${name}/deploy`}>{t("prv.auto.link")}</a></> : t(d.hook ? "prv.auto.uses" : "prv.auto.unsetAsk")}</p>
      {d.auto && d.other_repo && <Alert tone="warn">{repo ? t("prv.auto.other", { repo }) : t("prv.auto.otherUnnamed")}</Alert>}
      {/* Which steps there are to choose from is part of Deploy. */}
      {can("deploy") && (
        <Fold title={t("prv.steps")} meta={String(d.steps.length)} open={open} onToggle={setOpen}>
          {open && <Steps name={name} saved={d.steps} onSave={(steps) => save({ steps })} />}
        </Fold>
      )}
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
    </Card>
  );
}
