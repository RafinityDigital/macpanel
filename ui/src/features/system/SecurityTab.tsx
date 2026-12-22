import { useState } from "react";
import { EthernetPort, ShieldCheck } from "lucide-react";
import { get } from "../../api";
import { useT } from "../../i18n";
import { Card, Chip, State, useLoad } from "../../ui";
import FirewallSection from "../firewall/FirewallSection";
import { protectedReason, type FwStatus } from "../firewall/model";
import { sshState } from "./ssh";

// Ikon: ShieldCheck = pengaman bawaan macOS dan SSH, EthernetPort = port yang mendengarkan.

interface Port {
  addr: string;
  port: number;
  proc: string;
  exposed: boolean;
}

export default function SecurityTab() {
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
    <State loading={q.loading && !q.data} error={q.error} stale={!!d} onRetry={q.reload}>
      {d && (
        <div className="stack-l">
          <Card title={t("system.sec.hardening")} icon={ShieldCheck}>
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
          <Card title={t("system.sec.ports")} icon={EthernetPort}>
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
