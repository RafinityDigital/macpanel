import { useEffect, useState } from "react";
import { post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Chip } from "../../ui";
import { CommandRow } from "../ui/CommandRow";
import type { WarpStatus } from "./model";
import type { Cover, ProxyView } from "./proxyModel";
import { clock, lastWord, needsSetup, problem, SETUP, tunEngaged, type TunStatus } from "./tunModel";

interface Props {
  w: WarpStatus;
  tun: TunStatus | null;
  /** Keadaan Semua aplikasi gagal dibaca: pilihannya terkunci, dan sebabnya harus tertulis. */
  failed?: boolean;
  v: ProxyView;
  name: string;
  sel: Cover;
  onSel: (c: Cover) => void;
  busy: string;
  act: (key: string, run: () => Promise<unknown>, ok?: string) => Promise<boolean>;
}

/** WARP di luar mode Proxy memegang rute sendiri; keduanya tidak boleh menyala bersama. Ditolak juga di lab dan di sisi root. */
export const warpBlocks = (w: WarpStatus) => w.cli && w.mode !== "proxy";

/** Pindah ke "system": proxy sistem dinyalakan dulu, baru TUN dimatikan, supaya aplikasi itu tidak sempat keluar tanpa proxy.
 *  Satu pertanyaan di bawah sakelar: aplikasi mana yang lewat proxy. Bukan sakelar kedua; memilih saja tidak mengubah apa pun. */
export default function Coverage(p: Props) {
  const t = useT();
  const { tun, v, sel, busy } = p;
  const chip = (c: Cover) => (v.cover === c && v.exit === "via" ? <Chip tone="ok">{t("proxy.cover.now")}</Chip> : c === "all" && tun && !tunEngaged(tun) && needsSetup(tun) ? <Chip tone="mute">{t("proxy.cover.setup")}</Chip> : null);
  return (
    <fieldset className="px-cover">
      <legend className="small">{t("proxy.cover")}</legend>
      <div className="px-cover-opts">
        {(["system", "all"] as const).map((c) => (
          <label key={c} className={`loc-opt ${sel === c ? "on" : ""}`}>
            <input type="radio" name="px-cover" value={c} checked={sel === c} disabled={!!busy || !tun || tun.state === "starting"} onChange={() => p.onSel(c)} aria-describedby={`px-cover-${c}`} />
            <span className="loc-main">
              <span className="loc-head"><strong>{t(`proxy.cover.${c}`)}</strong>{chip(c)}</span>
              <span className="small" id={`px-cover-${c}`}>{t(c === "all" ? "proxy.cover.allHint" : "proxy.limits")}</span>
            </span>
          </label>
        ))}
      </div>
      {p.failed && <p className="small">{t("proxy.cover.unread")}</p>}
      {sel === "system" && v.cover === "all" && (
        <div className="stack">
          <p className="small">{t("proxy.cover.toSystemWhy")}</p>
          <div className="row">
            <button type="button" className="btn" disabled={!!busy || !v.ready} onClick={() => void p.act("move", async () => { await post("/api/warp/sysproxy", { enabled: true }); await post("/api/tun/off", {}); }, t("warp.sys.turnedOn"))}>
              {busy === "move" ? t("common.processing") : t("proxy.cover.toSystem")}
            </button>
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
        <CommandRow cmd={`sudo /bin/bash ${tun.folder}/stop.sh`} />
      </div>
    );
  if (tunEngaged(tun)) return tun.strict ? null : <p className="small">{t("proxy.all.notStrict")}</p>;
  const pending = v.cover === "system" && <p className="small">{t("proxy.cover.toAllWhy")}</p>;
  return (
    <div className="stack">
      {tun.state === "failed" && <Alert tone="bad">{t("proxy.all.failed", { reason })}</Alert>}
      {tun.state === "off" && tun.reason === "timeout" && <Alert tone="warn">{t("proxy.all.timeout")}</Alert>}
      {!!tun.changed && <Alert tone="warn">{t("proxy.all.changed")}</Alert>}
      {(lastWord(tun) || !!tun.changed) && tun.loaded !== false && (
        <div className="row">
          <button type="button" className="btn" disabled={!!busy} onClick={() => void act("dismiss", () => post("/api/tun/off", {}))}>{busy === "dismiss" ? t("common.processing") : t("proxy.all.dismiss")}</button>
        </div>
      )}
      {pending}
      {needsSetup(tun) ? (
        <Setup again={tun.installed ? t(tun.outdated ? "err.tun.outdated" : "err.tun.unloaded") : ""} />
      ) : warpBlocks(w) ? (
        <Alert tone="warn">{t("proxy.all.warpMode")}</Alert>
      ) : v.cover === "system" && (
        <>
          <p className="small">{t("proxy.all.rule")}</p>
          <div className="row">
            <button type="button" className="btn btn-primary" disabled={!!busy || !v.ready} onClick={() => void act("trial", () => post("/api/tun/trial", {}))}>{t("proxy.all.start")}</button>
          </div>
        </>
      )}
    </div>
  );
}

function Setup({ again }: { again: string }) {
  const t = useT();
  return (
    <div className="stack">
      <h3 className="h3">{t(again ? "proxy.all.setupTitleAgain" : "proxy.all.setupTitle")}</h3>
      {again && <p>{t("proxy.all.again", { reason: again })}</p>}
      <p className="small">{t("proxy.all.setupWhy")}</p>
      <ol className="px-setup">
        {SETUP.map((cmd, i) => <li key={cmd}><CommandRow label={t(`proxy.all.step${i + 1}`)} cmd={cmd} /></li>)}
        <li><p className="small">{t("proxy.all.step4")}</p></li>
      </ol>
    </div>
  );
}

/** Hitungan dari server, dilanjutkan tiap detik di layar. Yang mengakhiri percobaan adalah layanan root, bukan hitungan ini. */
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

/** Batas dan jalan keluar darurat. Terlipat; perintahnya tidak bergantung pada panel. */
export function AllAppsMore({ tun }: { tun: TunStatus | null }) {
  const t = useT();
  return (
    <details className="px-more">
      <summary>{t(tun?.folder ? "proxy.all.more" : "proxy.more")}</summary>
      <div className="stack">
        {["layers", "gap", "udp", "dns", "how"].map((k) => <p key={k} className="small">{t(`proxy.all.more.${k}`)}</p>)}
        {tun?.folder && <CommandRow label={t("proxy.all.more.emergency")} cmd={`sudo /bin/bash ${tun.folder}/stop.sh`} />}
        {tun?.folder && <CommandRow label={t("proxy.all.more.remove")} cmd={`sudo /bin/bash ${tun.folder}/remove.sh`} />}
      </div>
    </details>
  );
}
