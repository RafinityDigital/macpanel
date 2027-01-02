import { useEffect, useRef, useState } from "react";
import { get, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Chip, Form, FormEnd, Send } from "../../ui";
import { CommandRow } from "../ui/CommandRow";
import { Fold } from "../ui/Fold";
import { SudoField, useSudo } from "../ui/SudoField";
import type { WarpStatus } from "./model";
import { isOff, isSetUp, moving } from "./moving";
import { udpWith, type Cover, type ProxyView } from "./proxyModel";
import { turnOnAll } from "./turnOnAll";
import { clock, lastWord, needsSetup, problem, SETUP, tunEngaged, type TunStatus } from "./tunModel";

interface Props {
  w: WarpStatus;
  tun: TunStatus | null;
  /** The state of All apps could not be read: the choice is locked, and the reason must be shown. */
  failed?: boolean;
  v: ProxyView;
  name: string;
  sel: Cover;
  onSel: (c: Cover) => void;
  busy: string;
  act: (key: string, run: () => Promise<unknown>, ok?: string | (() => string), told?: (e: unknown) => boolean) => Promise<boolean>;
}

/** Outside Proxy mode WARP owns the routes itself, so ANOTHER connection cannot carry all apps. Also refused in lab and on the root side. */
export const warpBlocks = (w: WarpStatus, v: ProxyView) => w.cli && w.mode !== "proxy" && v.chosen?.kind !== "warp";

/** Switch to "system": the system proxy is turned on first and only then TUN off, so those apps never go out without a proxy in between. WARP as a full tunnel
 *  has no proxy port, so for it the order is reversed. */
async function toSystem(full: boolean) {
  if (full) await moving(() => post("/api/tun/off", {}), isOff);
  await post("/api/warp/sysproxy", { enabled: true });
  if (!full) await moving(() => post("/api/tun/off", {}), isOff);
}

/** One question below the switch: which apps go through the proxy. Not a second switch; choosing alone changes nothing. */
export default function Coverage(p: Props) {
  const t = useT();
  const { tun, v, sel, busy } = p;
  const chip = (c: Cover) => (v.cover === c && v.exit === "via" ? <Chip tone="ok">{t("proxy.cover.now")}</Chip> : c === "all" && tun && !tunEngaged(tun) && needsSetup(tun) ? <Chip tone="mute">{t("proxy.cover.setup")}</Chip> : null);
  // While it is on, whether UDP is included has been measured and is shown below the choice; "tested when you turn it on" is no longer true.
  const reach = v.cover === "all" && tun?.state === "on" && tun.udp !== undefined ? "on" : udpWith(v.chosen);
  return (
    <fieldset className="px-cover">
      <legend className="small">{t("proxy.cover")}</legend>
      <div className="px-cover-opts">
        {(["system", "all"] as const).map((c) => (
          <label key={c} className={`loc-opt ${sel === c ? "on" : ""}`}>
            <input type="radio" name="px-cover" value={c} checked={sel === c} disabled={!!busy || !tun || tun.state === "starting"} onChange={() => p.onSel(c)} aria-describedby={`px-cover-${c}`} />
            <span className="loc-main">
              <span className="loc-head"><strong>{t(`proxy.cover.${c}`)}</strong>{chip(c)}</span>
              <span className="small" id={`px-cover-${c}`}>{t(c === "all" ? `proxy.cover.all.${reach}` : "proxy.limits")}</span>
            </span>
          </label>
        ))}
      </div>
      {p.failed && <p className="small">{t("proxy.cover.unread")}</p>}
      {sel === "system" && v.cover === "all" && (
        <div className="stack">
          <p className="small">{t("proxy.cover.toSystemWhy")}</p>
          <div className="row">
            <button type="button" className="btn" aria-describedby={v.ready ? undefined : "px-cover-why"} disabled={!!busy || !v.ready} onClick={() => void p.act("move", () => toSystem(!!p.w.full), t("warp.sys.turnedOn"))}>
              {busy === "move" ? t("common.processing") : t("proxy.cover.toSystem")}
            </button>
            {!v.ready && <span id="px-cover-why" className="small">{t("proxy.hint.notReady", { name: p.name })}</span>}
          </div>
        </div>
      )}
      {sel === "all" && tun && <AllApps {...p} tun={tun} />}
    </fieldset>
  );
}

function AllApps({ w, tun, v, name, busy, act }: Props & { tun: TunStatus }) {
  const t = useT();
  const why = problem(tun);
  const reason = why ? t(`err.tun.${why}`) : "";
  if (tun.state === "starting" || busy === "trial") return <p role="status">{t("proxy.all.starting")}</p>;
  if (tun.state === "trial")
    return (
      <div className="px-trial stack">
        <p className="px-line" role="timer"><Countdown left={tun.left ?? 0} /></p>
        {tun.answers === false && <Alert tone="warn">{t("proxy.all.trialDown", { name })}</Alert>}
        <p>{t("proxy.all.trialTry")}</p>
        <p>{t("proxy.all.trialIdle")}</p>
        <div className="row">
          <button type="button" className="btn btn-primary" disabled={!!busy} onClick={() => void act("keep", () => post("/api/tun/keep", {}), t("proxy.all.kept"))}>
            {busy === "keep" ? t("common.processing") : t("proxy.all.keep")}
          </button>
        </div>
      </div>
    );
  if (tun.state === "waiting") return <Alert tone="warn">{t("proxy.all.waiting", { reason })}</Alert>;
  if (tun.state === "unknown")
    return (
      <div className="stack">
        <Alert tone="warn">{t("proxy.all.unknown")}</Alert>
        <Setup again={t(tun.outdated ? "proxy.all.againUpdated" : "proxy.all.againStuck")} live={name} busy={busy} act={act} />
      </div>
    );
  if (tunEngaged(tun))
    return (
      <div className="stack">
        {tun.state === "on" && tun.udp !== undefined && <p className="small">{t(tun.udp ? "proxy.all.udpOn" : "proxy.all.udpOff", { name })}</p>}
        {!tun.strict && <p className="small">{t("proxy.all.notStrict")}</p>}
        {tun.state === "on" && tun.outdated && <SetupLater live={name} busy={busy} act={act} />}
      </div>
    );
  // WARP started outside the panel does own the routes; the difference is not a leftover to clean up.
  const changed = !!tun.changed && v.exit !== "outside";
  const pending = v.cover === "system" && <p className="small">{t("proxy.cover.toAllWhy")}</p>;
  return (
    <div className="stack">
      {tun.state === "failed" && <Alert tone="bad">{t(tun.kept ? "proxy.all.lost" : "proxy.all.failed", { reason })}</Alert>}
      {tun.state === "off" && tun.reason === "timeout" && <Alert tone="warn">{t("proxy.all.timeout")}</Alert>}
      {changed && <Alert tone="warn">{t("proxy.all.changed")}</Alert>}
      {(lastWord(tun) || changed) && tun.loaded !== false && (
        <div className="row">
          <button type="button" className="btn" disabled={!!busy} onClick={() => void act("dismiss", () => post("/api/tun/off", {}))}>{busy === "dismiss" ? t("common.processing") : t("proxy.all.dismiss")}</button>
        </div>
      )}
      {pending}
      {needsSetup(tun) ? (
        <Setup again={!tun.installed ? "" : tun.outdated ? t("proxy.all.againUpdated") : t("proxy.all.again", { reason: t("err.tun.unloaded") })} busy={busy} act={act} />
      ) : warpBlocks(w, v) ? (
        <Alert tone="warn">{t("proxy.all.warpMode")}</Alert>
      ) : v.cover === "system" && (
        <>
          <p className="small">{t("proxy.all.rule")}</p>
          <div className="row">
            <button type="button" className="btn btn-primary" aria-describedby={v.ready ? undefined : "px-cover-why"} disabled={!!busy || !v.ready} onClick={() => void act("trial", () => turnOnAll(t("proxy.all.notKept", { name })), t("proxy.all.kept"))}>{t("proxy.all.start")}</button>
            {!v.ready && <span id="px-cover-why" className="small">{t("proxy.hint.notReady", { name })}</span>}
          </div>
        </>
      )}
    </div>
  );
}

type Act = Pick<Props, "busy" | "act">;

function SudoForm({ id, run, label, working, ok, danger, busy, act }: Act & { id: string; run: (password: string) => Promise<unknown>; label: string; working: string; ok: string | (() => string); danger?: boolean }) {
  const t = useT();
  const sudo = useSudo();
  const send = () => {
    const password = sudo.take();
    void act(id, () => run(password), ok, sudo.told);
  };
  return (
    <Form className="stack" autoComplete="off" onSubmit={() => { if (!busy) send(); }}>
      <SudoField sudo={sudo} hint={t("proxy.all.pwHint")} busy={!!busy} />
      <FormEnd className="form-end form-end-start">
        <Send tone={danger ? "danger" : "primary"} busy={!!busy}>{busy === id ? working : label}</Send>
      </FormEnd>
    </Form>
  );
}

/** The "Set up again" button opens a form elsewhere in this card: bring the view and the focus to its heading. */
export const toSetup = () => {
  const h = document.getElementById("px-setup");
  h?.scrollIntoView?.({ block: "center" });
  h?.focus({ preventScroll: true });
};

/** While it is on, setting up again is not urgent and cuts the internet for a moment: first the consequence, then the password once the button is pressed. */
function SetupLater({ live, busy, act }: Act & { live: string }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  if (open) return <Setup again={t("proxy.all.againUpdated")} live={live} busy={busy} act={act} />;
  return (
    <div className="alert alert-warn px-app" role="status">
      <span>{t("proxy.all.againUpdated")} {t("proxy.all.againLive")}</span>
      <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => { setOpen(true); setTimeout(toSetup, 0); }}>{t("proxy.all.setupTitleAgain")}</button>
    </div>
  );
}

/** `live` = name of the connection that carries all apps now (or may still do so). What was on before is turned on again by the server; the result is read
 *  from its state, because the connection of a browser on the same Mac breaks when the routes move. */
function Setup({ again, live, busy, act }: Act & { again: string; live?: string }) {
  const t = useT();
  const on = useRef(false);
  const run = async (password: string) => {
    await moving(() => post("/api/tun/setup", { password }), isSetUp);
    const s = await get<TunStatus>("/api/tun");
    if (s.state === "failed" && s.kept) throw new Error(t("proxy.all.lost", { reason: t(`err.tun.${s.reason}`) }));
    on.current = tunEngaged(s);
  };
  return (
    <div className="stack">
      <h3 className="h3 swap-anchor" id="px-setup" tabIndex={-1}>{t(again ? "proxy.all.setupTitleAgain" : "proxy.all.setupTitle")}</h3>
      {again && <p className="small">{again}</p>}
      <p className="small">{t("proxy.all.setupWhy")}{!live && ` ${t("proxy.all.setupStaysOff")}`}</p>
      {live && <Alert tone="warn">{t("proxy.all.setupLive", { name: live })}</Alert>}
      <SudoForm id="setup" run={run} label={t(again ? "proxy.all.setupTitleAgain" : "proxy.all.setupGo")} working={t("proxy.all.settingUp")} ok={() => t(on.current ? "proxy.all.setupBack" : "proxy.all.setupDone")} busy={busy} act={act} />
      <Fold title={t("proxy.all.setupTerm")}>
        <ol className="px-setup">
          {SETUP.map((cmd, i) => <li key={cmd}><CommandRow label={t(`proxy.all.step${i + 1}`)} cmd={cmd} /></li>)}
          <li><p className="small">{t("proxy.all.step4")}</p></li>
        </ol>
      </Fold>
    </div>
  );
}

/** The count comes from the server and is continued every second on the screen. The root service ends the trial, not this count. */
function Countdown({ left }: { left: number }) {
  const t = useT();
  const [now, setNow] = useState(left);
  useEffect(() => {
    const end = Date.now() + left * 1000;
    setNow(left);
    const h = window.setInterval(() => setNow(Math.max(0, Math.round((end - Date.now()) / 1000))), 1000);
    return () => window.clearInterval(h);
  }, [left]);
  return <>{t("proxy.all.trialLeft", { time: clock(now) })}</>;
}

/** Limits and the emergency way out. Folded; the command does not depend on the panel. */
export function AllAppsMore({ tun, busy, act }: Act & { tun: TunStatus | null }) {
  const t = useT();
  const [form, setForm] = useState(false);
  const installed = !!tun?.installed;
  return (
    <Fold title={t(tun?.folder ? "proxy.all.more" : "proxy.more")}>
      {["layers", "gap", "udp", "dns", "how"].map((k) => <p key={k} className="small">{t(`proxy.all.more.${k}`)}</p>)}
      {tun?.folder && <CommandRow label={t("proxy.all.more.emergency")} cmd={`sudo /bin/bash ${tun.folder}/stop.sh`} />}
      {installed && tunEngaged(tun) && <p className="small">{t("proxy.all.removeFirst")}</p>}
      {installed && !tunEngaged(tun) && (form ? (
        <SudoForm id="remove" run={(password) => post("/api/tun/remove", { password })} label={t("proxy.all.more.remove")} working={t("proxy.all.removing")} ok={t("proxy.all.removed")} danger busy={busy} act={act} />
      ) : (
        <div className="row"><button type="button" className="btn" disabled={!!busy} onClick={() => setForm(true)}>{t("proxy.all.more.remove")}</button></div>
      ))}
    </Fold>
  );
}
