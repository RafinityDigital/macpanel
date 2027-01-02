import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, DatabaseBackup, HardDrive, Usb } from "lucide-react";
import { errText, fmtTime, get, post } from "../../api";
import { currentLang, useT } from "../../i18n";
import { isActive, jobReason, trackJob, useTrackedJobs } from "../../jobs";
import { fmtBytes } from "../../lib";
import { Alert, Card, Chip, EmptyState, Field, Form, FormEnd, Modal, PageHead, Send, State, sentence, useLoad, useReply, type Tone } from "../../ui";
import { INTERNAL } from "../backup/model";
import { describe } from "../tasks/schedule";
import {
  backupTime, buildSites, countChoice, extractKey, initialChoice, missingTools, noteText, outcomes, prune, replacing, rowId, runBody, unpaired, verdict,
  type BackupRow, type Choice, type Outcome, type Plan, type RestoreList,
} from "./model";
import { PartialNote } from "../backup/PartialNote";
import { KeptCard } from "./Kept";

// Icons: DatabaseBackup = backup (same as its menu item), HardDrive/Usb = internal/external disk (same as the Backup location card), ArrowLeft = back.

const FIRST = 5;
/** The result of a restore that finished while the page was left still opens by itself for this long (seconds); after that it is only in Activity. */
const RECENT = 86400;
const CHECK_JOB = "restore_check ";
const PAGE = { php: "#/runtime", apps: "#/aplikasi" } as const;
type T = ReturnType<typeof useT>;

export default function RestorePage() {
  const t = useT();
  const list = useLoad(() => get<RestoreList>("/api/restore/backups"));
  const [picked, setPicked] = useState<string | null>(null);
  const [all, setAll] = useState(false);
  // The key is only in the memory of this page, so that it need not be pasted twice; it is dropped once the restore starts or the page is closed.
  const [key, setKey] = useState("");
  const [mine, setChecking] = useState(false);
  const jobs = useTrackedJobs();
  // A check that was started before this page was opened (left and came back, or from another device).
  const live = jobs.find((j) => isActive(j.status) && !!j.action?.startsWith(CHECK_JOB));
  const checking = mine || !!live;
  const [starting, setStarting] = useState(0);
  const [err, setErr] = useState("");
  const [plan, setPlan] = useState<Plan | null>(null);
  const [choice, setChoice] = useState<Choice | null>(null);
  const [review, setReview] = useState(false);

  const rows = list.data?.backups ?? [];
  const usable = (r: BackupRow) => r.available && r.complete;
  const row = rows.find((r) => rowId(r) === picked) ?? rows.find(usable);
  const busy = starting > 0 || !!plan?.running;

  const load = useCallback(async (r: BackupRow): Promise<Plan> => {
    const q = new URLSearchParams({ loc: r.loc, name: r.name, lang: currentLang() });
    return get<Plan>(`/api/restore/plan?${q}`);
  }, []);
  const show = useCallback(async (r: BackupRow) => {
    const p = await load(r);
    if (p.unchecked) return;
    setPlan(p);
    setChoice(initialChoice(p));
  }, [load]);

  // The page was reloaded during a restore, or opened again after the restore finished: show its state or its result right away.
  const last = list.data?.last;
  const running = list.data?.running;
  useEffect(() => {
    const fresh = !!last && (running || Date.now() / 1000 - (last.ended || last.at) < RECENT);
    const r = fresh ? rows.find((x) => x.name === last.name && x.available) : undefined;
    if (!r) return;
    setPicked(rowId(r));
    show(r).catch((x) => setErr(errText(x)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running, last?.name]);

  // A check that was left: as soon as it finishes, its content (or the reason it failed) shows without having to check again.
  const left = useRef(0);
  useEffect(() => {
    if (!list.data) return;
    if (mine) {
      left.current = 0;
      return;
    }
    const j = live ?? (left.current ? jobs.find((x) => x.id === left.current) : undefined);
    if (!j) return;
    const r = rows.find((x) => x.available && j.action === CHECK_JOB + x.name);
    if (r) setPicked(rowId(r));
    left.current = live ? live.id : 0;
    if (live) return;
    if (j.status !== "ok") setErr(jobReason(j.output) || t("rst.checkFail"));
    else if (r) show(r).catch((x) => setErr(errText(x)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobs, mine, live?.id, list.data]);

  useEffect(() => {
    if (!busy || !row) return;
    const tick = setInterval(async () => {
      try {
        const p = await load(row);
        if (p.unchecked) return;
        setPlan(p);
        if ((p.run?.at ?? 0) >= starting) setStarting(0); // the run is on record: from here on `running` from the server decides
        if (!p.running) setChoice((c) => (c ? prune(c, p) : c));
      } catch {
        /* the network dropped briefly: try again */
      }
    }, 3000);
    return () => clearInterval(tick);
  }, [busy, row, starting, load]);

  const said = useReply<"key">({ key: ["err.backup.restore_key_unknown"] });
  const pick = (r: BackupRow) => {
    said.clear();
    setPicked(rowId(r));
    setPlan(null);
    setChoice(null);
    setErr("");
  };
  const check = async () => {
    if (!row) return;
    setChecking(true);
    setErr("");
    said.clear();
    setPlan(null);
    try {
      const r = await post<{ job: number }>("/api/restore/check", { loc: row.loc, name: row.name, key: extractKey(key), lang: currentLang() });
      trackJob(r.job, t("job.restore_check", { detail: row.name }), async (j) => {
        try {
          if (j.status === "ok") await show(row);
          else setErr(jobReason(j.output) || t("rst.checkFail"));
        } catch (x) {
          setErr(errText(x));
        }
        setChecking(false);
      });
    } catch (x) {
      if (!said.fail(x)) setErr(errText(x));
      setChecking(false);
    }
  };
  const run = async () => {
    if (!row || !plan || !choice) return;
    const at = Math.floor(Date.now() / 1000) - 120; // the clocks of the browser and the Mac may differ a little
    const r = await post<{ job: number }>("/api/restore/run", runBody(row, plan, choice, key, currentLang()));
    setKey("");
    setErr("");
    setReview(false);
    setStarting(Math.max(at, (plan?.run?.at ?? 0) + 1));
    trackJob(r.job, t("job.restore_run", { detail: row.name }), async (j) => {
      setStarting(0);
      try {
        const p = await load(row);
        setPlan(p);
        setChoice(initialChoice(p));
        void list.reload(); // the versions that were replaced
        if ((p.run?.ended ?? 0) < at) setErr(jobReason(j.output) || t("rst.runFail")); // refused before anything was done
      } catch (x) {
        setErr(errText(x));
      }
    });
    window.scrollTo(0, 0);
  };

  const missingDisk = list.data && !list.data.active.mounted ? list.data.active.disk : "";
  const shown = all ? rows : rows.slice(0, FIRST);
  return (
    <>
      <PageHead
        title={t("rst.title")}
        desc={t("rst.desc")}
        action={<a className="btn" href="#/backup"><ArrowLeft size={18} aria-hidden="true" />{t("rst.back")}</a>}
      />
      {plan?.run && <Results plan={plan} busy={busy} />}
      {starting > 0 && !plan?.running && <Alert tone="warn">{t("rst.waiting")}</Alert>}
      {err && <Alert>{err}</Alert>}
      <KeptCard
        rows={list.data?.kept ?? []}
        disabled={busy || checking}
        onChanged={async () => {
          await list.reload();
          if (row && plan) await show(row); // what is on this Mac changed
        }}
      />
      <Card title={t("rst.pick")}>
        <State
          loading={list.loading && !list.data}
          error={list.error}
          stale={!!list.data}
          onRetry={list.reload}
          empty={!!list.data && rows.length === 0}
          emptyState={
            missingDisk
              ? { kind: "off", icon: Usb, title: t("rst.off.t", { disk: missingDisk }), desc: t("rst.off.d"), action: { label: t("rst.recheck"), onClick: () => void list.reload() } }
              : { kind: "off", icon: DatabaseBackup, title: t("rst.zero.t"), desc: t("rst.zero.d"), action: { label: t("rst.recheck"), onClick: () => void list.reload() } }
          }
        >
          <div className="stack">
            {missingDisk && (
              <div className="rst-off">
                <Alert tone="warn">{t("rst.off.t", { disk: missingDisk })}. {t("rst.off.d")}</Alert>
                <button data-read className="btn" onClick={() => void list.reload()}>{t("rst.recheck")}</button>
              </div>
            )}
            <fieldset className="loc-list rst-rows" disabled={busy || checking}>
              <legend className="sr">{t("rst.pick")}</legend>
              {shown.map((r) => <BackupOption key={rowId(r)} r={r} on={!!row && rowId(r) === rowId(row)} ok={usable(r)} onPick={() => pick(r)} t={t} />)}
            </fieldset>
            {rows.length > FIRST && !all && <div><button data-read className="btn" onClick={() => setAll(true)}>{t("rst.showAll", { n: rows.length })}</button></div>}
            {row && usable(row) && (
              <Form className="stack" autoComplete="off" onSubmit={() => { if (!busy && !checking) void check(); }}>
                <Field label={t("rst.key")} hint={row.secrets ? t("rst.keyHint") : t("rst.keyOff")} reply={said.at("key")}>
                  {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} type="password" className="mono" placeholder="AGE-SECRET-KEY-1..." autoComplete="off" spellCheck={false} disabled={!row.secrets || busy || checking} value={key} onChange={(e) => setKey(e.target.value)} />}
                </Field>
                <div>
                  <button className={plan ? "btn" : "btn btn-primary"} disabled={busy || checking}>
                    {checking ? t("rst.checking") : plan ? t("rst.checkAgain") : t("rst.check")}
                  </button>
                </div>
              </Form>
            )}
          </div>
        </State>
      </Card>
      {plan && choice && !busy && <Contents plan={plan} choice={choice} setChoice={setChoice} onReview={() => setReview(true)} t={t} />}
      <Card title={t("rst.not.t")}>
        <p className="small muted">{t("rst.not.d")}</p>
        <ul className="rst-plain small">
          {["ts", "dns", "2fa", "cert", "docker"].map((k) => <li key={k}>{t(`rst.not.${k}`)}</li>)}
        </ul>
      </Card>
      {review && plan && choice && <Review plan={plan} choice={choice} hasKey={!!key.trim()} onRun={run} onClose={() => setReview(false)} t={t} />}
    </>
  );
}

function BackupOption({ r, on, ok, onPick, t }: { r: BackupRow; on: boolean; ok: boolean; onPick: () => void; t: T }) {
  const Icon = r.loc === INTERNAL ? HardDrive : Usb;
  return (
    <label className={`loc-opt${on ? " on" : ""}${ok ? "" : " off"}`}>
      <input type="radio" name="rst-backup" checked={on} disabled={!ok} onChange={onPick} />
      <span className="loc-main">
        <span className="loc-head">
          <strong>{fmtTime(backupTime(r.name) || r.at)}</strong>
          {!r.available && <Chip tone="mute">{t("rst.unplugged")}</Chip>}
          {r.available && !r.complete && <Chip tone={r.making ? "info" : "bad"}>{t(r.making ? "rst.making" : "rst.incomplete")}</Chip>}
          {r.old && r.complete && <Chip tone="warn">{t("rst.old")}</Chip>}
        </span>
        <span className="small muted loc-head"><Icon size={16} aria-hidden="true" />{r.disk || t("ops.bkl.internal")} · {fmtBytes(r.size)}</span>
        {r.available && !r.complete && <span className="small">{t(r.making ? "rst.makingWhy" : "rst.incompleteWhy")}</span>}
        {r.complete && <PartialNote skipped={r.skipped} />}
      </span>
    </label>
  );
}

function Pick({ id, name, on, off, reason, fix, chip, onChange, children }: { id: string; name: string; on: boolean; off: boolean; reason?: string; fix?: keyof typeof PAGE; chip?: { tone: Tone; text: string }; onChange: (v: boolean) => void; children?: React.ReactNode }) {
  const t = useT();
  return (
    <li className="rst-item">
      <label className="check check-block">
        <input type="checkbox" checked={on} disabled={off} onChange={(e) => onChange(e.target.checked)} aria-describedby={`${id}-d`} />
        <span className="loc-head"><strong>{name}</strong>{chip && <Chip tone={chip.tone}>{chip.text}</Chip>}</span>
      </label>
      <div id={`${id}-d`} className="rst-more small">
        {children}
        {reason && <span className="rst-why">{sentence(reason)}. {fix && <a href={PAGE[fix]}>{t(`rst.go.${fix}`)}</a>}</span>}
      </div>
    </li>
  );
}

function Contents({ plan, choice, setChoice, onReview, t }: { plan: Plan; choice: Choice; setChoice: (c: Choice) => void; onReview: () => void; t: T }) {
  const toggle = (k: "sites" | "dbs" | "tasks", id: string) => (v: boolean) => setChoice({ ...choice, [k]: v ? [...choice[k], id] : choice[k].filter((x) => x !== id) });
  const chip = (r: { done: boolean; blocked: string; exists?: boolean }) =>
    r.done ? { tone: "ok" as const, text: t("rst.done") } : r.blocked ? { tone: "mute" as const, text: t("rst.cannot") } : r.exists ? { tone: "info" as const, text: t("rst.here") } : undefined;
  const swap = replacing(plan, choice);
  const siteName = (id: string) => plan.sites.find((s) => s.id === id)?.name ?? id;
  const waiting = unpaired(plan, choice);
  const tools = missingTools(plan, choice);
  const builds = buildSites(plan, choice);
  const n = countChoice(choice);
  const why = n === 0 ? t("rst.pickOne") : waiting.length > 0 ? t("rst.pairFirst", { names: waiting.map((d) => d.name).join(", ") }) : tools.length > 0 ? t("rst.toolFirst") : "";
  return (
    <>
      {plan.missing.length > 0 && <Alert tone="warn">{[t("rst.lacks"), ...plan.missing].join("\n")}</Alert>}
      {plan.secrets && !(plan.sites.length > 0 && plan.sites.every((s) => s.exists)) && (plan.unlocked ? <Alert tone="ok">{t("rst.keyOk")}</Alert> : <Alert tone="warn">{t("rst.noKey")}</Alert>)}
      <Card title={t("rst.sites")}>
        {plan.sites.some((s) => s.exists) && <p className="small">{t("rst.swapAsk")}</p>}
        {plan.sites.length === 0 ? <EmptyState kind="off" compact title={t("rst.sites0")} /> : (
          <ul className="rst-list">
            {plan.sites.map((s) => (
              <Pick key={s.id} id={`rst-s-${s.id}`} name={s.kind === "folder" ? s.name : `${s.name}.${plan.tld}`} on={choice.sites.includes(s.id)} off={!s.exists && (s.done || !!s.blocked)} reason={s.blocked} fix={s.needs.find((x) => x.must && !x.ok)?.page} chip={chip(s)} onChange={toggle("sites", s.id)}>
                <span className="muted">
                  {[t(`rst.kind.${s.kind}`), s.php ? `PHP ${s.php}` : "", s.folder ? fmtBytes(s.size) : t("rst.addrOnly"), s.enabled ? "" : t("rst.paused")].filter(Boolean).join(" · ")}
                </span>
                {s.exists && choice.sites.includes(s.id) && <span>{t("rst.swapSite")}</span>}
                {s.app && s.envs.length === 0 && !s.done && !s.blocked && !s.exists && <span>{plan.unlocked ? t("rst.env0") : t("rst.envLocked")}</span>}
                {s.needs.filter((x) => !x.ok && !x.must).map((x) => (
                  <span key={x.what}>{t("rst.needTool", { what: x.what })} <a href={PAGE[x.page]}>{t(`rst.go.${x.page}`)}</a></span>
                ))}
              </Pick>
            ))}
          </ul>
        )}
      </Card>
      <Card title={t("rst.dbs")}>
        {plan.databases.some((d) => d.exists) && <p className="small">{t("rst.swapAsk")}</p>}
        {plan.databases.length === 0 ? <EmptyState kind="off" compact title={t("rst.dbs0")} /> : (
          <ul className="rst-list">
            {plan.databases.map((d) => (
              <Pick key={d.id} id={`rst-d-${d.id}`} name={d.name} on={choice.dbs.includes(d.id)} off={!d.exists && (d.done || !!d.blocked)} reason={d.blocked} fix={d.engine_up ? undefined : "apps"} chip={chip(d)} onChange={toggle("dbs", d.id)}>
                <span className="muted">{[d.label, t("rst.tables", { n: d.tables }), d.sites.length ? t("rst.usedBy", { names: d.sites.map(siteName).join(", ") }) : ""].filter(Boolean).join(" · ")}</span>
                {d.exists && choice.dbs.includes(d.id) && <span>{t("rst.swapDb")}</span>}
                {d.how === "unknown" && choice.dbs.includes(d.id) && (
                  <Field label={t("rst.whose", { name: d.name })} hint={d.hint ? t("rst.whoseHint", { name: siteName(d.hint) }) : t("rst.whoseWhy")}>
                    {(id, dd) => (
                      <select id={id} aria-describedby={dd} value={d.id in choice.pairs ? `=${choice.pairs[d.id]}` : ""} onChange={(e) => setChoice({ ...choice, pairs: { ...choice.pairs, [d.id]: e.target.value.slice(1) } })}>
                        <option value="" disabled>{t("rst.whosePick")}</option>
                        {plan.sites.filter((s) => s.folder).map((s) => <option key={s.id} value={`=${s.id}`}>{s.name}</option>)}
                        <option value="=">{t("rst.whoseOnly")}</option>
                      </select>
                    )}
                  </Field>
                )}
              </Pick>
            ))}
          </ul>
        )}
      </Card>
      <Card title={t("rst.tasks")}>
        {plan.tasks.length === 0 ? <EmptyState kind="off" compact title={t("rst.tasks0")} /> : (
          <>
            <p className="small">{t("rst.tasksOff")}</p>
            <ul className="rst-list">
              {plan.tasks.map((k) => (
                <Pick key={k.id} id={`rst-t-${k.id}`} name={k.name} on={choice.tasks.includes(k.id)} off={k.done || !!k.blocked} reason={k.blocked} chip={chip(k)} onChange={toggle("tasks", k.id)}>
                  <span className="muted">{t(k.kind === "worker" ? "rst.worker" : "rst.job")}{k.schedule && ` · ${describe(k.schedule)}`}</span>
                  {k.cmd && <code className="mono rst-cmd">{k.cmd}</code>}
                </Pick>
              ))}
            </ul>
          </>
        )}
      </Card>
      <Card title={t("rst.build")}>
        <div className="stack">
          <label className="check check-block">
            <input type="checkbox" checked={choice.build} disabled={builds.length === 0} onChange={(e) => setChoice({ ...choice, build: e.target.checked })} />
            <span>{t("rst.buildLabel")}</span>
          </label>
          <p className="small muted">{builds.length === 0 ? t("rst.buildSkip") : t("rst.buildWhy", { names: builds.map((s) => s.name).join(", ") })}</p>
          {tools.length > 0 && <Alert tone="warn">{[t("rst.toolList"), ...new Set(tools.map((x) => `${x.need.what} (${x.site})`))].join("\n")}</Alert>}
          {swap.sites.some((s) => s.dbs.some((i) => !choice.dbs.includes(i) && plan.databases.some((d) => d.id === i && d.exists))) && <Alert tone="warn">{t("rst.onlyFiles")}</Alert>}
          <FormEnd className="form-end form-end-start" why={why} ready={t("rst.canReview")}>
            <Send onClick={onReview}>{t("rst.review")}</Send>
          </FormEnd>
        </div>
      </Card>
    </>
  );
}

function Review({ plan, choice, hasKey, onRun, onClose, t }: { plan: Plan; choice: Choice; hasKey: boolean; onRun: () => Promise<void>; onClose: () => void; t: T }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const names = (rows: { id: string; name: string }[], ids: string[]) => rows.filter((r) => ids.includes(r.id)).map((r) => r.name).join(", ");
  const builds = choice.build ? buildSites(plan, choice) : [];
  const swap = replacing(plan, choice);
  const old = [...swap.sites, ...swap.dbs];
  const fresh = { sites: choice.sites.filter((i) => !swap.sites.some((s) => s.id === i)), dbs: choice.dbs.filter((i) => !swap.dbs.some((d) => d.id === i)) };
  const lines = [
    old.length > 0 && t("rst.rv.keep"),
    swap.sites.length > 0 && t("rst.rv.swapSites", { names: names(plan.sites, choice.sites.filter((i) => !fresh.sites.includes(i))) }),
    swap.dbs.length > 0 && t("rst.rv.swapDbs", { names: names(plan.databases, choice.dbs.filter((i) => !fresh.dbs.includes(i))) }),
    fresh.sites.length > 0 && t("rst.rv.sites", { names: names(plan.sites, fresh.sites) }),
    fresh.dbs.length > 0 && t("rst.rv.dbs", { names: names(plan.databases, fresh.dbs) }),
    builds.length > 0 && t("rst.rv.build", { names: builds.map((s) => s.name).join(", ") }),
    fresh.sites.length > 0 ? t("rst.rv.open") : swap.sites.length > 0 && t("rst.rv.look"),
    choice.tasks.length > 0 && t("rst.rv.tasks", { names: names(plan.tasks, choice.tasks) }),
  ].filter((x): x is string => !!x);
  const go = async () => {
    setBusy(true);
    setErr("");
    try {
      await onRun();
    } catch (x) {
      setErr(errText(x));
      setBusy(false);
    }
  };
  return (
    <Modal title={t("rst.rv.title")} onClose={() => !busy && onClose()}>
      <div className="stack">
        <ol className="rst-steps">{lines.map((l) => <li key={l}>{l}</li>)}</ol>
        {old.length > 0 && <Alert tone="warn">{t("rst.rv.swapWarn", { backup: fmtTime(backupTime(plan.name)) })}</Alert>}
        <p className="small">{t(old.length > 0 ? "rst.rv.swapSafe" : "rst.rv.safe")}</p>
        {builds.length > 0 && <Alert tone="warn">{t("rst.rv.code")}</Alert>}
        {plan.secrets && !hasKey && fresh.sites.length > 0 && <Alert tone="warn">{t("rst.noKey")}</Alert>}
        {fresh.sites.length > 0 && (!plan.same_home || plan.old_tld !== plan.tld) && <p className="small">{t(plan.old_tld !== plan.tld ? "rst.rv.moved" : "rst.rv.home", plan.old_tld !== plan.tld ? { old: plan.old_tld, now: plan.tld } : {})}</p>}
        <p className="small muted">{t("rst.rv.free", { free: fmtBytes(plan.free) })}</p>
        {err && <p className="alert alert-bad pre" role="alert">{err}</p>}
        <div className="row-end">
          <button className="btn" disabled={busy} onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn btn-primary" disabled={busy} onClick={go}>{busy ? t("rst.rv.busy") : t("rst.rv.go", { n: countChoice(choice) })}</button>
        </div>
      </div>
    </Modal>
  );
}

const TONE: Record<string, Tone> = { ok: "ok", todo: "warn", fail: "bad", run: "info", wait: "mute" };

function Results({ plan, busy }: { plan: Plan; busy: boolean }) {
  const t = useT();
  const rows = outcomes(plan);
  const v = verdict(rows);
  const good = rows.filter((r) => r.result.status === "ok" || r.result.status === "todo").length;
  const state = (r: Outcome) => r.result.status ?? "wait";
  return (
    <Card title={t(busy ? "rst.res.now" : "rst.res.t")}>
      <div className="stack">
        {busy ? <p role="status">{t("rst.res.run", { done: good, n: rows.length })}</p> : <Alert tone={v === "ok" ? "ok" : v === "fail" ? "bad" : "warn"}>{t(`rst.res.${v}`, { ok: good, bad: rows.length - good })}</Alert>}
        <ul className="rst-list">
          {rows.map((r) => (
            <li key={`${r.kind}:${r.id}`} className="rst-item">
              <div className="loc-head">
                <strong>{r.name}</strong>
                <span className="small muted">{t(`rst.is.${r.kind}`)}</span>
                <Chip tone={TONE[state(r)]} busy={state(r) === "run"}>
                  {state(r) === "run" && r.result.step ? t("rst.st.runStep", { step: t(`rst.step.${r.result.step}`) }) : state(r) === "fail" && r.kind === "site" && r.result.step ? t("rst.st.failStep", { step: t(`rst.step.${r.result.step}`) }) : t(`rst.st.${state(r)}`)}
                </Chip>
              </div>
              {r.result.error && <p className="small">{r.result.error}</p>}
              {r.result.fix && <p className="small">{t("rst.fix", { fix: r.result.fix })}</p>}
              {(r.result.notes ?? []).length > 0 && <ul className="rst-plain small muted">{r.result.notes!.map((n) => <li key={noteText(n)}>{noteText(n)}</li>)}</ul>}
            </li>
          ))}
        </ul>
        {!busy && plan.tasks.some((k) => k.done && !k.on) && (
          <div className="rst-off"><p>{t("rst.res.tasks")}</p><a className="btn" href="#/tugas">{t("rst.res.goTasks")}</a></div>
        )}
      </div>
    </Card>
  );
}
