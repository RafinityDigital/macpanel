import { useState } from "react";
import { errText, fmtTime, get, post } from "../../api";
import { useT, type Key } from "../../i18n";
import { Alert, Card, Chip, EmptyState, State, usePoll, type Tone } from "../../ui";
import { num } from "../analytics/model";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { ActionNote } from "../ui/ActionNote";
import { useNoteExpire } from "../ui/useExpire";
import { useLanding } from "../ui/useLanding";
import { AllowAsk, BlockAsk, OffAsk } from "./BodyDialogs";
import { allowedGroups, downText, fieldLabel, fieldToAllow, kindLabel, ready, type AllowedGroup, type BodyFound, type BodySite, type BodySkipped, type Ready } from "./body";
import type { Mode } from "./model";

/** The last part of the address that opens the Public tab at this card. */
export const BODY_PART = "formulir";
const ID = "isi-formulir";

const RESULT: Record<BodyFound["result"], { tone: Tone; text: Key }> = { would: { tone: "warn", text: "body.v.would" }, block: { tone: "ok", text: "waf.v.stopped" }, low: { tone: "mute", text: "body.v.low" } };
const READY: Partial<Record<Ready, { tone: Tone; text: Key }>> = { no: { tone: "warn", text: "body.ready.no" }, wait: { tone: "mute", text: "body.ready.wait" }, yes: { tone: "ok", text: "body.ready.yes" } };
const NOW: Record<Mode, Key> = { log: "body.now.log", block: "body.now.block", off: "body.now.off" };

/** Whether what visitors send in forms is checked on one site, what was found, and whether the site can start to refuse. */
export function BodyCard({ name, open }: { name: string; /** the site is on the internet now */ open: boolean }) {
  const t = useT();
  const q = usePoll(() => get<BodySite>(`/api/sites/${name}/waf/body`), 30000, [name, open]);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string; gone?: boolean } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const [asking, setAsking] = useState<"block" | "off" | null>(null);
  const [allowing, setAllowing] = useState<BodyFound | null>(null);
  const [linked] = useState(() => location.hash.endsWith(`/${BODY_PART}`));
  const d = q.data;
  useLanding(ID, linked && !!d);
  // One press can be several entries, one for each rule. When one of them fails, the list shows how far it came.
  const send = async (path: "" | "/allow" | "/revoke", bodies: object[], ok: string, gone?: boolean) => {
    setBusy(true);
    setNote(null);
    try {
      for (const b of bodies) await post(`/api/sites/${name}/waf/body${path}`, b);
      setNote({ tone: "ok", text: ok, gone });
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
    } finally {
      await q.reload();
      setBusy(false);
    }
  };
  const set = (mode: Mode) => {
    setAsking(null);
    void send("", [{ mode }], t(NOW[mode], { name }));
  };
  const allow = (x: BodyFound, whole: boolean) => {
    setAllowing(null);
    void send("/allow", whole ? [{ rule: 0, page: x.allow, field: "" }] : x.rules.map((rule) => ({ rule, page: x.allow, field: fieldToAllow(x.field) })), t("body.done.allow"), true);
  };
  const mode = d?.site.mode;
  const on = !!d && d.site.public && mode !== "off";
  const down = on ? downText(d, mode === "block" ? "body.down.block" : "body.down.log") : "";
  const works = on && d.why !== "missing"; // a program without this has never looked at anything
  const say = works && mode === "log" ? ready(d) : null;
  return (
    <div id={ID} className="swap-anchor">
      <Card
        title={t("body.title")}
        action={d && (
          <select aria-label={t("body.mode", { name })} aria-describedby="body-d" value={mode} disabled={busy} onChange={(e) => (e.target.value === "log" ? set("log") : setAsking(e.target.value as "block" | "off"))}>
            <option value="log">{t("waf.mode.log")}</option><option value="block">{t("waf.mode.block")}</option><option value="off">{t("waf.mode.off")}</option>
          </select>
        )}
      >
        <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
          {d && (
            <>
              <p id="body-d" className="small muted">{t(d.site.public ? `body.${mode}` : `body.shut.${mode}`)}</p>
              {down && <Alert tone="warn">{down}{d.why === "missing" && <> <a href="#/pembaruan">{t("nav.updates")}</a></>}</Alert>}
              <ActionNote note={note} focus={!!note?.gone} />
              {say && (
                <div className="row sp-row part">
                  <div className="stack-tight">
                    <h3 className="h3 row">{t("body.ready")}{READY[say.state] && <Chip tone={READY[say.state]!.tone}>{t(READY[say.state]!.text)}</Chip>}</h3>
                    <p className="small muted">{say.text}</p>
                  </div>
                  <button type="button" className="btn" disabled={busy} onClick={() => setAsking("block")}>{t("guard.toBlock")}</button>
                </div>
              )}
              {works && d.found && <Found found={d.found} more={d.more} busy={busy} onAllow={setAllowing} />}
              {on && d.site.allow.length > 0 && <Allowed list={allowedGroups(d.site.allow)} busy={busy} onRevoke={(g) => void send("/revoke", g.rules.map((rule) => ({ rule, page: g.page, field: g.field })), t("body.done.revoke"), true)} />}
              {works && <Skipped n={d.skipped} kb={Math.round(d.limit / 1024)} />}
            </>
          )}
        </State>
        {asking === "block" && d && <BlockAsk d={d} onGo={() => set("block")} onClose={() => setAsking(null)} />}
        {asking === "off" && <OffAsk name={name} onGo={() => set("off")} onClose={() => setAsking(null)} />}
        {allowing && <AllowAsk name={name} x={allowing} onGo={(whole) => allow(allowing, whole)} onClose={() => setAllowing(null)} />}
      </Card>
    </div>
  );
}

function Found({ found, more, busy, onAllow }: { found: BodyFound[]; more: boolean; busy: boolean; onAllow: (x: BodyFound) => void }) {
  const t = useT();
  const lv = useListView<BodyFound>(found, (x) => `${x.page} ${x.field} ${kindLabel(x.kind)} ${x.usual ? t("body.usual") : ""} ${x.rules.join(" ")}`, 10);
  return (
    <div className="stack part">
      <h3 className="h3">{t("body.found")}</h3>
      <p className="small muted">{t("body.found.help")}</p>
      {found.length === 0 ? <EmptyState kind="ok" compact title={t("body.found.zero")} /> : (
        <>
          <ListSearch lv={lv} label={t("body.found.search")} />
          {lv.view.rows.length === 0 ? <ListEmpty lv={lv} compact /> : (
            <div className="tbl-wrap">
              <table className="tbl tbl-stack waf-tbl">
                <caption className="sr">{t("body.found")}</caption>
                <thead>
                  <tr>
                    <th scope="col">{t("body.col.what")}</th>
                    <th scope="col">{t("body.col.field")}</th>
                    <th scope="col">{t("waf.col.result")}</th>
                    <th scope="col" className="num">{t("waf.col.times")}</th>
                    <th scope="col">{t("waf.col.last")}</th>
                    <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
                  </tr>
                </thead>
                <tbody>
                  {lv.view.rows.map((x) => (
                    <tr key={`${x.page} ${x.field} ${x.kind}`}>
                      <th scope="row">{kindLabel(x.kind)}<span className="mono small muted block wrap-any">{x.page}</span>{x.usual && <Chip tone="mute">{t("body.usual")}</Chip>}</th>
                      <td data-label={t("body.col.field")} className={x.field && x.field !== "?" ? "mono wrap-any" : ""}>{fieldLabel(x.field)}</td>
                      <td data-label={t("waf.col.result")}><Chip tone={RESULT[x.result].tone}>{t(RESULT[x.result].text)}</Chip></td>
                      <td data-label={t("waf.col.times")} className="num">{num(x.n)}</td>
                      <td data-label={t("waf.col.last")}>{fmtTime(x.last)}</td>
                      <td className="cell-end">{x.allow && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onAllow(x)}>{t("iso.allow")}<span className="sr"> {kindLabel(x.kind)}, {x.page}</span></button>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <Pager lv={lv} />
          {found.some((x) => `${x.page}${x.field}`.includes("*")) && <p className="small muted">{t("body.found.star")}</p>}
          {found.some((x) => x.usual) && <p className="small muted">{t("body.found.usual")}</p>}
          {found.some((x) => x.result === "low") && <p className="small muted">{t("body.found.low")}</p>}
        </>
      )}
      {more && <p className="small muted">{t("body.found.more")}</p>}
    </div>
  );
}

function Allowed({ list, busy, onRevoke }: { list: AllowedGroup[]; busy: boolean; onRevoke: (g: AllowedGroup) => void }) {
  const t = useT();
  return (
    <div className="stack part">
      <h3 className="h3">{t("body.ok")}</h3>
      <ul className="list">
        {list.map((g) => (
          <li key={g.key} className="list-row sp-row">
            <span className="stack-tight">
              <b className="small">{g.kind ? kindLabel(g.kind) : t("body.ok.whole")}</b>
              <span className="small mono wrap-any">{g.page}{g.field && ` · ${g.field}`}</span>
            </span>
            <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onRevoke(g)}>{t("body.ok.revoke")}<span className="sr"> {g.page} {g.field}</span></button>
          </li>
        ))}
      </ul>
    </div>
  );
}

const REASONS = ["big", "fields", "busy", "encoded"] as const;

function Skipped({ n, kb }: { n: BodySkipped; kb: number }) {
  const t = useT();
  const rows = REASONS.filter((k) => n[k] > 0);
  if (rows.length === 0) return null;
  return (
    <div className="stack part">
      <h3 className="h3">{t("body.skip")}</h3>
      <p className="small muted">{t("body.skip.help")}</p>
      <dl className="kv pub-kv">
        {rows.map((k) => <div key={k}><dt>{t(`body.skip.${k}`, { kb })}</dt><dd>{num(n[k])}</dd></div>)}
      </dl>
    </div>
  );
}
