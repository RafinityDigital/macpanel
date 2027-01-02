import { useState } from "react";
import { errText, fmtTime, get } from "../../api";
import { useT, type Key } from "../../i18n";
import { Alert, Modal, State, useLoad } from "../../ui";
import { count, country } from "../analytics/model";
import type { Act } from "./BlocksCard";
import { signLabel, timeLeft, type Ban, type GuardEvents } from "./guard";
import { SignList } from "./SignList";

type Then = "" | "allow" | "block";
/** Every way out, with what follows from it. */
const WAYS: { then: Then; label: Key; desc: Key; done: Key; cls: string }[] = [
  { then: "", label: "guard.ban.open", desc: "guard.ban.openD", done: "guard.ban.opened", cls: "btn" },
  { then: "allow", label: "waf.allow", desc: "guard.ban.allowD", done: "waf.allowed", cls: "btn" },
  { then: "block", label: "guard.ban.keep", desc: "guard.ban.keepD", done: "guard.ban.kept", cls: "btn btn-danger-ghost" },
];

/** One address that was blocked by itself: what it did, and what the owner can do about it. */
export function BanDialog({ ban, act, onClose }: { ban: Ban; act: Act; onClose: () => void }) {
  const t = useT();
  // A block lasts a day at most, but "1 day" starts at midnight.
  const q = useLoad(() => get<GuardEvents>("/api/waf/events?days=7"), [ban.ip]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const signs = q.data?.events.find((e) => (e.kind === "block" || e.kind === "again") && e.ip === ban.ip)?.signs ?? [];
  const go = async (then: Then, done: string) => {
    setBusy(true);
    setErr("");
    if (await act("/api/waf/auto/release", { ip: ban.ip, then }, done, true, (e) => setErr(errText(e)))) onClose();
    else setBusy(false);
  };
  return (
    <Modal title={t("guard.ban.title", { ip: ban.ip })} onClose={onClose} wide>
      <div className="stack user-manage">
        {err && <Alert>{err}</Alert>}
        <dl className="kv small">
          <div><dt>{t("guard.col.why")}</dt><dd>{signLabel(ban.why)}</dd></div>
          {ban.cc && <div><dt>{t("waf.k.country")}</dt><dd>{country(ban.cc)}</dd></div>}
          <div><dt>{t("waf.col.sites")}</dt><dd className="wrap-any">{ban.sites.join(", ") || "-"}</dd></div>
          <div><dt>{t("guard.ban.since")}</dt><dd>{fmtTime(ban.at)}</dd></div>
          {ban.n > 0 && <div><dt>{t("guard.ban.signs")}</dt><dd>{t("guard.ban.n", { n: count(ban.n) })}</dd></div>}
          <div><dt>{t("pub.remaining")}</dt><dd>{timeLeft(ban.until)}{ban.again && ` (${t("guard.auto.again")})`}</dd></div>
        </dl>
        <section className="stack-tight">
          <h3 className="h3">{t("guard.sign.title")}</h3>
          <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
            {signs.length > 0 ? <SignList signs={signs} /> : <p className="small muted">{t("guard.sign.lost")}</p>}
          </State>
        </section>
        {WAYS.map((w) => (
          <div key={w.then} className="set-row part">
            <p className="small muted">{t(w.desc)}</p>
            <button type="button" className={w.cls} disabled={busy} onClick={() => void go(w.then, t(w.done, { ip: ban.ip }))}>{t(w.label)}</button>
          </div>
        ))}
      </div>
    </Modal>
  );
}
