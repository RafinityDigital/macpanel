import { useState } from "react";
import { Globe } from "lucide-react";
import { useT } from "../../i18n";
import { Alert, Chip, EmptyState, Field } from "../../ui";
import { PD_LINK, validHost } from "../publicdomain/model";
import { useCopy } from "../ui/CommandRow";
import { hostOf } from "./copies";

export type Kind = "temp" | "fixed";
export interface FixedInfo {
  domain?: { domain: string; state: "none" | "login" | "ready" | "broken"; leftover: string[] };
  /** What the WAF does with this site; "" = not known. */
  waf?: "log" | "block" | "off" | "";
  /** The site whose real data this test copy holds; "" = none. */
  real_data?: string;
}

/** What somebody confirms before a site gets a public address. For a copy with real data that is the data, not only the address. */
export const ackText = (info: FixedInfo, t: ReturnType<typeof useT>) => (info.real_data ? t("pub.ackData", { host: hostOf(info.real_data) }) : t("pub.ack"));

/** Temporary or permanent: the choice before a site is opened. */
export function KindPicker({ value, example, onPick }: { value: Kind; example: string; onPick: (k: Kind) => void }) {
  const t = useT();
  return (
    <fieldset className="loc-list pub-kinds">
      <legend className="field-label">{t("pub.kind")}</legend>
      {(["temp", "fixed"] as const).map((k) => (
        <label key={k} className={`loc-opt${value === k ? " on" : ""}`}>
          <input data-read type="radio" name="pub-kind" value={k} checked={value === k} onChange={() => onPick(k)} />
          <span className="loc-main">
            <strong>{t(k === "temp" ? "pub.kind.temp" : "pub.kind.fixed")}</strong>
            <span className="small muted wrap-any">{k === "temp" ? t("pub.kind.tempD") : t("pub.kind.fixedD", { host: example })}</span>
          </span>
        </label>
      ))}
    </fieldset>
  );
}

/** Opens the site under a name on the domain of the owner. Without a domain that works: what is missing, and the way there. */
export function FixedForm({ name, info, busy, onOpen }: { name: string; info: FixedInfo; busy: boolean; onOpen: (host: string) => void }) {
  const t = useT();
  const [host, setHost] = useState(name);
  const [ack, setAck] = useState(false);
  const { domain = "", state = "none" } = info.domain ?? {};
  if (state !== "ready" || !domain) {
    const why = state === "none" ? t("pub.fx.none") : state === "login" ? t("pub.fx.login", { domain }) : t("pub.fx.broken");
    return <EmptyState kind="off" compact icon={Globe} title={t(state === "none" ? "pub.fx.noneT" : "pub.fx.notReadyT")} desc={why} action={{ label: t("pub.fx.settings"), href: PD_LINK }} />;
  }
  const ok = validHost(host);
  return (
    <form className="stack" autoComplete="off" onSubmit={(e) => { e.preventDefault(); if (ok && ack && !busy) onOpen(host); }}>
      <ul className="pub-list small muted">
        <li>{t("pub.fx.pt1")}</li>
        <li>{t("pub.fx.pt2")}</li>
        <li>{t("pub.fx.pt3")}</li>
        <li>{t("pub.pt3")}</li>
      </ul>
      {(info.waf === "log" || info.waf === "off") && (
        <Alert tone="warn">{t(info.waf === "log" ? "pub.fx.wafLog" : "pub.fx.wafOff")} <a href="#/waf/situs">{t("pub.fx.wafSet")}</a></Alert>
      )}
      <Field label={t("pub.fx.name")} hint={t("pub.fx.nameHint")}>
        {(id, dd) => (
          <span className="host-in">
            <input id={id} aria-describedby={dd} aria-invalid={!ok} className="mono" autoCapitalize="none" spellCheck={false} placeholder={name} value={host} maxLength={63} disabled={busy} onChange={(e) => setHost(e.target.value.trim().toLowerCase())} />
            <span className="mono host-end">.{domain}</span>
          </span>
        )}
      </Field>
      <p className="small" role="status">{t("pub.fx.full")}: <span className="mono wrap-any">{ok ? `https://${host}.${domain}` : "-"}</span></p>
      <label className="check">
        <input type="checkbox" checked={ack} disabled={busy} onChange={(e) => setAck(e.target.checked)} />
        {ackText(info, t)}
      </label>
      <div>
        <button className="btn btn-primary" disabled={busy || !ack || !ok}>{busy ? t("pub.starting") : t("pub.fx.open")}</button>
      </div>
    </form>
  );
}

/** The site is open at its permanent address. */
export function FixedOpen({ url, active, busy, onClose }: { url: string; active: boolean; busy: boolean; onClose: () => void }) {
  const t = useT();
  const { state, copy } = useCopy();
  return (
    <>
      <div className="alert alert-warn" role="alert">{t("pub.fx.warnActive")}</div>
      <dl className="kv pub-kv">
        <div>
          <dt>{t("pub.address")}</dt>
          <dd className="mono">{url ? <a className="row-link wrap-any" href={url} target="_blank" rel="noopener noreferrer">{url}</a> : "-"}</dd>
        </div>
        <div>
          <dt>{t("pub.row.kind")}</dt>
          <dd className="row"><Chip tone="warn">{t("pub.public")}</Chip><span>{t("pub.kind.fixed")}</span></dd>
        </div>
        <div>
          <dt>{t("pub.row.limit")}</dt>
          <dd>{t("pub.forever")}</dd>
        </div>
      </dl>
      {!url ? <p className="small muted">{t("pub.fx.badUrl")}</p> : !active && <p className="small muted">{t("pub.fx.connecting")}</p>}
      <div className="row">
        {url && <button data-read type="button" className="btn" onClick={() => void copy(url)}>{t(state === "ok" ? "pub.copied" : "pub.copy")}</button>}
        <button type="button" className="btn btn-danger" disabled={busy} onClick={onClose}>{busy ? t("common.processing") : t("pub.close")}</button>
      </div>
      {state === "fail" && <Alert>{t("manage.copyFail")}</Alert>}
    </>
  );
}
