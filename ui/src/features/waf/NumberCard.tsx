import { useState, type FormEvent } from "react";
import { SearchX } from "lucide-react";
import { errText, fmtTime, get } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, Chip, EmptyState, Field } from "../../ui";
import { agentName, country } from "../analytics/model";
import { ATTACK_PART } from "./attack";
import { listRule, ruleLabel } from "./model";

// Icon: SearchX = nothing found.

/** The number itself, also when it was pasted together with the words around it. The server explains what is wrong with anything else. */
const numberIn = (s: string): string => /(?:^|[^0-9a-z])([0-9a-f]{8})(?![0-9a-z])/.exec(s.toLowerCase())?.[1] ?? s.trim();

interface Row { t: number; site: string; ip: string; m: string; path: string; s: number; cc: string; agent: string; rule: string }

/** A visitor who is refused reads a number on the page. Here the owner finds what that request was. */
export function NumberCard() {
  const t = useT();
  const [id, setId] = useState("");
  const [busy, setBusy] = useState(false);
  const [bad, setBad] = useState("");
  const [got, setGot] = useState<{ id: string; row: Row | null; days: number } | null>(null);
  const find = async (e: FormEvent) => {
    e.preventDefault();
    const want = numberIn(id);
    setBusy(true);
    setBad("");
    setGot(null);
    try {
      setGot({ id: want, ...(await get<{ row: Row | null; days: number }>(`/api/waf/request?id=${encodeURIComponent(want)}`)) });
    } catch (x) {
      setBad(errText(x));
    } finally {
      setBusy(false);
    }
  };
  const r = got?.row;
  return (
    <Card title={t("waf.no.title")}>
      <div className="stack">
        <form data-read className="pub-time" onSubmit={(e) => void find(e)}>
          <Field label={t("waf.no.label")}>
            {(x) => <input id={x} className="mono" aria-describedby="waf-no-d" value={id} maxLength={200} autoComplete="off" autoCapitalize="none" spellCheck={false} placeholder="7f3a91c0" onChange={(e) => setId(e.target.value)} />}
          </Field>
          <button type="submit" className="btn" disabled={busy || id.trim().length < 8}>{busy ? t("common.processing") : t("waf.no.find")}</button>
        </form>
        <p id="waf-no-d" className="small muted">{t("waf.no.help")}</p>
        <div role="status">
          {got && !r && <EmptyState kind="search" compact icon={SearchX} title={t("waf.no.none", { id: got.id })} desc={t("waf.no.noneD", { n: got.days })} />}
          {r && (
            <dl className="kv">
              <div><dt>{t("waf.no.answer")}</dt><dd className="row"><Chip tone={r.rule === "check" ? "warn" : r.rule ? "bad" : r.s >= 400 ? "warn" : "ok"}>{r.s}</Chip>{r.rule === "check" && <span>{t("waf.no.held")} <a href={`#/website/${r.site}/publik/${ATTACK_PART}`}>{t("waf.no.openPublic")}</a></span>}{r.rule && r.rule !== "check" && <span>{t("waf.no.rule", { rule: ruleLabel(r.rule) })} <a href={listRule(r.rule) ? "#/waf/blokir" : "#/waf/situs"}>{t(listRule(r.rule) ? "waf.no.open" : "waf.no.openSites")}</a></span>}{!r.rule && r.s >= 400 && <span>{t("waf.no.notWaf")} <a href={`#/website/${r.site}/log`}>{t("waf.no.log")}</a></span>}</dd></div>
              <div><dt>{t("dev.sl.col.site")}</dt><dd><a href={`#/website/${r.site}`}>{r.site}</a></dd></div>
              <div><dt>{t("waf.no.page")}</dt><dd className="mono wrap-any">{r.m} {r.path}</dd></div>
              <div><dt>IP</dt><dd className="mono wrap-any">{r.ip}{r.cc && ` · ${country(r.cc)}`}</dd></div>
              <div><dt>Browser</dt><dd>{agentName(r.agent)}</dd></div>
              <div><dt>{t("waf.no.time")}</dt><dd>{fmtTime(r.t)}</dd></div>
            </dl>
          )}
        </div>
        {bad && <Alert tone="bad">{bad}</Alert>}
      </div>
    </Card>
  );
}
