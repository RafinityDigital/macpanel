import { useEffect, useRef, useState } from "react";
import { Check, Circle, Loader2 } from "lucide-react";
import { errText, get, post } from "../../api";
import { useT } from "../../i18n";
import { trackJob } from "../../jobs";
import { Alert, Card, Modal } from "../../ui";
import { CommandRow } from "../ui/CommandRow";
import { Fold } from "../ui/Fold";
import type { U } from "./model";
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

export function SelfCard({ data, offline }: { data: SelfStatus | null; offline: boolean }) {
  const t = useT();
  if (!data || !visible(data)) return null;
  const r = data.run;
  const why = r.error && r.error !== "checks" ? t(`ops.self.e.${r.error}`) : "";
  const vars = { from: r.from, to: r.to, why };
  return (
    <Card title={r.state === "running" ? t("ops.self.running", vars) : "MacPanel"}>
      <div className="stack">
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
      </div>
    </Card>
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
        <p>{t("ops.self.body", { from: u.from, to: u.to })}</p>
        <ul className="self-notes">
          <li>{t("ops.self.keeps")}</li>
          <li>{t("ops.self.back")}</li>
          <li>{t("ops.self.takes")}</li>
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
