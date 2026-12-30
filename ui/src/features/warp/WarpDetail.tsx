import { useEffect, useState } from "react";
import { Check, Copy, Download } from "lucide-react";
import { post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Field } from "../../ui";
import { useExpire } from "../ui/useExpire";
import { Fold } from "../ui/Fold";
import { fullTunnel, phase, type WarpStatus } from "./model";
import { useAct, type Note } from "./useAct";

// Icons: Copy/Check = copy the address, Download = install.

/** What only WARP has: the mode, the proxy address, and the warning about the mode. */
export default function WarpDetail({ w, busy, chosen, reload, onNote, onAllApps, onMode }: { w: WarpStatus; busy: string; chosen: boolean; reload: () => Promise<unknown>; onNote: (n: Note) => void; onAllApps: () => void; onMode: (mode: string) => void }) {
  const t = useT();
  // "warp" (full) is never applied from here: the way to it is All apps, which protects Tailscale.
  const current = w.mode === "warp" || w.safe_modes.includes(w.mode) ? w.mode : "proxy";
  const [mode, setMode] = useState(current);
  const [copied, setCopied] = useState<"" | "ok" | "fail">("");
  useExpire(copied, () => setCopied(""), 2000);
  const ph = phase(w);
  useEffect(() => {
    setMode(current);
  }, [current]);
  const copy = () => navigator.clipboard.writeText(w.proxy_url).then(() => setCopied("ok"), () => setCopied("fail"));

  if (ph === "unregistered")
    return (
      <div className="stack">
        <Alert tone="warn">{t("warp.unregistered")}</Alert>
        <WarpInstall finish reload={reload} onClose={(n) => onNote(n ?? null)} />
      </div>
    );
  if (ph === "notinstalled") return <Alert tone="warn">{t("warp.noCli")}</Alert>;
  if (ph === "full") return <p className="small">{t("warp.fullNow")}</p>;
  return (
    <div className="stack">
      {ph === "unsafe" && <Alert tone="warn">{t(fullTunnel(w) ? "warp.outside" : "warp.unsafe", { mode: w.mode_raw || w.mode })}</Alert>}
      {ph === "dns" && <Alert tone="warn">{t("warp.dnsOnly")}</Alert>}
      <form className="stack" onSubmit={(e) => { e.preventDefault(); if (mode !== w.mode && mode !== "warp" && !busy) onMode(mode); }}>
        <Field label={t("warp.modeLabel")} hint={t(`warp.modeHint.${mode}`)}>
          {(id, d) => (
            <select id={id} aria-describedby={d} value={mode} disabled={!!busy} onChange={(e) => setMode(e.target.value)}>
              {["warp", ...w.safe_modes].map((m) => <option key={m} value={m}>{t(`warp.modeName.${m}`)}</option>)}
            </select>
          )}
        </Field>
        {mode === "warp" && (chosen ? (
          <div className="row"><button type="button" className="btn btn-sm" onClick={onAllApps}>{t("warp.openAll")}</button></div>
        ) : (
          <p className="small">{t("warp.pickFirst")}</p>
        ))}
        {mode !== w.mode && mode !== "warp" && <div className="row-end"><button className="btn btn-sm btn-primary" disabled={!!busy}>{t("warp.applyMode")}</button></div>}
      </form>
      {w.mode === "proxy" && <div className="row">
        <span className="small">{t("warp.proxyAddr")}</span>
        <code className="mono">{w.proxy_url}</code>
        <button data-read type="button" className="btn btn-sm" onClick={() => void copy()}>
          {copied === "ok" ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}
          {t(copied === "ok" ? "cmd.copied" : "cmd.copy")}
        </button>
        {copied === "fail" && <span className="small" role="alert">{t("system.clipFail")}</span>}
      </div>}
      <Fold title={t("warp.about")}>
        <p className="small">{t("warp.intro")}</p>
        <p className="small">{t("warp.ip.limits")}</p>
      </Fold>
    </div>
  );
}

/** Install WARP from "Add connection". The password is dropped from state as soon as it is sent; it is not stored in the browser.
 *  `finish`: an earlier install stopped before WARP was registered. The route is the same; lab continues from the registration. */
export function WarpInstall({ reload, onClose, finish = false }: { reload: () => Promise<unknown>; onClose: (n?: Note) => void; finish?: boolean }) {
  const t = useT();
  const { busy, note, act } = useAct(reload);
  const [pw, setPw] = useState("");
  const install = async () => {
    const secret = pw;
    setPw("");
    if (await act("install", () => post("/api/warp/install", { password: secret }))) onClose({ tone: "ok", text: t("warp.installed") });
  };
  return (
    <form className="stack" autoComplete="off" onSubmit={(e) => { e.preventDefault(); if (pw && !busy) void install(); }}>
      <p className="small">{t(finish ? "warp.finish.how" : "warp.install.how")}</p>
      <p className="small">{t("warp.install.manual")}</p>
      <p className="small">
        {t("warp.install.terms")} <a href="https://www.cloudflare.com/application/terms/" target="_blank" rel="noreferrer">{t("warp.install.termsLink")}</a>, <a href="https://www.cloudflare.com/application/privacypolicy/" target="_blank" rel="noreferrer">{t("warp.install.privacyLink")}</a>.
      </p>
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
      <Field label={t("fw.install.pw")} hint={t("fw.install.pwHint")}>
        {(id, d) => <input id={id} aria-describedby={d} type="password" autoComplete="new-password" placeholder={t("fw.install.pwPh")} value={pw} disabled={!!busy} onChange={(e) => setPw(e.target.value)} />}
      </Field>
      <div className="row">
        <button className="btn btn-primary" disabled={!!busy || !pw}>
          <Download size={18} aria-hidden="true" />
          {busy ? t(finish ? "common.processing" : "warp.installing") : t(finish ? "warp.finish.go" : "warp.install.go")}
        </button>
        {!finish && <button type="button" className="btn" disabled={!!busy} onClick={() => onClose()}>{t("egress.cancel")}</button>}
      </div>
    </form>
  );
}
