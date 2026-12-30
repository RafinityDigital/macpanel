import { useState } from "react";
import { ChevronDown, Database, Eraser, KeyRound, Power, Timer } from "lucide-react";
import { errText, fmtTime, get, post } from "../../api";
import type { ServiceInfo } from "../../data";
import { useT } from "../../i18n";
import { trackJob, useEnded } from "../../jobs";
import { fmtBytes } from "../../lib";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, State, TabPanel, Tabs, useLoad, type EmptyProps } from "../../ui";
import { num } from "../analytics/model";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { jobFail } from "../manage/text";
import { getRole } from "../../role";
import { useNoteExpire } from "../ui/useExpire";
import { ENGINES, SVC_OF, engineOff, usableEngine, type Engine } from "./engines";
import { SavedPassword } from "./SavedPassword";
import { SLOW_ID, seconds, shorten, TEXT_SHORT, took, type SlowAction, type SlowList, type SlowQuery } from "./slow";

// Icons: Timer = slow queries, Power = the recording on or off, Eraser = empty the list, KeyRound = no access.

const NAME: Record<Engine, string> = { mariadb: "MariaDB", mysql: "MySQL", pgsql: "PostgreSQL" };

/** Which queries take the most time, per engine. For admins only, like the log of an app. onLogin: the panel can sign in to an engine again. */
export function SlowQueries({ svcs, onLogin }: { svcs: ServiceInfo[] | undefined; onLogin?: () => void }) {
  const t = useT();
  const [picked, setPicked] = useState<Engine | "">("");
  const present = ENGINES.filter((en) => engineOff(svcs, en) !== "not_installed");
  if (!svcs || present.length === 0) return null;
  const eng = picked && present.includes(picked) ? picked : usableEngine(svcs, present);
  const list = <Queries key={eng} engine={eng} onLogin={onLogin} />;
  const tab = (en: Engine) => `slow-${en}`; // the settings of the servers have tabs on this page too
  return (
    <Card title={<span id={SLOW_ID} className="swap-anchor">{t("db.slow.title")}</span>}>
      {present.length === 1 ? list : (
        <>
          <Tabs tabs={present.map((en) => ({ id: tab(en), label: NAME[en] }))} value={tab(eng)} onChange={(id) => setPicked(present.find((en) => tab(en) === id)!)} label={t("db.cfg.servers")} />
          <TabPanel id={tab(eng)}>{list}</TabPanel>
        </>
      )}
    </Card>
  );
}

function Queries({ engine, onLogin }: { engine: Engine; onLogin?: () => void }) {
  const t = useT();
  const saved = useEnded("dbcfg_set"); // the limit is in the settings on this page
  const q = useLoad(() => get<SlowList>(`/api/db/${engine}/slow`), [saved]);
  const [asking, setAsking] = useState<SlowAction | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const d = q.data;
  const name = NAME[engine];

  const run = async (action: SlowAction) => {
    setNote(null);
    setBusy(true);
    try {
      const r = await post<{ job: number }>(`/api/db/${engine}/slow`, { action, confirm: engine });
      trackJob(r.job, t(`job.db_slow.${action}`, { detail: name }), (j) => {
        setBusy(false);
        setNote(j.status === "ok" ? { tone: "ok", text: t(`db.slow.done.${action}`, { engine: name }) } : { tone: "bad", text: jobFail(j.output, t("db.slow.fail")) });
        void q.reload();
      });
    } catch (x) {
      setBusy(false);
      throw x;
    }
  };
  // Without a restart nothing is interrupted, so the button is enough. With one, and for emptying, the dialog says first what happens.
  const start = (action: "on" | "off") => (d?.restart ? setAsking(action) : void run(action).catch((x) => setNote({ tone: "bad", text: errText(x) })));

  const grant = { label: t("db.slow.grant"), icon: KeyRound, disabled: busy, onClick: () => setAsking("grant") };
  const signedIn = () => {
    setNote({ tone: "ok", text: t("db.login.ok", { engine: name }) });
    void q.reload();
    onLogin?.();
  };
  const turnOn = { label: t("db.slow.on"), icon: Power, disabled: busy, onClick: () => start("on") };
  return (
    <div className="stack">
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
      <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
        {d && d.items.length === 0 && <EmptyState compact {...emptyOf(d, name, t)} action={d.can_on ? turnOn : d.why === "rights" && engine === "pgsql" ? grant : emptyOf(d, name, t).action} />}
        {d?.why === "login" && getRole() === "admin" && <SavedPassword engine={engine} onSaved={signedIn} />}
        {d && d.items.length > 0 && <QueryTable d={d} />}
        {d?.state === "on" && engine === "mysql" && <p className="small muted">{t("db.slow.builtin")}</p>}
        {d && (d.can_off || d.can_clear || (d.can_on && d.items.length > 0)) && (
          <div className="row-end">
            {d.can_clear && (
              <button type="button" className="btn" disabled={busy} onClick={() => setAsking("clear")}>
                <Eraser size={18} aria-hidden="true" /> {t("db.slow.clear")}
              </button>
            )}
            {d.can_off && (
              <button type="button" className="btn" disabled={busy} onClick={() => start("off")}>
                <Power size={18} aria-hidden="true" /> {t("db.slow.off")}
              </button>
            )}
            {d.can_on && d.items.length > 0 && (
              <button type="button" className="btn btn-primary" disabled={busy} onClick={turnOn.onClick}>
                <Power size={18} aria-hidden="true" /> {t("db.slow.on")}
              </button>
            )}
          </div>
        )}
      </State>
      {asking && d && (
        <ConfirmDialog
          title={t(`db.slow.ask.${asking}`, { engine: name })}
          word={engine}
          verb={t(`db.slow.${asking}`)}
          body={asking === "clear" ? <p>{t("db.slow.clearBody", { engine: name })}</p> : asking === "grant" ? <p>{t("db.slow.grantBody", { engine: name })}</p> : <RestartNote d={d} name={name} off={asking === "off"} />}
          onConfirm={() => run(asking)}
          onClose={() => setAsking(null)}
        />
      )}
    </div>
  );
}

function RestartNote({ d, name, off }: { d: SlowList; name: string; off: boolean }) {
  const t = useT();
  return (
    <div className="stack">
      <p>{t("db.slow.restart", { engine: name })}</p>
      {d.sites.length > 0 ? (
        <>
          <p>{t("db.slow.sites")}</p>
          <ul className="list">{d.sites.map((s) => <li key={s} className="list-row"><span className="mono">{s}</span></li>)}</ul>
        </>
      ) : <p>{t("db.slow.noSites")}</p>}
      <p className="small muted">{t("db.slow.others", { engine: name })}{off && ` ${t("db.slow.offNote")}`}</p>
    </div>
  );
}

/** Why there is no list, and what to do about it. */
function emptyOf(d: SlowList, name: string, t: ReturnType<typeof useT>): EmptyProps {
  const v = { engine: name, s: seconds(d.threshold, 3) };
  const apps = { label: t("manage.db.openApps"), href: `#/aplikasi/${SVC_OF[d.engine]}` };
  if (d.state === "down") return { kind: "off", icon: Database, title: t("manage.db.down.t", v), desc: t("db.slow.down"), action: apps };
  if (d.state === "missing") return { kind: "off", icon: Database, title: t("manage.db.missing.t", v), desc: t("db.slow.missing", v), action: apps };
  if (d.state === "unsupported") return { kind: "off", icon: Timer, title: t("db.slow.old.t", v), desc: t("db.slow.old.d") };
  if (d.state === "denied") {
    if (d.why === "file") return { kind: "off", icon: KeyRound, title: t("db.slow.file.t", v), desc: t("db.slow.file.d", v) };
    if (d.why === "rights") return { kind: "off", icon: KeyRound, title: t("db.slow.rights.t", v), desc: t(d.engine === "pgsql" ? "db.slow.rights.pg" : "db.slow.rights.my", v) };
    if (d.why === "none") return { kind: "off", icon: KeyRound, title: t("db.slow.nopw.t", v), desc: t("db.slow.nopw.d", v) };
    return { kind: "off", icon: KeyRound, title: t("db.slow.login.t", v), desc: t(getRole() === "admin" ? "db.slow.login.d" : "db.slow.login.ro", v) };
  }
  if (d.state === "off" && !d.can_on) return { kind: "off", icon: Timer, title: t("db.slow.own.t", v), desc: t("db.slow.own.d", v) };
  if (d.state === "off") return { kind: "start", icon: Timer, title: t("db.slow.off.t", v), desc: t(d.engine === "mariadb" ? "db.slow.off.log" : d.restart ? "db.slow.off.restart" : "db.slow.off.ready", v) };
  return { kind: "ok", title: t("db.slow.none.t"), desc: t("db.slow.none.d", v) };
}

function QueryTable({ d }: { d: SlowList }) {
  const t = useT();
  const lv = useListView<SlowQuery>(d.items, (r) => `${r.db} ${r.text}`, 5);
  const [open, setOpen] = useState("");
  const hint = d.items.find((r) => r.hint)?.hint; // the same for the whole engine, so it is explained once
  const blocks = d.engine === "pgsql"; // PostgreSQL counts what it reads in blocks, and does not keep when a query last ran
  return (
    <>
      <p className="small muted">
        {t(`db.slow.what.${d.counts}`, { s: seconds(d.threshold, 3) })} {d.since ? t("db.slow.since", { time: fmtTime(d.since) }) : t("db.slow.order")} {t("db.slow.masked")}
      </p>
      {hint && <p className="small muted"><Chip tone="warn">{t("db.slow.hint")}</Chip> {t(`db.slow.hint.${hint}`)}</p>}
      {d.state === "off" && <Alert tone="warn">{t("db.slow.stopped")}</Alert>}
      <ListSearch lv={lv} label={t("db.slow.search")} />
      {lv.view.rows.length === 0 ? <ListEmpty lv={lv} compact /> : (
        <div className="tbl-wrap">
          <table className="tbl tbl-stack slow-tbl">
            <caption className="sr">{t("db.slow.title")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("db.slow.col.query")}</th>
                <th scope="col" className="num">{t("db.slow.col.total")}</th>
                <th scope="col" className="num">{t("db.slow.col.count")}</th>
                <th scope="col" className="num">{t("db.slow.col.avg")}</th>
                <th scope="col" className="num">{t("db.slow.col.max")}</th>
                <th scope="col" className="num">{t(blocks ? "db.slow.col.data" : "db.slow.col.rows")}</th>
                {!blocks && <th scope="col" className="col-low">{t("db.slow.col.last")}</th>}
              </tr>
            </thead>
            <tbody>
              {lv.view.rows.map((r) => {
                const key = `${r.db} ${r.text}`;
                const whole = open === key || r.text.length <= TEXT_SHORT;
                return (
                  <tr key={key}>
                    <th scope="row" className="slow-q">
                      <span className="row"><span className="small muted">{t("db.slow.in", { db: r.db })}</span>{r.hint && <Chip tone="warn">{t("db.slow.hint")}</Chip>}</span>
                      {r.hidden ? <span className="muted">{t("db.slow.hidden")}</span> : <code className="mono wrap-any">{whole ? r.text : shorten(r.text)}</code>}
                      {r.text.length > TEXT_SHORT && (
                        <button data-read type="button" className="btn btn-sm px-toggle" aria-expanded={whole} onClick={() => setOpen(whole ? "" : key)}>{t(whole ? "db.slow.less" : "db.slow.whole")}<ChevronDown size={16} aria-hidden="true" /></button>
                      )}
                    </th>
                    <td className="num" data-label={t("db.slow.col.total")}><strong>{took(r.total_ms)}</strong></td>
                    <td className="num" data-label={t("db.slow.col.count")}>{num(r.count)}×</td>
                    <td className="num" data-label={t("db.slow.col.avg")}>{took(r.avg_ms)}</td>
                    <td className="num" data-label={t("db.slow.col.max")}>{took(r.max_ms)}</td>
                    <td className="num" data-label={t(blocks ? "db.slow.col.data" : "db.slow.col.rows")}>{blocks ? fmtBytes(r.bytes_read) : r.rows_read === null ? "-" : num(r.rows_read)}</td>
                    {!blocks && <td className="col-low" data-label={t("db.slow.col.last")}>{r.last ? fmtTime(r.last) : "-"}</td>}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <Pager lv={lv} />
      {(d.more > 0 || d.cut) && <p className="small muted">{d.more > 0 && t("db.slow.more", { n: d.more })} {d.cut && t("db.slow.cut")}</p>}
    </>
  );
}
