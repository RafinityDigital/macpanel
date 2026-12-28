import { useMemo, useState } from "react";
import { fmtTime, type post } from "../../api";
import { useT, type Key } from "../../i18n";
import { Card, Chip, EmptyState, Field } from "../../ui";
import { count, countries, country } from "../analytics/model";
import { FilterTabs, ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { entries, looksLikeIP, type Entry, type Kind, type Waf } from "./model";

/** `gone`: the pressed button disappears with its row, so the focus moves to the result. */
export type Act = (path: Parameters<typeof post>[0], body: object, ok: string, gone?: boolean) => Promise<boolean>;

const KINDS: Record<Kind, { label: Key; hint: Key; bad: Key; example: string }> = {
  ip: { label: "waf.k.ip", hint: "waf.ips.hint", bad: "waf.ips.bad", example: "203.0.113.7" },
  ua: { label: "waf.k.ua", hint: "waf.k.uaHint", bad: "waf.k.uaBad", example: "AhrefsBot" },
  path: { label: "waf.k.path", hint: "waf.k.pathHint", bad: "waf.k.pathBad", example: "/admin" },
  country: { label: "waf.k.country", hint: "waf.k.countryHint", bad: "waf.k.countryHint", example: "" },
};
const ALL = Object.keys(KINDS) as Kind[];

/** What a request to the server looks like for one entry; addresses have a route of their own. The sites say which one of two rows for the same thing is meant. */
const send = (act: Act, e: Pick<Entry, "kind" | "act" | "value" | "sites"> & { note?: string }, remove: boolean, ok: string) =>
  e.kind === "ip"
    ? act("/api/waf/ip", { action: remove ? "remove" : e.act === "allow" ? "allow" : "block", ip: e.value, sites: e.sites, ...(remove ? {} : { note: e.note }) }, ok, remove)
    : act("/api/waf/rule", { action: remove ? "remove" : "add", kind: e.kind, value: e.value, sites: e.sites, ...(remove ? {} : { only: e.act === "only", note: e.note }) }, ok, remove);

export function BlocksCard({ d, busy, act }: { d: Waf; busy: boolean; act: Act }) {
  const t = useT();
  const rows = entries(d);
  const name = (e: Pick<Entry, "kind" | "value">) => (e.kind === "country" ? country(e.value) : e.value);
  const lv = useListView<Entry>(rows, (x) => `${x.value} ${name(x)} ${x.note} ${x.sites.join(" ")}`, 10, ALL.map((k) => ({ id: k, label: t(KINDS[k].label), test: (x) => x.kind === k })));
  const where = (e: Entry) => (e.sites.length ? t("waf.where.only", { names: e.sites.join(", ") }) : e.but.length ? t("waf.where.but", { names: e.but.join(", ") }) : t("an.allSites"));
  const which = (e: Entry) => (e.twin ? `${name(e)} (${where(e)})` : name(e));
  const met = (e: Entry) => {
    if (e.act !== "deny" || e.stopped === undefined) return "";
    if (e.stopped) return t("waf.ips.stopped", { n: count(e.stopped), time: fmtTime(e.last ?? 0) });
    return t(e.kind === "ip" && e.seen === false ? "waf.ips.never" : "waf.ips.quiet");
  };
  return (
    <Card title={t("waf.bl.title")}>
      <div className="stack">
        <p className="small muted">{t("waf.bl.help")}</p>
        <AddForm d={d} busy={busy} act={act} />
        {rows.length === 0 ? <EmptyState kind="start" compact title={t("waf.bl.empty")} /> : (
          <>
            <FilterTabs lv={lv} label={t("list.filter")} />
            <ListSearch lv={lv} />
            {lv.view.rows.length === 0 && <ListEmpty lv={lv} compact />}
          </>
        )}
        <ul className="list">
          {lv.view.rows.map((x) => (
            <li key={x.key} className="list-row waf-hit">
              <span className="stack-tight">
                <span className="row"><span className={x.kind === "country" ? "wrap-any" : "mono wrap-any"}>{name(x)}</span><Chip tone={x.act === "deny" ? "bad" : "ok"}>{t(x.act === "deny" ? "waf.ips.denied" : x.act === "only" ? "waf.act.only" : "waf.ips.allowed")}</Chip></span>
                <span className="small muted wrap-any">{[t(KINDS[x.kind].label), where(x), x.note, fmtTime(x.at)].filter(Boolean).join(" · ")}</span>
                {met(x) && <span className="small muted">{met(x)}</span>}
              </span>
              <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void send(act, x, true, t("waf.removed", { ip: which(x) }))}>{t("waf.ips.remove")}<span className="sr"> {which(x)}</span></button>
            </li>
          ))}
        </ul>
        <Pager lv={lv} />
      </div>
    </Card>
  );
}

function AddForm({ d, busy, act }: { d: Waf; busy: boolean; act: Act }) {
  const t = useT();
  const [kind, setKind] = useState<Kind>("ip");
  const [value, setValue] = useState("");
  const [how, setHow] = useState<Entry["act"]>("deny");
  const [some, setSome] = useState(false);
  const [sites, setSites] = useState<string[]>([]);
  const [memo, setMemo] = useState("");
  const all = useMemo(countries, [t]);
  const k = KINDS[kind];
  const wrong = value !== "" && ((kind === "ip" && !looksLikeIP(value)) || (kind === "path" && !/^\/[^?#]+$/.test(value.trim())) || (kind === "ua" && value.trim().length < 3));
  const pick = (x: Kind) => { setKind(x); setValue(""); setHow("deny"); };
  const label = kind === "country" ? country(value) : value.trim();
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        const ok = t(how === "allow" ? "waf.allowed" : how === "only" ? "waf.onlyDone" : "waf.blocked", { ip: label });
        void send(act, { kind, act: how, value: value.trim(), sites: some ? sites : [], note: memo.trim() }, false, ok).then((done) => { if (done) { setValue(""); setMemo(""); } });
      }}
    >
      <div className="grid2">
        <Field label={t("waf.k")}>{(id) => <select id={id} value={kind} onChange={(e) => pick(e.target.value as Kind)}>{ALL.map((x) => <option key={x} value={x}>{t(KINDS[x].label)}</option>)}</select>}</Field>
        <Field label={t(kind === "ip" ? "waf.ips.ip" : k.label)} hint={t(wrong ? k.bad : k.hint)}>
          {(id, dd) => kind === "country"
            ? <select id={id} aria-describedby={dd} value={value} onChange={(e) => setValue(e.target.value)}><option value="">{t("waf.k.choose")}</option>{all.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}</select>
            : <input id={id} className="mono" aria-describedby={dd} aria-invalid={wrong} value={value} maxLength={200} onChange={(e) => setValue(e.target.value)} placeholder={k.example} autoComplete="off" autoCapitalize="off" spellCheck={false} />}
        </Field>
        {(kind === "ip" || kind === "country") && (
          <Field label={t("waf.ips.act")} hint={how === "only" ? t("waf.act.onlyHint") : how === "allow" ? t("waf.act.allowHint") : undefined}>
            {(id, dd) => (
              <select id={id} aria-describedby={dd} value={how} onChange={(e) => setHow(e.target.value as Entry["act"])}>
                <option value="deny">{t("waf.block")}</option>
                {kind === "ip" ? <option value="allow">{t("waf.allow")}</option> : <option value="only">{t("waf.act.only")}</option>}
              </select>
            )}
          </Field>
        )}
        <Field label={t("waf.where")}>{(id) => <select id={id} value={some ? "some" : "all"} onChange={(e) => setSome(e.target.value === "some")}><option value="all">{t("an.allSites")}</option><option value="some">{t("waf.where.some")}</option></select>}</Field>
      </div>
      {some && (
        <fieldset className="waf-what waf-pick">
          <legend className="small muted">{t("waf.where.pick")}</legend>
          {d.sites.map((s) => <label key={s.name} className="check"><input type="checkbox" checked={sites.includes(s.name)} onChange={(e) => setSites(e.target.checked ? [...sites, s.name] : sites.filter((x) => x !== s.name))} /><span className="wrap-any">{s.name}</span></label>)}
        </fieldset>
      )}
      <Field label={t("waf.ips.note")}>{(id) => <input id={id} value={memo} maxLength={80} placeholder={t("waf.ips.noteEx")} onChange={(e) => setMemo(e.target.value)} />}</Field>
      <div className="row-end"><button className="btn btn-primary" disabled={busy || !value.trim() || wrong || (some && sites.length === 0)}>{t("waf.ips.add")}</button></div>
    </form>
  );
}
