import { useEffect, useState } from "react";
import { FlaskConical, ShieldCheck, ShieldOff } from "lucide-react";
import { get, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, Chip, Field, State, usePoll } from "../../ui";
import { useLanding } from "../ui/useLanding";
import { useRefocus } from "../ui/useRefocus";
import { focusIn, useStep } from "../ui/useStep";
import { Fold } from "../ui/Fold";
import { defaultProvider, dohPhase, servicesLabel, testVerdict, VERDICT_TONE, type DohStatus, type DohTest } from "./dohModel";
import { useAct } from "./useAct";

// Icons: ShieldCheck = protection / turn on, ShieldOff = turn off, FlaskConical = interception test.

const PHASE_TONE = { off: "mute", on: "ok", broken: "bad", held: "warn", warp: "mute" } as const;
const HASH = "#/sistem/dns/terenkripsi";
const useDoh = () => usePoll(() => get<DohStatus>("/api/doh"), 15000);

/** The second card in the DNS tab: the path for names of internet sites. The first card (addresses of local sites) does not depend on it. */
export default function EncryptedDnsCard() {
  const t = useT();
  const q = useDoh();
  const { busy, note, act } = useAct(q.reload);
  useRefocus();
  const form = useStep();
  const [pw, setPw] = useState("");
  const [prov, setProv] = useState("");
  const [test, setTest] = useState<DohTest | null>(null);
  const d = q.data;
  // Links from the Proxy tab and the search land on this card, not on the card with the local addresses.
  const linked = (!!d || !!q.error) && location.hash === HASH;
  useLanding("px-doh", linked);
  useEffect(() => {
    if (linked) document.getElementById("px-doh")?.focus({ preventScroll: true });
  }, [linked]);
  const phase = d ? dohPhase(d) : "off";
  const verdict = test ? testVerdict(test) : null;

  /** The password is dropped from state as soon as it is sent; it is not stored on the browser side. */
  const turnOn = async () => {
    const secret = pw;
    setTest(null); // a test result only holds for the state it was taken in
    setPw("");
    if (await act("on", () => post("/api/doh/on", { password: secret, provider: prov || (d ? defaultProvider(d) : "cloudflare") }), t("doh.enabled"))) form.hide();
  };

  return (
    <Card title={<span className="with-icon swap-anchor" id="px-doh" tabIndex={-1}><ShieldCheck size={18} aria-hidden="true" /> {t("doh.title")}</span>}>
      <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
        {d && (
          <div className="stack">
            <div className="row">
              <Chip tone={PHASE_TONE[phase]}>{t(`doh.phase.${phase}`)}</Chip>
              {d.enabled && <span className="small muted">{t(`doh.prov.${d.provider}`)}</span>}
            </div>
            <p className="small">{t("doh.short")}</p>
            {!d.enabled && !d.installed && <p className="small muted">{t("doh.notInstalled")}</p>}
            {d.taken_by === "warp" && <p>{d.enabled ? t("doh.byWarpOn", { name: t(`doh.prov.${d.provider}`) }) : t("doh.byWarp")}</p>}
            {note && <Alert tone={note.tone}>{note.text}</Alert>}
            {(phase === "broken" || phase === "held") && <Alert tone="warn">{t(`doh.${phase}`)}</Alert>}

            {!d.enabled && form.open ? (
              <form className="stack" autoComplete="off" onSubmit={(e) => { e.preventDefault(); if (pw && !busy) void turnOn(); }}>
                <Field label={t("doh.provider.label")} hint={t("doh.provider.hint")}>
                  {(id, h) => (
                    <select id={id} ref={focusIn} aria-describedby={h} value={prov || defaultProvider(d)} disabled={!!busy} onChange={(e) => setProv(e.target.value)}>
                      {d.providers.map((p) => <option key={p} value={p}>{t(`doh.prov.${p}`)}</option>)}
                    </select>
                  )}
                </Field>
                <Field label={t("fw.install.pw")} hint={t("doh.pwHint")}>
                  {(id, h) => <input id={id} aria-describedby={h} type="password" autoComplete="new-password" placeholder={t("fw.install.pwPh")} value={pw} disabled={!!busy} onChange={(e) => setPw(e.target.value)} />}
                </Field>
                <div className="row">
                  <button className="btn btn-primary" disabled={!!busy || !pw}>{busy === "on" ? t("doh.enabling") : t("doh.enable")}</button>
                  <button type="button" className="btn" disabled={!!busy} onClick={() => { form.hide(); setPw(""); }}>{t("common.cancel")}</button>
                </div>
              </form>
            ) : (
              <div className="row">
                {d.enabled ? (
                  <button type="button" ref={form.back ? focusIn : undefined} className="btn" disabled={!!busy} onClick={() => { setTest(null); void act("off", () => post("/api/doh/off", {}), t("doh.disabled")); }}>
                    <ShieldOff size={18} aria-hidden="true" />
                    {busy === "off" ? t("doh.disabling") : t("doh.disable")}
                  </button>
                ) : (
                  <button type="button" ref={form.back ? focusIn : undefined} className="btn" disabled={!!busy} onClick={form.show}>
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
                <Alert tone={VERDICT_TONE[verdict]}>{t(`doh.verdict.${verdict}`)}</Alert>
                <ul className="list">
                  {!test.carried && <li className="list-row"><span>{t("doh.seen.plain")}</span><strong>{test.plain || t("doh.seen.none")}</strong></li>}
                  <li className="list-row"><span>{t("doh.seen.doh")}</span><strong>{test.doh || t("doh.seen.none")}</strong></li>
                  {d.enabled && <li className="list-row"><span>{t("doh.seen.system")}</span><strong>{test.system || t("doh.seen.none")}</strong></li>}
                </ul>
              </div>
            )}

            <Fold title={t("proxy.more")}>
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
            </Fold>
          </div>
        )}
      </State>
    </Card>
  );
}

/** One line in the Protection card of the Proxy tab: only the state. The settings are in the DNS tab. */
export function EncryptedDnsLine() {
  const t = useT();
  const { data: d, error } = useDoh();
  const phase = d ? dohPhase(d) : "off";
  return (
    <section className="row px-doh-line" aria-labelledby="px-doh-l">
      <h3 className="h3" id="px-doh-l">{t("doh.title")}</h3>
      {d ? <Chip tone={PHASE_TONE[phase]}>{t(`doh.phase.${phase}`)}</Chip> : <span className="small muted">{error ? t("proxy.strict.unread") : t("state.loading")}</span>}
      <a className="btn" href={HASH}>{t("doh.open")}</a>
    </section>
  );
}
