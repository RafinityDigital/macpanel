import { useEffect, useState } from "react";
import { Check, Copy, Download } from "lucide-react";
import { post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Field } from "../../ui";
import { useExpire } from "../ui/useExpire";
import { phase, type WarpStatus } from "./model";
import { useAct, type Note } from "./useAct";

// Ikon: Copy/Check = salin alamat, Download = pasang.

/** Hal yang hanya ada pada WARP: mode, alamat proxy, dan peringatan modenya. */
export default function WarpDetail({ w, busy, onMode }: { w: WarpStatus; busy: string; onMode: (mode: string) => void }) {
  const t = useT();
  const [mode, setMode] = useState("proxy");
  const [copied, setCopied] = useState<"" | "ok" | "fail">("");
  useExpire(copied, () => setCopied(""), 2000);
  const ph = phase(w);
  useEffect(() => {
    setMode(w.safe_modes.includes(w.mode) ? w.mode : "proxy");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [w.mode]);
  const copy = () => navigator.clipboard.writeText(w.proxy_url).then(() => setCopied("ok"), () => setCopied("fail"));

  if (ph === "unregistered") return <Alert tone="warn">{t("warp.unregistered")}</Alert>;
  if (ph === "notinstalled") return <Alert tone="warn">{t("warp.noCli")}</Alert>;
  if (ph === "full") return <p className="small">{t("warp.fullNow")}</p>;
  return (
    <div className="stack">
      {ph === "unsafe" && <Alert tone="bad">{t("warp.unsafe", { mode: w.mode_raw || w.mode })}</Alert>}
      {ph === "dns" && <Alert tone="warn">{t("warp.dnsOnly")}</Alert>}
      <form className="stack" onSubmit={(e) => { e.preventDefault(); if (mode !== w.mode && !busy) onMode(mode); }}>
        <Field label={t("warp.modeLabel")} hint={t(`warp.modeHint.${mode}`)}>
          {(id, d) => (
            <select id={id} aria-describedby={d} value={mode} disabled={!!busy} onChange={(e) => setMode(e.target.value)}>
              {w.safe_modes.map((m) => <option key={m} value={m}>{t(`warp.modeName.${m}`)}</option>)}
            </select>
          )}
        </Field>
        {mode !== w.mode && <div className="row"><button className="btn btn-sm btn-primary" disabled={!!busy}>{t("warp.applyMode")}</button></div>}
      </form>
      <div className="row">
        <span className="small">{t("warp.proxyAddr")}</span>
        <code className="mono">{w.proxy_url}</code>
        <button type="button" className="btn btn-sm" onClick={() => void copy()}>
          {copied === "ok" ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}
          {t(copied === "ok" ? "cmd.copied" : "cmd.copy")}
        </button>
        {copied === "fail" && <span className="small" role="alert">{t("system.clipFail")}</span>}
      </div>
      <details className="px-more">
        <summary>{t("warp.about")}</summary>
        <div className="stack">
          <p className="small">{t("warp.intro")}</p>
          <p className="small">{t("warp.fullTunnelRefused")}</p>
          <p className="small">{t("warp.ip.limits")}</p>
        </div>
      </details>
    </div>
  );
}

/** Pasang WARP dari "Tambah koneksi". Password dibuang dari state segera setelah dikirim; tidak disimpan di browser. */
export function WarpInstall({ reload, onClose }: { reload: () => Promise<unknown>; onClose: (n?: Note) => void }) {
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
      <p className="small">{t("warp.install.how")}</p>
      <p className="small">{t("warp.install.manual")}</p>
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
      <Field label={t("fw.install.pw")} hint={t("fw.install.pwHint")}>
        {(id, d) => <input id={id} aria-describedby={d} type="password" autoComplete="new-password" placeholder={t("fw.install.pwPh")} value={pw} disabled={!!busy} onChange={(e) => setPw(e.target.value)} />}
      </Field>
      <div className="row">
        <button className="btn btn-primary" disabled={!!busy || !pw}>
          <Download size={18} aria-hidden="true" />
          {busy ? t("warp.installing") : t("warp.install.go")}
        </button>
        <button type="button" className="btn" disabled={!!busy} onClick={() => onClose()}>{t("egress.cancel")}</button>
      </div>
    </form>
  );
}
