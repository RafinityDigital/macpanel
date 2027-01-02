import { useEffect, useRef, useState, type ReactNode } from "react";
import { Cloud, ExternalLink, Globe } from "lucide-react";
import { errText, get, post } from "../../api";
import { clock, useT } from "../../i18n";
import { errMsg } from "../../serverText";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, Field, Form, FormEnd, Modal, Send, State, unless, useLoad, useReply } from "../../ui";
import { ActionNote } from "../ui/ActionNote";
import { useNoteExpire } from "../ui/useExpire";
import { CF_DASH, cleanDomain, leftBehind, linkState, otherNameservers, validDomain, type PublicDomain } from "./model";

// Icons: Cloud = Cloudflare, which carries these addresses; Globe = nothing is open on the internet yet; ExternalLink = opens a new tab.

const WATCH_MS = 3000; // while the owner approves in another tab

/** A sentence with a link to the dashboard of Cloudflare at {link}. */
function WithDash({ k, args = {} }: { k: string; args?: Record<string, string> }) {
  const t = useT();
  const [before, after] = t(k, { ...args, link: "\n" }).split("\n");
  return <>{before}<a href={CF_DASH} target="_blank" rel="noopener noreferrer">{CF_DASH.replace("https://", "")}</a>{after}</>;
}

/** How to move a domain to Cloudflare. */
function Move({ domain, names }: { domain: string; names: string[] }) {
  const t = useT();
  return (
    <div className="howto" role="status">
      <p><strong>{t("settings.pd.mv.title", { domain })}</strong></p>
      <p className="small wrap-any">{names.length > 0 ? t("settings.pd.mv.now", { names: names.join(", ") }) : t("settings.pd.mv.what")}</p>
      <ol className="dns-steps small">
        <li><WithDash k="settings.pd.mv.s1" args={{ domain }} /></li>
        <li>{t("settings.pd.mv.s2")}</li>
        <li>{t("settings.pd.mv.s3")}</li>
        <li>{t("settings.pd.mv.s4")}</li>
      </ol>
    </div>
  );
}

function Hosts({ d }: { d: PublicDomain }) {
  const t = useT();
  return (
    <section className="stack part">
      <h3 className="h3">{t("settings.pd.sites")}</h3>
      {d.hosts.length === 0 ? (
        <EmptyState kind="start" compact icon={Globe} title={t("settings.pd.none.t")} desc={t("settings.pd.none.d")} action={{ label: t("settings.pd.none.go"), href: "#/website", primary: false }} />
      ) : (
        <ul className="list">
          {d.hosts.map((h) => (
            <li key={h.site} className="list-row">
              <span>
                <strong className="block">{h.site}</strong>
                {h.url && <a className="mono small wrap-any" href={h.url} target="_blank" rel="noopener noreferrer">{h.url}<span className="sr"> {t("dev.sd.newTab")}</span></a>}
              </span>
              <span className="row">
                {!h.ready && d.state === "ready" && <Chip tone="warn">{t("settings.pd.site.wait")}</Chip>}
                <a className="btn btn-sm" href={`#/website/${h.site}/publik`}>{t("settings.pd.site.set")}<span className="sr"> {h.site}</span></a>
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

type Note = { tone: "ok" | "bad" | "warn"; text: string } | null;

/** The card "Public domain" in Settings: one next step in every state. */
export default function PublicDomainCard() {
  const t = useT();
  const q = useLoad(() => get<PublicDomain>("/api/public/domain"));
  const d = q.data;
  const [typed, setTyped] = useState("");
  const [moving, setMoving] = useState<{ domain: string; names: string[] } | null>(null);
  const [busy, setBusy] = useState<"" | "set" | "login" | "hook">("");
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const [dlg, setDlg] = useState<"" | "remove" | "hook">("");
  const link = d && (d.state === "login" || d.state === "broken") ? linkState(d) : "";
  const reload = q.reload;

  // The owner approves in another tab: this page looks by itself and moves on.
  useEffect(() => {
    if (link !== "open") return;
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible") void reload();
    }, WATCH_MS);
    return () => window.clearInterval(id);
  }, [link, reload]);

  // lab may drop a link whose time is over, so the page remembers that there was one.
  const [asked, setAsked] = useState(false);
  const [behind, setBehind] = useState<string[]>([]); // still at Cloudflare after disconnecting
  const state = d?.state;
  const domain = d?.domain ?? "";
  const before = useRef(state);
  useEffect(() => {
    if (link === "open") setAsked(true);
    if (state === "none" || state === "ready") setAsked(false);
    if (state === "ready" && (before.current === "login" || before.current === "broken")) setNote({ tone: "ok", text: t("settings.pd.login.done", { domain }) });
    before.current = state;
  }, [link, state, domain, t]);

  const act = async (what: "login" | "hook", path: "/api/public/domain/login" | "/api/public/hook", body: object, done: string) => {
    setBusy(what);
    setNote(null);
    try {
      await post(path, body);
      if (done) setNote({ tone: "ok", text: done });
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
    }
    await reload();
    setBusy("");
  };
  const login = () => act("login", "/api/public/domain/login", {}, "");
  const setHook = async (on: boolean) => {
    await act("hook", "/api/public/hook", on ? { on, ack: true } : { on }, t(on ? "settings.pd.hook.done" : "settings.pd.hook.closed"));
    setDlg("");
  };

  const said = useReply<"domain">({ domain: ["err.sites.public_domain_name", "lab.public.not_main_domain", "lab.public.local_name", "lab.public.bad_domain"] });
  const name = cleanDomain(typed);
  const again = moving !== null && moving.domain === name;
  const save = async () => {
    setBusy("set");
    setNote(null);
    said.clear();
    try {
      await post("/api/public/domain", { domain: name });
      setMoving(null);
      setTyped("");
      setNote({ tone: "ok", text: t("settings.pd.saved", { domain: name }) });
    } catch (e) {
      const names = otherNameservers(e);
      setMoving(names && { domain: name, names });
      if (!names) {
        if (!said.fail(e)) setNote({ tone: "bad", text: errText(e) });
      } else if (again) setNote({ tone: "warn", text: t("settings.pd.mv.still") });
    }
    await reload();
    setBusy("");
  };

  const start = (label: string): ReactNode => (
    <button type="button" className="btn btn-primary" disabled={busy !== ""} onClick={() => void login()}>{busy === "login" ? t("settings.pd.login.starting") : label}</button>
  );
  const drop = (label: string): ReactNode => <button type="button" className={state === "login" ? "btn" : "btn btn-danger-ghost"} disabled={busy !== ""} onClick={() => setDlg("remove")}>{label}</button>;

  return (
    <Card title={t("settings.pd.title")} icon={Cloud}>
      <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
        {d && (
          <div className="stack">
            <p className="small muted">{t("settings.pd.desc")}</p>
            <ActionNote note={note} focus={note?.tone === "ok"} />
            {d.leftover.length > 0 && <Alert tone="warn"><WithDash k="settings.pd.left" args={{ names: d.leftover.join(", ") }} /></Alert>}
            {behind.length > 0 && <Alert tone="warn"><WithDash k="settings.pd.rm.left" args={{ names: behind.join(", ") }} /></Alert>}
            {!d.installed ? (
              <EmptyState kind="off" compact icon={Cloud} title={t("pub.notInstalled")} desc={t("settings.pd.needs")} action={{ label: t("pub.openApps"), href: "#/aplikasi/cloudflared" }} />
            ) : d.state === "none" ? (
              <Form className="stack" autoComplete="off" onSubmit={() => { if (validDomain(name) && !busy) void save(); }}>
                <Field label={t("settings.pd.label")} hint={t("settings.pd.hint")} need={!typed.trim()} err={unless(typed.trim(), validDomain(name), t("settings.pd.badName"))} late reply={said.at("domain")}>
                  {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} required className="mono" inputMode="url" autoCapitalize="none" spellCheck={false} placeholder={t("settings.pd.ph")} value={typed} maxLength={260} disabled={busy !== ""} onChange={(e) => setTyped(e.target.value)} />}
                </Field>
                {moving && again && <Move {...moving} />}
                <FormEnd>
                  <Send busy={busy !== ""}>{busy === "set" ? t("settings.pd.checking") : t(again ? "settings.pd.mv.again" : "settings.pd.save")}</Send>
                </FormEnd>
              </Form>
            ) : (
              <>
                {d.state === "broken" && (
                  <>
                    <Alert>{d.message ? errMsg(d.message) : domain ? t("settings.pd.broken.t", { domain }) : t("settings.pd.broken.any")}</Alert>
                    <p className="small">{t(domain ? "settings.pd.broken.d" : "settings.pd.broken.reset")}</p>
                  </>
                )}
                {d.state === "login" && <p>{t("settings.pd.login.intro", { domain })}</p>}
                {link === "open" ? (
                  <>
                    <ol className="dns-steps small">
                      <li>{t("settings.pd.login.s1")}</li>
                      <li>{t("settings.pd.login.s2", { domain })}</li>
                      <li>{t("settings.pd.login.s3")}</li>
                    </ol>
                    <div className="row">
                      <a className="btn btn-primary" href={d.login.url} target="_blank" rel="noopener noreferrer">
                        <ExternalLink size={18} aria-hidden="true" />
                        {t("settings.pd.login.open")}<span className="sr"> {t("dev.sd.newTab")}</span>
                      </a>
                      {drop(t(d.state === "login" ? "settings.pd.other" : "settings.pd.rm"))}
                    </div>
                    <p className="small muted" role="status">
                      {t("settings.pd.login.waiting")} {d.login.expires > 0 && t("settings.pd.login.until", { time: clock(new Date(d.login.expires * 1000)) })}
                    </p>
                  </>
                ) : (
                  d.state !== "ready" && (
                    <>
                      {d.state === "login" && d.message !== "" && <Alert tone="warn">{errMsg(d.message)}</Alert>}
                      {(link === "over" || asked) && d.message === "" && busy !== "login" && <Alert tone="warn">{t("settings.pd.login.expired")}</Alert>}
                      <div className="row">
                        {domain && start(t(d.state === "broken" ? "settings.pd.broken.go" : "settings.pd.login.start"))}
                        {drop(t(d.state === "login" ? "settings.pd.other" : "settings.pd.rm"))}
                      </div>
                    </>
                  )
                )}
                {d.state === "ready" && <Ready d={d} busy={busy !== ""} onHook={(on) => (on ? setDlg("hook") : void setHook(false))} />}
                {d.state === "broken" && d.hosts.length > 0 && <Hosts d={d} />}
                {d.state === "ready" && <div className="row-end">{drop(t("settings.pd.rm.t", { domain }))}</div>}
              </>
            )}
          </div>
        )}
      </State>
      {d && dlg === "hook" && (
        <Modal title={t("settings.pd.hook.askT")} onClose={() => setDlg("")}>
          <div className="stack">
            <p className="wrap-any">{t("settings.pd.hook.askD", { url: d.hook.url || t("settings.pd.hook.t") })}</p>
            <div className="row-end">
              <button data-read type="button" className="btn" disabled={busy !== ""} onClick={() => setDlg("")}>{t("common.cancel")}</button>
              <button type="button" className="btn btn-primary" disabled={busy !== ""} onClick={() => void setHook(true)}>{busy === "hook" ? t("common.processing") : t("settings.pd.hook.go")}</button>
            </div>
          </div>
        </Modal>
      )}
      {d && dlg === "remove" && (
        <ConfirmDialog
          title={domain ? t("settings.pd.rm.t", { domain }) : t("settings.pd.rm")}
          body={
            <ul className="bullets">
              {d.hosts.length > 0 && <li>{t("settings.pd.rm.sites", { n: d.hosts.length })}</li>}
              {d.hook.on && <li>{t("settings.pd.rm.hook")}</li>}
              <li>{t(d.state === "login" ? "settings.pd.rm.early" : "settings.pd.rm.dns")}</li>
              {d.state !== "login" && <li>{t("settings.pd.rm.keep")}</li>}
            </ul>
          }
          word={domain || t("settings.pd.rm")}
          verb={t("settings.pd.rm")}
          onClose={() => setDlg("")}
          onConfirm={async () => {
            const r = await post<{ output?: string }>("/api/public/domain/remove", { confirm: domain });
            setBehind(leftBehind(r));
            await reload();
            setNote({ tone: "ok", text: domain ? t("settings.pd.rm.done", { domain }) : t("settings.pd.rm.doneAny") });
          }}
        />
      )}
    </Card>
  );
}

function Ready({ d, busy, onHook }: { d: PublicDomain; busy: boolean; onHook: (on: boolean) => void }) {
  const t = useT();
  const up = d.tunnel.running ? d.tunnel.connected : false;
  const idle = !d.tunnel.running && d.hosts.length === 0 && !d.hook.on; // nothing to carry: after Stop on the Apps page, for example
  return (
    <>
      <dl className="kv">
        <div><dt>{t("settings.pd.row.domain")}</dt><dd className="mono wrap-any">{d.domain}</dd></div>
        <div><dt>{t("settings.pd.row.conn")}</dt><dd><Chip tone={up ? "ok" : up === false && !idle ? "bad" : "mute"}>{t(up ? "settings.pd.conn.ok" : idle ? "settings.pd.conn.idle" : up === false ? "settings.pd.conn.bad" : "settings.pd.conn.unknown")}</Chip></dd></div>
      </dl>
      {d.message !== "" && <Alert tone="warn">{errMsg(d.message)}</Alert>}
      {up === false && <p className="small">{t(idle ? "settings.pd.conn.idleHelp" : "settings.pd.conn.help")}</p>}
      <Hosts d={d} />
      <div className="set-row part">
        <div>
          <h3 id="pd-hook" className="h3">{t("settings.pd.hook.t")}</h3>
          <p id="pd-hook-d" className="small muted">{t(d.hook.on ? "settings.pd.hook.on" : "settings.pd.hook.off")}</p>
        </div>
        <button type="button" role="switch" aria-checked={d.hook.on} aria-labelledby="pd-hook" aria-describedby="pd-hook-d" disabled={busy} className={`switch ${d.hook.on ? "on" : ""}`} onClick={() => onHook(!d.hook.on)}>
          <span className="switch-knob" />
        </button>
      </div>
    </>
  );
}
