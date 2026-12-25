import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Gauge, Pencil, Plus, RefreshCw } from "lucide-react";
import { errText, fmtTime, get, post } from "../../api";
import { useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { useRefreshable } from "../../refresh";
import { Alert, Chip, sentence } from "../../ui";
import { FilterTabs, ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { AddServer, EditServer } from "./ServerDialogs";
import { Fact } from "./SourceFacts";
import type { EgressSource } from "./egressModel";
import { hasPick, moving } from "./moving";
import { bySpeed, LONG_LIST, typeLabel, type ProxyServer, type ServerList } from "./serverModel";

// Icons: Gauge = delay test, RefreshCw = update the subscription, Plus = add a server, Pencil = edit a server.

export const SERVER_PAGE = 10;
const RETEST_WAIT = 6000; // slightly longer than the time limit of the delay test in mihomo (5 seconds)
const FACETS = ["trojan", "vless", "vmess", "ss", "hysteria2"].map((id) => ({ id, label: typeLabel(id), test: (s: ProxyServer) => s.type === id }));

interface Props {
  s: EgressSource;
  /** All apps are going through this connection now, so changing the server can move the network. */
  covered?: boolean;
  busy: string;
  reload: () => Promise<unknown>;
  run: (key: string, call: () => Promise<unknown>, ok?: string) => Promise<boolean>;
}

/** The servers inside one connection. One server: just facts. Several servers: one is used at a time, picked automatically or locked. */
export default function ServerPicker({ s, covered = false, busy, run, reload }: Props) {
  const t = useT();
  const [data, setData] = useState<ServerList | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(async () => {
    try {
      setData(await get<ServerList>(`/api/egress/${s.id}/servers`));
      setErr("");
    } catch (e) {
      setErr(errText(e));
    }
  }, [s.id]);
  // Reloaded when the state changes, also when it is changed from the terminal.
  useEffect(() => { void load(); }, [load, s.running, s.updated, s.pick, s.server?.name, s.server?.at, s.check?.at]);
  // Old failures are being retested in the background: the result is read after the time limit of that test. Limited, so that it does not loop forever.
  const again = useRef(0);
  const retesting = !!data?.servers.some((x) => x.retest);
  useEffect(() => {
    if (!retesting) again.current = 0;
    if (!retesting || again.current >= 3) return;
    const id = setTimeout(() => { again.current++; void load(); }, RETEST_WAIT);
    return () => clearTimeout(id);
  }, [data, retesting, load]);
  useRefreshable(load); // Reload in the top bar also retries a list that could not be read
  const rows = useMemo(() => bySpeed(data?.servers ?? []), [data]);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<ProxyServer | null>(null);
  const lv = useListView(rows, (x) => `${x.name} ${typeLabel(x.type)} ${x.host}`, SERVER_PAGE, FACETS);
  const saved = () => Promise.all([load(), reload()]);
  const auto = (data?.pick ?? s.pick) === "auto";
  const u = s.usage ?? {};
  const choose = (key: string, name: string) => run("pick", () => moving(() => post(`/api/egress/${s.id}/pick`, { server: key }), hasPick(s.id, key, covered)), key === "auto" ? t("proxy.sv.pickedAuto") : t("proxy.sv.picked", { name }));
  const delay = () => run("delay", async () => setData(await post<ServerList>(`/api/egress/${s.id}/delay`, {})));
  const skipped = Object.entries(s.skipped ?? {});
  const one = rows.length === 1 ? rows[0] : null;
  const long = rows.length > LONG_LIST;
  const links = s.mode === "links";
  const locked = auto ? null : (rows.find((x) => x.key === data?.pick) ?? null);
  const current = rows.find((x) => x.key === data?.now);
  const warnings = (x: ProxyServer) => (
    <>
      {x.insecure && <span className="small">{t(`proxy.sv.cert.${x.insecure}`)}</span>}
      {x.plain && <span className="small">{t("proxy.sv.plain")}</span>}
    </>
  );

  const speed = (x: ProxyServer) => {
    if (x.blocked) return <Chip tone="mute">{t("proxy.sv.blocked")}</Chip>;
    if (x.retest && again.current < 3) return <Chip tone="mute" busy>{t("proxy.sv.testing")}</Chip>;
    if (x.ok === false) return <Chip tone="bad">{t("proxy.sv.dead")}</Chip>;
    return <span className={x.ok ? "px-ms" : "px-ms muted"}>{x.ok ? `${x.ms} ms` : t("proxy.sv.untested")}</span>;
  };

  return (
    <section className="stack px-servers" aria-label={t("proxy.sv.title", { name: s.label || s.id })}>
      {s.mode === "sub" && (
        <div className="px-facts">
          <dl>
            <div><dt>{t("proxy.sv.updated")}</dt><dd>{fmtTime(s.updated ?? 0)}</dd></div>
            {u.used != null && <div><dt>{t("proxy.sv.traffic")}</dt><dd>{u.total ? t("proxy.sv.trafficOf", { used: fmtBytes(u.used), total: fmtBytes(u.total) }) : fmtBytes(u.used)}</dd></div>}
            {u.expire != null && <div><dt>{t(u.expire * 1000 < Date.now() ? "proxy.sv.expired" : "proxy.sv.expire")}</dt><dd>{fmtTime(u.expire)}</dd></div>}
          </dl>
        </div>
      )}
      {s.tls === "insecure" && <Alert tone="warn">{t("proxy.sv.insecure")}</Alert>}
      {s.http && <Alert tone="warn">{t("proxy.sv.http")}</Alert>}
      {skipped.map(([code, n]) => <p key={code} className="small">{t("proxy.sv.skipped", { n })} {sentence(t(`err.px.skip_${code}`))}.</p>)}
      {err && <Alert>{err}</Alert>}
      {one && (
        <div className="px-facts">
          <dl>
            <Fact k={t("proxy.sv.one")}>{one.name}</Fact>
            <Fact k={t("proxy.sv.type")}>{typeLabel(one.type)}</Fact>
            <Fact k={t("proxy.sv.host")}><span className="mono">{one.host}</span></Fact>
            <Fact k={t("proxy.f.ms")}>{speed(one)}</Fact>
          </dl>
          {warnings(one)}
        </div>
      )}
      {rows.length > 1 && (
        <>
          <div>
            <h3 className="h3">{t("proxy.sv.heading", { n: rows.length })}</h3>
            <p className="small muted">{t("proxy.sv.about")}</p>
          </div>
          <div className="px-mode">
            <p className="small">
              <strong>{t(auto ? "proxy.sv.auto" : "proxy.sv.manual")}</strong>{" "}
              {auto ? t("proxy.sv.autoHint") : t("proxy.sv.manualHint", { name: locked?.name ?? "" })}
              {auto && data?.running && current && ` ${t("proxy.sv.nowIs", { name: current.name })}`}
            </p>
            {!auto && <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => void choose("auto", "")}>{t("proxy.sv.useAuto")}</button>}
          </div>
          {long && <FilterTabs lv={lv} label={t("proxy.sv.filter")} />}
          {long && <ListSearch lv={lv} label={t("proxy.sv.search")} hint={t("proxy.sv.searchPh")} />}
          {lv.filteredCount === 0 && lv.searching ? <ListEmpty lv={lv} compact /> : (
            <ul className="px-server-list">
              {lv.view.rows.map((x) => {
                const now = !!data?.running && data.now === x.key;
                const next = !now && x.key === data?.pick;
                return (
                  <li key={x.key} className="px-server">
                    <div className="px-server-id">
                      <strong>{x.name}</strong>
                      <span className="small muted">{typeLabel(x.type)}, <span className="mono">{x.host}</span></span>
                      {warnings(x)}
                    </div>
                    <div className="row px-server-act">
                      {speed(x)}
                      {now || next ? <Chip tone={now ? "ok" : "mute"}>{t(now ? "proxy.sv.now" : "proxy.sv.next")}</Chip> : (
                        <button type="button" className="btn btn-sm" aria-label={t("proxy.sv.useAria", { name: x.name })} disabled={!!busy || x.blocked} onClick={() => void choose(x.key, x.name)}>{t("proxy.sv.use")}</button>
                      )}
                      <button type="button" className="btn btn-sm btn-icon" aria-label={t("proxy.sv.editAria", { name: x.name })} title={t("proxy.sv.edit")} disabled={!!busy} onClick={() => setEditing(x)}><Pencil size={16} aria-hidden="true" /></button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
          <Pager lv={lv} />
        </>
      )}
      {data && (
        <div className="row">
          {!one && (
            <button type="button" className="btn btn-sm" disabled={!!busy || !s.running || s.installed === false} onClick={() => void delay()}>
              <Gauge size={16} aria-hidden="true" />
              {busy === `delay-${s.id}` ? t("proxy.sv.testing") : t("proxy.sv.test")}
            </button>
          )}
          {one && (
            <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => setEditing(one)}>
              <Pencil size={16} aria-hidden="true" />
              {t("proxy.sv.rename")}
            </button>
          )}
          {links && (
            <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => setAdding(true)}>
              <Plus size={16} aria-hidden="true" />
              {t("proxy.sv.add")}
            </button>
          )}
          {s.mode === "sub" && (
            <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => void run("refresh", () => post(`/api/egress/${s.id}/refresh`, {}), t("proxy.sv.refreshed"))}>
              <RefreshCw size={16} aria-hidden="true" />
              {busy === `refresh-${s.id}` ? t("proxy.sv.refreshing") : t("proxy.sv.refresh")}
            </button>
          )}
        </div>
      )}
      {!one && !s.running && s.installed !== false && <p className="small muted">{t("proxy.sv.needRun")}</p>}
      {adding && <AddServer id={s.id} onClose={() => setAdding(false)} onSaved={saved} />}
      {editing && <EditServer id={s.id} server={editing} removable={links && rows.length > 1} onClose={() => setEditing(null)} onSaved={saved} />}
    </section>
  );
}
