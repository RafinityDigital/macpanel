import { useState } from "react";
import { CalendarClock, Code2, Globe, Link2, Terminal } from "lucide-react";
import { errText, get, post } from "../../api";
import { Alert, Field, Modal, useLoad } from "../../ui";
import { parseTaskCommand } from "./command";
import { days, DEFAULT_PICK, describe, fromSpec, modes, nextRuns, toBody, type Mode, type Pick } from "./schedule";
import { clock, localeTag, t, useT, currentTld } from "../../i18n";
import { usePhpVersions } from "../sites/usePhpVersions";

// Type icons: Terminal = shell script, Code2 = programming language, Link2 = URL; used in the table and the form so the type can be seen at a glance.
export type TaskType = "shell" | "php" | "node" | "python" | "url" | "cmd";

/** A stored task as GET /api/tasks/{kind}/{name} returns it. `members`: the processes that one edit covers. `env`: only the names. */
export interface TaskDef {
  name: string;
  members: { name: string; on: boolean }[];
  type: TaskType;
  dir: string;
  cmd: string;
  script: string;
  url: string;
  php: string;
  env: string[];
  procs?: number;
  schedule?: string;
}

export const taskTypes = (): { id: TaskType; label: string; hint: string; worker: boolean }[] => [
  { id: "shell", label: t("dev.task.type.shell"), hint: t("dev.task.hint.shell"), worker: true },
  { id: "php", label: "PHP", hint: t("dev.task.hint.php"), worker: true },
  { id: "node", label: "Node", hint: t("dev.task.hint.node"), worker: true },
  { id: "python", label: "Python", hint: t("dev.task.hint.python"), worker: true },
  { id: "url", label: t("dev.task.type.url"), hint: t("dev.task.hint.url"), worker: false },
];

export const TypeIcon = ({ t, size = 16 }: { t: string; size?: number }) => {
  const I = t === "shell" ? Terminal : t === "url" ? Link2 : t === "php" || t === "node" || t === "python" ? Code2 : Globe;
  return <I size={size} className="icon" aria-hidden="true" />;
};

const DEFAULT_CMD: Record<string, string> = { php: "php artisan schedule:run", node: "npm run start", python: "python3 worker.py", shell: "", url: "" };
const MAX_SCRIPT = 20000;
const fmtNext = (d: Date) => `${d.toLocaleDateString(localeTag(), { weekday: "short", day: "numeric", month: "short" })}, ${clock(d)}`;

export function SchedulePicker({ pick, set }: { pick: Pick; set: (p: Pick) => void }) {
  const t = useT();
  const up = (k: keyof Pick, v: Pick[keyof Pick]) => set({ ...pick, [k]: v });
  const r = toBody(pick);
  const spec = "error" in r ? "" : (r.body.every ? `every ${r.body.every}` : r.body.at ? (() => { const [h, m] = r.body.at!.split(":"); return `${Number(m)} ${Number(h)} * * *`; })() : r.body.cron ?? "");
  const next = spec && !spec.startsWith("every") ? nextRuns(spec) : [];
  return (
    <fieldset className="stack sched">
      <legend className="field-label"><CalendarClock size={16} className="icon" aria-hidden="true" /> {t("dev.task.schedule")}</legend>
      <div className="grid2">
        <Field label={t("dev.task.pattern")}>
          {(id) => (
            <select id={id} value={pick.mode} onChange={(e) => up("mode", e.target.value as Mode)}>
              {modes().map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
            </select>
          )}
        </Field>
        {(pick.mode === "minutes" || pick.mode === "hours") && (
          <Field label={pick.mode === "minutes" ? t("dev.task.everyHowManyMin") : t("dev.task.everyHowManyHour")} hint={pick.mode === "minutes" ? t("dev.task.range59") : t("dev.task.range999")}>
            {(id, d) => <input id={id} aria-describedby={d} className="mono" inputMode="numeric" placeholder="5" value={pick.n} onChange={(e) => up("n", e.target.value)} required />}
          </Field>
        )}
        {pick.mode === "hourly" && (
          <Field label={t("dev.task.atMinute")} hint={t("dev.task.range0")}>
            {(id, d) => <input id={id} aria-describedby={d} className="mono" inputMode="numeric" placeholder="0" value={pick.minute} onChange={(e) => up("minute", e.target.value)} required />}
          </Field>
        )}
        {(pick.mode === "daily" || pick.mode === "weekly" || pick.mode === "monthly") && (
          <Field label={t("dev.task.time24")} hint={t("dev.task.tz")}>
            {(id, d) => <input id={id} aria-describedby={d} type="time" value={pick.time} onChange={(e) => up("time", e.target.value)} required />}
          </Field>
        )}
        {pick.mode === "monthly" && (
          <Field label={t("dev.task.date")} hint={t("dev.task.dateHint")}>
            {(id, d) => <input id={id} aria-describedby={d} className="mono" inputMode="numeric" placeholder="1" value={pick.dom} onChange={(e) => up("dom", e.target.value)} required />}
          </Field>
        )}
      </div>
      {pick.mode === "weekly" && (
        <div className="stack">
          <span className="field-label" id="days-label">{t("dev.task.days")}</span>
          <div className="row" role="group" aria-labelledby="days-label">
            {days().map((d, i) => (
              <button key={d} type="button" className={`chip-btn ${pick.days.includes(i) ? "on" : ""}`} aria-pressed={pick.days.includes(i)} onClick={() => up("days", pick.days.includes(i) ? pick.days.filter((x) => x !== i) : [...pick.days, i])}>
                {d}
              </button>
            ))}
          </div>
        </div>
      )}
      {pick.mode === "custom" && (
        <div className="stack">
          <Field label={t("dev.task.cronExpr")} hint={t("dev.task.cronHint")}>
            {(id, d) => <input id={id} aria-describedby={d} className="mono" placeholder="*/15 8-17 * * 1-5" value={pick.cron} onChange={(e) => up("cron", e.target.value)} required />}
          </Field>
          <div className="row">
            {[[t("dev.task.p.min"), "* * * * *"], [t("dev.task.p.min5"), "*/5 * * * *"], [t("dev.task.p.min30"), "*/30 * * * *"], [t("dev.task.p.hour"), "@hourly"], [t("dev.task.p.day"), "@daily"], [t("dev.task.p.weekdays"), "0 8 * * 1-5"], [t("dev.task.p.week"), "@weekly"], [t("dev.task.p.month"), "@monthly"]].map(([l, v]) => (
              <button key={v} type="button" className="btn btn-sm" onClick={() => up("cron", v)}>{l}</button>
            ))}
          </div>
        </div>
      )}
      <div className="sched-note" role="status" aria-live="polite">
        <p className={`small ${"error" in r ? "field-err" : "muted"}`}>
          {"error" in r ? r.error : <><strong>{describe(spec)}</strong>{next.length > 0 && <> · {t("dev.task.next")}: {next.map((d) => fmtNext(d)).join("; ")}</>}</>}
        </p>
        {/* For those used to crontab: its equivalent. "every" is no equivalent: launchd counts it from when it was loaded, not on the full minute. */}
        {!("error" in r) && (spec.startsWith("every") ? <p className="small muted">{t("dev.task.everyNote")}</p> : pick.mode !== "custom" && pick.mode !== "boot" && <p className="small muted">{t("dev.task.sameAs")} <span className="mono">{spec}</span></p>)}
      </div>
    </fieldset>
  );
}

/** The form of a new task, or of an existing one (`edit`): then only what was changed is sent, and the rest of the task stays exactly as it is. */
export default function AddTask({ kind, edit, onClose, onDone }: { kind: "worker" | "job"; edit?: TaskDef; onClose: () => void; onDone: () => void }) {
  const t = useT();
  const phpVersions = usePhpVersions();
  // Without a choice a task uses the PHP linked by Homebrew, not the version of its site and not the terminal default: name the version.
  const brew = useLoad(() => get<{ brew_linked?: string }>("/api/php/default")).data?.brew_linked ?? "";
  const [first] = useState(() => edit
    ? { name: edit.name, dir: edit.dir, type: edit.type === "cmd" ? parseTaskCommand(edit.cmd).type : edit.type, cmd: edit.cmd, script: edit.script, url: edit.url, php: edit.php, procs: String(edit.procs ?? 1) }
    : { name: "", dir: "", type: "shell" as TaskType, cmd: "", script: "", url: "", php: "", procs: "1" });
  const [f, setF] = useState(first);
  const stored = edit?.schedule !== undefined ? fromSpec(edit.schedule) : DEFAULT_PICK;
  const [pick, setPick] = useState<Pick>(stored ?? DEFAULT_PICK);
  // null = the schedule was not touched: it is not sent, and a stored one that this form cannot show stays as it is.
  const [sched, setSched] = useState<Pick | null>(edit ? null : pick);
  const [picking, setPicking] = useState(!!stored);
  const setSchedule = (p: Pick) => { setPick(p); setSched(p); };
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const up = (k: keyof typeof f, v: string) => setF((p) => ({ ...p, [k]: v }));
  const types = taskTypes().filter((ty) => kind === "job" || ty.worker);
  if (first.type === "cmd") types.push({ id: "cmd", label: t("dev.task.type.cmd"), hint: t("dev.task.hint.cmd"), worker: true });
  const setType = (ty: TaskType) => setF((p) => ({ ...p, type: ty, cmd: p.cmd === "" || Object.values(DEFAULT_CMD).includes(p.cmd) ? DEFAULT_CMD[ty] : p.cmd }));
  const when = kind === "job" && sched ? toBody(sched) : { body: {} };
  const bytes = new TextEncoder().encode(f.script).length;
  const noun = t(kind === "worker" ? "dev.task.noun.worker" : "dev.task.noun.job");

  /** Everything for a new task; for an existing one only the fields that differ. */
  const changes = (schedule: object) => {
    const content = f.type === "shell" ? "script" : f.type === "url" ? "url" : "cmd";
    const body: Record<string, unknown> = edit ? {} : { name: f.name };
    if (!edit || f.type !== first.type || f[content] !== first[content]) Object.assign(body, { type: f.type, [content]: f[content] });
    if (edit ? f.dir !== first.dir : f.type !== "url" || f.dir) body.dir = f.dir;
    if (f.type !== "url" && f.php !== first.php) body.php = f.php || "auto";
    if (kind === "worker" && (!edit || f.procs !== first.procs)) body.procs = Number(f.procs);
    return Object.assign(body, schedule);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if ("error" in when) return setErr(when.error);
    const body = changes(when.body);
    if (edit && !Object.keys(body).length) return onClose();
    setBusy(true);
    setErr("");
    try {
      if (edit) await post(`/api/tasks/${kind}/${edit.members[0].name}/edit`, body);
      else await post(`/api/tasks/${kind}`, body);
      onDone();
    } catch (x) {
      setErr(errText(x));
      setBusy(false);
    }
  };

  return (
    <Modal title={t(edit ? "dev.task.editTitle" : "dev.task.add", { noun, name: f.name })} onClose={onClose} wide>
      <form onSubmit={submit} className="stack">
        <div className="grid2">
          <Field label={t("dev.col.name")} hint={t(edit ? "dev.task.nameFixed" : "dev.task.nameHint")}>
            {(id, d) => <input id={id} aria-describedby={d} disabled={!!edit} data-autofocus={edit ? undefined : true} className="mono" placeholder="queue-default" maxLength={39} value={f.name} onChange={(e) => up("name", e.target.value.toLowerCase())} required pattern="[a-z][a-z0-9\-]{0,38}" title={t("dev.task.nameHint")} />}
          </Field>
          <Field label={t("dev.task.type")} hint={types.find((ty) => ty.id === f.type)?.hint}>
            {(id, d) => (
              <select id={id} aria-describedby={d} data-autofocus={edit ? true : undefined} value={f.type} onChange={(e) => setType(e.target.value as TaskType)}>
                {types.map((ty) => <option key={ty.id} value={ty.id}>{ty.label}</option>)}
              </select>
            )}
          </Field>
        </div>
        <div className="grid2">
          <Field label={f.type === "url" ? t("dev.task.dirOpt") : t("dev.task.dir")} hint={t("dev.task.dirHint")}>
            {(id, d) => <input id={id} aria-describedby={d} className="mono" value={f.dir} onChange={(e) => up("dir", e.target.value)} required={f.type !== "url"} placeholder={t("dev.task.dirPh")} />}
          </Field>
          {f.type !== "url" && (
            <Field label={t("dev.task.phpVer")} hint={t("dev.task.phpVerHint")}>
              {(id, d) => (
                <select id={id} aria-describedby={d} value={f.php} onChange={(e) => up("php", e.target.value)}>
                  <option value="">{brew ? t("dev.task.phpBrew", { v: brew }) : t("dev.task.phpDefault")}</option>
                  {/* The version the task has now stays in the list, also while the list loads or after that version was removed: otherwise it would read "Automatic". */}
                  {[...new Set([...phpVersions, ...(first.php ? [first.php] : [])])].sort().map((v) => <option key={v}>{v}</option>)}
                </select>
              )}
            </Field>
          )}
        </div>
        {f.type === "shell" && (
          <Field label={t("dev.task.script")} hint={t("dev.task.scriptHint", { bytes, max: MAX_SCRIPT })}>
            {(id, d) => <textarea id={id} aria-describedby={d} className="mono script-box" rows={9} spellCheck={false} maxLength={MAX_SCRIPT} placeholder={t("dev.task.shellPh")} value={f.script} onChange={(e) => up("script", e.target.value)} required />}
          </Field>
        )}
        {f.type !== "shell" && f.type !== "url" && (
          <Field label={t("dev.task.cmd")} hint={t("dev.task.cmdHint")}>
            {(id, d) => <input id={id} aria-describedby={d} className="mono" placeholder={DEFAULT_CMD[f.type]} value={f.cmd} onChange={(e) => up("cmd", e.target.value)} required />}
          </Field>
        )}
        {f.type === "url" && (
          <Field label={t("dev.task.urlAddr")} hint={t("dev.task.urlHint")}>
            {(id, d) => <input id={id} aria-describedby={d} className="mono" type="url" placeholder={`https://example.${currentTld()}/schedule/run`} value={f.url} onChange={(e) => up("url", e.target.value)} required />}
          </Field>
        )}
        {kind === "worker" ? (
          <Field label={t("dev.task.procs")} hint={t("dev.task.procsHint")}>{(id, d) => <input id={id} aria-describedby={d} type="number" min={1} max={8} placeholder="1" required value={f.procs} onChange={(e) => up("procs", e.target.value)} />}</Field>
        ) : picking ? (
          <SchedulePicker pick={pick} set={setSchedule} />
        ) : (
          <p className="row">
            <span>{t("dev.task.schedNow", { when: describe(edit?.schedule ?? "") || "-" })}</span>
            <button type="button" className="btn btn-sm" onClick={() => { setPicking(true); setSched(pick); }}>{t("dev.task.schedChange")}</button>
          </p>
        )}
        {edit && edit.members.length > 1 && <p className="small">{t("dev.task.editAll", { names: edit.members.map((m) => m.name).join(", ") })}</p>}
        {edit && edit.env.length > 0 && <p className="small">{t("dev.task.envKept", { names: edit.env.join(", ") })}</p>}
        {f.type === "shell" && <Alert tone="warn">{t("dev.task.shellWarn")}</Alert>}
        {err && <Alert>{err}</Alert>}
        {edit && <p className="small">{t(!edit.members.some((m) => m.on) ? "dev.task.editOff" : kind === "job" ? "dev.task.editNoteJob" : "dev.task.editNote")}</p>}
        <p className="small muted">{t("dev.task.reauthNote")}</p>
        <div className="row-end">
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn btn-primary" disabled={busy}>{busy ? t(edit ? "dev.task.saving" : "dev.task.creating") : t(edit ? "dev.task.save" : "dev.task.create")}</button>
        </div>
      </form>
    </Modal>
  );
}
