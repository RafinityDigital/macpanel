import { useEffect, useState } from "react";
import { ExternalLink, TriangleAlert } from "lucide-react";
import { fmtTime, get } from "../../api";
import { useLang, useT } from "../../i18n";
import { Card, Chip, State, useLoad } from "../../ui";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { Fold } from "../ui/Fold";
import { safeHref } from "./model";
import { ReleaseNotes } from "./ReleaseNotes";
import { SelfCard, SelfDialog, useSelfUpdate } from "./SelfUpdate";
import { markSeen } from "./self";
import { releaseDay, searchText, type Attempt, type Entry, type Versions } from "./versions";

// Icons: TriangleAlert = an update that did not work out, ExternalLink = opens in a new tab.

/** The version that runs now, what a newer one brings, and every version with when it was installed on this Mac. */
export default function VersionsTab() {
  const t = useT();
  const lang = useLang();
  const { data, error, loading, reload } = useLoad(() => get<Versions>(`/api/updates/versions?lang=${lang}`), [lang]);
  const self = useSelfUpdate(reload);
  const [ask, setAsk] = useState(false);
  const run = self.data?.run;
  useEffect(() => {
    if (run?.state === "ok" && !run.error) markSeen(run); // whoever is here has found what is new
  }, [run]);
  const busy = run?.state === "running";
  const news = data?.status === "new";
  const href = safeHref(data?.url ?? "");
  return (
    <>
      {run?.state !== "ok" && <SelfCard data={self.data} offline={self.offline} />}
      <State loading={loading && !data} error={error} stale={!!data} onRetry={reload}>
        {data && (
          <>
            <Card title={t("ops.up.tab.macpanel")}>
              <div className="stack">
                <dl className="kv">
                  <div>
                    <dt>{t("ops.ver.now")}</dt>
                    <dd className="row">
                      <span className="mono">{data.version}</span>
                      {data.status === "latest" && <Chip tone="ok">{t("ops.ver.latest")}</Chip>}
                    </dd>
                  </div>
                  <div><dt>{t("ops.ver.since")}</dt><dd>{data.since ? fmtTime(data.since) : t("ops.ver.sinceUnknown")}</dd></div>
                  {data.checked > 0 && <div><dt>{t("ops.ver.checked")}</dt><dd>{fmtTime(data.checked)}</dd></div>}
                </dl>
                {data.status === "unknown" && <p className="small">{t("ops.ver.unknown")} <a className="row-link" href="#/pembaruan">{t("ops.ver.check")}</a></p>}
                {data.status === "nogit" && <p className="small">{t("ops.ver.nogit")}</p>}
                {news && !busy && (
                  <div className="self-offer">
                    <strong>{t("ops.self.available", { to: data.latest })}</strong>
                    <button className="btn btn-primary" onClick={() => setAsk(true)}>{t("ops.self.btn")}</button>
                  </div>
                )}
              </div>
            </Card>
            {news && (
              <Card title={t("ops.ver.news")}>
                <div className="stack">
                  {data.news.map((r) => <ReleaseNotes key={r.version} r={r} lang={lang} titled />)}
                  {data.news.length === 0 && <p className="small">{t("ops.ver.newsUnread", { to: data.latest })}</p>}
                  {href && <p><a className="row-link" href={href} target="_blank" rel="noopener noreferrer">{t("ops.self.github")} <ExternalLink size={14} aria-hidden="true" /></a></p>}
                </div>
              </Card>
            )}
            <History data={data} lang={lang} />
          </>
        )}
      </State>
      {ask && data && <SelfDialog u={{ from: data.version, to: data.latest, target: "panel", homepage: data.url }} onClose={() => setAsk(false)} onStarted={self.reload} />}
    </>
  );
}

function History({ data, lang }: { data: Versions; lang: string }) {
  const t = useT();
  const lv = useListView(data.history, searchText);
  return (
    <Card title={t("ops.ver.history")}>
      <div className="stack">
        <p className="small muted">{data.first ? t("ops.ver.first", { time: fmtTime(data.first) }) : t("ops.ver.firstSoon")}</p>
        <ListSearch lv={lv} label={t("ops.ver.search")} hint={t("ops.ver.searchHint")} />
        {lv.filteredCount === 0 ? <ListEmpty lv={lv} compact /> : <div className="rel-history">{lv.view.rows.map((e) => <Version key={e.version} e={e} lang={lang} open={e === data.history[0]} />)}</div>}
        <Pager lv={lv} />
      </div>
    </Card>
  );
}

function Version({ e, lang, open }: { e: Entry; lang: string; open: boolean }) {
  const t = useT();
  const last = e.installs[0];
  const ran = last ? (last.at ? t("ops.ver.installed", { time: fmtTime(last.at) }) : t("ops.ver.ranOnce")) : e.state === "skipped" ? t("ops.ver.skipped") : "";
  const exact = e.installs.length > 1 || (last && last.version !== `v${e.version}` && last.version !== e.version);
  return (
    <>
      {e.attempts.map((a) => <Failed key={a.at + a.to} a={a} />)}
      <Fold title={e.version} meta={[releaseDay(e), e.state === "now" ? t("ops.ver.now") : "", ran].filter(Boolean).join(" · ")} className="rel-fold" open={open || undefined}>
        {exact && (
          <ul className="small rel-runs">
            {e.installs.map((i, n) => (
              <li key={n}><span className="mono">{i.version}</span> {i.at ? t("ops.ver.installed", { time: fmtTime(i.at) }) : t("ops.ver.ranOnce")}</li>
            ))}
          </ul>
        )}
        <ReleaseNotes r={e} lang={lang} />
      </Fold>
    </>
  );
}

function Failed({ a }: { a: Attempt }) {
  const t = useT();
  // "The log shows the cause" is of no use here: each update starts a new log.
  const why = a.error && !["unknown", "checks"].includes(a.error) && a.result !== "cut" ? ` ${t(`ops.self.e.${a.error}`)}` : "";
  return (
    <p className="small rel-failed">
      <TriangleAlert size={16} aria-hidden="true" />
      <span>{t(`ops.ver.try.${a.result}`, { to: a.to })}{why}{a.at > 0 && <span className="muted"> {fmtTime(a.at)}</span>}</span>
    </p>
  );
}
