import { useEffect, useRef, useState, type Ref } from "react";
import { ArrowRight, Check, Copy, Globe, Network, RotateCcw, ShieldCheck, TriangleAlert } from "lucide-react";
import { errText, get, post } from "../../api";
import { currentTld, useT } from "../../i18n";
import { Alert, Card, Chip, Field, Modal, State, useLoad, type Tone } from "../../ui";
import { ActionNote } from "../ui/ActionNote";
import { useNoteExpire } from "../ui/useExpire";
import { Fold } from "../ui/Fold";
import { canReview, confirmMatches, keptNames, leavingHost, parseResult, phaseOf, RECOMMENDED, tailscaleTarget, validateTld, type Check as TldCheck, type DomainStatus, type SetResult } from "./domainModel";

const LEVEL_TONE: Record<string, Tone> = { ok: "ok", warn: "warn", bad: "bad" };

// Icons: Globe = domain, Network = DNS, ShieldCheck = certificate, TriangleAlert = attention, ArrowRight = old -> new name, RotateCcw = roll back.

function CopyValue({ value, label }: { value: string; label: string }) {
  const t = useT();
  const [done, setDone] = useState(false);
  return (
    <span className="dom-copy">
      <code className="mono">{value}</code>
      <button data-read
        type="button"
        className="btn btn-sm btn-ghost"
        aria-label={t("settings.dom.copyAria", { what: label })}
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(value);
            setDone(true);
            setTimeout(() => setDone(false), 1500);
          } catch {
            /* the clipboard can be blocked */
          }
        }}
      >
        {done ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}
        <span className="sr">{done ? t("ops.job.copied") : t("ops.dc.copy")}</span>
      </button>
    </span>
  );
}

/** Dialog that asks for the sudo password for one action (finish/roll back the migration). The password is dropped from the state right after it is sent.
 *  `leaving`: this page is open through the address that the action will switch off. */
function SudoDialog({ title, body, leaving, verb, busyText, onSubmit, onClose }: { title: string; body: string; leaving: { host: string; next: string } | null; verb: string; busyText: string; onSubmit: (pw: string) => Promise<void>; onClose: () => void }) {
  const t = useT();
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const go = async () => {
    const secret = pw;
    setPw("");
    setBusy(true);
    setErr("");
    try {
      await onSubmit(secret);
    } catch (e) {
      setErr(errText(e));
      setBusy(false);
    }
  };
  return (
    <Modal title={title} onClose={onClose}>
      <form className="stack" autoComplete="off" onSubmit={(e) => { e.preventDefault(); if (pw && !busy) void go(); }}>
        <p>{body}</p>
        {leaving && <Alert tone="warn">{t("settings.dom.leaving", leaving)}</Alert>}
        <Field label={t("settings.dom.pw")} hint={t("settings.dom.pwHint")}>
          {(id, h) => <input id={id} aria-describedby={h} type="password" autoComplete="current-password" placeholder={t("fw.install.pwPh")} value={pw} disabled={busy} onChange={(e) => setPw(e.target.value)} />}
        </Field>
        {err && <p className="alert alert-bad pre" role="alert">{err}</p>}
        <div className="row-end">
          <button type="button" className="btn" onClick={onClose} disabled={busy}>{t("common.cancel")}</button>
          <button className="btn btn-primary" disabled={busy || pw === ""}>{busy ? busyText : verb}</button>
        </div>
      </form>
    </Modal>
  );
}

function StepsBar({ step, at }: { step: number; at: Ref<HTMLOListElement> }) {
  const t = useT();
  const names = [t("settings.dom.step1"), t("settings.dom.step2"), t("settings.dom.step3")];
  return (
    <ol className="dom-steps" ref={at} tabIndex={-1} aria-label={t("settings.dom.steps")}>
      {names.map((n, i) => (
        <li key={n} aria-current={i === step ? "step" : undefined} className={i < step ? "done" : i === step ? "on" : ""}>
          <span className="dom-step-n" aria-hidden="true">{i < step ? <Check size={14} /> : i + 1}</span>
          {n}
        </li>
      ))}
    </ol>
  );
}

function Next({ r, ip }: { r: SetResult; ip: string }) {
  const t = useT();
  return (
    <ul className="dom-next">
      {r.manual.map((m) => (
        <li key={m.code}>
          {m.code === "tailscale_dns" && (
            <>
              <Network size={18} aria-hidden="true" />
              <span>
                {t("settings.dom.next.tailscale")} {t("settings.dom.f.domain")}: <CopyValue value={r.new} label={t("settings.dom.f.domain")} /> {t("settings.dom.f.ns")}: <CopyValue value={m.ip || ip} label={t("settings.dom.f.ns")} />
              </span>
            </>
          )}
          {m.code === "env_urls" && (<><TriangleAlert size={18} aria-hidden="true" /><span>{t("settings.dom.next.env", { n: m.n ?? 0 })}</span></>)}
          {m.code === "restart_apps" && (<><TriangleAlert size={18} aria-hidden="true" /><span>{t("settings.dom.next.apps", { apps: (m.apps ?? []).join(", ") })}</span></>)}
          {m.code === "jobs_urls" && (<><TriangleAlert size={18} aria-hidden="true" /><span>{t("settings.dom.next.jobs", { jobs: (m.jobs ?? []).join(", ") })}</span></>)}
          {m.code === "relogin" && (<><Globe size={18} aria-hidden="true" /><span>{t("settings.dom.next.relogin", { host: m.host ?? `panel.${r.new}` })}</span></>)}
        </li>
      ))}
      {r.warn_certs.length > 0 && (
        <li><ShieldCheck size={18} aria-hidden="true" /><span>{t("settings.dom.next.certs", { sites: r.warn_certs.join(", ") })}</span></li>
      )}
    </ul>
  );
}

function ChangeDialog({ d, onClose, onDone }: { d: DomainStatus; onClose: () => void; onDone: () => void }) {
  const t = useT();
  const [step, setStep] = useState(0);
  const [raw, setRaw] = useState("");
  const [risk, setRisk] = useState(false);
  const [plan, setPlan] = useState<DomainStatus | null>(null);
  const [typed, setTyped] = useState("");
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [result, setResult] = useState<SetResult | null>(null);
  const first = useRef<HTMLInputElement>(null);
  const steps = useRef<HTMLOListElement>(null);
  const c: TldCheck = validateTld(raw);
  const same = c.ok && c.tld === d.tld;
  const ip = d.dns.ip ?? "";

  // The Continue and Back buttons are unmounted when the step changes: the focus moves to the field of that step, or to its list of steps.
  useEffect(() => {
    if (step === 1) steps.current?.focus();
    else first.current?.focus();
  }, [step]);

  const review = async () => {
    setBusy(true);
    setErr("");
    try {
      const r = await post<DomainStatus>("/api/domain/check", { tld: c.tld });
      if (r.plan_error) throw new Error(r.plan_error);
      setPlan(r);
      setStep(1);
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  };

  const apply = async () => {
    const secret = pw;
    setPw("");
    setBusy(true);
    setErr("");
    try {
      const r = await post<{ output?: string }>("/api/domain/set", { tld: c.tld, confirm: typed, password: secret, accept_risk: risk });
      const parsed = parseResult(r.output ?? "");
      if (!parsed) throw new Error(t("settings.dom.noResult"));
      setResult(parsed);
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  };

  if (result) {
    return (
      <Modal title={t("settings.dom.doneTitle")} onClose={() => { onDone(); onClose(); }} wide>
        <div className="stack">
          <Alert tone="ok">{t("settings.dom.doneText", { old: result.old, new: result.new })}</Alert>
          <Next r={result} ip={ip} />
          <p className="small muted">{t("settings.dom.doneBackup")}</p>
          <div className="row">
            <a className="btn btn-primary" href={`https://panel.${result.new}`}>{t("settings.dom.openNew", { host: `panel.${result.new}` })}</a>
            <button type="button" className="btn" onClick={() => { onDone(); onClose(); }}>{t("common.close")}</button>
          </div>
        </div>
      </Modal>
    );
  }

  const target = tailscaleTarget(c.tld, d.dns.ip);
  return (
    <Modal title={t("settings.dom.dlgTitle")} onClose={onClose} wide>
      <div className="stack">
        <StepsBar step={step} at={steps} />
        {step === 0 && (
          <form className="stack" autoComplete="off" onSubmit={(e) => { e.preventDefault(); if (canReview(c, d.tld, risk) && !busy) void review(); }}>
            <div role="radiogroup" aria-label={t("settings.dom.suggested")} className="dom-picks">
              {RECOMMENDED.map((r) => (
                <button key={r} type="button" role="radio" aria-checked={c.tld === r} className={`dom-pick${c.tld === r ? " on" : ""}`} onClick={() => { setRaw(r); setRisk(false); }}>
                  <span className="mono">.{r}</span>
                  {r === d.tld && <span className="small muted">{t("settings.dom.current")}</span>}
                </button>
              ))}
            </div>
            <Field label={t("settings.dom.custom")} hint={t("settings.dom.customHint")}>
              {(id, h) => (
                <input id={id} aria-describedby={h} ref={first} className="mono" placeholder={t("settings.dom.customPh")} value={raw} maxLength={41} autoComplete="off" spellCheck={false} onChange={(e) => { setRaw(e.target.value); setRisk(false); }} />
              )}
            </Field>
            {raw.trim() !== "" && (
              <p className="dom-verdict" role="status">
                <Chip tone={same ? "mute" : (LEVEL_TONE[c.level] ?? "mute")}>{same ? t("settings.dom.sameTag") : t(`settings.dom.level.${c.level}`)}</Chip>
                <span className="small">{same ? t("settings.dom.same") : t(`settings.dom.code.${c.code}`)}</span>
              </p>
            )}
            {c.level === "warn" && c.ok && !same && (
              <label className="check">
                <input type="checkbox" checked={risk} onChange={(e) => setRisk(e.target.checked)} />
                <span>{t("settings.dom.accept", { tld: c.tld })}</span>
              </label>
            )}
            {err && <p className="alert alert-bad pre" role="alert">{err}</p>}
            <div className="row-end">
              <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
              <button className="btn btn-primary" disabled={!canReview(c, d.tld, risk) || busy}>{busy ? t("state.loading") : t("settings.dom.continue")}</button>
            </div>
          </form>
        )}
        {step === 1 && plan?.plan && (
          <>
            <div className="tbl-wrap">
              <table className="tbl dom-table">
                <thead>
                  <tr><th scope="col">{t("settings.dom.col.site")}</th><th scope="col">{t("settings.dom.col.new")}</th></tr>
                </thead>
                <tbody>
                  {plan.plan.sites.map((s) => (
                    <tr key={s.name}>
                      <th scope="row" className="mono">{s.name}</th>
                      <td className="mono">{s.to.join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <ul className="dom-changes">
              <li><ShieldCheck size={18} aria-hidden="true" /> {t("settings.dom.chg.certs", { n: plan.sites.filter((s) => s.cert_ours).length })}</li>
              <li><Network size={18} aria-hidden="true" /> {t("settings.dom.chg.dns")}</li>
              <li><ArrowRight size={18} aria-hidden="true" /> {t("settings.dom.chg.both", { old: d.tld })}</li>
              <li><Globe size={18} aria-hidden="true" /> {t("settings.dom.chg.panel", { new: c.tld })}</li>
            </ul>
            {plan.env_hits.length > 0 && <Alert tone="warn">{t("settings.dom.attn.env", { n: plan.env_hits.length, tld: d.tld })}</Alert>}
            {plan.compose_apps.length > 0 && <Alert tone="warn">{t("settings.dom.attn.apps", { apps: plan.compose_apps.join(", ") })}</Alert>}
            {plan.job_hits.length > 0 && <Alert tone="warn">{t("settings.dom.attn.jobs", { jobs: plan.job_hits.join(", ") })}</Alert>}
            <div className="dom-ts">
              <p><strong>{t("settings.dom.ts.title")}</strong></p>
              <p className="small">{t("settings.dom.ts.how")}</p>
              <p className="small">{t("settings.dom.f.domain")}: <CopyValue value={target.domain} label={t("settings.dom.f.domain")} /> · {t("settings.dom.f.ns")}: <CopyValue value={target.nameserver || "-"} label={t("settings.dom.f.ns")} /></p>
            </div>
            <div className="row-end">
              <button type="button" className="btn" onClick={() => setStep(0)}>{t("settings.dom.back")}</button>
              <button type="button" className="btn btn-primary" onClick={() => setStep(2)}>{t("settings.dom.continue")}</button>
            </div>
          </>
        )}
        {step === 2 && (
          <form className="stack" autoComplete="off" onSubmit={(e) => { e.preventDefault(); if (!busy && pw !== "" && confirmMatches(typed, c.tld)) void apply(); }}>
            <p>{t("settings.dom.confirmIntro", { old: d.tld, new: c.tld })}</p>
            <Field label={t("settings.dom.typeLabel", { tld: c.tld })}>
              {(id) => <input id={id} ref={first} className="mono" placeholder={c.tld} value={typed} autoComplete="off" spellCheck={false} disabled={busy} onChange={(e) => setTyped(e.target.value)} />}
            </Field>
            <Field label={t("settings.dom.pw")} hint={t("settings.dom.pwHint")}>
              {(id, h) => <input id={id} aria-describedby={h} type="password" autoComplete="current-password" placeholder={t("fw.install.pwPh")} value={pw} disabled={busy} onChange={(e) => setPw(e.target.value)} />}
            </Field>
            {err && <p className="alert alert-bad pre" role="alert">{err}</p>}
            <div className="row-end">
              <button type="button" className="btn" onClick={() => setStep(1)} disabled={busy}>{t("settings.dom.back")}</button>
              <button className="btn btn-primary" disabled={busy || pw === "" || !confirmMatches(typed, c.tld)}>{busy ? t("settings.dom.changing") : t("settings.dom.apply")}</button>
            </div>
            {busy && <p className="small muted" role="status">{t("settings.dom.wait")}</p>}
          </form>
        )}
      </div>
    </Modal>
  );
}

export default function DomainSection() {
  const t = useT();
  const q = useLoad(() => get<DomainStatus>("/api/domain"));
  const [dlg, setDlg] = useState<"" | "change" | "finish" | "rollback">("");
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  // The address of this page was just switched off: this does not disappear by itself, because afterward only this link is still useful.
  const [left, setLeft] = useState<{ host: string; next: string } | null>(null);
  const d = q.data;
  const phase = d ? phaseOf(d) : "normal";
  const tld = d?.tld ?? currentTld();
  const leaving = (act: "finish" | "rollback") => (d ? leavingHost(location.hostname, act, d) : null);

  const run = (act: "finish" | "rollback") => async (password: string) => {
    const r = await post<{ output?: string }>(`/api/domain/${act}`, { password });
    const kept = act === "rollback" ? keptNames(r.output ?? "") : [];
    setDlg("");
    setLeft(leaving(act));
    setNote({ tone: "ok", text: [t(act === "finish" ? "settings.dom.finished" : "settings.dom.rolledBack"), kept.length > 0 && t("settings.dom.kept", { names: kept.join(", ") })].filter(Boolean).join(" ") });
    await q.reload();
  };

  const r = d?.dns.resolver;
  const resolverText = !r ? "" : r.managed_by_tailscale ? t("settings.dom.res.ts") : r.exists ? t("settings.dom.res.manual", { tld }) : t("settings.dom.res.none");

  return (
    <Card title={t("settings.dom.title")} icon={Globe} action={d && phase === "normal" ? <button type="button" className="btn" onClick={() => setDlg("change")}>{t("settings.dom.change")}</button> : undefined}>
      {left && (
        <div className="alert alert-warn px-app" role="status">
          <span>{t("settings.dom.left", { host: left.host })}</span>
          <a className="btn btn-sm" href={`https://${left.next}`}>{t("settings.dom.openNew", { host: left.next })}</a>
        </div>
      )}
      <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload} skeleton="rows">
        {d && (
          <div className="stack">
            <p className="small muted">{t("settings.dom.desc")}</p>
            <ActionNote note={note} focus />
            {phase === "transition" && (
              <div className="dom-transition" role="status">
                <p><TriangleAlert size={18} aria-hidden="true" /> <strong>{t("settings.dom.tr.title")}</strong></p>
                <p>{t("settings.dom.tr.text", { old: d.old ?? "", new: d.tld })}</p>
                <div className="row">
                  <button type="button" className="btn btn-primary" onClick={() => setDlg("finish")}>{t("settings.dom.finish")}</button>
                  <button type="button" className="btn" onClick={() => setDlg("rollback")}><RotateCcw size={16} aria-hidden="true" /> {t("settings.dom.rollback")}</button>
                </div>
              </div>
            )}
            <dl className="kv">
              <div><dt>{t("settings.dom.now")}</dt><dd><span className="dom-now mono">.{d.tld}</span>{d.old && <span className="dom-now old mono">.{d.old}</span>}</dd></div>
              <div><dt>{t("settings.dom.row.sites")}</dt><dd>{t("settings.dom.sitesN", { n: d.sites.length })}</dd></div>
              <div><dt>{t("settings.dom.row.dns")}</dt><dd>{d.dns.conf && d.dns.ip ? t("settings.dom.dnsOk", { ip: d.dns.ip }) : t("settings.dom.dnsNone")}</dd></div>
              <div><dt>{t("settings.dom.row.resolver")}</dt><dd>{resolverText}</dd></div>
              <div><dt>{t("settings.dom.row.panel")}</dt><dd className="mono">{d.panel_origins.join(", ") || "-"}</dd></div>
            </dl>
            {d.env_hits.length > 0 && (
              <Fold title={t("settings.dom.attn.env", { n: d.env_hits.length, tld: d.old ?? d.tld })}>
                <ul className="list">
                  {d.env_hits.map((h) => (
                    <li key={`${h.file}:${h.key}`} className="mono small">{h.file} · {h.key}</li>
                  ))}
                </ul>
              </Fold>
            )}
            {d.compose_apps.length > 0 && <p className="small muted">{t("settings.dom.attn.apps", { apps: d.compose_apps.join(", ") })}</p>}
            {d.job_hits.length > 0 && <p className="small muted">{t("settings.dom.attn.jobs", { jobs: d.job_hits.join(", ") })}</p>}
          </div>
        )}
      </State>
      {d && dlg === "change" && <ChangeDialog d={d} onClose={() => setDlg("")} onDone={() => void q.reload()} />}
      {d && dlg === "finish" && (
        <SudoDialog title={t("settings.dom.finishTitle")} body={t("settings.dom.finishBody", { old: d.old ?? "", new: d.tld })} leaving={leaving("finish")} verb={t("settings.dom.finish")} busyText={t("settings.dom.changing")} onSubmit={run("finish")} onClose={() => setDlg("")} />
      )}
      {d && dlg === "rollback" && (
        <SudoDialog title={t("settings.dom.rollbackTitle")} body={t("settings.dom.rollbackBody", { new: d.tld })} leaving={leaving("rollback")} verb={t("settings.dom.rollback")} busyText={t("settings.dom.changing")} onSubmit={run("rollback")} onClose={() => setDlg("")} />
      )}
    </Card>
  );
}
