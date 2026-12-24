import { useState } from "react";
import { MonitorSmartphone, SquareTerminal, Waypoints } from "lucide-react";
import { get } from "../../api";
import { useT } from "../../i18n";
import { errMsg } from "../../serverText";
import { Alert, Card, EmptyState, State, useLoad } from "../../ui";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { CommandRow } from "../ui/CommandRow";
import { Fold } from "../ui/Fold";
import { actionsFor, osName, phase, shortName, sortDevices, viaApp, type Action, type Phase, type TsDevice, type TsInfo } from "./model";

// Ikon: Waypoints = jalur tailnet, MonitorSmartphone = perangkat, SquareTerminal = perintah untuk dijalankan sendiri.

export default function TailscaleTab() {
  const t = useT();
  const q = useLoad(() => get<TsInfo>("/api/tailscale"));
  const d = q.data;
  const p = d ? phase(d) : null;
  return (
    <div className="stack-l">
      <Card title="Tailscale" icon={Waypoints}>
        <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
          {d && p && <Status d={d} p={p} />}
        </State>
      </Card>
      {d && p === "running" && <Devices d={d} />}
      {d && p && p !== "running" && p !== "missing" && (
        <Card title={t("system.ts.dev.title")} icon={MonitorSmartphone}>
          <EmptyState kind="off" compact icon={MonitorSmartphone} title={t("empty.tsdev.t")} desc={t("empty.tsdev.d")} />
        </Card>
      )}
      {/* Tanpa data tidak ada perintah: "jalankan Tailscale" untuk layanan yang mungkin sedang berjalan hanya menyesatkan. */}
      {d && p && !viaApp(d) && <Manage p={p} />}
    </div>
  );
}

function Status({ d, p }: { d: TsInfo; p: Phase }) {
  const t = useT();
  const n = d.tailnet;
  const app = viaApp(d);
  const offline = p === "running" && !!n && !n.self_online;
  // Tailscale.app diatur lewat aplikasinya, jadi langkahnya menyebut aplikasi itu, bukan perintah.
  const next = app && (offline || p !== "running") ? `system.ts.app.${offline ? "offline" : p}` : `system.ts.next.${offline ? "offline" : p}`;
  return (
    <div className="stack">
      <p className="px-line" role="status">{offline ? t("system.ts.st.offline") : t(`system.ts.st.${p}`, { name: shortName(n?.name) || t("common.thisMac") })}</p>
      <p>{t(next)}</p>
      {p === "unknown" && d.error && <Alert tone="warn">{errMsg(d.error)}</Alert>}
      {n && n.health.length > 0 && <Alert tone="warn">{t("system.ts.health", { list: n.health.join("; ") })}</Alert>}
      {/* Hanya saat sudah tersambung: selain itu ada satu hal yang harus dibereskan lebih dulu, dan dua saran sekaligus membingungkan. */}
      {p === "running" && !offline && !app && !d.daemon_plist && (
        <Alert tone="warn">
          <div className="stack">
            <span>{t("system.ts.noBoot")}</span>
            <CommandRow cmd="lab tailscale install --apply" />
          </div>
        </Alert>
      )}
      {n?.ip && <CommandRow label={t("system.ts.ip")} cmd={n.ip} />}
      {n && (
        <Fold title={t("system.ts.details")}>
          <ul className="list">
            {n.name && <li className="list-row"><span>{t("system.ts.name")}</span><span className="mono wrap-any">{n.name}</span></li>}
            {n.version && <li className="list-row"><span>{t("apps.col.version")}</span><span className="mono wrap-any">{n.version}</span></li>}
            {!app && <li className="list-row"><span>{t("system.ts.boot")}</span><span>{t(d.daemon_plist ? "system.ts.yes" : "system.ts.no")}</span></li>}
          </ul>
        </Fold>
      )}
      {app && <p className="small muted">{t("system.ts.app.how")}</p>}
    </div>
  );
}

function Devices({ d }: { d: TsInfo }) {
  const t = useT();
  const all = sortDevices(d.devices ?? []);
  const on = all.filter((x) => x.online);
  const off = all.filter((x) => !x.online);
  return (
    <Card title={t("system.ts.dev.title")} icon={MonitorSmartphone}>
      {d.devices_failed ? (
        <Alert tone="warn">{t("system.ts.dev.failed")}</Alert>
      ) : (
        <div className="stack">
          <p>{t("system.ts.dev.count", { on: on.length, all: all.length })}</p>
          <DeviceList rows={on} label={t("system.ts.dev.on")} />
          {off.length > 0 && (
            <Fold title={t("system.ts.dev.off", { n: off.length })}>
              <DeviceList rows={off} label={t("system.ts.dev.off", { n: off.length })} />
            </Fold>
          )}
        </div>
      )}
    </Card>
  );
}

function DeviceList({ rows, label }: { rows: TsDevice[]; label: string }) {
  const t = useT();
  const lv = useListView(rows, (x) => `${x.name} ${osName(x.os)} ${x.ips.join(" ")}`);
  return (
    <>
    <ListSearch lv={lv} label={t("sec.pa.search")} hint={t("sec.pa.searchHint")} minItems={11} />
    {lv.filteredCount === 0 && lv.searching && <ListEmpty lv={lv} compact />}
    <ul className="list" aria-label={label}>
      {lv.view.rows.map((x) => (
        <li key={x.name + x.ips[0]} className="list-row ts-dev">
          <span className="wrap-any">
            <strong>{x.name}</strong>
            <span className="small muted">{[x.self ? t("system.ts.dev.self") : "", osName(x.os)].filter(Boolean).join(" · ")}</span>
          </span>
          <span className="mono small">{x.ips[0]}</span>
        </li>
      ))}
    </ul>
    <Pager lv={lv} />
    </>
  );
}

function Manage({ p }: { p: Phase }) {
  const t = useT();
  const [ack, setAck] = useState(false);
  const a = actionsFor(p);
  return (
    <Card title={t("system.ts.manage")} icon={SquareTerminal}>
      <div className="stack">
        <p className="small muted">{t("system.ts.how")}</p>
        {a.now.map((x) => <Commands key={x.id} a={x} />)}
        {a.other.length > 0 && (
          <Fold title={t("system.ts.other")}>
            {a.other.map((x) => <Commands key={x.id} a={x} />)}
          </Fold>
        )}
        {a.cut.length > 0 && (
          <Fold title={t("system.ts.cut")}>
            <Alert tone="warn">{t("system.ts.cutWarn")}</Alert>
            <label className="check check-block">
              <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
              <span>{t("system.ts.ack")}</span>
            </label>
            {ack && a.cut.map((x) => <Commands key={x.id} a={x} />)}
          </Fold>
        )}
      </div>
    </Card>
  );
}

function Commands({ a }: { a: Action }) {
  const t = useT();
  return (
    <section className="stack">
      <h3 className="h3">{a.title}</h3>
      <p className="small muted">{a.why}</p>
      {a.plan && <CommandRow label={t("cmd.plan")} name={a.title} cmd={a.plan} />}
      <CommandRow label={a.plan ? t("cmd.run") : undefined} name={a.title} cmd={a.run} />
    </section>
  );
}
