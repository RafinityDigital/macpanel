import { useMemo, useState, type ReactNode } from "react";
import { Ban, Plus } from "lucide-react";
import { fmtTime, type post } from "../../api";
import { useT, type Key } from "../../i18n";
import { Alert, Card, Chip, EmptyState, Field, Form, FormEnd, Modal, Send, useReply } from "../../ui";
import { count, countries, country } from "../analytics/model";
import { FilterTabs, ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { entries, looksLikeIP, type Entry, type Kind, type Waf } from "./model";

/** `gone`: the pressed button disappears with its row, so the focus moves to the result. `onFail`: a dialog shows the error itself, because the page behind it cannot be read. */
export type Act = (path: Parameters<typeof post>[0], body: object, ok: string, gone?: boolean, onFail?: (e: unknown) => void) => Promise<boolean>;

const KINDS: Record<Kind, { label: Key; hint: Key; bad: Key; example: string }> = {
  ip: { label: "waf.k.ip", hint: "waf.ips.hint", bad: "waf.ips.bad", example: "203.0.113.7" },
  ua: { label: "waf.k.ua", hint: "waf.k.uaHint", bad: "waf.k.uaBad", example: "AhrefsBot" },
  path: { label: "waf.k.path", hint: "waf.k.pathHint", bad: "waf.k.pathBad", example: "/admin" },
  country: { label: "waf.k.country", hint: "waf.k.countryHint", bad: "waf.k.countryHint", example: "" },
};
const ALL = Object.keys(KINDS) as Kind[];

/** What a request to the server looks like for one entry; addresses have a route of their own. The sites say which one of two rows for the same thing is meant. */
const send = (act: Act, e: Pick<Entry, "kind" | "act" | "value" | "sites"> & { note?: string }, remove: boolean, ok: string, onFail?: (e: unknown) => void) =>
  e.kind === "ip"
    ? act("/api/waf/ip", { action: remove ? "remove" : e.act === "allow" ? "allow" : "block", ip: e.value, sites: e.sites, ...(remove ? {} : { note: e.note }) }, ok, remove, onFail)
    : act("/api/waf/rule", { action: remove ? "remove" : "add", kind: e.kind, value: e.value, sites: e.sites, ...(remove ? {} : { only: e.act === "only", note: e.note }) }, ok, remove, onFail);

export function BlocksCard({ d, busy, act }: { d: Waf; busy: boolean; act: Act }) {
  const t = useT();
  const rows = entries(d);
  const name = (e: Pick<Entry, "kind" | "value">) => (e.kind === "country" ? country(e.value) : e.value);
  const lv = useListView<Entry>(rows, (x) => `${x.value} ${name(x)} ${x.note} ${x.sites.join(" ")}`, 10, ALL.map((k) => ({ id: k, label: t(KINDS[k].label), test: (x) => x.kind === k })));
  const where = (e: Entry) => (e.sites.length ? t("waf.where.only", { names: e.sites.join(", ") }) : e.but.length ? t("waf.where.but", { names: e.but.join(", ") }) : t("an.allSites"));
  const which = (e: Entry) => (e.twin ? `${name(e)} (${where(e)})` : name(e));
  const met = (e: Entry): ReactNode => {
    if (e.act !== "deny" || e.stopped === undefined) return "-";
    if (e.stopped) return <>{t("waf.ips.stopped", { n: count(e.stopped) })}<span className="small muted block">{t("waf.ips.last", { time: fmtTime(e.last ?? 0) })}</span></>;
    return <span className="small muted">{t(e.kind === "ip" && e.seen === false ? "waf.ips.never" : "waf.ips.quiet")}</span>;
  };
  const [adding, setAdding] = useState(false);
  const add = { label: t("waf.bl.add"), icon: Plus, onClick: () => setAdding(true), disabled: busy };
  return (
    <Card title={t("waf.bl.title")} action={rows.length > 0 && <button type="button" className="btn btn-primary" disabled={busy} onClick={add.onClick}><Plus size={18} aria-hidden="true" />{add.label}</button>}>
      <div className="stack">
        <p className="small muted">{t("waf.bl.help")}</p>
        {rows.length === 0 ? <EmptyState kind="start" compact icon={Ban} title={t("waf.bl.empty")} action={add} /> : (
          <>
            <FilterTabs lv={lv} label={t("list.filter")} />
            <ListSearch lv={lv} />
            {lv.view.rows.length === 0 ? <ListEmpty lv={lv} compact /> : (
              <div className="tbl-wrap">
                <table className="tbl tbl-stack waf-tbl">
                  <caption className="sr">{t("waf.bl.title")}</caption>
                  <thead>
                    <tr>
                      <th scope="col">{t("waf.col.what")}</th>
                      <th scope="col">{t("waf.ips.act")}</th>
                      <th scope="col">{t("waf.where")}</th>
                      <th scope="col">{t("waf.col.met")}</th>
                      <th scope="col">{t("waf.col.added")}</th>
                      <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {lv.view.rows.map((x) => (
                      <tr key={x.key}>
                        <th scope="row">
                          <span className={x.kind === "country" ? "wrap-any" : "mono wrap-any"}>{name(x)}</span>
                          <span className="small muted block">{t(KINDS[x.kind].label)}</span>
                          {x.note && <span className="small muted block wrap-any">{x.note}</span>}
                        </th>
                        <td data-label={t("waf.ips.act")}><Chip tone={x.act === "deny" ? "bad" : "ok"}>{t(x.act === "deny" ? "waf.ips.denied" : x.act === "only" ? "waf.act.only" : "waf.ips.allowed")}</Chip></td>
                        <td data-label={t("waf.where")} className="wrap-any">{where(x)}</td>
                        <td data-label={t("waf.col.met")}>{met(x)}</td>
                        <td data-label={t("waf.col.added")}>{x.at ? fmtTime(x.at) : "-"}</td>
                        <td className="cell-end"><button type="button" className="btn btn-sm" disabled={busy} onClick={() => void send(act, x, true, t("waf.removed", { ip: which(x) }))}>{t("waf.ips.remove")}<span className="sr"> {which(x)}</span></button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <Pager lv={lv} />
          </>
        )}
      </div>
      {adding && <AddDialog d={d} act={act} onClose={() => setAdding(false)} />}
    </Card>
  );
}

/** The result shows on the page; a refused entry keeps the dialog open, so nothing has to be typed again. */
function AddDialog({ d, act, onClose }: { d: Waf; act: Act; onClose: () => void }) {
  const t = useT();
  const [kind, setKind] = useState<Kind>("ip");
  const [value, setValue] = useState("");
  const [how, setHow] = useState<Entry["act"]>("deny");
  const [some, setSome] = useState(false);
  const [sites, setSites] = useState<string[]>([]);
  const [memo, setMemo] = useState("");
  const all = useMemo(countries, [t]);
  const k = KINDS[kind];
  const wrong = value.trim() !== "" && ((kind === "ip" && !looksLikeIP(value)) || (kind === "path" && !/^\/[^?#]+$/.test(value.trim())) || (kind === "ua" && value.trim().length < 3));
  const pick = (x: Kind) => { setKind(x); setValue(""); setHow("deny"); };
  const label = kind === "country" ? country(value) : value.trim();
  const [busy, setBusy] = useState(false);
  const said = useReply<"value" | "note">({ value: ["ip_invalid", "own_address", "own_browser", "block_value", "block_ua", "block_path", "block_country"].map((k) => `err.traffic.${k}`), note: ["err.traffic.note_long"] });
  return (
    <Modal title={t("waf.bl.add")} onClose={onClose} wide>
      <Form
        className="stack"
        onSubmit={() => {
          setBusy(true);
          said.clear();
          const ok = t(how === "allow" ? "waf.allowed" : how === "only" ? "waf.onlyDone" : "waf.blocked", { ip: label });
          void send(act, { kind, act: how, value: value.trim(), sites: some ? sites : [], note: memo.trim() }, false, ok, said.fail).then((done) => (done ? onClose() : setBusy(false)));
        }}
      >
        {said.rest && <Alert>{said.rest}</Alert>}
        <div className="grid2">
          <Field label={t("waf.k")}>{(id) => <select id={id} value={kind} onChange={(e) => pick(e.target.value as Kind)}>{ALL.map((x) => <option key={x} value={x}>{t(KINDS[x].label)}</option>)}</select>}</Field>
          <Field label={t(kind === "ip" ? "waf.ips.ip" : k.label)} hint={t(k.hint)} need={!value.trim()} err={wrong ? t(k.bad) : ""} late={kind !== "path" || value.trim() === "/"} reply={said.at("value")}>
            {(id, dd, bad) => kind === "country"
              ? <select id={id} aria-describedby={dd} aria-invalid={bad} required value={value} onChange={(e) => setValue(e.target.value)}><option value="">{t("waf.k.choose")}</option>{all.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}</select>
              : <input id={id} data-autofocus className="mono" aria-describedby={dd} aria-invalid={bad} required value={value} maxLength={200} onChange={(e) => setValue(e.target.value)} placeholder={k.example} autoComplete="off" autoCapitalize="off" spellCheck={false} />}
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
        <Field label={t("waf.ips.note")} reply={said.at("note")}>{(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} value={memo} maxLength={80} placeholder={t("waf.ips.noteEx")} onChange={(e) => setMemo(e.target.value)} />}</Field>
        <FormEnd lacks={[some && sites.length === 0 && t("waf.lack.sites")]}>
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <Send busy={busy}>{busy ? t("common.processing") : t("waf.ips.add")}</Send>
        </FormEnd>
      </Form>
    </Modal>
  );
}
