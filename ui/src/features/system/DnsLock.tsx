import { useState, type ReactNode } from "react";
import { Lock } from "lucide-react";
import { get, post } from "../../api";
import { useT } from "../../i18n";
import { errMsg } from "../../serverText";
import { Alert, Card, Chip, Field, State, useLoad } from "../../ui";
import { Fold } from "../ui/Fold";
import { useRefocus } from "../ui/useRefocus";
import { focusIn, useStep } from "../ui/useStep";
import { useAct } from "../warp/useAct";
import { answerOf, canApply, doKey, forDevices, reachOf, stale, type DnsLock } from "./lockModel";

// Icon: Lock = files that can only be changed with the Mac password.

const LOCK_CARD = "dns-lock";
/** Repair steps in the address card lead to this card instead of Terminal. */
export const toLockCard = () => {
  const h = document.getElementById(LOCK_CARD);
  h?.scrollIntoView?.({ block: "center" });
  h?.focus({ preventScroll: true });
};

/** Card in the DNS tab: dnsmasq runs as root, so a normal account should not be able to change its program or configuration. onChange reloads the DNS report above it. */
export default function DnsLockCard({ onChange }: { onChange: () => Promise<unknown> }) {
  const t = useT();
  const q = useLoad(() => get<DnsLock>("/api/dns/lock"));
  const { busy, note, act } = useAct(() => Promise.all([q.reload(), onChange()]));
  useRefocus();
  const d = q.data;
  const needs = !!d && stale(d);
  return (
    <Card title={<span className="with-icon swap-anchor" id={LOCK_CARD} tabIndex={-1}><Lock size={18} aria-hidden="true" /> {t("system.dnslock.title")}</span>}>
      <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
        {d && (
          <div className="stack">
            <div className="row">
              <Chip tone={d.state === "absent" ? "mute" : d.state === "open" || needs ? "warn" : "ok"}>{t(`system.dnslock.s.${needs ? "update" : d.state}`)}</Chip>
            </div>
            <p className="small">{t(`system.dnslock.${d.state}`)}{d.state === "open" && !d.problem && ` ${t("system.dnslock.openFix")}`}</p>
            {note && <Alert tone={note.tone}>{note.text}</Alert>}
            {d.problem && <Alert tone="warn">{errMsg(d.problem)}</Alert>}
            {needs && d.update.map((k) => <Alert key={k} tone="warn">{t(`system.dnslock.up.${k}`, { now: d.tailnet, old: d.old_address, brew: d.brew, version: d.version })}</Alert>)}
            {canApply(d) && <LockForm d={d} busy={busy} act={act} />}
            {d.state === "locked" && <Details d={d} busy={busy} act={act} />}
          </div>
        )}
      </State>
    </Card>
  );
}

type Act = Pick<ReturnType<typeof useAct>, "busy" | "act">;

function LockForm({ d, busy, act }: Act & { d: DnsLock }) {
  const t = useT();
  const form = useStep();
  const [devices, setDevices] = useState<boolean | null>(null);
  const net = devices ?? forDevices(d);
  const label = t(`system.dnslock.do.${doKey(d)}`);
  if (!form.open) {
    return (
      <div className="row">
        <button type="button" ref={form.back ? focusIn : undefined} className={d.state === "locked" ? "btn" : "btn btn-primary"} disabled={!!busy} onClick={form.show}><Lock size={18} aria-hidden="true" /> {label}</button>
      </div>
    );
  }
  const plan = d.plan;
  return (
    <SudoForm
      busy={busy}
      label={label}
      working={busy === "lock" ? t("system.dnslock.doing") : ""}
      idle={doKey(d) === "change" && reachOf(d, net) === ""}
      onCancel={() => { form.hide(); setDevices(null); }}
      onSend={(password) => act("lock", () => post("/api/dns/lock", { password, reach: reachOf(d, net) }), t("system.dnslock.done")).then((ok) => { if (ok) form.hide(); })}
    >
      {plan && (
        <ul className="list">
          <li className="list-row"><span>{t("system.dnslock.plan.names")}</span><span className="mono">{plan.tlds.map((x) => `*.${x}`).join(", ")}</span></li>
          <li className="list-row"><span>{t("system.dnslock.plan.answer")}</span><span className="mono">{answerOf(d, net)}</span></li>
          {plan.servers.length > 0 && <li className="list-row"><span>{t("system.dnslock.plan.fwd")}</span><span className="mono">{plan.servers.join(", ")}</span></li>}
        </ul>
      )}
      {(d.tailnet || forDevices(d)) && (
        <label className="check"><input type="checkbox" checked={net} disabled={!!busy} onChange={(e) => setDevices(e.target.checked)} />{t("system.dnslock.reach")}</label>
      )}
      {d.state !== "absent" && <p className="small">{t(plan?.servers.length ? "system.dnslock.pauseNet" : "system.dnslock.pause")}</p>}
    </SudoForm>
  );
}

function Details({ d, busy, act }: Act & { d: DnsLock }) {
  const t = useT();
  const form = useStep();
  return (
    <Fold title={t("system.dnslock.back.t")}>
      <p className="small">{t("system.dnslock.where", { version: d.version })}</p>
      <p className="small">{t("system.dnslock.back.d")}</p>
      {form.open ? (
        <SudoForm
          busy={busy}
          label={t("system.dnslock.back.do")}
          working={busy === "unlock" ? t("system.dnslock.back.doing") : ""}
          onCancel={form.hide}
          onSend={(password) => act("unlock", () => post("/api/dns/unlock", { password }), t("system.dnslock.back.done"))}
        />
      ) : (
        <div className="row"><button type="button" ref={form.back ? focusIn : undefined} className="btn" disabled={!!busy} onClick={form.show}>{t("system.dnslock.back.do")}</button></div>
      )}
    </Fold>
  );
}

/** The password leaves the state as soon as it is sent; nothing is kept in the browser. */
function SudoForm({ busy, label, working, idle, onCancel, onSend, children }: { busy: string; label: string; working: string; idle?: boolean; onCancel: () => void; onSend: (password: string) => unknown; children?: ReactNode }) {
  const t = useT();
  const [pw, setPw] = useState("");
  const send = () => {
    const secret = pw;
    setPw("");
    onSend(secret);
  };
  return (
    <form className="stack" autoComplete="off" onSubmit={(e) => { e.preventDefault(); if (pw && !busy && !idle) send(); }}>
      {children}
      <Field label={t("fw.install.pw")} hint={t("system.dnslock.pwHint")}>
        {(id, h) => <input id={id} ref={focusIn} aria-describedby={h} type="password" autoComplete="new-password" placeholder={t("fw.install.pwPh")} value={pw} disabled={!!busy} onChange={(e) => setPw(e.target.value)} />}
      </Field>
      <div className="row">
        <button className="btn btn-primary" disabled={!!busy || !pw || idle}>{working || label}</button>
        <button type="button" className="btn" disabled={!!busy} onClick={onCancel}>{t("common.cancel")}</button>
      </div>
    </form>
  );
}
