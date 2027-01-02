import { useEffect, useState } from "react";
import { Globe } from "lucide-react";
import { errText, get, post } from "../../api";
import { Alert, Card, Chip, EmptyState, Field, FormEnd, Modal, Send, State, useLoad, useReply } from "../../ui";
import { useT } from "../../i18n";
import { PD_LINK } from "../publicdomain/model";
import { AttackCard } from "../waf/AttackCard";
import { BodyCard } from "../waf/BodyCard";
import type { Urgent } from "../waf/guard";
import { useNoteExpire } from "../ui/useExpire";
import { hostOf } from "./copies";
import { FixedForm, FixedOpen, KindPicker, ackText, type FixedInfo, type Kind } from "./FixedAddress";
import { IsolateCard, IsolateOption, isolateShown, type Isolation } from "./IsolateCard";
import { PublicAuth, type PublicAuthInfo } from "./PublicAuth";
import { PublicCheck } from "./PublicCheck";
import { AllCut, OpenNote, TempWait } from "./PublicState";

/** `reach`: whether the internet can find the address already; null = that could not be asked. */
type Tunnel = { site: string; active: boolean; url: string; expires: number; seconds_left: number; forever?: boolean; adjustable?: boolean; kind?: Kind; host?: string; reach?: boolean | null; wait_since?: number };
type PublicInfo = FixedInfo & { installed: boolean; ttl_default: number; ttl_min: number; ttl_max: number; tunnel: Tunnel | null; active_total: number; https?: boolean; auth?: PublicAuthInfo; urgent?: Urgent };

const TTLS = [30, 60, 120, 240, 480, 1440];
const FOREVER = 0;

/** The time limit as the server wants it. */
const timeBody = (ttl: number) => (ttl === FOREVER ? { forever: true } : { ttl_min: ttl });

function dur(m: number, t: ReturnType<typeof useT>) {
  if (m < 60) {
    return t("pub.min", { n: m });
  }
  return m % 60 === 0 ? t("pub.h", { h: m / 60 }) : t("pub.hm", { h: Math.floor(m / 60), m: m % 60 });
}

function Times({ info }: { info: PublicInfo }) {
  const t = useT();
  return (
    <>
      {TTLS.filter((m) => m >= info.ttl_min && m <= info.ttl_max).map((m) => (
        <option key={m} value={m}>{dur(m, t)}</option>
      ))}
      <option value={FOREVER}>{t("pub.forever")}</option>
    </>
  );
}

function left(sec: number, t: ReturnType<typeof useT>) {
  const m = Math.max(0, Math.ceil(sec / 60));
  return dur(m, t);
}

/** Visitors over http are sent to https. Turning that off says first what it means. */
function HttpsSwitch({ name, on, forced, busy, onSet }: { name: string; on: boolean; /** the public address asks for a password, which never goes over http */ forced: boolean; busy: boolean; onSet: (on: boolean) => void }) {
  const t = useT();
  const [ask, setAsk] = useState(false);
  return (
    <div className="set-row part">
      <div>
        <h3 id="pub-https" className="h3">{t("pub.https")}</h3>
        <p id="pub-https-d" className="small muted">{t(forced ? "guard.pub.https" : on ? "pub.https.d" : "pub.https.offD")}</p>
      </div>
      <button type="button" role="switch" aria-checked={on} aria-labelledby="pub-https" aria-describedby="pub-https-d" disabled={busy || forced} className={`switch ${on ? "on" : ""}`} onClick={() => (on ? setAsk(true) : onSet(true))}>
        <span className="switch-knob" />
      </button>
      {ask && (
        <Modal title={t("pub.https.askT", { name })} onClose={() => setAsk(false)}>
          <div className="stack">
            <ul className="bullets">
              <li>{t("pub.https.ask1")}</li>
              <li>{t("pub.https.ask2")}</li>
              <li>{t("pub.https.ask3")}</li>
            </ul>
            <div className="row-end">
              <button data-read type="button" className="btn" data-autofocus onClick={() => setAsk(false)}>{t("common.cancel")}</button>
              <button type="button" className="btn btn-danger" onClick={() => { setAsk(false); onSet(false); }}>{t("pub.https.go")}</button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}

export function PublicAccess({ name, tabs }: { name: string; /** the tabs that this site has */ tabs?: readonly string[] }) {
  const t = useT();
  const { data, error, loading, reload } = useLoad(() => get<PublicInfo>(`/api/sites/${name}/public`), [name]);
  const iso = useLoad(() => get<Isolation>(`/api/sites/${name}/isolate`), [name]);
  const [boxed, setBoxed] = useState(true); // isolate the site before it is opened
  const [kind, setKind] = useState<Kind>("temp");
  const [picked, setTtl] = useState<number | null>(null);
  const [next, setNext] = useState(""); // the new time limit of an open tunnel, "" = not chosen
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string; /** a switch in the settings card answers there, not in the card above it */ set?: boolean } | null>(null);
  useNoteExpire(msg, () => setMsg(null));
  const said = useReply<"host">({ host: ["lab.public.name_taken", "lab.public.host_used", "lab.public.host_reserved", "lab.public.bad_host"] });
  const [copied, setCopied] = useState(false);
  const ttl = picked ?? (data?.ttl_default || 120); // never "no limit" unless somebody picks it
  const active = !!data?.tunnel;
  const reach = data?.tunnel?.reach;
  const waiting = !!data?.tunnel?.url && reach === false;
  const cut = data?.urgent?.level === "cut"; // no address leads here now, and none can be opened
  const maint = data?.urgent?.level === "maint";
  const closed = !!data?.installed && !active && !cut; // it can be opened from here
  const locked = !!data?.auth && (data.auth.on || data.auth.site);
  const exposed = active || cut;
  const [boxCard, setBoxCard] = useState(""); // of this site. Once there it stays: what became of a click is told in it
  useEffect(() => { if (isolateShown(iso.data, exposed)) setBoxCard(name); }, [iso.data, exposed, name]);
  const choice = iso.data?.state === "off"; // nothing to choose when it is isolated already, or cannot be
  const more = { ...(data?.real_data ? { real_data: true } : {}), ...(choice ? { isolate: boxed } : {}) };
  const option = choice && <IsolateOption on={boxed} busy={busy} onSet={setBoxed} />;
  useEffect(() => {
    if (!active) {
      return;
    }
    const id = window.setInterval(reload, 15000);
    return () => window.clearInterval(id);
  }, [active, reload]);
  const act = async (path: string, body: object, ok: string) => {
    const set = path === "https" || path === "auth";
    setBusy(true);
    setMsg(null);
    said.clear();
    try {
      await post(`/api/sites/${name}/public/${path}`, body);
      setMsg({ tone: "ok", text: ok, set });
      if (!set) { // a switch says nothing about what was filled in to open the site
        setAck(false);
        setNext("");
      }
      reload();
      if (path === "on" || path === "fixed") void iso.reload(); // opening a site isolates it
    } catch (x) {
      if (!(path === "fixed" && said.fail(x))) setMsg({ tone: "bad", text: errText(x), set });
    } finally {
      setBusy(false);
    }
  };
  const copy = (u: string) => {
    // Without HTTPS there is no navigator.clipboard at all: do not throw a silent error, say that it has to be copied by hand.
    Promise.resolve()
      .then(() => navigator.clipboard.writeText(u))
      .then(() => {
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1500);
      })
      .catch(() => setMsg({ tone: "bad", text: t("manage.copyFail") }));
  };
  const note = msg && <Alert tone={msg.tone}>{msg.text}</Alert>;
  return (
    <State loading={loading && !data} error={error} stale={!!data} onRetry={reload}>
      {closed && <PublicCheck name={name} tabs={tabs} again={`${data.auth?.on} ${iso.data?.state}`} />}
      {data && (
        <Card title={t("pub.title")}>
          {!data.installed && (
            <EmptyState kind="off" compact icon={Globe} title={t("pub.notInstalled")} desc={t("manage.pub.off.d")} action={{ label: t("pub.openApps"), href: "#/aplikasi/cloudflared" }} />
          )}
          {data.installed && cut && <AllCut />}
          {data.installed && !cut && data.tunnel?.kind === "fixed" && (
            <FixedOpen url={data.tunnel.url} active={data.tunnel.active && reach !== false} busy={busy} note={<OpenNote maint={maint} locked={locked} open={t("pub.fx.warnActive")} />} onClose={() => void act("off", {}, t("pub.closed"))} />
          )}
          {data.installed && !cut && data.tunnel && data.tunnel.kind !== "fixed" && (
            <>
              {(!waiting || maint) && <OpenNote maint={maint} locked={locked} open={t("pub.warnActive")} />}
              {waiting ? (
                <TempWait url={data.tunnel.url} since={data.tunnel.wait_since ?? 0} forever={!!data.tunnel.forever} />
              ) : (
                <dl className="kv pub-kv">
                  <div>
                    <dt>{t("pub.address")}</dt>
                    <dd className="mono">
                      {data.tunnel.url ? <a className="row-link wrap-any" href={data.tunnel.url} target="_blank" rel="noopener noreferrer">{data.tunnel.url}</a> : t("pub.waiting")}
                    </dd>
                  </div>
                  <div>
                    <dt>{t("pub.remaining")}</dt>
                    <dd className="row">
                      <Chip tone="warn">{t("pub.public")}</Chip>
                      <span>{data.tunnel.forever ? t("pub.forever") : left(data.tunnel.seconds_left, t)}</span>
                    </dd>
                  </div>
                </dl>
              )}
              {!data.tunnel.url && <p className="small muted">{t("pub.connecting")}</p>}
              {data.tunnel.url && reach === null && <p className="small muted">{t("guard.wait.unknown")}</p>}
              {waiting ? null : data.tunnel.adjustable ? (
                <>
                  <div className="pub-time">
                    <Field label={t("pub.change")}>
                      {(id) => (
                        <select id={id} aria-describedby="pub-change-d" value={next} disabled={busy} onChange={(e) => setNext(e.target.value)}>
                          <option value="" disabled>{t("pub.pick")}</option>
                          <Times info={data} />
                        </select>
                      )}
                    </Field>
                    <button type="button" className="btn" disabled={busy || next === ""} onClick={() => act("time", timeBody(Number(next)), t("pub.changed"))}>{t("pub.apply")}</button>
                  </div>
                  <p id="pub-change-d" className="small muted">{t(next === String(FOREVER) ? "pub.foreverHint" : "pub.changeHint")}</p>
                </>
              ) : (
                data.tunnel.active && data.tunnel.url && <p className="small muted">{t("pub.old")}</p>
              )}
              <div className="row">
                {data.tunnel.url && (
                  <button data-read type="button" className="btn" onClick={() => copy(data.tunnel!.url)}>
                    {copied ? t("pub.copied") : t("pub.copy")}
                  </button>
                )}
                <button type="button" className="btn btn-danger" disabled={busy} onClick={() => act("off", {}, t("pub.closed"))}>
                  {busy ? t("common.processing") : t("pub.close")}
                </button>
              </div>
            </>
          )}
          {closed && maint && <OpenNote maint locked={locked} open="" />}
          {closed && data.real_data && <Alert tone="warn">{t("pub.realData", { host: hostOf(data.real_data) })}</Alert>}
          {closed && <p className="small muted">{t("pub.intro")}</p>}
          {closed && <KindPicker value={kind} example={`${name}.${data.domain?.domain || t("settings.pd.ph")}`} onPick={setKind} />}
          {closed && kind === "fixed" && (
            <FixedForm name={name} info={data} locked={locked} busy={busy} reply={said.at("host")} extra={option} onOpen={(host) => void act("fixed", { host, ack: true, ...more }, t("pub.fx.opened"))} />
          )}
          {closed && kind === "temp" && (
            <>
              <ul className="pub-list small muted">
                <li>{t("pub.pt1")}</li>
                <li>{t(locked ? "guard.pub.locked" : "pub.pt2")}</li>
                <li>{t("pub.pt3")}</li>
              </ul>
              <Field label={t("pub.ttl")} hint={t(ttl === FOREVER ? "pub.foreverHint" : "pub.ttlHint")}>
                {(id, dd) => (
                  <select id={id} aria-describedby={dd} value={ttl} onChange={(e) => setTtl(Number(e.target.value))}>
                    <Times info={data} />
                  </select>
                )}
              </Field>
              {option}
              <label className="check">
                <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
                {ackText(data, t)}
              </label>
              <FormEnd className="form-end form-end-start" lacks={[!ack && t("form.ack")]}>
                <Send type="button" busy={busy} onClick={() => act("on", { ...timeBody(ttl), ack: true, ...more }, t("pub.opened"))}>
                  {busy ? t("pub.starting") : t("pub.open")}
                </Send>
              </FormEnd>
            </>
          )}
          {closed && data.active_total > 0 && <p className="small muted">{t("pub.others", { n: data.active_total })}</p>}
          {!!data.domain?.leftover?.length && (
            <Alert tone="warn">{t("pub.left", { names: data.domain.leftover.join(", ") })} <a href={PD_LINK}>{t("pub.fx.settings")}</a></Alert>
          )}
          {!msg?.set && note}
        </Card>
      )}
      {data?.installed && <AttackCard name={name} open={active} />}
      {data && (boxCard === name || (exposed && !!iso.error)) && <IsolateCard name={name} q={iso} open={active} onChanged={() => void iso.reload()} />}
      {data?.installed && <BodyCard name={name} open={exposed} />}
      {data?.installed && (data.https !== undefined || data.auth) && (
        <Card title={t("guard.pub.set")}>
          {data.https !== undefined && (
            <HttpsSwitch name={name} on={data.https || !!data.auth?.on} forced={!!data.auth?.on} busy={busy} onSet={(on) => void act("https", { on }, t(on ? "pub.https.on" : "pub.https.off"))} />
          )}
          {data.auth && (
            <PublicAuth name={name} auth={data.auth} open={active && !cut} busy={busy} onSet={(on) => void act("auth", { on }, t(on ? "guard.pa.nowOn" : "guard.pa.nowOff"))} onReload={reload} />
          )}
          {msg?.set && note}
        </Card>
      )}
    </State>
  );
}
