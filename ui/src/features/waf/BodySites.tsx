import { Globe } from "lucide-react";
import { fmtTime, get } from "../../api";
import { useT, type Key } from "../../i18n";
import { Alert, Card, Chip, EmptyState, State, usePoll, type Tone } from "../../ui";
import { num } from "../analytics/model";
import { ListSearch, Pager, useListView } from "../list/ListTools";
import { BODY_PART } from "./BodyCard";
import { downText, summary, type BodyAll, type BodyRow } from "./body";
import type { Mode } from "./model";

// Icon: Globe = open to the internet.

const MODE: Record<Mode, { tone: Tone; text: Key }> = { log: { tone: "mute", text: "waf.mode.log" }, block: { tone: "ok", text: "waf.mode.block" }, off: { tone: "mute", text: "waf.mode.off" } };

/** The check of forms on every open site. The setting itself is with the public address of the site, next to what was found there. */
export function BodySites() {
  const t = useT();
  const q = usePoll(() => get<BodyAll>("/api/waf/body"), 30000);
  const d = q.data;
  const sites = (d?.sites ?? []).filter((s) => s.public);
  const lv = useListView<BodyRow>(sites, (s) => s.site, 10);
  const down = d && sites.some((s) => s.mode !== "off") ? downText(d, sites.some((s) => s.mode === "block") ? "body.down.blocks" : "body.down.log") : "";
  const c = d?.counts;
  return (
    <Card title={t("body.title")}>
      <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
        {d && c && (
          <div className="stack">
            <p className="small muted">{t("body.sites.help")}</p>
            {down && <Alert tone="warn">{down}{d.why === "missing" && <> <a href="#/pembaruan">{t("nav.updates")}</a></>}</Alert>}
            {sites.length === 0 ? <EmptyState kind="off" compact icon={Globe} title={t("body.sites.none.t")} desc={t("body.sites.none.d")} /> : (
              <>
                <ListSearch lv={lv} />
                <ul className="list">
                  {lv.view.rows.map((s) => (
                    <li key={s.site} className="list-row sp-row">
                      <span className="stack-tight">
                        <span className="row"><b className="wrap-any">{s.site}</b><Chip tone={MODE[s.mode].tone}>{t(MODE[s.mode].text)}</Chip></span>
                        <span className="small muted">{summary(s, d.read)}</span>
                      </span>
                      <a className="btn btn-sm" href={`#/website/${s.site}/publik/${BODY_PART}`}>{t("ov.svc.manage")}<span className="sr"> {s.site}</span></a>
                    </li>
                  ))}
                </ul>
                <Pager lv={lv} />
              </>
            )}
            {d.running && d.since > 0 && <p className="small muted">{t("body.counts", { time: fmtTime(d.since), a: num(c.checked), b: num(c.blocked), c: num(c.skipped.big + c.skipped.fields + c.skipped.busy + c.skipped.encoded + c.dropped) })}</p>}
          </div>
        )}
      </State>
    </Card>
  );
}
