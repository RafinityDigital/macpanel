import type { ReactNode } from "react";
import { ExternalLink, Network } from "lucide-react";
import { get } from "../../api";
import { useT } from "../../i18n";
import { Card, Chip, State, useLoad } from "../../ui";
import { CommandRow } from "../ui/CommandRow";
import { Fold } from "../ui/Fold";
import EncryptedDnsCard from "../warp/EncryptedDns";
import DnsLockCard, { toLockCard } from "./DnsLock";
import { badSites, chip, headline, macVia, type DnsReport, type MacSide, type NetSide } from "./dns";

// Icons: Network = name to address on the network, ExternalLink = the Tailscale console opens in a new tab.

const TS_DNS = "https://login.tailscale.com/admin/dns";

/** DNS tab: whether local sites open on this Mac and on other devices; if not, why and what to do. Then the files of the dnsmasq that answers, and encrypted DNS. */
export default function DnsTab() {
  const t = useT();
  const q = useLoad(() => get<DnsReport>("/api/sys/dns"));
  const d = q.data;
  return (
    <>
      <Card title={t("system.dns.title", d ? { tld: d.tld } : undefined)} icon={Network}>
        <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
          {d && <Report d={d} />}
        </State>
      </Card>
      <DnsLockCard onChange={q.reload} />
      <EncryptedDnsCard />
    </>
  );
}

function Report({ d }: { d: DnsReport }) {
  const t = useT();
  const tld = d.tld;
  const { mac, tailnet: net } = d;
  const vars = (s: MacSide | NetSide) => ({ tld, ip: s.ip ?? "", server: s.server ?? "", port: s.port ?? 53, me: d.tailscale_ip ?? "" });
  const answered = mac.state === "ok" || net.state === "ok";
  const macNote =
    mac.state === "ok"
      ? `${t(`system.dns.via.${macVia(mac)}`, vars(mac))}${mac.ip?.startsWith("127.") && macVia(mac) === "local" ? ` ${t("system.dns.offline")}` : ""}`
      : t(`system.dns.mac.${mac.cause}`, vars(mac));
  const netNote = net.state === "ok" ? `${t("system.dns.net.ok")}${net.route === "unknown" ? ` ${t("system.dns.net.routeUnknown")}` : ""}` : t(`system.dns.net.${net.cause}`, vars(net));
  return (
    <div className="stack">
      <p className="px-line">{t(headline(d), { tld, n: badSites(d) })}</p>
      <ul className="list">
        <Path label={t("system.dns.onMac")} s={mac} note={macNote} />
        <Path label={t("system.dns.onNet")} s={net} note={netNote} />
        {answered && d.sites.total > 0 && d.sites.bad.length === 0 && (
          <li className="list-row">
            <strong>{t("system.dns.sites")}</strong>
            <span className="small muted">{t("system.dns.sitesOk", { n: d.sites.total })}</span>
          </li>
        )}
      </ul>

      {d.sites.bad.length > 0 && (
        <section className="stack" aria-labelledby="dns-bad">
          <h3 className="h3" id="dns-bad">{t("system.dns.bad.t")}</h3>
          <ul className="list">
            {d.sites.bad.map((b) => (
              <li key={`${b.where}-${b.name}`} className="list-row">
                <span className="px-conn-id">
                  <span className="mono">{b.name}</span>
                  <span className="small muted">{t(b.where === "mac" ? "system.dns.onMac" : "system.dns.onNet")}</span>
                </span>
                <span className="row">
                  {b.ip && <span className="mono">{b.ip}</span>}
                  <Chip tone="bad">{t(b.ip ? "system.dns.c.wrong" : "system.dns.c.down")}</Chip>
                </span>
              </li>
            ))}
          </ul>
          <p className="small">{t("system.dns.bad.hint", { tld })}</p>
        </section>
      )}

      <Fix title={t("system.dns.fix.mac")} s={mac} />
      <Fix title={t("system.dns.fix.net")} s={net} />

      <div className="row">
        <a className="btn" href="#/pengaturan/domain">{t("system.dns.toSuffix")}</a>
      </div>

      <Fold title={t("proxy.more")}>
        <p className="small">{t("system.dns.how.rule", { tld })}</p>
        {net.state !== "off" && <p className="small">{t("system.dns.how.limit")}</p>}
        <Raw label={`/etc/resolver/${tld}`} text={d.resolver} />
        <Raw label="dnsmasq" text={d.config.join("\n")} />
      </Fold>
    </div>
  );
}

function Path({ label, s, note }: { label: string; s: MacSide | NetSide; note: ReactNode }) {
  const t = useT();
  const c = chip(s);
  return (
    <li className="list-row">
      <div className="px-conn-id">
        <strong>{label}</strong>
        <p className="small muted">{note}</p>
      </div>
      <span className="row">
        {s.ip && <span className="mono">{s.ip}</span>}
        <Chip tone={c.tone}>{t(c.key)}</Chip>
      </span>
    </li>
  );
}

/** Repair steps, only while something is broken. What the panel can do itself points to its card; the owner runs the rest in Terminal. */
function Fix({ title, s }: { title: string; s: MacSide | NetSide }) {
  const t = useT();
  if (s.steps.length === 0) return null;
  const typed = s.steps.some((x) => x.cmd && x.code !== "lock");
  return (
    <section className="howto" aria-label={title}>
      <h3 className="h3">{title}</h3>
      <ol className="dns-steps">
        {s.steps.map((x, i) => (
          <li key={i}>
            {x.code === "lock" ? (
              <div className="stack-tight">
                <p className="small">{t("system.dns.step.lock")}</p>
                <div><button data-read type="button" className="btn btn-sm" onClick={toLockCard}>{t("system.dns.toLock")}</button></div>
              </div>
            ) : x.cmd ? (
              <CommandRow label={t(`system.dns.step.${x.code}`)} cmd={x.cmd} />
            ) : (
              <div className="stack-tight">
                <p className="small">{t("system.dns.step.route", { zone: x.zone ?? "", ip: x.ip ?? "" })}</p>
                <div>
                  <a className="btn btn-sm" href={TS_DNS} target="_blank" rel="noopener noreferrer">
                    <ExternalLink size={16} aria-hidden="true" /> {t("system.dns.console")}
                    <span className="sr"> {t("dev.sd.newTab")}</span>
                  </a>
                </div>
              </div>
            )}
          </li>
        ))}
      </ol>
      {(typed || s.steps.some((x) => x.code === "route")) && <p className="small muted">{t(typed ? "system.dns.after" : "system.dns.afterConsole")}</p>}
    </section>
  );
}

function Raw({ label, text }: { label: string; text: string | null }) {
  const t = useT();
  return (
    <div className="stack-tight">
      <p className="small mono">{label}</p>
      {text ? <pre className="logbox" tabIndex={0} role="region" aria-label={label}>{text}</pre> : <p className="small muted">{t("system.dns.absentFile")}</p>}
    </div>
  );
}
