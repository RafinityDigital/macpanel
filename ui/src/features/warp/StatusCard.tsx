import { useState } from "react";
import { Laptop } from "lucide-react";
import { fmtTime, post } from "../../api";
import { useT } from "../../i18n";
import { fmtAgo } from "../../lib";
import { Alert, Card, Chip } from "../../ui";
import { foreignServices, ipVerdict, IP_VERDICT_TONE, recentOutage, type IpCheck, type WarpStatus } from "./model";
import { showsHomeIp, type EgressStatus } from "./egressModel";
import { knownIp, proxyView, sourceName } from "./proxyModel";
import { useAct } from "./useAct";

// Ikon: Laptop = lalu lintas Mac ini.

export default function StatusCard({ w, e, reload }: { w: WarpStatus; e: EgressStatus; reload: () => Promise<unknown> }) {
  const t = useT();
  const { busy, note, act } = useAct(reload);
  const [ip, setIp] = useState<IpCheck | null>(null);
  const v = proxyView(w, e);
  const sp = w.sysproxy;
  const name = v.chosen ? sourceName(v.chosen) : t("proxy.noConnection");
  const now = Date.now() / 1000;
  const back = recentOutage(sp, now);
  const foreign = foreignServices(w);
  const known = knownIp(v, ip);
  // Hasil cek untuk koneksi yang sudah diganti tidak lagi berlaku.
  const result = ip && ip.source === (v.chosen?.id ?? null) ? ip : null;
  const verdict = result && v.chosen ? ipVerdict(result) : null;

  const toggle = () => act("sys", () => post("/api/warp/sysproxy", { enabled: !v.on }), t(v.on ? "warp.sys.turnedOff" : "warp.sys.turnedOn"));
  const reconnect = () => act("again", () => post(v.chosen?.kind === "warp" ? "/api/warp/connect" : `/api/egress/${v.chosen?.id}/start`, {}), t("proxy.held.sent"));
  const toConnections = () => {
    const h = document.getElementById("px-connections");
    h?.scrollIntoView({ block: "start" });
    h?.focus({ preventScroll: true });
  };
  const check = () => act("ip", async () => setIp(await post<IpCheck>("/api/warp/ip", {})));

  return (
    <Card title={<span className="with-icon"><Laptop size={18} aria-hidden="true" /> {t("proxy.status")}</span>}>
      <div className="stack">
        {note && <Alert tone={note.tone}>{note.text}</Alert>}
        <div className="px-now">
          <div className="px-exit">
            <p className="px-line">
              {t(v.exit === "down" ? "proxy.exit.via" : `proxy.exit.${v.exit}`, { name })} {v.exit === "down" && <Chip tone="bad">{t("proxy.notAnswering")}</Chip>}
            </p>
            {!result && v.exit !== "foreign" && v.exit !== "down" && v.exit !== "held" && (
              <p className="small muted">{known ? <>{t("proxy.f.ip")} <span className="mono">{known.ip}</span>, {t("proxy.ip.measured", { ago: fmtAgo(now - known.at) })}</> : t("proxy.ip.unmeasured")}</p>
            )}
          </div>
          <div className="px-switch">
            <span id="px-sw">{t("warp.sys.title")}</span>
            <button type="button" role="switch" aria-checked={v.on} aria-labelledby="px-sw" aria-describedby={v.on ? undefined : "px-sw-hint"} disabled={!!busy || (!v.on && !v.ready)} className={`switch ${v.on ? "on" : ""}`} onClick={() => void toggle()}>
              <span className="switch-knob" />
            </button>
          </div>
        </div>

        {!v.on && <p id="px-sw-hint" className="small">{!v.chosen ? t("proxy.hint.pick") : t(v.ready ? "proxy.hint.ready" : "proxy.hint.notReady", { name })}</p>}
        {v.exit === "down" && <Alert tone="bad">{v.chosen ? t("proxy.down", { name }) : t("proxy.downNoChoice")}</Alert>}
        {v.exit === "held" && (
          <div className="alert alert-warn stack" role="alert">
            <p>{v.chosen ? t("proxy.held", { name }) : t("proxy.heldNoChoice")}{sp.held && ` ${t("proxy.heldSince", { time: fmtTime(sp.held.at) })}`}</p>
            <div className="row">
              {v.chosen && <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => void reconnect()}>{busy === "again" ? t("common.processing") : t("proxy.held.again")}</button>}
              <button type="button" className="btn btn-sm" onClick={toConnections}>{t("proxy.held.other")}</button>
              <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => void toggle()}>{t("proxy.held.off")}</button>
            </div>
            <p className="small">{t("proxy.held.offHint")}</p>
          </div>
        )}
        {v.chosen && v.ready && showsHomeIp(v.chosen) && verdict !== "hidden" && <Alert tone="warn">{t("proxy.exposed.status", { name })}</Alert>}
        {!v.on && sp.auto_off && <Alert tone="warn">{t("warp.sys.autoOff", { time: fmtTime(sp.auto_off.at), name })}</Alert>}
        {back && <Alert tone="warn">{t("warp.sys.backOn", { from: fmtTime(back.from), to: fmtTime(back.to) })}</Alert>}
        {foreign.length > 0 && <Alert tone="warn">{t("warp.sys.foreignNote", { names: foreign.join(", ") })}</Alert>}

        <div className="row">
          <button type="button" className="btn" disabled={!!busy} onClick={() => void check()}>{busy === "ip" ? t("warp.ip.checking") : t("warp.ip.check")}</button>
        </div>
        {result && (
          <div className="stack" role="status">
            <ul className="list">
              {(v.chosen ? (["direct", "proxy"] as const) : (["direct"] as const)).map((k) => (
                <li key={k} className="list-row">
                  <span>{k === "direct" ? t("warp.ip.direct") : t("warp.ip.proxy", { name })}</span>
                  {result[k].ip ? <span className="mono">{result[k].ip}{result[k].colo && ` · ${result[k].colo}`}</span> : <span className="small">{result[k].error || t("warp.ip.failed")}</span>}
                </li>
              ))}
            </ul>
            {verdict && (
              <p className="small">
                <Chip tone={IP_VERDICT_TONE[verdict]}>{t(`warp.ip.${verdict}`)}</Chip>{" "}
                {verdict === "unknown" ? t(v.ready ? "warp.ip.unknownHint" : "proxy.ip.notRunning", { name }) : verdict === "hidden" && !v.on ? t("proxy.ip.stillDirect") : ""}
              </p>
            )}
            <p className="small muted">{t("proxy.ip.checked", { ago: fmtAgo(now - result.at) })}</p>
          </div>
        )}

        <p className="small muted">{t("proxy.limits")}</p>
        <details className="px-more">
          <summary>{t("proxy.more")}</summary>
          <div className="stack">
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
          </div>
        </details>
      </div>
    </Card>
  );
}
