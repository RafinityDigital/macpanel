import { useEffect, useState } from "react";
import { FlaskConical, ShieldCheck, ShieldOff } from "lucide-react";
import { get, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, Chip, Field, State, usePoll } from "../../ui";
import { defaultProvider, dohPhase, servicesLabel, testVerdict, type DohStatus, type DohTest } from "./dohModel";
import type { WarpStatus } from "./model";
import StrictMode from "./StrictMode";
import { tunActive, type TunStatus } from "./tunModel";
import { useAct } from "./useAct";
import { useLanding } from "../ui/useLanding";
import WebrtcGuard from "./WebrtcGuard";

// Ikon: ShieldCheck = perlindungan / menyalakan, ShieldOff = mematikan, FlaskConical = uji pencegatan.

const PHASE_TONE = { off: "mute", on: "ok", broken: "bad" } as const;

/** Perlindungan yang tidak bergantung pada koneksi yang dipilih. Tiap perlindungan satu bagian <section>. */
export default function ProtectionCard({ w, failed = false, tun, reload }: { w: WarpStatus | null | undefined; failed?: boolean; tun: TunStatus | null; reload: () => Promise<unknown> }) {
  const t = useT();
  return (
    <Card title={<span className="with-icon"><ShieldCheck size={18} aria-hidden="true" /> {t("proxy.protection")}</span>}>
      <div className="px-protect">
        {w && <StrictMode w={w} tun={tun} reload={reload} />}
        {failed && (
          <section className="stack" aria-labelledby="px-strict">
            <h3 className="h3" id="px-strict">{t("proxy.strict")}</h3>
            <p className="small">{t("proxy.strict.unread")}</p>
          </section>
        )}
        <WebrtcGuard covered={tunActive(tun)} />
        <EncryptedDns />
      </div>
    </Card>
  );
}

function EncryptedDns() {
  const t = useT();
  const q = usePoll(() => get<DohStatus>("/api/doh"), 15000);
  const { busy, note, act } = useAct(q.reload);
  const [form, setForm] = useState(false);
  const [pw, setPw] = useState("");
  const [prov, setProv] = useState("");
  const [test, setTest] = useState<DohTest | null>(null);
  const d = q.data;
  const loaded = !!d;
  // Tombol di tab DNS membuka tab ini di bagian DNS terenkripsi, bukan di kartu Status.
  const linked = loaded && location.hash.split("/")[3] === "dns";
  useLanding("px-doh", linked);
  useEffect(() => {
    if (linked) document.getElementById("px-doh")?.focus({ preventScroll: true });
  }, [linked]);
  const phase = d ? dohPhase(d) : "off";
  const verdict = test ? testVerdict(test) : null;

  /** Password dibuang dari state segera setelah dikirim; tidak disimpan di sisi browser. */
  const turnOn = async () => {
    const secret = pw;
    setPw("");
    if (await act("on", () => post("/api/doh/on", { password: secret, provider: prov || (d ? defaultProvider(d) : "cloudflare") }), t("doh.enabled"))) setForm(false);
  };

  return (
      <State loading={q.loading && !d} error={q.error} onRetry={q.reload} skeleton="cards">
        {d && (
          <section className="stack" aria-labelledby="px-doh">
            <div className="row">
              <h3 className="h3 swap-anchor" id="px-doh" tabIndex={-1}>{t("doh.title")}</h3>
              <Chip tone={PHASE_TONE[phase]}>{t(`doh.phase.${phase}`)}</Chip>
              {d.enabled && <span className="small muted">{t(`doh.prov.${d.provider}`)}</span>}
            </div>
            <p className="small">{t("doh.short")}</p>
            {note && <Alert tone={note.tone}>{note.text}</Alert>}
            {phase === "broken" && <Alert tone="warn">{t("doh.broken")}</Alert>}

            {!d.enabled && form ? (
              <form className="stack" autoComplete="off" onSubmit={(e) => { e.preventDefault(); if (pw && !busy) void turnOn(); }}>
                <Field label={t("doh.provider.label")} hint={t("doh.provider.hint")}>
                  {(id, h) => (
                    <select id={id} aria-describedby={h} value={prov || defaultProvider(d)} disabled={!!busy} onChange={(e) => setProv(e.target.value)}>
                      {d.providers.map((p) => <option key={p} value={p}>{t(`doh.prov.${p}`)}</option>)}
                    </select>
                  )}
                </Field>
                <Field label={t("fw.install.pw")} hint={t("doh.pwHint")}>
                  {(id, h) => <input id={id} aria-describedby={h} type="password" autoComplete="new-password" placeholder={t("fw.install.pwPh")} value={pw} disabled={!!busy} onChange={(e) => setPw(e.target.value)} />}
                </Field>
                <div className="row">
                  <button className="btn btn-primary" disabled={!!busy || !pw}>{busy === "on" ? t("doh.enabling") : t("doh.enable")}</button>
                  <button type="button" className="btn" disabled={!!busy} onClick={() => { setForm(false); setPw(""); }}>{t("common.cancel")}</button>
                </div>
              </form>
            ) : (
              <div className="row">
                {d.enabled ? (
                  <button type="button" className="btn" disabled={!!busy} onClick={() => void act("off", () => post("/api/doh/off", {}), t("doh.disabled"))}>
                    <ShieldOff size={18} aria-hidden="true" />
                    {busy === "off" ? t("doh.disabling") : t("doh.disable")}
                  </button>
                ) : (
                  <button type="button" className="btn" disabled={!!busy} onClick={() => setForm(true)}>
                    <ShieldCheck size={18} aria-hidden="true" />
                    {t("doh.enable")}
                  </button>
                )}
                <button type="button" className="btn" disabled={!!busy} onClick={() => void act("test", async () => setTest(await post<DohTest>("/api/doh/test", {})))}>
                  <FlaskConical size={18} aria-hidden="true" />
                  {busy === "test" ? t("doh.testing") : t("doh.test")}
                </button>
              </div>
            )}

            {test && verdict && (
              <div className="stack">
                <Alert tone={verdict === "intercepted" ? "warn" : verdict === "clean" ? "ok" : "bad"}>{t(`doh.verdict.${verdict}`)}</Alert>
                <ul className="list">
                  <li className="list-row"><span>{t("doh.seen.plain")}</span><strong>{test.plain || t("doh.seen.none")}</strong></li>
                  <li className="list-row"><span>{t("doh.seen.doh")}</span><strong>{test.doh || t("doh.seen.none")}</strong></li>
                  {d.enabled && <li className="list-row"><span>{t("doh.seen.system")}</span><strong>{test.system || t("doh.seen.none")}</strong></li>}
                </ul>
              </div>
            )}

            <details className="px-more">
              <summary>{t("proxy.more")}</summary>
              <div className="stack">
                <p className="small">{t("doh.intro")}</p>
                <p className="small">{t("doh.limits")}</p>
                <ul className="list">
                  {d.services.map((s) => (
                    <li key={s.name} className="list-row">
                      <span>{s.name} <span className="small muted">{s.dns.length ? s.dns.join(", ") : t("doh.dns.auto")}</span></span>
                      <span className="small">{t(`doh.svc.${servicesLabel(s)}`)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </details>
          </section>
        )}
      </State>
  );
}
