import { useEffect, useState } from "react";
import { ExternalLink } from "lucide-react";
import { errText, get, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, State, useLoad } from "../../ui";
import { CommandRow } from "../ui/CommandRow";
import { keyPage, type HostInfo, type KeyInfo } from "./source";

/** The public half of the deploy key, and where it goes. Used in Add site and on the Deploy tab. */
export function PublicKey({ value, host, path }: { value: string; host: string; path: string }) {
  const t = useT();
  const page = keyPage(host, path);
  const where = host === "github.com" ? "src.key.gh" : host === "gitlab.com" ? "src.key.gl" : "src.key.other";
  return (
    <div className="stack git-key">
      <CommandRow cmd={value} name={t("src.key.pub")} />
      <p className="small muted">{t(where)}</p>
      {page && (
        <div>
          <a className="btn" href={page} target="_blank" rel="noopener noreferrer"><ExternalLink size={16} aria-hidden="true" /> {t("src.key.open")}<span className="sr"> {t("dev.sd.newTab")}</span></a>
        </div>
      )}
    </div>
  );
}

/** Two things a private repository needs before the first connection: a key it accepts, and proof that the server is the right one. */
export function GitAccess({ host, path, site, onReady }: { host: string; path: string; site: string; onReady: (ready: boolean) => void }) {
  const t = useT();
  const key = useLoad(() => get<KeyInfo>(site ? `/api/deploy/key?site=${encodeURIComponent(site)}` : "/api/deploy/key"), [site]);
  const fp = useLoad(() => post<HostInfo>("/api/deploy/host/check", { host }), [host]);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const mine = fp.data?.host === host ? fp.data : null; // the answer for the previous host may still be on screen
  const ready = !!key.data?.exists && !!mine?.known;
  useEffect(() => {
    onReady(ready);
    return () => onReady(false);
  }, [ready]); // eslint-disable-line react-hooks/exhaustive-deps

  const act = async (what: string, fn: () => Promise<unknown>, reload: () => Promise<void>) => {
    setBusy(what);
    setErr("");
    try {
      await fn();
      await reload();
    } catch (x) {
      setErr(errText(x));
    } finally {
      setBusy("");
    }
  };
  const makeKey = (forSite: string) => act("key", () => post("/api/deploy/key", { site: forSite }), key.reload);

  return (
    <div className="stack git-access">
      <section className="stack">
        <h3 className="h3">{t("src.key.step")}</h3>
        <State loading={key.loading && !key.data} error={key.error} stale={!!key.data} onRetry={key.reload}>
          {key.data && !key.data.exists && (
            <>
              <p className="small muted">{t("src.key.why")}</p>
              <div><button type="button" className="btn" disabled={busy !== ""} onClick={() => void makeKey("")}>{t(busy === "key" ? "src.key.making" : "src.key.make")}</button></div>
            </>
          )}
          {key.data?.exists && (
            <>
              <PublicKey value={key.data.key} host={host} path={path} />
              {key.data.own ? (
                <p className="small muted">{t("src.key.own")}</p>
              ) : (
                site && (
                  <p className="small muted site-quick">
                    {t("src.key.inUse")} <button type="button" className="linklike" disabled={busy !== ""} onClick={() => void makeKey(site)}>{t("src.key.makeOwn")}</button>
                  </p>
                )
              )}
            </>
          )}
        </State>
      </section>
      <section className="stack">
        <h3 className="h3">{t("src.host.step", { host })}</h3>
        <State loading={fp.loading && !mine} error={fp.error} stale={!!mine} onRetry={fp.reload}>
          {mine?.known && <p className="small">{t("src.host.known")} <span className="mono wrap-any">{mine.fingerprint}</span></p>}
          {mine && !mine.known && (
            <>
              <p className="mono wrap-any">{mine.type} {mine.fingerprint}</p>
              {mine.official === false ? (
                <Alert>{t("src.host.bad", { host })}</Alert>
              ) : (
                <>
                  <p className="small muted">{t(mine.official ? "src.host.same" : "src.host.compare", { host })}</p>
                  <div><button type="button" className="btn" disabled={busy !== ""} onClick={() => void act("host", () => post("/api/deploy/host/accept", { host, fingerprint: mine.fingerprint }), fp.reload)}>{t(busy === "host" ? "ops.saving" : "src.host.accept")}</button></div>
                </>
              )}
            </>
          )}
        </State>
      </section>
      {err && <Alert>{err}</Alert>}
    </div>
  );
}
