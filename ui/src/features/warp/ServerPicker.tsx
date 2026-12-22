import { useCallback, useEffect, useMemo, useState } from "react";
import { Gauge, RefreshCw } from "lucide-react";
import { errText, fmtTime, get, post } from "../../api";
import { useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { Alert, Chip, sentence } from "../../ui";
import { FilterTabs, ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import type { EgressSource } from "./egressModel";
import { bySpeed, typeLabel, type ProxyServer, type ServerList } from "./serverModel";

// Ikon: Gauge = uji jeda, RefreshCw = perbarui langganan.

export const SERVER_PAGE = 10;
const FACETS = ["trojan", "vless", "vmess", "ss", "hysteria2"].map((id) => ({ id, label: typeLabel(id), test: (s: ProxyServer) => s.type === id }));

interface Props {
  s: EgressSource;
  busy: string;
  run: (key: string, call: () => Promise<unknown>, ok?: string) => Promise<boolean>;
}

/** Rincian akun atau langganan: masa berlaku, server yang dipakai, uji jeda, dan pilihan server. */
export default function ServerPicker({ s, busy, run }: Props) {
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
  // Dimuat ulang saat keadaannya berubah, juga bila diubah dari terminal.
  useEffect(() => { void load(); }, [load, s.running, s.updated, s.pick, s.server?.name, s.server?.at]);
  const rows = useMemo(() => bySpeed(data?.servers ?? []), [data]);
  const lv = useListView(rows, (x) => `${x.name} ${typeLabel(x.type)} ${x.host}`, SERVER_PAGE, FACETS);
  const auto = (data?.pick ?? s.pick) === "auto";
  const u = s.usage ?? {};
  const choose = (key: string, name: string) => run("pick", () => post(`/api/egress/${s.id}/pick`, { server: key }), key === "auto" ? t("proxy.sv.pickedAuto") : t("proxy.sv.picked", { name }));
  const delay = () => run("delay", async () => setData(await post<ServerList>(`/api/egress/${s.id}/delay`, {})));
  const skipped = Object.entries(s.skipped ?? {});

  const speed = (x: ProxyServer) => {
    if (x.blocked) return <Chip tone="mute">{t("proxy.sv.blocked")}</Chip>;
    if (x.ok === false) return <Chip tone="bad">{t("proxy.sv.dead")}</Chip>;
    return <span className={x.ok ? "px-ms" : "px-ms muted"}>{x.ok ? `${x.ms} ms` : t("proxy.sv.untested")}</span>;
  };

  return (
    <section className="stack px-servers" aria-label={t("proxy.sv.title", { name: s.id })}>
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
      <div className="row">
        <button type="button" className="btn btn-sm" disabled={!!busy || !s.running || s.installed === false} onClick={() => void delay()}>
          <Gauge size={16} aria-hidden="true" />
          {busy === `delay-${s.id}` ? t("proxy.sv.testing") : t("proxy.sv.test")}
        </button>
        {s.mode === "sub" && (
          <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => void run("refresh", () => post(`/api/egress/${s.id}/refresh`, {}), t("proxy.sv.refreshed"))}>
            <RefreshCw size={16} aria-hidden="true" />
            {busy === `refresh-${s.id}` ? t("proxy.sv.refreshing") : t("proxy.sv.refresh")}
          </button>
        )}
      </div>
      {!s.running && s.installed !== false && <p className="small muted">{t("proxy.sv.needRun")}</p>}
      {err && <Alert>{err}</Alert>}
      {data && (
        <>
          <div className="px-server px-auto">
            <div className="px-server-id">
              <strong>{t("proxy.sv.auto")}</strong>
              <span className="small muted">{t("proxy.sv.autoHint")}</span>
            </div>
            {auto ? <Chip tone="ok">{t("egress.state.chosen")}</Chip> : <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => void choose("auto", "")}>{t("proxy.sv.useAuto")}</button>}
          </div>
          <FilterTabs lv={lv} label={t("proxy.sv.filter")} />
          <ListSearch lv={lv} label={t("proxy.sv.search")} hint={t("proxy.sv.searchPh")} />
          {lv.filteredCount === 0 && lv.searching ? <ListEmpty lv={lv} compact /> : (
            <ul className="px-server-list">
              {lv.view.rows.map((x) => {
                const chosen = data.pick === x.key;
                const now = data.running && data.now === x.key;
                return (
                  <li key={x.key} className="px-server">
                    <div className="px-server-id">
                      <strong>{x.name}</strong>
                      <span className="small muted">{typeLabel(x.type)}, <span className="mono">{x.host}</span></span>
                      {x.insecure && <span className="small">{t(`proxy.sv.cert.${x.insecure}`)}</span>}
                      {x.plain && <span className="small">{t("proxy.sv.plain")}</span>}
                    </div>
                    <div className="row px-server-act">
                      {speed(x)}
                      {now && <Chip tone="ok">{t("proxy.sv.now")}</Chip>}
                      {chosen && !now && <Chip tone="mute">{t("egress.state.chosen")}</Chip>}
                      {!chosen && <button type="button" className="btn btn-sm" aria-label={t("proxy.pickAria", { name: x.name })} disabled={!!busy || x.blocked} onClick={() => void choose(x.key, x.name)}>{t("proxy.pick")}</button>}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
          <Pager lv={lv} />
        </>
      )}
    </section>
  );
}
