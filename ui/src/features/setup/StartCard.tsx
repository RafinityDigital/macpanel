import { useState } from "react";
import { X } from "lucide-react";
import { errText, getRole, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, Chip } from "../../ui";
import { placeOf, steps, titleOf, useAfterInstall, useSetup, whyOf } from "./model";

/** How many steps the card lists; the rest is on the Installation health page. */
const SHOWN = 4;
export const HEALTH = "#/pengaturan/pemasangan";

/**
 * "Start here", below the state of the server on the Overview while something is still open. Closed once = closed for every account and device, because what is left belongs to this Mac.
 * Read-only accounts do not see it: there is nothing they can do there.
 */
export default function StartCard() {
  return getRole() === "viewer" ? null : <Steps />;
}

function Steps() {
  const t = useT();
  const q = useSetup(true);
  useAfterInstall(() => void q.reload());
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const left = steps(q.data?.checks ?? []);
  if (!q.data || q.data.hidden || left.length === 0) return null;

  const close = async () => {
    setBusy(true);
    setErr("");
    try {
      await post("/api/setup/card", { hidden: true });
      document.getElementById("main")?.focus({ preventScroll: true }); // the button goes away too; without this the focus falls back to <body>
      await q.reload();
    } catch (x) {
      setErr(errText(x));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card
      className="setup-card"
      title={t("setup.card.title")}
      action={
        <button type="button" className="btn btn-ghost btn-icon" aria-label={t("setup.card.close")} title={t("setup.card.close")} disabled={busy} onClick={() => void close()}>
          <X size={18} aria-hidden="true" />
        </button>
      }
    >
      <p className="small muted">{t("setup.card.desc", { n: left.length })}</p>
      {err && <Alert>{err}</Alert>}
      <ol className="setup-list">
        {left.slice(0, SHOWN).map((c, i) => {
          const at = placeOf(c) ?? { href: HEALTH, label: t("setup.go.how") };
          return (
            <li key={c.id} className="setup-row">
              <div>
                <p className="setup-name"><strong>{titleOf(c)}</strong>{c.level === "must" && <Chip tone="bad">{t("setup.st.bad")}</Chip>}</p>
                {c.why && <p className="small muted">{whyOf(c)}</p>}
              </div>
              <a className={`btn ${i === 0 ? "btn-primary" : ""}`} href={at.href}>
                {at.label}
                <span className="sr">: {titleOf(c)}</span>
              </a>
            </li>
          );
        })}
      </ol>
      <a className="setup-more small" href={HEALTH}>{left.length > SHOWN ? t("setup.card.more", { n: left.length - SHOWN }) : t("setup.card.all")}</a>
    </Card>
  );
}
