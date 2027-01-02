import { useState, type ReactNode } from "react";
import { CircleUserRound, KeyRound, PanelsTopLeft, Plus } from "lucide-react";
import { t, useT } from "../i18n";
import { errText, fmtTime, get, post } from "../api";
import { goTab } from "../route";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, Field, Form, FormEnd, Modal, PageHead, Send, State, TabPanel, Tabs, unless, useLoad, useReply } from "../ui";
import { hasDevicePref, setDevicePref, setPublicSettings, useServerTheme, useThemePref, usePanelName, type Pref } from "../settings";
import AboutCard from "../features/about/AboutCard";
import AppearanceCard from "../features/appearance/AppearanceCard";
import NotifyCard from "../features/notify/NotifyCard";
import TelegramCard from "../features/notify/TelegramCard";
import WeeklyCard from "../features/notify/WeeklyCard";
import DomainSection from "../features/domain/DomainSection";
import PublicDomainCard from "../features/publicdomain/PublicDomainCard";
import ThresholdsCard from "../features/hardware/ThresholdsCard";
import { ConnectAgent } from "../features/tokens/ConnectAgent";
import { ActionNote } from "../features/ui/ActionNote";
import { QrCode } from "../features/ui/QrCode";
import { useNoteExpire } from "../features/ui/useExpire";
import { useLanding } from "../features/ui/useLanding";
import { useOnceGuard } from "../features/ui/useOnceGuard";
import { useRefocus } from "../features/ui/useRefocus";
import UninstallCard from "../features/uninstall/UninstallCard";
import SetupHealth, { SetupLink } from "../features/setup/SetupHealth";

const THEMES: { id: Pref; key: string }[] = [
  { id: "system", key: "theme.system" },
  { id: "light", key: "theme.light" },
  { id: "dark", key: "theme.dark" },
];

type Note = { tone: "ok" | "bad"; text: string } | null;

async function copy(v: string, set: (n: Note) => void, what: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(v);
    set({ tone: "ok", text: t("settings.copied", { what }) });
    return true;
  } catch {
    set({ tone: "bad", text: t("settings.copyFail") });
    return false;
  }
}

// ---------- Panel: name and theme ----------
function PanelCard() {
  const t = useT();
  const q = useLoad(() => get<{ name: string; theme: Pref; can_edit: boolean }>("/api/settings"));
  const name = usePanelName();
  const pref = useThemePref();
  const serverTheme = useServerTheme();
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const said = useReply<"name">({ name: ["err.settings.panel_name_140_characters"] });
  const canEdit = q.data?.can_edit ?? false;
  const save = async (body: { name?: string; theme?: string }, done: string) => {
    setBusy(true);
    setNote(null);
    said.clear();
    try {
      setPublicSettings(await post<{ name: string; theme: string }>("/api/settings", body));
      if (body.name !== undefined) setDraft(null); // changing the theme does not discard the name being typed
      setNote({ tone: "ok", text: done });
    } catch (x) {
      if (!said.fail(x)) setNote({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  const shown = draft ?? name;
  return (
    <Card title={t("settings.panel.title")} icon={PanelsTopLeft}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        <div className="stack">
          {note && <Alert tone={note.tone}>{note.text}</Alert>}
          <Form className="stack" onSubmit={() => save({ name: shown }, t("settings.name.saved"))}>
            <Field label={t("settings.name.label")} hint={canEdit ? t("settings.name.hint.edit") : t("settings.name.hint.ro")} need={!shown.trim()} err={unless(shown.trim(), /^[\p{L}\p{N}][\p{L}\p{N} _.&'-]{0,39}$/u, t("settings.name.bad"))} reply={said.at("name")}>
              {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} placeholder="MacPanel" value={shown} maxLength={40} disabled={!canEdit} onChange={(e) => setDraft(e.target.value)} required />}
            </Field>
            <FormEnd why={!canEdit ? t("settings.name.hint.ro") : shown === name && t("form.clean")} ready={t("form.unsaved")}>
              <Send busy={busy}>{busy ? t("settings.saving") : t("settings.name.save")}</Send>
            </FormEnd>
          </Form>
          <div className="stack">
            <span className="field-label">{t("settings.theme.device")}</span>
            <div className="seg" role="group" aria-label={t("settings.theme.device")}>
              {THEMES.map((th) => (
                <button data-own key={th.id} type="button" className={`seg-btn ${pref === th.id ? "on" : ""}`} aria-pressed={pref === th.id} onClick={() => setDevicePref(th.id)}>
                  {t(th.key)}
                </button>
              ))}
            </div>
            <p className="small muted">
              {t("settings.theme.local")}{" "}
              {hasDevicePref() && (
                <button data-own type="button" className="btn btn-ghost" onClick={() => setDevicePref(null)}>
                  {t("settings.theme.reset")}
                </button>
              )}
            </p>
          </div>
          <Field label={t("settings.theme.default")} hint={t("settings.theme.defaultHint")}>
            {(id, dd) => (
              <select id={id} aria-describedby={dd} value={serverTheme} disabled={!canEdit || busy} onChange={(e) => save({ theme: e.target.value }, t("settings.theme.defaultSaved"))}>
                {THEMES.map((th) => (
                  <option key={th.id} value={th.id}>
                    {t(th.key)}
                  </option>
                ))}
              </select>
            )}
          </Field>
        </div>
      </State>
    </Card>
  );
}

// ---------- 2FA ----------
const LOW_CODES = 2; // number of recovery codes left at which they need to be replaced; the panel has no button yet to create new ones

/** No `qr` = the running panel predates the QR code (the new UI is installed, the program has not been restarted yet). */
interface Setup2FA { secret: string; qr?: string[] }

export function TwoFactor() {
  const t = useT();
  const q = useLoad(() => get<{ enabled: boolean; recovery_left: number }>("/api/me/2fa"));
  const [note, setNote] = useState<Note>(null);
  const [setup, setSetup] = useState<Setup2FA | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  useNoteExpire(note, () => setNote(null));
  useRefocus();
  const [off, setOff] = useState(false);
  const [busy, setBusy] = useState(false);
  const start = async () => {
    setBusy(true);
    setNote(null);
    try {
      setSetup(await post<Setup2FA>("/api/me/2fa/setup", {}));
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  const on = q.data?.enabled;
  return (
    <Card title={t("settings.2fa.title")} action={q.data ? <Chip tone={on ? "ok" : "warn"}>{on ? t("settings.on") : t("settings.off")}</Chip> : undefined}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        <div className="stack">
          <ActionNote note={note} focus={note?.tone === "ok"} />
          {on ? (
            <>
              <p className="small muted">{t("settings.2fa.onText", { left: q.data?.recovery_left ?? "" })}</p>
              {(q.data?.recovery_left ?? LOW_CODES + 1) <= LOW_CODES && <Alert tone="warn">{t("settings.2fa.low", { n: q.data!.recovery_left })}</Alert>}
              <div className="row-end">
                <button data-own className="btn btn-danger-ghost" onClick={() => setOff(true)}>
                  {t("settings.2fa.disable")}
                </button>
              </div>
            </>
          ) : (
            <>
              <Alert tone="warn">{t("settings.2fa.offWarn")}</Alert>
              <div className="row-end">
                <button data-own className="btn btn-primary" disabled={busy} onClick={start}>
                  {busy ? t("settings.preparing") : t("settings.2fa.enable")}
                </button>
              </div>
            </>
          )}
        </div>
      </State>
      {setup && <EnableDialog setup={setup} onClose={() => setSetup(null)} onDone={(c) => { setSetup(null); setCodes(c); q.reload(); }} />}
      {codes && <CodesDialog codes={codes} onClose={() => setCodes(null)} />}
      {off && <DisableDialog onClose={() => setOff(false)} onDone={() => { setOff(false); q.reload(); setNote({ tone: "ok", text: t("settings.2fa.disabledDone") }); }} />}
    </Card>
  );
}

/** A code of the app or a recovery code: something is missing, or it is shorter than the shortest of them. */
const codeCheck = (code: string) => ({ need: !code.trim(), err: unless(code.trim(), code.trim().length >= 6, t("login.codeShort")), late: true });

function EnableDialog({ setup, onClose, onDone }: { setup: Setup2FA; onClose: () => void; onDone: (codes: string[]) => void }) {
  const t = useT();
  const [code, setCode] = useState("");
  const said = useReply<"code">({ code: ["err.auth.wrong_code"] });
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note>(null);
  const submit = async () => {
    setBusy(true);
    said.clear();
    try {
      const r = await post<{ recovery_codes: string[] }>("/api/me/2fa/enable", { code: code.trim() });
      onDone(r.recovery_codes);
    } catch (x) {
      said.fail(x);
      setBusy(false);
    }
  };
  return (
    <Modal title={t("settings.2fa.enable")} onClose={onClose} wide={!!setup.qr}>
      <Form className="stack" onSubmit={submit}>
        {setup.qr && <p className="small">{t("settings.2fa.scan")}</p>}
        <div className={setup.qr ? "qr-setup" : "stack"}>
          {setup.qr && <QrCode rows={setup.qr} label={t("settings.2fa.qrAlt")} />}
          <div className="stack">
            <p className="small muted">{t(setup.qr ? "settings.2fa.keyHelp" : "settings.2fa.setupHelp")}</p>
            <div className="row">
              <code className="mono" style={{ wordBreak: "break-all" }}>{setup.secret}</code>
              <button data-own type="button" className="btn" onClick={() => copy(setup.secret, setNote, t("settings.copy.key"))}>
                {t("settings.copy")}<span className="sr"> {t("settings.copy.key")}</span>
              </button>
            </div>
            {note && <Alert tone={note.tone}>{note.text}</Alert>}
            <Field label={t("settings.2fa.code")} hint={t("settings.2fa.codeHint")} {...codeCheck(code)} reply={said.at("code")}>
              {(id, dd, bad) => <input data-own id={id} aria-describedby={dd} aria-invalid={bad} data-autofocus inputMode="numeric" autoComplete="one-time-code" className="mono code-input" placeholder="123456" value={code} onChange={(e) => setCode(e.target.value)} required />}
            </Field>
          </div>
        </div>
        {said.rest && <Alert>{said.rest}</Alert>}
        <FormEnd>
          <button data-own type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <Send data-own busy={busy}>{busy ? t("login.checking") : t("settings.activate")}</Send>
        </FormEnd>
      </Form>
    </Modal>
  );
}

function CodesDialog({ codes, onClose }: { codes: string[]; onClose: () => void }) {
  const t = useT();
  const [note, setNote] = useState<Note>(null);
  const once = useOnceGuard(onClose);
  return (
    <Modal title={t("settings.codes.title")} onClose={once.tryClose}>
      <div className="stack">
        <Alert tone="warn">{t("settings.codes.warn")}</Alert>
        <ul className="list mono">
          {codes.map((c) => (
            <li key={c} className="list-row">
              {c}
            </li>
          ))}
        </ul>
        {note && <Alert tone={note.tone}>{note.text}</Alert>}
        {once.warn && <Alert>{t("settings.once.unsaved")}</Alert>}
        <div className="row-end">
          <button data-own className="btn" data-autofocus onClick={async () => { if (await copy(codes.join("\n"), setNote, t("settings.codes.name"))) once.onCopied(); }}>
            {t("settings.copyAll")}
          </button>
          <button data-own className="btn btn-primary" onClick={onClose}>
            {t("settings.savedIt")}
          </button>
        </div>
      </div>
    </Modal>
  );
}

function DisableDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const t = useT();
  const [pw, setPw] = useState("");
  const [code, setCode] = useState("");
  const said = useReply();
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true);
    said.clear();
    try {
      await post("/api/me/2fa/disable", { password: pw, code: code.trim() });
      onDone();
    } catch (x) {
      said.fail(x);
      setBusy(false);
    }
  };
  return (
    <Modal title={t("settings.2fa.disable")} onClose={onClose}>
      <Form className="stack" onSubmit={submit} autoComplete="off">
        <p className="small muted">{t("settings.2fa.disableHelp")}</p>
        <Field label={t("login.pw")} need={!pw}>{(id, dd, bad) => <input data-own id={id} aria-describedby={dd} aria-invalid={bad} type="password" data-autofocus autoComplete="current-password" placeholder={t("login.pw.ph")} value={pw} onChange={(e) => setPw(e.target.value)} required />}</Field>
        <Field label={t("settings.2fa.codeOrRecovery")} {...codeCheck(code)}>{(id, dd, bad) => <input data-own id={id} aria-describedby={dd} aria-invalid={bad} autoComplete="one-time-code" className="mono code-input" placeholder="123456" value={code} onChange={(e) => setCode(e.target.value)} required />}</Field>
        {said.rest && <Alert>{said.rest}</Alert>}
        <FormEnd>
          <button data-own type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <Send data-own tone="danger" busy={busy}>{busy ? t("login.checking") : t("settings.2fa.disable")}</Send>
        </FormEnd>
      </Form>
    </Modal>
  );
}

// ---------- Token API ----------
interface Tok {
  id: number;
  name: string;
  prefix: string;
  scope: string;
  created: number;
  expires: number;
  last_used: number;
  last_ip: string;
}
const SCOPE_KEY: Record<string, string> = { read: "settings.scope.read", operate: "settings.scope.operate", full: "settings.scope.full" };
const scopeLabel = (s: string) => (SCOPE_KEY[s] ? t(SCOPE_KEY[s]) : s);
const SCOPE_TONE: Record<string, "ok" | "warn" | "bad"> = { read: "ok", operate: "warn", full: "bad" };

function Tokens() {
  const t = useT();
  const q = useLoad(() => get<{ tokens: Tok[]; max: number }>("/api/me/tokens"));
  const [adding, setAdding] = useState(false);
  const [note, setNote] = useState<Note>(null);
  const [made, setMade] = useState<{ token: string; scope: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const [rev, setRev] = useState<Tok | null>(null);
  const list = q.data?.tokens ?? [];
  const max = q.data?.max ?? 10;
  const full = list.length >= max;
  return (
    <Card
      title={t("settings.tok.title")}
      icon={KeyRound}
      action={list.length > 0 && <button className="btn btn-primary" aria-describedby={full ? "tok-full" : undefined} disabled={full} onClick={() => setAdding(true)}><Plus size={18} aria-hidden="true" />{t("settings.tok.create")}</button>}
    >
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        <div className="stack">
          <p className="small muted">
            {t("settings.tok.i1")}<span className="mono">panelctl</span>{t("settings.tok.i2")}<span className="mono">Authorization: Bearer</span>{t("settings.tok.i3")}
          </p>
          <ActionNote note={note} focus={note?.tone === "ok"} />
          {list.length === 0 ? (
            <EmptyState kind="start" compact icon={KeyRound} title={t("settings.tok.none")} desc={t("empty.tok.d")} action={{ label: t("settings.tok.create"), icon: Plus, onClick: () => setAdding(true) }} />
          ) : (
            <div className="tbl-wrap">
              <table className="tbl tbl-stack">
                <caption className="sr">{t("settings.tok.title")}</caption>
                <thead>
                  <tr>
                    <th scope="col">{t("settings.tok.col.name")}</th>
                    <th scope="col">{t("settings.tok.level")}</th>
                    <th scope="col">{t("settings.tok.col.used")}</th>
                    <th scope="col">{t("settings.tok.col.until")}</th>
                    <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((tk) => (
                    <tr key={tk.id}>
                      <th scope="row"><span className="wrap-any">{tk.name}</span><span className="mono small muted block">{tk.prefix}…</span></th>
                      <td data-label={t("settings.tok.level")}><Chip tone={SCOPE_TONE[tk.scope] ?? "mute"}>{scopeLabel(tk.scope)}</Chip></td>
                      <td data-label={t("settings.tok.col.used")}>{tk.last_used ? fmtTime(tk.last_used) : t("settings.tok.never")}{!!tk.last_used && tk.last_ip && <span className="mono small muted block">{tk.last_ip}</span>}</td>
                      <td data-label={t("settings.tok.col.until")}>{fmtTime(tk.expires)}</td>
                      <td className="cell-end"><button className="btn btn-sm btn-danger-ghost" onClick={() => setRev(tk)}>{t("settings.revoke")}<span className="sr"> {tk.name}</span></button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {full && <p id="tok-full" className="small muted">{t("settings.tok.full", { n: max })}</p>}
          <ConnectAgent />
        </div>
      </State>
      {adding && <CreateToken onClose={() => setAdding(false)} onMade={(m) => { setAdding(false); setMade(m); void q.reload(); }} />}
      {made && <MadeDialog made={made} onClose={() => setMade(null)} />}
      {rev && (
        <ConfirmDialog
          title={t("settings.tok.revokeTitle")}
          body={<>{t("settings.tok.revokeBody", { name: rev.name })}</>}
          word={rev.name}
          verb={t("settings.revoke")}
          onClose={() => setRev(null)}
          onConfirm={async () => {
            await post("/api/me/tokens/revoke", { id: rev.id });
            setRev(null);
            await q.reload();
            setNote({ tone: "ok", text: t("settings.tok.revoked", { name: rev.name }) });
          }}
        />
      )}
    </Card>
  );
}

function CreateToken({ onClose, onMade }: { onClose: () => void; onMade: (made: { token: string; scope: string }) => void }) {
  const t = useT();
  const [name, setName] = useState("");
  const [scope, setScope] = useState("operate");
  const [days, setDays] = useState("90");
  const [busy, setBusy] = useState(false);
  const said = useReply<"name">({ name: ["err.auth.token_name_140_characters"] });
  const create = async () => {
    setBusy(true);
    said.clear();
    try {
      onMade(await post<{ token: string; scope: string }>("/api/me/tokens", { name: name.trim(), scope, days: Number(days) }));
    } catch (x) {
      said.fail(x);
      setBusy(false);
    }
  };
  return (
    <Modal title={t("settings.tok.create")} onClose={onClose} wide>
      <Form className="stack" onSubmit={create}>
        {said.rest && <Alert>{said.rest}</Alert>}
        <div className="grid2">
          <Field label={t("settings.tok.name")} hint={t("settings.tok.nameHint")} need={!name.trim()} err={unless(name.trim(), /^[A-Za-z0-9][A-Za-z0-9 _.-]{0,39}$/, t("settings.tok.namePattern"))} room={t("settings.tok.namePattern")} reply={said.at("name")}>
            {(id, dd, bad) => <input id={id} data-autofocus aria-describedby={dd} aria-invalid={bad} placeholder={t("settings.tok.namePh")} value={name} maxLength={40} onChange={(e) => setName(e.target.value)} required autoComplete="off" />}
          </Field>
          <Field label={t("settings.tok.level")} hint={t(`settings.tok.can.${scope}`)}>
            {(id, dd) => (
              <select id={id} aria-describedby={dd} value={scope} onChange={(e) => setScope(e.target.value)}>
                <option value="read">{t("settings.scope.read")}</option>
                <option value="operate">{t("settings.scope.operate")}</option>
                <option value="full">{t("settings.scope.full")}</option>
              </select>
            )}
          </Field>
          <Field label={t("settings.tok.validity")}>
            {(id) => (
              <select id={id} value={days} onChange={(e) => setDays(e.target.value)}>
                <option value="7">{t("fmt.day", { n: 7 })}</option>
                <option value="30">{t("fmt.day", { n: 30 })}</option>
                <option value="90">{t("fmt.day", { n: 90 })}</option>
                <option value="365">{t("fmt.day", { n: 365 })}</option>
              </select>
            )}
          </Field>
        </div>
        <FormEnd>
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <Send busy={busy}>{busy ? t("settings.creating") : t("settings.tok.create")}</Send>
        </FormEnd>
      </Form>
    </Modal>
  );
}

function MadeDialog({ made, onClose }: { made: { token: string; scope: string }; onClose: () => void }) {
  const t = useT();
  const [note, setNote] = useState<Note>(null);
  const once = useOnceGuard(onClose);
  return (
    <Modal title={t("settings.tok.made")} onClose={once.tryClose} wide>
      <div className="stack">
        <Alert tone="warn">{t("settings.tok.madeWarn")}</Alert>
        <div className="row">
          <code className="mono" style={{ wordBreak: "break-all" }}>{made.token}</code>
        </div>
        <p className="small muted">
          {t("settings.tok.m1")}<span className="mono">~/.config/macpanel/token</span>{t("settings.tok.m2")}<span className="mono">panelctl whoami</span>{t("settings.tok.m3", { scope: scopeLabel(made.scope) })}
        </p>
        {note && <Alert tone={note.tone}>{note.text}</Alert>}
        {once.warn && <Alert>{t("settings.once.unsaved")}</Alert>}
        <div className="row-end">
          <button className="btn" data-autofocus onClick={async () => { if (await copy(made.token, setNote, t("settings.tok.name2"))) once.onCopied(); }}>
            {t("settings.tok.copyToken")}
          </button>
          <button className="btn btn-primary" onClick={onClose}>
            {t("settings.savedIt")}
          </button>
        </div>
      </div>
    </Modal>
  );
}

// Labels are read at render time (getter) so that they follow the active language. `also`: older addresses of one card, still used by links elsewhere in the panel and in the guide.
const TABS: { id: string; label: string; also?: string[]; body: (sub: string) => ReactNode }[] = [
  {
    id: "umum",
    get label() { return t("settings.tab.general"); },
    body: () => (
      <>
        <PanelCard />
        <AppearanceCard />
        <SetupLink />
        <Card title={t("settings.me.title")} icon={CircleUserRound}><p className="small muted">{t("settings.me.text")}<a href="#/profil">{t("profile.mine")}</a>.</p></Card>
      </>
    ),
  },
  {
    id: "domain",
    also: ["domain-publik"],
    get label() { return t("settings.tab.domain"); },
    body: () => (
      <>
        <DomainSection />
        <div id="domain-publik" className="swap-anchor"><PublicDomainCard /></div>
      </>
    ),
  },
  {
    id: "notifikasi",
    get label() { return t("settings.tab.notify"); },
    body: () => (
      <>
        <NotifyCard />
        <TelegramCard />
        <WeeklyCard />
        <ThresholdsCard />
      </>
    ),
  },
  { id: "token", get label() { return t("settings.tab.token"); }, body: () => <Tokens /> },
  {
    id: "tentang",
    also: ["uninstall"],
    get label() { return t("settings.tab.about"); },
    body: (sub) => (
      <>
        <AboutCard />
        <UninstallCard focus={sub === "uninstall"} />
      </>
    ),
  },
];

/** The active tab is always read from the address, so a reload, the Back button, and links to one card work. */
export default function Settings({ sub = "" }: { sub?: string }) {
  const t = useT();
  useRefocus();
  useLanding("domain-publik", sub === "domain-publik"); // PD_LINK, from the Public and Deploy tabs of a site
  if (sub === "pemasangan") return <SetupHealth />;
  const tab = TABS.find((x) => x.id === sub || x.also?.includes(sub)) ?? TABS[0];
  return (
    <>
      <PageHead title={t("nav.settings")} desc={t("settings.page.desc")} />
      <Tabs tabs={TABS} value={tab.id} onChange={(id) => goTab(`#/pengaturan/${id}`)} label={t("settings.tabs")} />
      <TabPanel id={tab.id}>{tab.body(sub)}</TabPanel>
    </>
  );
}
