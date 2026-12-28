import { useState } from "react";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { errText, fmtTime, get, post } from "../api";
import { localeTag, useT } from "../i18n";
import { Alert, Card, Chip, EmptyState, Field, PageHead, State, usePoll } from "../ui";
import { FilterTabs, ListEmpty, ListSearch, Pager, useListView } from "../features/list/ListTools";
import { ActionNote } from "../features/ui/ActionNote";
import { Fold } from "../features/ui/Fold";
import { useNoteExpire } from "../features/ui/useExpire";
import { BlockDialog } from "../features/waf/BlockDialog";
import { PeriodPicker } from "../features/waf/PeriodPicker";
import { VisitorsCard } from "../features/waf/VisitorsCard";
import { listed, looksLikeIP, ruleLabel, total, type Count, type Hit, type Mode, type Period, type Waf, type WafIP, type WafSite } from "../features/waf/model";

type Note = { tone: "ok" | "bad"; text: string } | null;
type Act = (path: Parameters<typeof post>[0], body: object, ok: string) => Promise<boolean>;

export default function WafPage() {
  const t = useT();
  const [days, setDays] = useState<Period>(7);
  const q = usePoll(() => get<Waf>(`/api/waf?days=${days}`), 30000, [days]);
  const d = q.data;
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const [block, setBlock] = useState("");
  const act: Act = async (path, body, ok) => {
    setBusy(true);
    setNote(null);
    try {
      await post(path, body);
      await q.reload();
      setNote({ tone: "ok", text: ok });
      return true;
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
      return false;
    } finally {
      setBusy(false);
    }
  };
  const sum = total(d?.by_rule ?? []);
  const n = (x: number) => x.toLocaleString(localeTag());
  return (
    <>
      <PageHead title={t("nav.waf")} desc={t("waf.desc")} action={<PeriodPicker value={days} onChange={setDays} />} />
      <div className="stack-l">
        <ActionNote note={note} />
        <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
          {d && !d.on && (
            <Card title={t("waf.off.title")} icon={ShieldAlert}>
              <div className="stack">
                <p>{t("waf.off.body")}</p>
                <div className="row"><button type="button" className="btn btn-primary" disabled={busy} onClick={() => void act("/api/waf/install", {}, t("waf.installed"))}>{t("waf.install")}</button></div>
              </div>
            </Card>
          )}
          {d?.on && (
            <div className="stack-l">
              <Card title={t("waf.sum.title")} icon={ShieldCheck}>
                <div className="stack">
                  <dl className="kpis waf-sum">
                    <div><dt>{t("waf.sum.stopped")}</dt><dd>{n(sum.stopped)}</dd></div>
                    <div><dt>{t("waf.sum.seen")}</dt><dd>{n(sum.seen)}</dd></div>
                  </dl>
                  {sum.stopped + sum.seen === 0 ? (
                    <EmptyState kind="ok" compact title={t("waf.none.t")} desc={t("waf.none.d")} />
                  ) : (
                    <div className="grid2 waf-sum">
                      <Counts title={t("waf.byRule")} rows={d.by_rule} label={ruleLabel} />
                      <Counts title={t("waf.byIp")} rows={d.by_ip.slice(0, 8)} label={(x) => x || t("waf.others")} mono />
                    </div>
                  )}
                </div>
              </Card>
              {d.recent.length > 0 && <Hits rows={d.recent} ips={d.ips} busy={busy} onBlock={setBlock} />}
              {d.visitors && <VisitorsCard rows={d.visitors} busy={busy} onBlock={setBlock} />}
              <SitesCard d={d} busy={busy} act={act} />
              <IPsCard ips={d.ips} busy={busy} act={act} />
              <Fold title={t("waf.how.title")}>
                <div className="stack">
                  <p>{t("waf.how.1")}</p>
                  <p>{t("waf.how.2")}</p>
                  <p>{t("waf.how.3")}</p>
                </div>
              </Fold>
            </div>
          )}
        </State>
      </div>
      {block && <BlockDialog ip={block} onClose={() => setBlock("")} onBlock={(what) => act("/api/waf/ip", { action: "block", ip: what }, t("waf.blocked", { ip: what }))} />}
    </>
  );
}

function Counts({ title, rows, label, mono }: { title: string; rows: Count[]; label: (name: string) => string; mono?: boolean }) {
  return (
    <div>
      <h3 className="h3">{title}</h3>
      <ul className="list">
        {rows.map((r) => <li key={r.name} className="list-row hit-row"><span className={mono ? "mono" : undefined}>{label(r.name)}</span><span className="mono">{(r.stopped + r.seen).toLocaleString(localeTag())}</span></li>)}
      </ul>
    </div>
  );
}

function Hits({ rows, ips, busy, onBlock }: { rows: Hit[]; ips: WafIP[]; busy: boolean; onBlock: (ip: string) => void }) {
  const t = useT();
  const lv = useListView<Hit>(rows, (r) => `${r.ip} ${r.site} ${ruleLabel(r.rule)} ${r.path} ${r.ua}`, 10, [
    { id: "stopped", label: t("waf.sum.stopped"), test: (r) => r.verdict !== "log" },
    { id: "log", label: t("waf.sum.seen"), test: (r) => r.verdict === "log" },
  ]);
  return (
    <Card title={t("waf.hits.title")}>
      <div className="stack">
        <FilterTabs lv={lv} label={t("dev.runs.filter")} />
        <ListSearch lv={lv} label={t("waf.hits.search")} />
        {lv.view.rows.length === 0 && <ListEmpty lv={lv} compact />}
        <ul className="list">
          {lv.view.rows.map((r) => (
            <li key={`${r.site} ${r.ip} ${r.rule} ${r.verdict} ${r.last}`} className="list-row waf-hit">
              <span className="stack-tight">
                <span className="row"><b>{ruleLabel(r.rule)}</b><Chip tone={r.verdict === "log" ? "warn" : "ok"}>{t(r.verdict === "log" ? "waf.v.log" : "waf.v.stopped")}</Chip></span>
                <span className="mono small wrap-any">{r.path}</span>
                <span className="small muted wrap-any">{t("waf.hits.meta", { site: r.site, ip: r.ip || t("waf.others"), n: r.n, time: fmtTime(r.last) })}</span>
              </span>
              {r.ip && !listed(ips, r.ip) && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onBlock(r.ip)}>{t("waf.block")}<span className="sr"> {r.ip}</span></button>}
            </li>
          ))}
        </ul>
        <Pager lv={lv} />
      </div>
    </Card>
  );
}

function SitesCard({ d, busy, act }: { d: Waf; busy: boolean; act: Act }) {
  const t = useT();
  const lv = useListView<WafSite>(d.sites, (s) => s.name, 10);
  const late = d.sites.filter((s) => s.covered === false);
  const save = (s: WafSite, body: object) => void act(`/api/sites/${s.name}/waf`, body, t("waf.site.saved", { name: s.name }));
  return (
    <Card title={t("waf.sites.title")}>
      <div className="stack">
        <p className="small muted">{t("waf.sites.help")}</p>
        {late.length > 0 && (
          <Alert tone="warn">
            <span className="waf-late">
              <span>{t("waf.late", { names: late.map((s) => s.name).join(", ") })}</span>
              <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void act("/api/waf/install", {}, t("waf.lateDone"))}>{t("waf.lateFix")}</button>
            </span>
          </Alert>
        )}
        {d.sites.length === 0 && <EmptyState kind="start" compact title={t("waf.sites.none")} />}
        <ListSearch lv={lv} />
        <ul className="list">
          {lv.view.rows.map((s) => (
            <li key={s.name} className="list-row waf-site">
              <span className="row"><b className="wrap-any">{s.name}</b>{s.covered === false && <Chip tone="warn">{t("waf.uncovered")}</Chip>}</span>
              <span className="waf-set">
                <label><span className="small muted">{t("waf.mode")}</span>
                  <select value={s.mode} disabled={busy} onChange={(e) => save(s, { mode: e.target.value as Mode })}>
                    <option value="log">{t("waf.mode.log")}</option><option value="block">{t("waf.mode.block")}</option><option value="off">{t("waf.mode.off")}</option>
                  </select>
                </label>
                <label><span className="small muted">{t("waf.rate")}</span>
                  <select value={s.rate} disabled={busy || s.mode === "off"} onChange={(e) => save(s, { rate: Number(e.target.value) })}>
                    <option value={0}>{t("waf.rate.0")}</option>
                    {d.rates.map((r) => <option key={r} value={r}>{t("waf.rate.n", { n: r })}</option>)}
                  </select>
                </label>
                <label className="check"><input type="checkbox" checked={s.login} disabled={busy || s.mode === "off"} onChange={(e) => save(s, { login: e.target.checked })} /><span>{t("waf.login")}</span></label>
              </span>
            </li>
          ))}
        </ul>
        <Pager lv={lv} />
      </div>
    </Card>
  );
}

function IPsCard({ ips, busy, act }: { ips: WafIP[]; busy: boolean; act: Act }) {
  const t = useT();
  const [ip, setIp] = useState("");
  const [memo, setMemo] = useState("");
  const [how, setHow] = useState<"block" | "allow">("block");
  const wrong = ip !== "" && !looksLikeIP(ip);
  const lv = useListView<WafIP>(ips, (x) => `${x.ip} ${x.note}`, 10);
  return (
    <Card title={t("waf.ips.title")}>
      <div className="stack">
        <p className="small muted">{t("waf.ips.help")}</p>
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            void act("/api/waf/ip", { action: how, ip: ip.trim(), note: memo.trim() }, t(how === "block" ? "waf.blocked" : "waf.allowed", { ip: ip.trim() })).then((ok) => { if (ok) { setIp(""); setMemo(""); } });
          }}
        >
          <div className="grid2">
            <Field label={t("waf.ips.ip")} hint={t(wrong ? "waf.ips.bad" : "waf.ips.hint")}>
              {(id, dd) => <input id={id} className="mono" aria-describedby={dd} aria-invalid={wrong} value={ip} onChange={(e) => setIp(e.target.value)} placeholder="203.0.113.7" autoComplete="off" spellCheck={false} />}
            </Field>
            <Field label={t("waf.ips.act")}>
              {(id) => <select id={id} value={how} onChange={(e) => setHow(e.target.value as "block" | "allow")}><option value="block">{t("waf.block")}</option><option value="allow">{t("waf.allow")}</option></select>}
            </Field>
          </div>
          <Field label={t("waf.ips.note")}>{(id) => <input id={id} value={memo} maxLength={80} placeholder={t("waf.ips.noteEx")} onChange={(e) => setMemo(e.target.value)} />}</Field>
          <div className="row-end"><button className="btn btn-primary" disabled={busy || !ip || wrong}>{t("waf.ips.add")}</button></div>
        </form>
        {ips.length === 0 ? <EmptyState kind="start" compact title={t("waf.ips.none")} /> : <ListSearch lv={lv} />}
        <ul className="list">
          {lv.view.rows.map((x) => (
            <li key={x.ip} className="list-row">
              <span className="stack-tight">
                <span className="row"><span className="mono wrap-any">{x.ip}</span><Chip tone={x.act === "deny" ? "bad" : "ok"}>{t(x.act === "deny" ? "waf.ips.denied" : "waf.ips.allowed")}</Chip></span>
                <span className="small muted wrap-any">{x.note ? `${x.note} · ` : ""}{fmtTime(x.at)}</span>
                {x.act === "deny" && x.seen !== undefined && <span className="small muted">{x.stopped ? t("waf.ips.stopped", { n: x.stopped, time: fmtTime(x.last ?? 0) }) : t(x.seen ? "waf.ips.quiet" : "waf.ips.never")}</span>}
              </span>
              <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void act("/api/waf/ip", { action: "remove", ip: x.ip }, t("waf.removed", { ip: x.ip }))}>{t("waf.ips.remove")}<span className="sr"> {x.ip}</span></button>
            </li>
          ))}
        </ul>
        <Pager lv={lv} />
      </div>
    </Card>
  );
}
