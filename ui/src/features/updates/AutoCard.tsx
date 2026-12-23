import { useState } from "react";
import { errText, fmtTime, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, Field, State } from "../../ui";
import { useExpire } from "../ui/useExpire";
import { DAYS, groupSkipped, runText, type AutoItem, type AutoRun, type AutoStatus } from "./auto";

interface Props {
  data: AutoStatus | null;
  error: string;
  loading: boolean;
  reload: () => Promise<unknown>;
}

const ver = (i: AutoItem) => (i.from && i.to ? `${i.name} ${i.from} → ${i.to}` : `${i.name} ${i.to}`.trim());

/** Pembaruan otomatis: satu sakelar, jadwalnya, apa yang terjadi terakhir kali, dan apa yang sedang menahannya. */
export default function AutoCard({ data: s, error, loading, reload }: Props) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useExpire(err, () => setErr(""));
  const [edit, setEdit] = useState(false);
  const act = async (path: "/api/updates/auto" | "/api/updates/auto/ack", body: unknown) => {
    setBusy(true);
    setErr("");
    try {
      await post(path, body);
      setEdit(false);
      await reload();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  };
  const save = (change: Partial<AutoStatus>) => {
    if (!s) return;
    const n = { ...s, ...change };
    void act("/api/updates/auto", { enabled: n.enabled, mode: n.mode, every: n.every, day: n.day, time: n.time });
  };
  return (
    <Card
      title={<span id="up-auto">{t("ops.au.title")}</span>}
      action={
        s && (
          <button type="button" role="switch" aria-checked={s.enabled} aria-labelledby="up-auto" aria-describedby="up-auto-d" disabled={busy || s.state === "running"} className={`switch ${s.enabled ? "on" : ""}`} onClick={() => save({ enabled: !s.enabled })}>
            <span className="switch-knob" />
          </button>
        )
      }
    >
      <State loading={loading && !s} error={error} onRetry={() => void reload()} skeleton="rows" stale={!!s}>
        {s && (
          <div className="stack">
            <p id="up-auto-d">{t(s.mode === "install" ? "ops.au.desc" : "ops.au.descNotify")}</p>
            {err && <Alert>{err}</Alert>}
            <Condition s={s} busy={busy} onAck={() => void act("/api/updates/auto/ack", {})} />
            {edit ? (
              <ScheduleForm s={s} busy={busy} onSave={save} onCancel={() => setEdit(false)} />
            ) : (
              <dl className="kv au-facts">
                <div>
                  <dt>{t("ops.au.every")}</dt>
                  <dd>
                    {s.every === "daily" ? t("ops.au.sumDaily", { time: s.time }) : t("ops.au.sumWeekly", { day: t(`ops.au.day.${s.day}`), time: s.time })}. {t(`ops.au.mode.${s.mode}`)}.{" "}
                    <button type="button" className="linklike au-edit" disabled={busy || s.state === "running"} onClick={() => setEdit(true)}>
                      {t("ops.au.edit")}
                    </button>
                  </dd>
                </div>
                {s.enabled && s.next > 0 && s.state !== "broken" && (
                  <div>
                    <dt>{t("ops.au.next")}</dt>
                    <dd>{fmtTime(s.next)}</dd>
                  </div>
                )}
                {(s.enabled || s.last) && (
                  <div>
                    <dt>{t("ops.au.last")}</dt>
                    <dd>{s.last ? `${fmtTime(s.last.at)}${s.last.late ? ` (${t("ops.au.late")})` : ""}. ${runText(t, s.last)}.` : t("ops.au.never")}</dd>
                  </div>
                )}
              </dl>
            )}
            {s.last && s.last.installed.length + s.last.skipped.length + (s.last.failed ? 1 : 0) > 0 && <LastRun r={s.last} />}
          </div>
        )}
      </State>
    </Card>
  );
}

/** Hanya satu keadaan yang ditampilkan: yang paling menentukan apa yang terjadi berikutnya. */
function Condition({ s, busy, onAck }: { s: AutoStatus; busy: boolean; onAck: () => void }) {
  const t = useT();
  if (s.hold) {
    return (
      <div className="alert alert-bad stack" role="alert">
        <p>{s.hold.name ? t("ops.au.hold", { name: s.hold.name }) : t("ops.au.holdStop")}</p>
        <p className="small au-path">{t("ops.au.log", { path: s.log })}</p>
        <div>
          <button type="button" className="btn" disabled={busy} onClick={onAck}>
            {t("ops.au.ack")}
          </button>
        </div>
      </div>
    );
  }
  if (!s.enabled) return null;
  const times = { time: fmtTime(s.missed), retry: fmtTime(s.retry) };
  switch (s.state) {
    case "broken":
      return <Alert>{t("ops.au.st.broken")}</Alert>;
    case "running":
      return <p className="callout" role="status">{t("ops.au.st.running")}</p>;
    case "waiting_network":
    case "catching_up":
      return <Alert tone="warn">{t(`ops.au.st.${s.state}`, times)}</Alert>;
    case "postponed":
      return <Alert tone="warn">{t("ops.au.st.postponed", { ...times, why: s.waiting_why === "services" ? t("ops.au.why.services", { names: s.waiting.join(", ") }) : t("ops.au.why.busy") })}</Alert>;
  }
  if (s.mode === "install" && !s.backup_ok) {
    return (
      <p className="alert alert-warn" role="status">
        {t("ops.au.noBackup")}{" "}
        <a className="row-link" href="#/backup">
          {t("ops.au.openBackup")}
        </a>
      </p>
    );
  }
  return null;
}

function ScheduleForm({ s, busy, onSave, onCancel }: { s: AutoStatus; busy: boolean; onSave: (c: Partial<AutoStatus>) => void; onCancel: () => void }) {
  const t = useT();
  const [mode, setMode] = useState(s.mode);
  const [every, setEvery] = useState(s.every);
  const [day, setDay] = useState(s.day);
  const [time, setTime] = useState(s.time);
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ mode, every, day, time });
      }}
    >
      <div className="grid2">
        <Field label={t("ops.au.mode")}>
          {(id) => (
            <select id={id} value={mode} onChange={(e) => setMode(e.target.value as AutoStatus["mode"])}>
              {(["install", "notify"] as const).map((m) => <option key={m} value={m}>{t(`ops.au.mode.${m}`)}</option>)}
            </select>
          )}
        </Field>
        <Field label={t("ops.au.every")}>
          {(id) => (
            <select id={id} value={every} onChange={(e) => setEvery(e.target.value as AutoStatus["every"])}>
              {(["weekly", "daily"] as const).map((m) => <option key={m} value={m}>{t(`ops.au.every.${m}`)}</option>)}
            </select>
          )}
        </Field>
        {every === "weekly" && (
          <Field label={t("ops.au.day")}>
            {(id) => (
              <select id={id} value={day} onChange={(e) => setDay(e.target.value as AutoStatus["day"])}>
                {DAYS.map((d) => <option key={d} value={d}>{t(`ops.au.day.${d}`)}</option>)}
              </select>
            )}
          </Field>
        )}
        <Field label={t("ops.au.time")} hint={t("ops.au.timeHint")}>
          {(id, dd) => <input id={id} aria-describedby={dd} type="time" value={time} onChange={(e) => setTime(e.target.value)} required />}
        </Field>
      </div>
      <div className="row">
        <button className="btn btn-primary" disabled={busy || !/^\d\d:\d\d$/.test(time)}>{busy ? t("common.processing") : t("ops.au.save")}</button>
        <button type="button" className="btn" disabled={busy} onClick={onCancel}>{t("common.cancel")}</button>
      </div>
    </form>
  );
}

function LastRun({ r }: { r: AutoRun }) {
  const t = useT();
  return (
    <details className="px-more">
      <summary>{t("ops.au.detail")}</summary>
      <dl className="kv au-run">
        {r.failed && (
          <div>
            <dt>{t("ops.au.failed")}</dt>
            <dd>
              <span className="mono">{ver(r.failed)}</span>: {t(`ops.au.fail.${["partial", "timeout"].includes(r.failed.why ?? "") ? r.failed.why : "failed"}`)}
            </dd>
          </div>
        )}
        {r.installed.length > 0 && (
          <div>
            <dt>{t("ops.au.installed")}</dt>
            <dd className="mono">{r.installed.map(ver).join(", ")}</dd>
          </div>
        )}
        {groupSkipped(t, r.skipped).map((g) => (
          <div key={g.why}>
            <dt>{g.why.charAt(0).toUpperCase() + g.why.slice(1)}</dt>
            <dd className="mono">{g.items.map(ver).join(", ")}</dd>
          </div>
        ))}
      </dl>
      {r.errors.length > 0 && <p className="small muted">{t("ops.au.errors", { list: r.errors.join(", ") })}</p>}
    </details>
  );
}
