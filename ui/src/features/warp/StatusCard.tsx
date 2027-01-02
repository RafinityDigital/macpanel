import { useEffect, useState } from "react";
import { Laptop } from "lucide-react";
import { fmtTime, post } from "../../api";
import { errMsg } from "../../serverText";
import { useT } from "../../i18n";
import { fmtAgo } from "../../lib";
import { Alert, Card, Chip } from "../../ui";
import { ActionNote } from "../ui/ActionNote";
import { Fold } from "../ui/Fold";
import { foreignServices, ipVerdict, IP_VERDICT_TONE, recentOutage, type IpCheck, type WarpStatus } from "./model";
import Coverage, { AllAppsMore, toSetup, warpBlocks } from "./Coverage";
import { sameIp, type EgressStatus } from "./egressModel";
import { freshIp, knownIp, proxyView, sourceName, sysReady, type Cover } from "./proxyModel";
import { lastWord, needsSetup, problem, type TunStatus } from "./tunModel";
import { turnOff } from "./turnOff";
import { turnOnAll, useTurningOn, watchTurnOn } from "./turnOnAll";
import { useAct } from "./useAct";

// Icon: Laptop = the traffic of this Mac.

export default function StatusCard({ w, e, tun, tunFailed = false, want, setWant, reload }: { w: WarpStatus; e: EgressStatus; tun: TunStatus | null; tunFailed?: boolean; want: Cover | null; setWant: (c: Cover | null) => void; reload: () => Promise<unknown> }) {
  const t = useT();
  const { busy: own, note, setNote, act } = useAct(reload);
  const turning = useTurningOn();
  const busy = own || (turning ? "trial" : "");
  // A check result only holds for the coverage it was measured with: while All apps is on, the path without a proxy cannot be measured.
  const [measured, setMeasured] = useState<{ ip: IpCheck; all: boolean } | null>(null);
  const v = proxyView(w, e, tun);
  const all = v.cover === "all";
  const outside = v.exit === "outside";
  const now = Date.now() / 1000;
  const ip = measured && measured.all === all && freshIp(measured.ip.at, now) ? measured.ip : null;
  /** The choice on the screen: the one just pressed, otherwise the one in effect. */
  const sel: Cover = want ?? v.cover ?? (lastWord(tun) || outside ? "all" : "system");
  const blocked = sel === "all" && (!tun || needsSetup(tun) || warpBlocks(w, v));
  const noPort = sel === "system" && v.ready && !sysReady(v, w);
  const sp = w.sysproxy;
  const name = v.chosen ? sourceName(v.chosen) : t("proxy.noConnection");
  const exitName = outside ? sourceName({ id: "warp", kind: "warp" }) : name;
  const back = recentOutage(sp, now);
  const foreign = foreignServices(w);
  const known = knownIp(v, ip);
  // A check result for a connection that has been replaced no longer holds.
  const result = ip && ip.source === (v.chosen?.id ?? null) ? ip : null;
  const verdict = result && v.chosen && !all && !outside ? ipVerdict(result) : null;

  /** An old message and a choice that has been applied are not carried into the next state. */
  const run: typeof act = async (key, call, ok, atField) => {
    const done = await act(key, call, ok, atField);
    if (done) setWant(null);
    else await reload().catch(() => undefined);
    return done;
  };
  useEffect(() => {
    const off = watchTurnOn((p) => void run("trial", () => p, t("proxy.all.kept")), (text) => setNote({ tone: "bad", text }));
    return off;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const toggle = () =>
    v.on ? run("sys", () => turnOff(w, tun), t("warp.sys.turnedOff"))
    : sel === "all" ? run("trial", () => turnOnAll(t("proxy.all.notKept", { name })), t("proxy.all.kept"))
    : run("sys", async () => {
        await post("/api/warp/sysproxy", { enabled: true });
        if (lastWord(tun)) await post("/api/tun/off", {}).catch(() => undefined); // another way was chosen: the message of the old trial is closed too
      }, t("warp.sys.turnedOn"));
  const reconnect = () => act("again", () => post(v.chosen?.kind === "warp" ? "/api/warp/connect" : `/api/egress/${v.chosen?.id}/start`, {}), t("proxy.held.sent"));
  const toProxyMode = () => run("mode", () => post("/api/warp/mode", { mode: "proxy" }), t("warp.modeSet", { mode: t("warp.modeName.proxy") }));
  const toConnections = () => {
    const h = document.getElementById("px-connections");
    h?.scrollIntoView({ block: "start" });
    h?.focus({ preventScroll: true });
  };
  // The same failure is already shown below the choice; one event, one message.
  const told = note?.tone === "bad" && sel === "all" && tun?.state === "failed" && note.text.toLowerCase().includes(t(`err.tun.${tun.reason}`).toLowerCase());
  const why = all && tun ? problem(tun) : "";
  const exitKey = v.exit === "held" && why && why !== "dead" ? "proxy.exit.allHeld" : v.exit === "via" || v.exit === "down" ? (all ? "proxy.exit.all" : "proxy.exit.via") : outside ? "proxy.exit.all" : `proxy.exit.${v.exit}`;
  const hint = !v.chosen ? (e.sources.length ? "proxy.hint.pick" : "proxy.hint.add") : sel === "all" && blocked ? (tun && needsSetup(tun) ? "proxy.all.setupHint" : "") : !v.ready ? "proxy.hint.notReady" : noPort ? "warp.hintFull" : sel === "all" ? "proxy.all.startHint" : "proxy.hint.ready";
  const check = () => act("ip", async () => setMeasured({ ip: await post<IpCheck>("/api/warp/ip", {}), all }));

  return (
    <Card title={<span className="with-icon" id="px-status" tabIndex={-1}><Laptop size={18} aria-hidden="true" /> {t("proxy.status")}</span>}>
      <div className="stack">
        <ActionNote note={told ? null : note} />
        <div className="px-now">
          <div className="px-exit">
            <p className="px-line">
              {t(exitKey, { name: exitName })} {v.exit === "down" && <Chip tone="bad">{t("proxy.notAnswering")}</Chip>}
            </p>
            {!result && (v.exit === "via" || v.exit === "direct" || outside) && (
              <p className="small muted">{known && !freshIp(known.at, now) ? t("proxy.ip.old", { ago: fmtAgo(now - known.at) }) : known ? <>{t("proxy.f.ip")} <span className="mono">{known.ip}</span>, {t("proxy.ip.measured", { ago: fmtAgo(now - known.at) })}</> : t("proxy.ip.unmeasured")}</p>
            )}
          </div>
          <div className="px-switch">
            <span id="px-sw">{t("proxy.switch")}</span>
            <button type="button" role="switch" aria-checked={v.on} aria-labelledby="px-sw" aria-describedby={v.on ? undefined : "px-sw-hint"} disabled={!!busy || v.exit === "starting" || (!v.on && (!v.ready || blocked || noPort))} className={`switch ${v.on ? "on" : ""}`} onClick={() => void toggle()}>
              <span className="switch-knob" />
            </button>
          </div>
        </div>

        <div className="row">
          <button type="button" className="btn" disabled={!!busy} onClick={() => void check()}>{busy === "ip" ? t("warp.ip.checking") : t("warp.ip.check")}</button>
        </div>
        {result && (
          <div className="stack" role="status">
            <ul className="list">
              {(all ? (["proxy"] as const) : v.chosen && !outside ? (["direct", "proxy"] as const) : (["direct"] as const)).map((k) => (
                <li key={k} className="list-row">
                  <span>{outside ? t("warp.ip.proxy", { name: exitName }) : k === "direct" ? t("warp.ip.direct") : t("warp.ip.proxy", { name })}</span>
                  {result[k].ip ? <span className="mono">{result[k].ip}{result[k].colo && ` · ${result[k].colo}`}</span> : <span className="small">{errMsg(result[k].error) || t("warp.ip.failed")}</span>}
                </li>
              ))}
            </ul>
            {verdict && (
              <p className="small">
                <Chip tone={IP_VERDICT_TONE[verdict]}>{t(`warp.ip.${verdict}`)}</Chip>{" "}
                {verdict === "unknown" ? t(v.ready ? "warp.ip.unknownHint" : "proxy.ip.notRunning", { name }) : verdict === "hidden" && !v.on ? t("proxy.ip.stillDirect") : ""}
              </p>
            )}
            {all && <p className="small">{t("proxy.all.ip")}</p>}
            <p className="small muted">{t("proxy.ip.checked", { ago: fmtAgo(now - result.at) })}</p>
          </div>
        )}

        {outside && !w.full && <p className="small">{t("proxy.outside", { name: exitName })}</p>}
        {!v.on && busy !== "trial" && hint && <p id="px-sw-hint" className="small">{t(hint, { name })}</p>}
        <Coverage w={w} tun={tun} failed={tunFailed} v={v} name={name} sel={sel} onSel={(c) => { setNote(null); setWant(c); }} busy={busy} act={run} />
        {(noPort || (sel === "all" && !v.on && warpBlocks(w, v))) && (
          <div className="stack">
            <div className="row">
              <button type="button" className="btn" disabled={!!busy} onClick={() => void toProxyMode()}>{busy === "mode" ? t("common.processing") : t("warp.toProxyMode")}</button>
            </div>
            <p className="small">{t("warp.toProxyModeHint")}</p>
          </div>
        )}
        {sel !== "all" && v.cover !== "all" && tun?.installed && needsSetup(tun) && (
          <div className="alert alert-warn px-app" role="status">
            <span>{t("proxy.all.setupAgain")}</span>
            <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => { setNote(null); setWant("all"); setTimeout(toSetup, 0); }}>{t("proxy.all.setupTitleAgain")}</button>
          </div>
        )}
        {v.exit === "down" && !all && <Alert tone="bad">{v.chosen ? t("proxy.down", { name }) : t("proxy.downNoChoice")}</Alert>}
        {v.exit === "held" && (
          <div className="alert alert-warn stack" role="alert">
            <p>{all ? (why && why !== "dead" ? t("proxy.all.heldOther", { reason: t(`err.tun.${why}`) }) : t("proxy.all.held", { name })) : v.chosen ? t("proxy.held", { name }) : t("proxy.heldNoChoice")}{!all && sp.held && ` ${t("proxy.heldSince", { time: fmtTime(sp.held.at) })}`}</p>
            <div className="row">
              {v.chosen && (!why || why === "dead") && <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => void reconnect()}>{busy === "again" ? t("common.processing") : t("proxy.held.again")}</button>}
              <button data-read type="button" className="btn btn-sm" onClick={toConnections}>{t("proxy.held.other")}</button>
              <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => void toggle()}>{t("proxy.held.off")}</button>
            </div>
            <p className="small">{t("proxy.held.offHint")}</p>
          </div>
        )}
        {v.chosen && v.ready && sameIp(v.chosen) && verdict !== "hidden" && <Alert tone="warn">{t("proxy.exposed.status", { name })}</Alert>}
        {!v.on && sp.auto_off && <Alert tone="warn">{t("warp.sys.autoOff", { time: fmtTime(sp.auto_off.at), name })}</Alert>}
        {back && !all && <Alert tone="warn">{t("warp.sys.backOn", { from: fmtTime(back.from), to: fmtTime(back.to) })}</Alert>}
        {foreign.length > 0 && <Alert tone="warn">{t("warp.sys.foreignNote", { names: foreign.join(", ") })}</Alert>}

        {sel === "all" ? <AllAppsMore tun={tun} busy={busy} act={run} /> : <Fold title={t("proxy.more")}>
          <p className="small">{t(sp.strict ? "proxy.guardStrict" : "warp.sys.guard")}</p>
          <p className="small">{t("warp.sys.safari")}</p>
          <p className="small">{t("warp.sys.limits")}</p>
          <p className="small">{t("warp.sys.bypass")} <span className="mono">{sp.bypass.join(", ")}</span></p>
          <ul className="list">
            {sp.services.map((s) => (
              <li key={s.service} className="list-row">
                <span className="small">{s.service}</span>
                <span className="small muted mono">{s.enabled ? `${s.server}:${s.port}` : s.foreign ? t("warp.sys.foreign", { addr: `${s.server}:${s.port}` }) : t("warp.sys.noProxy")}</span>
              </li>
            ))}
          </ul>
        </Fold>}
      </div>
    </Card>
  );
}
