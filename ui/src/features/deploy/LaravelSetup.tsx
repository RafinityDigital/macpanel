import { useState } from "react";
import { errText, get, post } from "../../api";
import { useServices } from "../../data";
import { useT } from "../../i18n";
import { can } from "../../role";
import { Alert, Card, Chip, Field, FormEnd, Send, State, useLoad, type Tone } from "../../ui";
import { ENGINES, engineOff, engineOption, usableEngine, type Engine } from "../db/engines";
import { useJobActive } from "../manage/busy";
import { jobFail } from "../php/reason";
import { finished } from "../sites/source";
import { useExpire } from "../ui/useExpire";

type StepState = "done" | "todo" | "wait" | "own" | "missing";
/** GET /api/sites/{name}/laravel, from cli/labcli/laravelsetup.py. */
interface Status {
  ready: boolean;
  /** The front end still has to be built once before the pages show up. */
  build: boolean;
  steps: { id: string; state: StepState; engine?: string; name?: string }[];
}

const TONE: Record<StepState, Tone> = { done: "ok", own: "ok", todo: "mute", wait: "mute", missing: "warn" };

/** First-time setup of a Laravel project that was just cloned or copied. Every step looks before it acts, so running it twice is safe. */
export function LaravelSetup({ name, onChanged }: { name: string; onChanged: () => void }) {
  const t = useT();
  const q = useLoad(() => get<Status>(`/api/sites/${name}/laravel`), [name]);
  const svcs = useServices().data?.services;
  const [pick, setPick] = useState<Engine | "">("");
  const [sending, setSending] = useState(false);
  const [err, setErr] = useState("");
  useExpire(err, () => setErr(""));
  const label = t("src.lv.job", { name });
  const busy = useJobActive()(label) || sending;
  const steps = q.data?.steps ?? [];
  const db = steps.find((s) => s.id === "database");
  const asked = db?.state === "todo" && db.engine !== "sqlite";
  // The project's own choice first (DB_CONNECTION), as long as that server is running.
  const own = ENGINES.find((e) => e === db?.engine);
  const engine = pick || (own && !engineOff(svcs, own) ? own : usableEngine(svcs));
  const stuck = steps.some((s) => s.state === "missing");

  const run = async () => {
    setSending(true);
    setErr("");
    try {
      const r = await post<{ job: number }>(`/api/sites/${name}/laravel`, asked ? { db: engine } : {});
      const j = await finished(r.job, label);
      setErr(j.status === "ok" ? "" : jobFail(j.output)); // on success the card itself changes to "every step is done"
      await q.reload();
      onChanged();
    } catch (x) {
      setErr(errText(x));
    } finally {
      setSending(false);
    }
  };

  return (
    <Card title={t("src.lv.title")}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        {q.data && (
          <>
            <p className="small muted">{t(q.data.ready ? "src.lv.ready" : "src.lv.d")} {q.data.ready && q.data.build && t("src.lv.build")}</p>
            {!q.data.ready && (
              <>
                <ul className="list">
                  {steps.map((s) => (
                    <li key={s.id} className="list-row">
                      <span>{t(`src.lv.${s.id}`)}{s.id === "database" && s.name && s.state !== "todo" && <span className="mono small muted"> {s.name}</span>}</span>
                      <Chip tone={TONE[s.state]}>{t(`src.lv.st.${s.state}`)}</Chip>
                    </li>
                  ))}
                </ul>
                {stuck && <Alert tone="warn">{t(can("env") ? "src.lv.noEnv" : "src.lv.noEnvAsk")}</Alert>}
                {asked && !stuck && (
                  <Field label={t("src.lv.engine")}>
                    {(id) => (
                      <select id={id} value={engine} disabled={busy} onChange={(e) => setPick(e.target.value as Engine)}>
                        {ENGINES.map((en) => <option key={en} value={en} disabled={!!engineOff(svcs, en)}>{engineOption(svcs, en)}</option>)}
                      </select>
                    )}
                  </Field>
                )}
              </>
            )}
            {steps.some((s) => s.id === "migrate" && s.state === "own") && <p className="small muted">{t("src.lv.away")}</p>}
            {err && <Alert>{err}</Alert>}
            {!q.data.ready && (
              <FormEnd lacks={[!stuck && asked && !!engineOff(svcs, engine) && t("ops.in.lack.db")]} why={stuck && t("form.above")} ready={t("src.lv.can")}>
                <Send type="button" busy={busy} onClick={() => void run()}>{t(busy ? "src.lv.running" : "src.lv.run")}</Send>
              </FormEnd>
            )}
          </>
        )}
      </State>
    </Card>
  );
}
