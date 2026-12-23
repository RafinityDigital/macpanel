import { get, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, State, usePoll } from "../../ui";
import { useAct } from "./useAct";

export interface Browser {
  id: "chrome" | "edge" | "brave" | "firefox" | "safari";
  name: string;
  /** Hanya Firefox: satu-satunya yang membaca kebijakan dari akun biasa. */
  can_set: boolean;
  on: boolean | null;
  why: "" | "missing" | "admin" | "custom";
}

const LIMITER = "https://chromewebstore.google.com/detail/webrtc-network-limiter/npeicpdbkakmehahjeeohfdhnlpdklia";
const STEPS: Record<Browser["id"], number> = { chrome: 3, edge: 3, brave: 2, firefox: 2, safari: 0 };

/** WebRTC per browser: sakelar hanya bila bisa ditegakkan tanpa root, selain itu langkah yang harus dilakukan sendiri. */
export default function WebrtcGuard({ covered }: { covered: boolean }) {
  const t = useT();
  const q = usePoll(() => get<{ browsers: Browser[] }>("/api/webrtc"), 60000);
  const { busy, note, act } = useAct(q.reload);
  const set = (enabled: boolean) => act("ff", () => post("/api/webrtc/firefox", { enabled }), t(enabled ? "proxy.rtc.ffOn" : "proxy.rtc.ffOff"));
  return (
    <section className="stack" aria-labelledby="px-rtc">
      <h3 className="h3" id="px-rtc">WebRTC</h3>
      <p className="small">{t(covered ? "proxy.rtc.covered" : "proxy.rtc.short")}</p>
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={() => void q.reload()}>
        {q.data && (
          <ul className="px-browsers">
            {q.data.browsers.map((b) => (
              <li key={b.id}>
                {b.can_set ? (
                  <>
                    <div className="px-protect-head">
                      <strong id={`px-b-${b.id}`}>{b.name}</strong>
                      <button type="button" role="switch" aria-checked={!!b.on} aria-label={t("proxy.rtc.ffLabel")} disabled={!!busy} className={`switch ${b.on ? "on" : ""}`} onClick={() => void set(!b.on)}>
                        <span className="switch-knob" />
                      </button>
                    </div>
                    <p className="small muted">{t("proxy.rtc.ffHint")}</p>
                  </>
                ) : STEPS[b.id] ? (
                  <details className="px-more">
                    <summary>{t("proxy.rtc.steps", { name: b.name })}</summary>
                    <div className="stack">
                      {b.why && b.why !== "missing" && <p className="small">{t(`proxy.rtc.why.${b.why}`)}</p>}
                      <ol className="px-steps small">
                        {Array.from({ length: STEPS[b.id] }, (_, i) => (
                          <li key={i}>
                            {t(`proxy.rtc.${b.id}.${i + 1}`)}
                            {i === 0 && (b.id === "chrome" || b.id === "edge") && <> <a href={LIMITER} target="_blank" rel="noreferrer">WebRTC Network Limiter</a>.</>}
                          </li>
                        ))}
                      </ol>
                    </div>
                  </details>
                ) : (
                  <>
                    <strong>{b.name}</strong>
                    <p className="small">{t("proxy.rtc.safari")}</p>
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
      </State>
      <p className="small muted">{t("proxy.rtc.calls")}</p>
      <details className="px-more">
        <summary>{t("proxy.more")}</summary>
        <div className="stack">
          <p className="small">{t("proxy.rtc.more.why")}</p>
          <p className="small">{t("proxy.rtc.more.left")}</p>
          <p className="small">{t("proxy.rtc.more.list")}</p>
        </div>
      </details>
    </section>
  );
}
