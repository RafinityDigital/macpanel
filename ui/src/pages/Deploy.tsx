import { useState } from "react";
import { Rocket } from "lucide-react";
import { errText, get, post } from "../api";
import { can, isOperator } from "../role";
import { trackJob } from "../jobs";
import { labOutput } from "../serverText";
import { Alert, Card, Chip, EmptyState, FormEnd, Send, State, useLoad } from "../ui";
import { useJobActive } from "../features/manage/busy";
import { DeployKey, type GitInfo } from "../features/deploy/DeployKey";
import { DeployHistory } from "../features/deploy/DeployHistory";
import { LaravelSetup } from "../features/deploy/LaravelSetup";
import { stepLabel } from "../features/manage/text";
import Webhook, { MAX_STEPS } from "./Webhook";
import { useT } from "../i18n";
import { useExpire } from "../features/ui/useExpire";

interface Info {
  dir: string;
  php: string | null;
  laravel?: boolean;
  /** `on`: ticked to begin with; `lab` decides, because it knows whether the project has a queue worker. */
  steps: { id: string; label: string; on?: boolean }[];
  git: GitInfo | null;
}

const EXCLUSIVE: Record<string, string> = { composer_install: "composer_install_nodev", composer_install_nodev: "composer_install" };

export default function Deploy({ name }: { name: string }) {
  const t = useT();
  const q = useLoad(() => get<Info>(`/api/sites/${name}/deploy`), [name]);
  const [sel, setSel] = useState<Set<string> | null>(null);
  const [sending, setBusy] = useState(false);
  // A deploy keeps running when the tab changes; its button follows the job status, not just the state of this component.
  const jobActive = useJobActive();
  const busy = sending || jobActive(t("ops.dp.job", { name }));
  const [out, setOut] = useState<{ ok: boolean; text: string } | null>(null);
  const [err, setErr] = useState("");
  useExpire(err, () => setErr(""));
  const [version, setVersion] = useState(0);
  const changed = () => {
    setVersion((v) => v + 1);
    void q.reload();
  };
  const steps = q.data?.steps ?? [];
  const chosen = sel ?? new Set(steps.filter((s) => s.on).map((s) => s.id));
  const toggle = (id: string) => {
    const n = new Set(chosen);
    if (n.has(id)) n.delete(id);
    else {
      n.add(id);
      if (EXCLUSIVE[id]) n.delete(EXCLUSIVE[id]);
    }
    setSel(n);
  };
  const run = async () => {
    setBusy(true);
    setErr("");
    setOut(null);
    try {
      const ordered = steps.filter((s) => chosen.has(s.id)).map((s) => s.id);
      const r = await post<{ job: number }>(`/api/sites/${name}/deploy`, { steps: ordered });
      trackJob(r.job, t("ops.dp.job", { name }), (j) => {
        setBusy(false);
        setOut({ ok: j.status === "ok", text: j.output });
        changed();
      });
    } catch (x) {
      setBusy(false);
      setErr(errText(x));
    }
  };
  if (q.error === t("lab.deploy.no_root")) {
    return (
      <Card title={t("ops.dp.unavailable")}>
        <p className="small muted">{t("ops.dp.unavailableBody")}</p>
      </Card>
    );
  }
  return (
    <div className="stack">
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        {q.data && (
          <>
            <Card title={t("ops.dp.project")}>
              <p className="mono small">{q.data.dir}</p>
              {q.data.git ? (
                <p className="small">
                  {t("ops.dp.branch")} <strong className="mono">{q.data.git.branch}</strong>{t("ops.dp.lastCommit")} <span className="mono">{q.data.git.commit}</span>{" "}
                  {q.data.git.dirty && <Chip tone="warn">{t("ops.dp.dirty")}</Chip>} {!q.data.git.remote && <Chip tone="warn">{t("ops.dp.noRemote")}</Chip>}
                </p>
              ) : (
                <p className="small muted">{t("ops.dp.noGit")}</p>
              )}
              <p className="small muted">{t("ops.dp.stepsNote")}</p>
            </Card>
            {q.data.laravel && <LaravelSetup name={name} onChanged={() => void q.reload()} />}
            <Card title={t("ops.dp.steps")}>
              {steps.length === 0 ? (
                <EmptyState kind="off" compact icon={Rocket} title={t("ops.dp.noSteps")} desc={t("empty.dp.d")} />
              ) : (
                <ul className="list">
                  {steps.map((s) => (
                    <li key={s.id} className="list-row">
                      <label className="check">
                        <input type="checkbox" checked={chosen.has(s.id)} onChange={() => toggle(s.id)} />
                        <span>{stepLabel(s)}</span>
                      </label>
                    </li>
                  ))}
                </ul>
              )}
              {chosen.size > MAX_STEPS && <Alert tone="warn">{t("manage.dp.max")}</Alert>}
              {err && <Alert>{err}</Alert>}
              <FormEnd lacks={[chosen.size === 0 && t("ops.dp.lack")]} why={chosen.size > MAX_STEPS && t("form.above")} ready={t("src.lv.can")}>
                <Send busy={busy} onClick={run}>
                  <Rocket size={18} aria-hidden="true" />
                  {busy ? t("ops.running") : t("ops.dp.run", { n: chosen.size })}
                </Send>
              </FormEnd>
            </Card>
            {out && (
              <Card title={out.ok ? t("ops.dp.resultOk") : t("ops.dp.resultBad")}>
                <pre className="logbox mono" tabIndex={0} aria-label={t("ops.dp.outputAria")}>{labOutput(out.text) || t("ops.dp.noOutput")}</pre>
              </Card>
            )}
            {q.data.git?.ssh && !isOperator() && <DeployKey name={name} git={q.data.git} onChanged={() => void q.reload()} />}
            <DeployHistory name={name} version={version} busy={busy || jobActive(t("ops.dph.jobCode", { name })) || jobActive(t("ops.dph.jobDb", { name }))} onChanged={changed} />
            {can("hook") && <Webhook name={name} steps={steps} />}
          </>
        )}
      </State>
    </div>
  );
}
