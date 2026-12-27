import { useEffect, useRef, useState } from "react";
import { ArrowRight, Check, Circle, Clock, ExternalLink, Loader2, ShieldCheck, Undo2 } from "lucide-react";
import { errText, get, post } from "../../api";
import { useT } from "../../i18n";
import { trackJob } from "../../jobs";
import { Alert, Card, Modal } from "../../ui";
import { CommandRow } from "../ui/CommandRow";
import { Fold } from "../ui/Fold";
import { safeHref, type U } from "./model";
import { STEPS, stepMarks, visible, type SelfStatus } from "./self";

/** The same steps by hand, for when the button cannot do it. Same as PANEL_UPDATE in cli/labcli/update.py. */
export const PANEL_UPDATE = "cd ~/MacPanel/server/panel && git pull --ff-only && ./install.sh --yes";

const FAST = 2000;
const SLOW = 30_000;

/** State of the update of MacPanel itself. While it runs, the panel is away for a moment: the last answer stays, and `offline` says so. When it is done in front
 *  of the user the page is loaded again, because the interface in this tab still belongs to the old version. */
export function useSelfUpdate(onEnd: () => void) {
  const [data, setData] = useState<SelfStatus | null>(null);
  const [offline, setOffline] = useState(false);
  const watched = useRef(false);
  const end = useRef(onEnd);
  end.current = onEnd;
  const [round, setRound] = useState(0);
  const running = data?.run.state === "running";
  useEffect(() => {
    let live = true;
    const read = async () => {
      try {
        const d = await get<SelfStatus>("/api/updates/self");
        if (!live || !d?.run) return; // no `run`: a panel that is older than this interface
        setOffline(false);
        setData(d);
        if (d.run.state === "running") watched.current = true;
        else if (watched.current) {
          watched.current = false;
          if (d.run.state === "ok") window.location.reload();
          else end.current();
        }
      } catch {
        if (live) setOffline(true);
      }
    };
    void read();
    const timer = setInterval(() => void read(), running ? FAST : SLOW);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [running, round]);
  return { data, offline, reload: () => setRound((n) => n + 1) };
}

/** From -> to, the one fact of this update that has to be seen at once. */
function Versions({ u }: { u: U }) {
  const t = useT();
  return (
    <dl className="self-ver">
      <div><dt>{t("ops.self.from")}</dt><dd className="mono">{u.from}</dd></div>
      <ArrowRight size={18} aria-hidden="true" />
      <div><dt>{t("ops.self.to")}</dt><dd className="mono">{u.to}</dd></div>
    </dl>
  );
}

function News({ u }: { u: U }) {
  const t = useT();
  const href = safeHref(u.homepage);
  return href && <a className="row-link" href={href} target="_blank" rel="noopener noreferrer">{t("ops.self.news")} <ExternalLink size={14} aria-hidden="true" /></a>;
}

/** Everything about MacPanel itself: a new version, the update that runs now, and how the last one ended. */
export function SelfCard({ data, offline, up, onUpdate }: { data: SelfStatus | null; offline: boolean; up?: U; onUpdate: () => void }) {
  const t = useT();
  const shown = !!data && visible(data);
  const offer = up && !(shown && data.run.state === "running") ? up : undefined;
  if (!shown && !offer) return null;
  return (
    <Card title={shown && data.run.state === "running" ? t("ops.self.running", { to: data.run.to }) : offer ? t("ops.self.available", { to: offer.to }) : "MacPanel"}>
      <div className="stack">
        {shown && <Progress data={data} offline={offline} />}
        {offer && (
          <div className="self-offer">
            <div className="stack-tight">
              <span>{t("ops.self.current", { from: offer.from })}</span>
              <News u={offer} />
            </div>
            <button className="btn btn-primary" onClick={onUpdate}>{t("ops.self.btn")}</button>
          </div>
        )}
      </div>
    </Card>
  );
}

function Progress({ data, offline }: { data: SelfStatus; offline: boolean }) {
  const t = useT();
  const r = data.run;
  const why = r.error && r.error !== "checks" ? t(`ops.self.e.${r.error}`) : "";
  const vars = { from: r.from, to: r.to, why };
  return (
    <>
      {r.state === "running" && r.step === "undo" && <Alert tone="warn">{t("ops.self.s.undo")}</Alert>}
      {r.state === "running" && r.step !== "undo" && (
        <ol className="self-steps" aria-live="polite">
          {stepMarks(r.step).map((mark, i) => (
            <li key={STEPS[i]} className={mark} aria-current={mark === "now" ? "step" : undefined}>
              {mark === "done" ? <Check size={18} aria-hidden="true" /> : mark === "now" ? <Loader2 size={18} aria-hidden="true" className="spin" /> : <Circle size={18} aria-hidden="true" />}
              <span>{t(`ops.self.s.${STEPS[i]}`)}</span>
            </li>
          ))}
        </ol>
      )}
      {r.state === "running" && <p className="small muted">{t(offline ? "ops.self.offline" : "ops.self.takes")}</p>}
      {r.state === "ok" && <Alert tone={r.error === "checks" ? "warn" : "ok"}>{t(r.error === "checks" ? "ops.self.doneChecks" : "ops.self.done", vars)}</Alert>}
      {(r.state === "failed" || r.state === "undone" || r.state === "cut") && <Alert tone="warn">{t(`ops.self.${r.state}`, vars)}</Alert>}
      {r.state === "broken" && (
        <>
          <Alert>{t("ops.self.broken", vars)}</Alert>
          <CommandRow label={t("ops.up.panelHow")} cmd={PANEL_UPDATE} name="MacPanel" />
          </>
        )}
        {data.log && !(r.state === "ok" && !r.error) && (
          <Fold title={t("ops.self.log")}>
            <pre className="logbox mono small" tabIndex={0}>{data.log}</pre>
          </Fold>
        )}
    </>
  );
}

export function SelfDialog({ u, onClose, onStarted }: { u: U; onClose: () => void; onStarted: () => void }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const go = async () => {
    setBusy(true);
    setErr("");
    try {
      const r = await post<{ job: number }>("/api/updates/apply", { target: u.target, confirm: u.target });
      trackJob(r.job, t("ops.self.title"), onStarted);
      onClose();
    } catch (e) {
      setErr(errText(e));
      setBusy(false);
    }
  };
  return (
    <Modal title={t("ops.self.title")} onClose={onClose}>
      <div className="stack">
        <Versions u={u} />
        <News u={u} />
        <ul className="self-notes">
          {([[ShieldCheck, "keeps"], [Undo2, "back"], [Clock, "takes"]] as const).map(([Icon, k]) => (
            <li key={k}><Icon size={18} aria-hidden="true" /><span>{t(`ops.self.${k}`)}</span></li>
          ))}
        </ul>
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn btn-primary" data-autofocus disabled={busy} onClick={() => void go()}>{busy ? t("common.processing") : t("ops.self.now")}</button>
        </div>
      </div>
    </Modal>
  );
}
