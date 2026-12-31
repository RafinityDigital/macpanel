import { useState } from "react";
import { errText, get, post } from "../../api";
import { useT, type Key } from "../../i18n";
import { Alert, Card, Chip, EmptyState, State, useLoad } from "../../ui";
import { useExpire } from "../ui/useExpire";

/** One thing that was looked at before a site is opened; what could not be looked at is not in the list. `detail`: names of files, or the value that was found. */
interface Item { id: string; level: "bad" | "warn" | "ok"; detail?: string }
type Tab = "env" | "akses" | "deploy" | "config";
/** What is wrong, in words, and the way to put it right: another tab of the site, or a button that does it here. */
const KNOWN: Record<string, { title: Key; desc: Key; name: Key; tab?: Tab; fix?: "waf" | "auto" }> = {
  debug: { title: "guard.chk.debug", desc: "guard.chk.debugD", name: "guard.chk.debugN", tab: "env" },
  env_local: { title: "guard.chk.local", desc: "guard.chk.localD", name: "guard.chk.localN", tab: "env" },
  waf: { title: "guard.chk.waf", desc: "guard.chk.wafD", name: "guard.chk.wafN", fix: "waf" },
  auto: { title: "guard.chk.auto", desc: "guard.chk.autoD", name: "guard.chk.autoN", fix: "auto" },
  login: { title: "guard.chk.login", desc: "guard.chk.loginD", name: "guard.chk.loginN", tab: "akses" },
  files: { title: "guard.chk.files", desc: "guard.chk.filesD", name: "guard.chk.filesN" },
  hot: { title: "guard.chk.hot", desc: "guard.chk.hotD", name: "guard.chk.hotN", tab: "deploy" },
  unreadable: { title: "guard.chk.secret", desc: "guard.chk.secretD", name: "guard.chk.secretN", tab: "config" },
  isolate: { title: "guard.chk.iso", desc: "guard.chk.isoD", name: "guard.chk.isoN" },
  dbadmin: { title: "guard.chk.dba", desc: "guard.chk.dbaD", name: "guard.chk.dbaN", tab: "env" },
};
const OPEN: Record<Tab, Key> = { env: "guard.chk.openEnv", akses: "guard.chk.openAccess", deploy: "guard.chk.openDeploy", config: "guard.chk.openConf" };
const RANK = { bad: 0, warn: 1, ok: 2 };
/** Laravel keeps a copy of its settings. When that is what is wrong, .env is right already and only the copy has to be made again. */
const LARAVEL = "bootstrap/cache/config.php";
/** Nothing to add to the sentence for the others. */
const SHOWN: Record<string, (detail: string) => string> = { debug: (d) => d, env_local: (d) => `APP_ENV=${d}`, files: (d) => d, unreadable: (d) => d.split(", ").map((x) => `.${x}`).join(", "), dbadmin: (d) => d };
/** A site that has no isolation: `detail` says why. One without a program, and a test copy, do not need it, so there is nothing to look at. */
const NO_BOX = ["missing", "system", "apache", "foreign", "disk"];
const NO_NEED = ["static", "copy"];

/** What to look at before a site goes on the internet. It only advises: the button that opens the site works whatever is said here. */
export function PublicCheck({ name, tabs, again }: { name: string; /** the tabs that this site has */ tabs?: readonly string[]; /** changes when a setting was changed that the check looks at */ again: string }) {
  const t = useT();
  const q = useLoad(() => get<{ items: Item[] }>(`/api/sites/${name}/public/check`), [name, again]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useExpire(err, () => setErr(""));
  const fix = async (what: "waf" | "auto") => {
    setBusy(true);
    setErr("");
    try {
      await (what === "waf" ? post(`/api/sites/${name}/waf`, { mode: "block" }) : post("/api/waf/auto", { on: true }));
      await q.reload();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  };
  const items = (q.data?.items ?? []).filter((x) => !(x.id === "isolate" && NO_NEED.includes(x.detail ?? ""))).sort((a, b) => RANK[a.level] - RANK[b.level]);
  const open = items.filter((x) => x.level !== "ok");
  const good = items.filter((x) => x.level === "ok").map((x) => (x.id === "files" && x.detail ? t("guard.chk.filesPart") : Object.hasOwn(KNOWN, x.id) ? t(KNOWN[x.id].name) : x.id)).join(", ");
  return (
    <Card title={t("guard.chk.title")}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        {q.data && (open.length === 0 ? <EmptyState kind="ok" compact title={t("guard.chk.none.t")} desc={good && t("guard.chk.good", { names: good })} /> : (
          <>
            <ul className="list">
              {open.map((x) => {
                const k = Object.hasOwn(KNOWN, x.id) ? KNOWN[x.id] : null;
                const copy = x.detail === LARAVEL;
                const noBox = x.id === "isolate" && NO_BOX.includes(x.detail ?? "");
                const to = copy ? "deploy" : k?.tab;
                const tab = to && (!tabs || tabs.includes(to)) ? to : null;
                return (
                  <li key={x.id} className="list-row sp-row">
                    <span className="stack-tight">
                      <span className="row"><b>{k ? t(x.id === "waf" && x.detail === "off" ? "guard.chk.wafOff" : noBox ? "guard.chk.isoNo" : k.title) : x.id}</b><Chip tone={x.level === "bad" ? "bad" : "warn"}>{t(x.level === "bad" ? "guard.chk.bad" : "guard.chk.warn")}</Chip></span>
                      {k && <span className="small muted">{t(noBox ? `iso.why.${x.detail}` : k.desc)}{copy && ` ${t("guard.chk.laravel")}`}</span>}
                      {x.detail && Object.hasOwn(SHOWN, x.id) && <span className="small mono wrap-any">{copy ? x.detail : SHOWN[x.id](x.detail)}</span>}
                    </span>
                    {tab && <a className="btn btn-sm" href={`#/website/${name}/${tab}`}>{t(OPEN[tab])}</a>}
                    {k?.fix && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void fix(k.fix!)}>{t(k.fix === "waf" ? "guard.toBlock" : "guard.chk.turnOn")}</button>}
                  </li>
                );
              })}
            </ul>
            {good && <p className="small muted">{t("guard.chk.good", { names: good })}</p>}
          </>
        ))}
      </State>
      {err && <Alert>{err}</Alert>}
    </Card>
  );
}
