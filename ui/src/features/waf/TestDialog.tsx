import { useState } from "react";
import { errText, post } from "../../api";
import { useT, type Key } from "../../i18n";
import { Alert, Chip, Modal, State, sentence, useLoad, type Tone } from "../../ui";
import type { Act } from "./BlocksCard";
import type { GuardTest } from "./guard";
import { ruleLabel } from "./model";

type Result = GuardTest["checks"][number]["result"];
const RESULTS: Record<Result, { tone: Tone; text: Key }> = {
  stopped: { tone: "ok", text: "guard.test.stopped" },
  logged: { tone: "warn", text: "guard.test.logged" },
  passed: { tone: "bad", text: "guard.test.passed" },
  off: { tone: "mute", text: "guard.test.off" },
  error: { tone: "warn", text: "guard.test.error" },
};
/** Files that must never be readable from outside; the other checks are the rules of the WAF. */
const FILES: Record<string, Key> = { env: "guard.test.env", git: "guard.test.git" };

/** The one sentence that sums it up: the worst first. */
function verdict(d: GuardTest): { tone: "ok" | "warn" | "bad"; text: Key } {
  const any = (r: Result, files?: boolean) => d.checks.some((c) => c.result === r && (files === undefined || files === Object.hasOwn(FILES, c.id)));
  if (any("passed", true)) return { tone: "bad", text: "guard.test.sum.files" };
  if (any("passed")) return { tone: "bad", text: "guard.test.sum.passed" };
  if (d.mode === "off") return { tone: "warn", text: "guard.test.sum.off" };
  if (any("logged")) return { tone: "warn", text: "guard.test.sum.logged" };
  return any("error") ? { tone: "warn", text: "guard.test.sum.error" } : { tone: "ok", text: "guard.test.sum.ok" };
}

/** Sends one harmless example of every attack to a site and shows what became of it. */
export function TestDialog({ site, act, onClose }: { site: string; act: Act; onClose: () => void }) {
  const t = useT();
  const q = useLoad(() => post<GuardTest>(`/api/sites/${site}/waf/test`), [site]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const d = q.data;
  const block = async () => {
    setBusy(true);
    setErr("");
    if (await act(`/api/sites/${site}/waf`, { mode: "block" }, t("waf.site.saved", { name: site }), false, (e) => setErr(errText(e)))) await q.reload();
    setBusy(false);
  };
  const sum = d && verdict(d);
  const wait = busy || q.loading;
  return (
    <Modal title={t("guard.test.title", { name: site })} onClose={onClose}>
      <div className="stack">
        <p className="small muted">{t("guard.test.what")}</p>
        {q.error && !q.loading && <Alert tone="warn">{sentence(q.error)}</Alert>}
        <State loading={q.loading && !d} error="">
          {d && sum && (
            <div className="stack" role="status">
              <Alert tone={sum.tone}>{t(sum.text)}{sum.tone === "bad" && <> <a href={`#/website/${site}/config`}>{t("guard.test.conf")}</a></>}</Alert>
              <ul className="list">
                {d.checks.map((c) => (
                  <li key={c.id} className="list-row">
                    <span>{Object.hasOwn(FILES, c.id) ? t(FILES[c.id]) : ruleLabel(c.id)}</span>
                    <Chip tone={RESULTS[c.result]?.tone}>{RESULTS[c.result] ? t(RESULTS[c.result].text) : c.result}</Chip>
                  </li>
                ))}
              </ul>
              {!d.auto && <p className="small">{t("guard.test.noAuto")} <a href="#/waf/blokir">{t("waf.no.open")}</a></p>}
            </div>
          )}
        </State>
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          <button data-read type="button" className="btn" onClick={onClose}>{t("common.close")}</button>
          {(d || q.error) && <button type="button" className="btn" disabled={wait} onClick={() => void q.reload()}>{q.loading ? t("doh.testing") : t("guard.test.again")}</button>}
          {d && d.mode !== "block" && <button type="button" className="btn btn-primary" disabled={wait} onClick={() => void block()}>{busy ? t("common.processing") : t("guard.toBlock")}</button>}
        </div>
      </div>
    </Modal>
  );
}
