import { useState } from "react";
import { Cog, CalendarClock } from "lucide-react";
import { errText, get, post } from "../../api";
import { Alert, Card, Chip, Modal, State, useLoad, type Tone } from "../../ui";
import { useT } from "../../i18n";
import { useNoteExpire } from "../ui/useExpire";
import { createRequest, needsAttention, sortProjects, type LaravelProject, type Make } from "./laravelModel";

const TONE: Record<string, Tone> = { present: "ok", recommended: "warn", check: "info", unused: "mute", sync: "mute" };

/** Suggests the scheduler cron job and the queue worker for detected Laravel projects. Creates nothing until the button is pressed. */
export default function LaravelHints({ onChanged }: { onChanged: () => void }) {
  const t = useT();
  const { data, error, loading, reload } = useLoad(() => get<{ projects: LaravelProject[] }>("/api/laravel"));
  const [pick, setPick] = useState<{ make: Make; p: LaravelProject } | null>(null);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const projects = sortProjects(data?.projects ?? []);
  const attn = projects.filter(needsAttention).length;

  const cell = (make: Make, p: LaravelProject) => {
    const part = make === "scheduler" ? p.schedule : p.queue;
    const state = part.state;
    const reason =
      make === "scheduler"
        ? t(`dev.lv.sched.${state}`, { n: p.schedule.count, task: p.schedule.task })
        : t(`dev.lv.queue.${state}`, { conn: p.queue.connection || "?", n: p.queue.users, names: p.queue.workers.join(", ") });
    const existing = state === "present";
    return (
      <td data-label={t(make === "scheduler" ? "dev.lv.col.sched" : "dev.lv.col.queue")}>
        <Chip tone={TONE[state] ?? "mute"}>{t(`dev.lv.state.${state}`)}</Chip>
        <span className="small muted lv-why">{reason}</span>
        {!existing && part.name && (
          <button type="button" className={`btn btn-sm${state === "recommended" ? " btn-primary" : state === "check" ? "" : " btn-ghost"}`} onClick={() => setPick({ make, p })}>
            {make === "scheduler" ? <CalendarClock size={16} aria-hidden="true" /> : <Cog size={16} aria-hidden="true" />}{" "}
            {state === "recommended" || state === "check" ? t(`dev.lv.make.${make}`) : t(`dev.lv.makeAnyway.${make}`)}
            <span className="sr"> {p.site}</span>
          </button>
        )}
      </td>
    );
  };

  return (
    <Card title={t("dev.lv.title")}>
      <State loading={loading && !data} error={error} stale={!!data} empty={!!data && projects.length === 0} emptyState={{ kind: "off", compact: true, icon: Cog, title: t("manage.lv.off.t"), desc: t("manage.lv.off.d") }} onRetry={reload} skeleton="rows">
        <p className="small muted">{t("dev.lv.desc")}</p>
        {attn > 0 && <Alert tone="warn">{t("dev.lv.attn", { n: attn })}</Alert>}
        {note && <Alert tone={note.tone}>{note.text}</Alert>}
        <div className="tbl-wrap">
          <table className="tbl lv-table">
            <thead>
              <tr>
                <th scope="col">{t("dev.lv.col.project")}</th>
                <th scope="col">{t("dev.lv.col.sched")}</th>
                <th scope="col">{t("dev.lv.col.queue")}</th>
              </tr>
            </thead>
            <tbody>
              {projects.map((p) => (
                <tr key={p.site}>
                  <th scope="row">
                    <span className="mono">{p.site}</span>
                    <span className="small muted lv-why">{[p.laravel && `Laravel ${p.laravel}`, p.php && `PHP ${p.php}`].filter(Boolean).join(" · ")}</span>
                  </th>
                  {cell("scheduler", p)}
                  {cell("worker", p)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </State>
      {pick && (
        <ConfirmCreate
          make={pick.make}
          p={pick.p}
          onClose={() => setPick(null)}
          onDone={(text) => {
            setPick(null);
            setNote({ tone: "ok", text });
            reload();
            onChanged();
          }}
        />
      )}
    </Card>
  );
}

function ConfirmCreate({ make, p, onClose, onDone }: { make: Make; p: LaravelProject; onClose: () => void; onDone: (text: string) => void }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const req = createRequest(make, p);
  if (!req) return null;
  const go = async () => {
    setBusy(true);
    setErr("");
    try {
      await post(`/api/tasks/${req.kind}`, req.body);
      onDone(t("dev.lv.created", { name: String(req.body.name) }));
    } catch (x) {
      setErr(errText(x));
      setBusy(false);
    }
  };
  return (
    <Modal title={t(`dev.lv.confirm.${make}`, { site: p.site })} onClose={onClose}>
      <div className="stack">
        <p>{t(`dev.lv.confirmBody.${make}`)}</p>
        <dl className="kv">
          <div><dt>{t("dev.lv.f.name")}</dt><dd className="mono">{String(req.body.name)}</dd></div>
          <div><dt>{t("dev.lv.f.dir")}</dt><dd className="mono">{p.root}</dd></div>
          <div><dt>{t("dev.lv.f.cmd")}</dt><dd className="mono">{String(req.body.cmd)}{p.php ? ` (PHP ${p.php})` : ""}</dd></div>
          <div><dt>{t("dev.lv.f.when")}</dt><dd>{make === "scheduler" ? t("dev.lv.when.sched") : t("dev.lv.when.worker")}</dd></div>
        </dl>
        <p className="small muted">{t("dev.lv.after")}</p>
        {err && <p className="alert alert-bad pre" role="alert">{err}</p>}
        <div className="row">
          <button type="button" className="btn" onClick={onClose} disabled={busy}>{t("common.cancel")}</button>
          <button type="button" className="btn btn-primary" onClick={go} disabled={busy}>{busy ? t("dev.lv.creating") : t("dev.lv.create")}</button>
        </div>
      </div>
    </Modal>
  );
}
