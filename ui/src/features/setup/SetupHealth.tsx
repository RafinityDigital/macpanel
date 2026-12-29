import { useState } from "react";
import { ClipboardCheck, RefreshCw } from "lucide-react";
import { errText, get, getRole, post } from "../../api";
import { currentLang, useT } from "../../i18n";
import { fmtAgo } from "../../lib";
import { Alert, Card, Chip, PageHead, State } from "../../ui";
import { CommandRow } from "../ui/CommandRow";
import { HEALTH } from "./StartCard";
import { isEngine, pending, placeOf, steps, titleOf, useAfterInstall, useSetup, whyOf, type Check } from "./model";

// ClipboardCheck icon: the installation checklist. RefreshCw: check again.

/** Commands that ask for the Mac password. mkcert and `macpanel dns lock` call sudo themselves, so the word is not in the command. */
const ASKS_PASSWORD = /\bsudo\b|^mkcert -install$|^macpanel dns lock$/;

function Row({ c, admin }: { c: Check; admin: boolean }) {
  const t = useT();
  const at = placeOf(c);
  const failed = c.level === "must";
  return (
    <li className="setup-row">
      <div>
        <p className="setup-name">
          <strong>{titleOf(c)}</strong> <Chip tone={c.ok ? "ok" : c.level === "opt" ? "mute" : failed ? "bad" : "warn"}>{t(c.ok ? "setup.st.ok" : c.level === "opt" ? "setup.st.opt" : failed ? "setup.st.bad" : "setup.st.you")}</Chip>
        </p>
        {c.why && c.level !== "opt" && <p className="small muted">{whyOf(c)}</p>}
      </div>
      {!c.ok && admin && at && (
        <a className="btn" href={at.href}>
          {at.label}
          <span className="sr">: {titleOf(c)}</span>
        </a>
      )}
      {!c.ok && admin && !at && c.next && <CommandRow cmd={c.next} name={titleOf(c)} label={t(ASKS_PASSWORD.test(c.next) ? "setup.cmd.sudo" : "setup.cmd")} />}
    </li>
  );
}

/** #/pengaturan/pemasangan: every item of `macpanel setup check` with its reason and next step. */
export default function SetupHealth() {
  const t = useT();
  const q = useSetup();
  useAfterInstall(() => void q.reload());
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const admin = getRole() !== "viewer";
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setErr("");
    try {
      await fn();
      await q.reload();
    } catch (x) {
      setErr(errText(x));
    } finally {
      setBusy(false);
    }
  };
  const all = q.data?.checks ?? [];
  const left = pending(all);
  const broken = left.some((c) => c.level === "must");
  const noDb = left.some((c) => c.id === "database"); // choosing an engine is already a task above; do not list the three again as optional
  const groups = [
    { id: "left", rows: left },
    { id: "opt", rows: all.filter((c) => !c.ok && c.level === "opt" && !(noDb && isEngine(c.id))) },
    { id: "ok", rows: all.filter((c) => c.ok) },
  ].filter((g) => g.rows.length > 0);
  return (
    <>
      <PageHead
        title={t("setup.health.title")}
        desc={t("setup.health.desc")}
        action={
          <button data-read type="button" className="btn" disabled={busy} onClick={() => void act(() => get(`/api/setup/check?fresh=1&lang=${currentLang()}`))}>
            <RefreshCw size={18} aria-hidden="true" />
            {busy ? t("setup.checking") : t("setup.again")}
          </button>
        }
      />
      {err && <Alert>{err}</Alert>}
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        {q.data && (
          <>
            <Alert tone={broken ? "bad" : left.length ? "warn" : "ok"}>
              {t(broken ? "setup.sum.bad" : left.length ? "setup.sum.left" : "setup.sum.ok", { n: left.length })} {t("setup.checked", { ago: fmtAgo(q.data.now - q.data.checked) })}
            </Alert>
            {groups.map((g) => (
              <Card key={g.id} title={t(`setup.group.${g.id}`)}>
                {g.id === "opt" && <p className="small muted">{t("setup.group.optHint")}</p>}
                <ul className="setup-list">{g.rows.map((c) => <Row key={c.id} c={c} admin={admin} />)}</ul>
              </Card>
            ))}
            {q.data.hidden && steps(all).length > 0 && (
              <p className="small muted">
                {t("setup.card.hidden")}{" "}
                <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void act(() => post("/api/setup/card", { hidden: false }))}>{t("setup.card.show")}</button>
              </p>
            )}
          </>
        )}
      </State>
    </>
  );
}

/** Link card on the Settings page. */
export function SetupLink() {
  const t = useT();
  return (
    <Card title={t("setup.health.title")} icon={ClipboardCheck} action={<a className="btn" href={HEALTH}>{t("setup.link.open")}</a>}>
      <p className="small muted">{t("setup.health.desc")}</p>
    </Card>
  );
}
