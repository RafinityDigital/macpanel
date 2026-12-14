import { sshState } from "../features/system/ssh";
import { useEffect, useState } from "react";
import { Container, RotateCw, Skull } from "lucide-react";
import { errText, get, post } from "../api";
import { trackJob } from "../jobs";
import { scanAge } from "../features/clean/model";
import { fmtBytes, fmtMem } from "../lib";
import CleanSection from "../features/clean/CleanSection";
import MemSection from "../features/clean/MemSection";
import VolumesCard, { loadVolumes } from "../features/volumes/VolumesCard";
import DiskPicker from "../features/volumes/DiskPicker";
import ExtScanCard from "../features/volumes/ExtScanCard";
import UsageRows from "../features/volumes/UsageRows";
import type { Volume } from "../features/volumes/model";
import { parseScans, showInternal, validSel, volsFor, type DiskSel } from "../features/volumes/volscan";
import DohSection from "../features/warp/DohSection";
import EgressSection from "../features/warp/EgressSection";
import WarpSection from "../features/warp/WarpSection";
import FirewallSection from "../features/firewall/FirewallSection";
import { protectedReason, type FwStatus } from "../features/firewall/model";
import TailscaleSection from "../features/tailscale/TailscaleSection";
import UninstallGuide from "../features/uninstall/UninstallGuide";
import InventorySection from "../features/system/InventorySection";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, PageHead, State, Tabs, sentence, useLoad } from "../ui";
import { t as tr, useT } from "../i18n";

// Label dibaca saat render (getter) supaya mengikuti bahasa aktif.
const TABS = [
  { id: "keamanan", get label() { return tr("system.tab.sec"); } },
  { id: "proses", get label() { return tr("system.tab.proc"); } },
  { id: "disk", get label() { return tr("system.tab.disk"); } },
  { id: "terpasang", get label() { return tr("system.tab.installed"); } },
  { id: "dns", label: "DNS" },
  { id: "tailscale", label: "Tailscale" },
  { id: "proxy", label: "Proxy" },
  { id: "docker", label: "Docker" },
  { id: "uninstall", label: "Uninstall" },
];

export default function System({ sub = "" }: { sub?: string }) {
  const t = useT();
  const [tab, setTab] = useState(TABS.some((x) => x.id === sub) ? sub : "keamanan");
  useEffect(() => { if (TABS.some((x) => x.id === sub)) setTab(sub); }, [sub]);
  return (
    <>
      <PageHead title={t("nav.system")} desc={t("system.desc")} />
      <Tabs tabs={TABS} value={tab} onChange={setTab} label={t("system.tabs.aria")} />
      <div role="tabpanel" aria-labelledby={`tab-${tab}`} className="tabpanel">
        {tab === "keamanan" ? <Security /> : tab === "proses" ? <Procs /> : tab === "disk" ? <SpaceMemory /> : tab === "terpasang" ? <InventorySection /> : tab === "dns" ? <Dns /> : tab === "tailscale" ? <TailscaleSection /> : tab === "proxy" ? <><EgressSection /><WarpSection /><DohSection /></> : tab === "uninstall" ? <UninstallGuide /> : <Docker />}
      </div>
    </>
  );
}

interface Port {
  addr: string;
  port: number;
  proc: string;
  exposed: boolean;
}

function Security() {
  const t = useT();
  const q = useLoad(() => get<{ firewall: string; stealth: string; ssh: { password_auth: string; root_login: string; kbd_interactive: string }; ports: Port[] }>("/api/sys/security"));
  const d = q.data;
  const [prefill, setPrefill] = useState<number | null>(null);
  const fwq = useLoad(() => get<FwStatus>("/api/firewall"));
  const fwst = fwq.data;
  const ruled = new Set((fwst?.ports ?? []).map((r) => r.port));
  const canBlock = (port: number) => !!fwst && fwst.helper.reachable && !ruled.has(port) && protectedReason(port, "tailnet", fwst) === "";
  const fwOn = !!d && /enabled/i.test(d.firewall);
  const sshOk = !!d && d.ssh.password_auth === "no" && !["yes"].includes(d.ssh.root_login);
  return (
    <State loading={q.loading && !q.data} error={q.error} onRetry={q.reload}>
      {d && (
        <div className="stack">
          <Card title={t("system.sec.hardening")}>
            <ul className="list">
              <li className="list-row"><span>{t("system.sec.fw")}</span><Chip tone={fwOn ? "ok" : "warn"}>{fwOn ? t("system.sec.on") : t("system.sec.off")}</Chip></li>
              {(["password", "root", "kbd"] as const).map((k) => {
                const s = sshState(k, k === "password" ? d.ssh.password_auth : k === "root" ? d.ssh.root_login : d.ssh.kbd_interactive);
                return <li key={k} className="list-row"><span>{t(`system.sec.${k === "password" ? "pw" : k}`)}</span><Chip tone={s.tone}>{s.text}</Chip></li>;
              })}
            </ul>
            <p className="small muted">{t("system.sec.note1")} <span className="mono">sudo</span>{t("system.sec.note2")} {sshOk ? "" : t("system.sec.check")}</p>
          </Card>
          <FirewallSection prefill={prefill} onPrefillUsed={() => setPrefill(null)} onChanged={() => void fwq.reload()} />
          <Card title={t("system.sec.ports")}>
            <p className="small muted">{t("system.sec.portsHint")}</p>
            <div className="tbl-wrap">
              <table className="tbl tbl-stack">
                <caption className="sr">{t("system.sec.caption")}</caption>
                <thead><tr><th scope="col">{t("apps.col.port")}</th><th scope="col">{t("system.address")}</th><th scope="col">{t("system.tab.proc")}</th><th scope="col">{t("apps.col.status")}</th><th scope="col"><span className="sr">{t("system.action")}</span></th></tr></thead>
                <tbody>
                  {d.ports.map((p, i) => (
                    <tr key={i}>
                      <td data-label={t("apps.col.port")} className="mono">{p.port}</td>
                      <td data-label={t("system.address")} className="mono">{p.addr}</td>
                      <td data-label={t("system.tab.proc")}>{p.proc}</td>
                      <td data-label={t("apps.col.status")}><Chip tone={p.exposed ? "warn" : "ok"}>{p.exposed ? t("system.sec.open") : t("system.sec.local")}</Chip></td>
                      <td className="cell-end">
                        {p.exposed && canBlock(p.port) && (
                          <button type="button" className="btn" aria-label={t("fw.rowBlockAria", { port: p.port })} onClick={() => setPrefill(p.port)}>
                            {t("fw.rowBlock")}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </State>
  );
}

interface Proc {
  pid: number;
  name: string;
  cpu: number;
  mem: number;
  rss_mb: number;
  etime: string;
  killable: boolean;
}

function Procs() {
  const t = useT();
  const q = useLoad(() => get<{ procs: Proc[]; total: number }>("/api/sys/procs"));
  const [kill, setKill] = useState<Proc | null>(null);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  return (
    <Card title={t("system.proc.title")} action={<button className="btn" onClick={q.reload}>{t("system.proc.refresh")}</button>}>
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
      <State loading={q.loading && !q.data} error={q.error} onRetry={q.reload}>
        <div className="tbl-wrap">
          <table className="tbl tbl-stack">
            <caption className="sr">{t("system.proc.caption")}</caption>
            <thead><tr><th scope="col">PID</th><th scope="col">{t("system.name")}</th><th scope="col">CPU %</th><th scope="col">RAM</th><th scope="col">{t("system.proc.run")}</th><th scope="col"><span className="sr">{t("system.action")}</span></th></tr></thead>
            <tbody>
              {q.data?.procs.map((p) => (
                <tr key={p.pid}>
                  <td data-label={"PID"} className="mono">{p.pid}</td>
                  <td data-label={t("system.name")}>{p.name}</td>
                  <td data-label="CPU %" className="mono">{p.cpu.toFixed(1)}</td>
                  <td data-label={"RAM"} className="mono">{fmtMem(p.rss_mb * 1048576)}</td>
                  <td data-label={t("system.proc.run")} className="mono">{p.etime}</td>
                  <td className="cell-end">
                    {p.killable ? (
                      <button className="btn btn-danger-ghost btn-sm" onClick={() => setKill(p)}>
                        <Skull size={16} aria-hidden="true" />{t("apps.stop")}<span className="sr"> {p.name} {p.pid}</span>
                      </button>
                    ) : (
                      <span className="small muted">{t("system.proc.managed")}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="small muted">{t("system.proc.note")}</p>
      </State>
      {kill && (
        <ConfirmDialog
          title={t("system.proc.stopTitle", { name: kill.name, pid: kill.pid })}
          word={kill.name}
          verb={t("system.proc.stopVerb")}
          body={<p>{t("system.proc.stopBody")}</p>}
          onConfirm={async () => {
            const r = await post<{ job?: number; output?: string }>("/api/sys/kill", { pid: kill.pid });
            setNote({ tone: "ok", text: r.output ?? t("system.proc.sent") });
            setTimeout(q.reload, 800);
          }}
          onClose={() => setKill(null)}
        />
      )}
    </Card>
  );
}

function SpaceMemory() {
  const vq = useLoad(loadVolumes);
  const sq = useLoad(() => get<unknown>("/api/sys/vol"));
  const [pick, setPick] = useState<DiskSel>("all");
  const vols = vq.data?.volumes ?? [];
  const sel = validSel(pick, vols);
  const shown = volsFor(sel, vols);
  const scans = parseScans(sq.data);
  const internal = vols.find((v) => v.kind === "internal");
  // Satu pilihan = satu fokus, supaya kartu tidak menumpuk:
  // Semua = ringkasan kapasitas tiap disk (tombol "Lihat isi" membuka disknya) + memori;
  // Internal = pemakaian folder di Mac + pembersihan (termasuk file besar) + memori;
  // disk eksternal = satu kartu disk itu (folder dan file besar dalam tab).
  const open = (v: Volume) => setPick(v.kind === "internal" ? "internal" : v.mount);
  return (
    <div className="stack">
      {vols.length > 0 && <DiskPicker vols={vols} sel={sel} onSel={setPick} />}
      {sel === "all" && <VolumesCard q={vq} onOpen={open} />}
      {sel === "internal" && <Disk name={internal?.name} used={internal?.used} />}
      {sel !== "all" && shown.filter((v) => v.kind === "external").map((v) => <ExtScanCard key={v.mount} vol={v} scan={scans[v.mount]} onDone={sq.reload} />)}
      {sel === "internal" && <CleanSection />}
      {showInternal(sel) && <MemSection />}
    </div>
  );
}

function Disk({ name, used }: { name?: string; used?: number }) {
  const t = useT();
  // Hasil tersimpan tampil seketika; du (belasan detik) hanya berjalan saat Hitung ulang, sebagai job di latar.
  const q = useLoad(() => get<{ rows: { name: string; kb: number }[]; total: number; free: number; at?: number }>("/api/sys/disk"));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const recount = () => {
    setBusy(true);
    setErr("");
    post<{ job: number }>("/api/sys/disk/recount", {})
      .then((r) => trackJob(r.job, t("system.disk.job"), () => { setBusy(false); q.reload(); }))
      .catch((e) => { setErr(errText(e)); setBusy(false); });
  };
  const now = Math.floor(Date.now() / 1000);
  return (
    <Card title={name ? t("system.disk.titleOf", { name }) : t("system.disk.title")} action={<button className="btn" onClick={recount} disabled={busy}><RotateCw aria-hidden="true" size={14} /> {busy ? t("system.disk.counting") : t("system.disk.recount")}</button>}>
      <State loading={q.loading && !q.data} error={q.error} onRetry={q.reload}>
        {q.data && (
          <>
            <p className="small muted ext-detail">
              <span>{t("system.disk.d1", { free: fmtBytes(q.data.free), total: fmtBytes(q.data.total) })}</span>
              {typeof q.data.at === "number" && <span>{t("vol.scan.meta", { age: scanAge(q.data.at, now) })}</span>}
            </p>
            {err && <Alert>{err}</Alert>}
            <UsageRows rows={q.data.rows.map((r) => ({ name: r.name, bytes: r.kb * 1024 }))} used={used ?? q.data.total - q.data.free} label={t("system.disk.title")} />
          </>
        )}
      </State>
    </Card>
  );
}

function Docker() {
  const t = useT();
  const q = useLoad(() => get<{ installed: boolean; running?: boolean; error?: string; containers?: { name: string; image: string; status: string; ports: string }[] }>("/api/sys/docker"));
  const d = q.data;
  return (
    <Card title="Docker">
      <State loading={q.loading && !q.data} error={q.error} onRetry={q.reload}>
        {d && !d.installed && <EmptyState kind="off" compact icon={Container} title={t("empty.sysdk.none.t")} desc={t("system.dk.none")} action={{ label: t("empty.sysdk.open"), href: "#/docker" }} />}
        {d?.installed && !d.running && <EmptyState kind="off" compact icon={Container} title={t("system.dk.down")} desc={d.error ? sentence(d.error) : undefined} action={{ label: t("empty.sysdk.open"), href: "#/docker" }} />}
        {d?.running && ((d.containers ?? []).length === 0 ? <EmptyState kind="start" compact icon={Container} title={t("system.dk.empty")} desc={t("empty.sysdk.empty.d")} action={{ label: t("empty.sysdk.open"), href: "#/docker" }} /> : (
          <ul className="list">{d.containers!.map((c) => <li key={c.name} className="list-row"><div><p className="mono">{c.name}</p><p className="small muted">{c.image} · {c.status}{c.ports ? ` · ${c.ports}` : ""}</p></div></li>)}</ul>
        ))}
        <p className="small muted">{t("system.dk.ro")}</p>
      </State>
    </Card>
  );
}

function Dns() {
  const t = useT();
  const q = useLoad(() => get<{ tld: string; config: string[]; resolver: string | null; wildcard: string | null; tailscale_ip: string | null; wildcard_matches_tailscale: boolean | null; responding: boolean; rows: { name: string; ip: string | null; ok: boolean }[] }>("/api/sys/dns"));
  const d = q.data;
  return (
    <State loading={q.loading && !q.data} error={q.error} onRetry={q.reload}>
      {d && (
        <div className="stack">
          <Card title={`DNS *.${d.tld}`} action={<button className="btn" onClick={q.reload}>{t("system.dns.recheck")}</button>}>
            <ul className="list">
              <li className="list-row"><span>{t("system.dns.answers")}</span><Chip tone={d.responding ? "ok" : "bad"}>{d.responding ? t("system.yes") : t("system.no")}</Chip></li>
              <li className="list-row"><span>{t("system.dns.points")}</span><span className="mono">{d.wildcard ?? t("system.dns.none")}</span></li>
              <li className="list-row"><span>{t("system.dns.tsip")}</span><span className="mono">{d.tailscale_ip ?? t("system.dns.unreadable")}</span></li>
              <li className="list-row"><span>{t("system.dns.same")}</span>{d.wildcard_matches_tailscale === null ? <Chip tone="mute">{t("system.dns.unknown")}</Chip> : <Chip tone={d.wildcard_matches_tailscale ? "ok" : "warn"}>{d.wildcard_matches_tailscale ? t("system.yes") : t("system.dns.differs")}</Chip>}</li>
              <li className="list-row"><span>/etc/resolver/{d.tld}</span><span className="mono">{d.resolver ?? t("system.dns.none")}</span></li>
            </ul>
            <p className="small muted">{t("system.dns.note1")} <span className="mono">/opt/homebrew/etc/dnsmasq.conf</span> {t("system.dns.note2")}</p>
            {d.wildcard_matches_tailscale === false && <Alert tone="warn">{t("system.dns.mismatch")}</Alert>}
          </Card>
          <Card title={t("system.dns.perSite")}>
            <ul className="list">
              {d.rows.map((r) => (
                <li key={r.name} className="list-row"><span className="mono">{r.name}</span><span className="mono">{r.ip ?? t("system.dns.noAnswer")}</span><Chip tone={r.ok ? "ok" : "bad"}>{r.ok ? t("system.dns.ok") : t("system.dns.wrong")}</Chip></li>
              ))}
            </ul>
          </Card>
        </div>
      )}
    </State>
  );
}
