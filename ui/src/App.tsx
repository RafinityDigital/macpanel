import { useCallback, useEffect, useRef, useState } from "react";
import { ChartColumn, Activity, BookOpen, Boxes, Container, Database, DatabaseBackup, Download, Globe, History, KeyRound, LayoutDashboard, Menu, Monitor, Moon, PanelLeftClose, PanelLeftOpen, Server, Settings as SettingsIcon, Users as UsersIcon, ShieldAlert, ShieldCheck, Sun, Timer, X, type LucideIcon } from "lucide-react";
import { clearSharedPolls } from "./sharedPoll";
import { followMoved, takeQuiet } from "./route";
import { ApiError, UNAUTH, api, errText, get, post, setCsrf, setStepUpHandler } from "./api";
import { NOTE_ID, useReadOnlyLock } from "./readonly";
import { can, homePage, isOperator, mayOpen, myRole, roleKey } from "./role";
import { Alert, Chip, Field, Form, Modal, PageHead, Send, Skeleton, sentence, statusTone, unless, useReply } from "./ui";
import ErrorBoundary from "./ErrorBoundary";
import { loadPublicSettings, setDevicePref, useAccent, usePanelName, usePanelVersion, useSkin, useThemePref } from "./settings";
import { BrandMark, useFavicon } from "./features/appearance/logo";
import { t, useLang, useT, type Key } from "./i18n";
import { showCurrent, useSideTip } from "./features/ui/sideTip";
import GlobalSearch from "./features/search/Search";
import LanguageSelect from "./features/profile/LanguageSelect";
import ProfileMenu from "./features/profile/ProfileMenu";
import { roleTitle } from "./features/roles/model";
import ProcessMenu from "./features/jobs/ProcessMenu";
import AlertMenu from "./features/alerts/AlertMenu";
import RefreshButton from "./features/refresh/RefreshButton";
import { applyMe, clearMe, type MeResp } from "./session";
import { forgetSession, timeLeft } from "./idle";
import IdleWarning from "./features/security/IdleWarning";
import { idleSpan } from "./features/security/model";
import Profile from "./pages/Profile";
import Settings, { TwoFactor } from "./pages/Settings";
import Users from "./pages/Users";
import Account from "./pages/Account";
import Security from "./pages/Security";
import WafPage from "./pages/Waf";
import Docs from "./pages/Docs";
import { dismissJob, elapsedSec, fmtDur, isActive, jobStatusText, jobSummary, lastLineText, syncActiveJobs, useTrackedJobs } from "./jobs";
import { labOutput } from "./serverText";
import { JobSummary } from "./features/jobs/JobDetail";
import Overview from "./pages/Overview";
import Analytics from "./pages/Analytics";
import Monitoring from "./pages/Monitoring";
import Sites from "./pages/Sites";
import Apps from "./pages/Apps";
import Databases from "./pages/Databases";
import Runtimes from "./pages/Runtimes";
import Docker from "./pages/Docker";
import Tasks from "./pages/Tasks";
import Updates from "./pages/Updates";
import ActivityPage from "./pages/Activity";
import Backups from "./pages/Backups";
import RestorePage from "./features/restore/RestorePage";
import System from "./pages/System";

function useTheme() {
  const pref = useThemePref();
  return { pref, next: () => setDevicePref(pref === "system" ? "light" : pref === "light" ? "dark" : "system") };
}

/** Browser tab title "Websites · MacPanel": the history and a row of tabs can be told apart, and a screen reader names the page that is open. */
function usePageTitle(label: string) {
  const name = usePanelName();
  useEffect(() => { document.title = label ? `${label} · ${name}` : name; }, [label, name]);
}

// ---------- sign-in ----------

type LoginNotice = "" | "expired" | "idle" | "logoutFailed";

/** A marker shared between tabs: written on every successful sign-in through the form. */
const SIGNED = "panel-signed";
const tellOtherTabs = () => {
  try {
    localStorage.setItem(SIGNED, String(Date.now()));
  } catch {
    /* storage is blocked: each tab signs in by itself */
  }
};

/** /api/me got no answer (network down, server error): explain it and retry by itself, do not show the sign-in form. */
function Unreachable({ error, busy, onRetry }: { error: string; busy: boolean; onRetry: () => void }) {
  const t = useT();
  const panelName = usePanelName();
  usePageTitle(t("boot.title"));
  return (
    <main className="login" id="main">
      <div className="login-card card">
        <div className="brand">
          <span className="brand-ic">
            <BrandMark size={20} />
          </span>
          <span>{panelName}</span>
        </div>
        <h1>{t("boot.title")}</h1>
        <Alert tone="warn">{sentence(error)}</Alert>
        <p className="small muted">{t("boot.body")}</p>
        <button className="btn btn-primary" aria-disabled={busy} onClick={onRetry}>
          {busy ? t("boot.trying") : t("state.retry")}
        </button>
      </div>
    </main>
  );
}

const loginError = (x: unknown) => (x instanceof ApiError && x.status === 429 ? t("login.locked") : sentence(errText(x)));

function Login({ onDone, notice, idleMin }: { onDone: () => void; notice: LoginNotice; idleMin: number }) {
  const t = useT();
  const panelName = usePanelName();
  const [step, setStep] = useState<"pwd" | "totp">("pwd");
  const [name, setName] = useState("");
  const [pw, setPw] = useState("");
  const [code, setCode] = useState("");
  const [trust, setTrust] = useState(false);
  const said = useReply<"pw" | "code">({ code: ["err.auth.wrong_code"] });
  const [busy, setBusy] = useState(false);
  usePageTitle(t("login.title"));
  const card = useErrorFocus<HTMLDivElement>(said.rest);

  const submitPwd = async () => {
    setBusy(true);
    said.clear();
    try {
      const r = await post<{ csrf: string; trusted?: boolean; no2fa?: boolean }>("/api/auth/login", { name, password: pw });
      setCsrf(r.csrf);
      setPw("");
      if (r.trusted || r.no2fa) {
        onDone();
        return;
      }
      setCode("");
      setStep("totp");
    } catch (x) {
      // The server deliberately does not tell a wrong name from a wrong password; the message names both.
      if (x instanceof ApiError && x.data?.code === "err.auth.login_failed") said.say("pw", t("login.failed"));
      else said.fail(x, loginError(x));
    } finally {
      setBusy(false);
    }
  };
  const submitCode = async () => {
    setBusy(true);
    said.clear();
    try {
      const r = await post<{ csrf: string }>("/api/auth/totp", { code: code.trim(), trust });
      setCsrf(r.csrf);
      onDone();
    } catch (x) {
      // The password step is valid only for a short time. Once it has expired, every code is refused: back to the password.
      const over = x instanceof ApiError && x.status === 401 && x.data?.code === "err.common.not_signed";
      if (over) setStep("pwd");
      said.fail(x, over ? t("login.stepExpired") : loginError(x));
      setCode("");
      setBusy(false);
    }
  };
  return (
    <main className="login" id="main">
      <div className="login-lang"><LanguageSelect signedIn={false} compact /></div>
      <div className="login-card card" ref={card}>
        <div className="brand">
          <span className="brand-ic">
            <BrandMark size={20} />
          </span>
          <span>{panelName}</span>
        </div>
        <h1>{step === "pwd" ? t("login.title") : t("login.title2")}</h1>
        {step === "pwd" && notice && !said.rest && !said.at("pw") && <Alert tone="warn">{t(`login.notice.${notice}`, { span: idleSpan(idleMin) })}</Alert>}
        {step === "pwd" ? (
          <Form key="pwd" onSubmit={submitPwd} className="stack">
            <Field label={t("login.user")} need={!name}>{(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} autoFocus autoComplete="username" placeholder={t("login.user.ph")} value={name} onChange={(e) => setName(e.target.value)} required />}</Field>
            <Field label={t("login.pw")} need={!pw} room={t("login.failed")} reply={said.at("pw")}>{(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} type="password" autoComplete="current-password" placeholder={t("login.pw.ph")} value={pw} onChange={(e) => setPw(e.target.value)} required />}</Field>
            {said.rest && <Alert>{said.rest}</Alert>}
            <Send busy={busy}>{busy ? t("login.checking") : t("login.next")}</Send>
          </Form>
        ) : (
          <Form key="totp" onSubmit={submitCode} className="stack">{/* own keys: without them React reuses the password field, and autoFocus only works on a new one */}
            <p className="muted small">{t("login.code.hint")}</p>
            <Field label={t("login.code")} need={!code.trim()} err={unless(code.trim(), code.trim().length >= 6, t("login.codeShort"))} late reply={said.at("code")}>{(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} autoFocus autoComplete="one-time-code" className="mono code-input" placeholder={t("login.code.ph")} value={code} onChange={(e) => setCode(e.target.value)} required spellCheck={false} />}</Field>
            <label className="check"><input type="checkbox" checked={trust} onChange={(e) => setTrust(e.target.checked)} />{t("login.trust")}</label>
            {said.rest && <Alert>{said.rest}</Alert>}
            <div className="row-end">
              <button type="button" className="btn" onClick={() => { setStep("pwd"); said.clear(); }}>
                {t("login.back")}
              </button>
              <Send busy={busy}>{busy ? t("login.checking") : t("login.title")}</Send>
            </div>
          </Form>
        )}
        <p className="small muted">{t("login.tailnet")}</p>
      </div>
    </main>
  );
}

/** Input refused: the cursor goes back to the secret field (password or code), ready to be typed again. */
function useErrorFocus<T extends HTMLElement>(err: string) {
  const box = useRef<T>(null);
  useEffect(() => {
    if (err) box.current?.querySelector<HTMLInputElement>('input[type="password"], .code-input')?.focus();
  }, [err]);
  return box;
}

function StepUpDialog({ resolve }: { resolve: (ok: boolean) => void }) {
  const t = useT();
  const [pw, setPw] = useState("");
  const said = useReply<"pw">({ pw: ["err.auth.wrong_password"] });
  const box = useErrorFocus<HTMLFormElement>(said.rest);
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true);
    said.clear();
    try {
      await post("/api/auth/stepup", { password: pw });
      resolve(true);
    } catch (x) {
      said.fail(x);
      setPw("");
      setBusy(false);
    }
  };
  return (
    <Modal title={t("stepup.title")} onClose={() => resolve(false)}>
      <Form ref={box} onSubmit={submit} className="stack">
        <p className="small">{t("stepup.body")}</p>
        <Field label={t("login.pw")} need={!pw} reply={said.at("pw")}>{(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} data-autofocus type="password" placeholder={t("login.pw.ph")} value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" maxLength={256} required />}</Field>
        {said.rest && <Alert>{said.rest}</Alert>}
        <div className="row-end">
          <button type="button" className="btn" onClick={() => resolve(false)}>
            {t("common.cancel")}
          </button>
          <Send busy={busy}>{busy ? t("login.checking") : t("stepup.verify")}</Send>
        </div>
      </Form>
    </Modal>
  );
}

/** A tick every 1 s as long as there is something to show (how long a job has been running). */
function useTick(on: boolean) {
  const [, setN] = useState(0);
  useEffect(() => {
    if (!on) return;
    const h = setInterval(() => setN((n) => n + 1), 1000);
    return () => clearInterval(h);
  }, [on]);
}

function JobTray() {
  const t = useT();
  const all = useTrackedJobs();
  const jobs = all.filter((j) => !j.dismissed);
  const anyActive = jobs.some((j) => isActive(j.status));
  useTick(anyActive);
  // Resume the monitoring after the page was reloaded or a job was started from another tab/device.
  useEffect(() => {
    const sync = () => { if (document.visibilityState === "visible") void syncActiveJobs(); }; // background tabs do not ask the server every 5 seconds
    void syncActiveJobs();
    const h = setInterval(sync, 5000);
    document.addEventListener("visibilitychange", sync);
    return () => { clearInterval(h); document.removeEventListener("visibilitychange", sync); };
  }, []);
  // Running jobs are always visible, then fresh results, then the queue. On a phone only two cards, so that the tray does not cover the page.
  const rank = (s: string) => (s === "berjalan" ? 0 : isActive(s) ? 2 : 1);
  const shown = [...jobs].sort((a, b) => rank(a.status) - rank(b.status)).slice(0, matchMedia("(max-width: 760px)").matches ? 2 : 4);
  // Only status changes are announced: the clock and the output line change every second, so the tray itself is not aria-live.
  const news = <p className="sr" role="status">{shown.map((j) => `${j.label}: ${jobStatusText(j.status)}`).join(". ")}</p>;
  if (!jobs.length) return news;
  return (
    <>
      {news}
      <div className="tray" role="region" aria-label={t("tray.aria")}>
        {shown.map((j) => {
          const live = isActive(j.status) ? lastLineText(j.output) : "";
          const failed = !isActive(j.status) && j.status !== "ok" ? j.output : "";
          return (
            <div key={j.id} className="tray-item">
              <div className="tray-top">
                <Chip tone={statusTone(j.status)} busy={j.status === "berjalan"}>
                  {jobStatusText(j.status)}
                </Chip>
                <span className="tray-label" title={j.label}>{j.label}</span>
                {isActive(j.status) && elapsedSec(j) > 0 && <span className="tray-time mono small muted">{fmtDur(elapsedSec(j))}</span>}
                <button data-read className="btn btn-ghost btn-icon btn-sm" onClick={() => dismissJob(j.id)} aria-label={t("tray.hide", { label: j.label })}>
                  <X size={16} aria-hidden="true" />
                </button>
              </div>
              {j.status === "antre" && <p className="small muted tray-note">{t("tray.queuedNote")}</p>}
              {live && <p className="mono small muted tray-live" title={live}>{live}</p>}
              {/* The summary already has the message and its advice; raw output only when there is nothing to summarize. */}
              {failed && (jobSummary(failed, 2).length ? <JobSummary output={failed} compact /> : <pre className="tray-out">{labOutput(failed.slice(-600))}</pre>)}
            </div>
          );
        })}
        {mayOpen("aktivitas") && <a className="tray-all small" href="#/aktivitas">{t("tray.all")}{jobs.length > shown.length ? ` (+${jobs.length - shown.length})` : ""}</a>}
      </div>
    </>
  );
}

// ---------- shell ----------

interface NavItem {
  id: string;
  tk: Key;
  icon: LucideIcon;
}
const GROUPS: { tk: Key; items: NavItem[] }[] = [
  { tk: "nav.overview.group", items: [{ id: "ringkasan", tk: "nav.overview", icon: LayoutDashboard }, { id: "pantau", tk: "nav.monitor", icon: Activity }, { id: "analitik", tk: "nav.analytics", icon: ChartColumn }] },
  { tk: "nav.manage.group", items: [{ id: "website", tk: "nav.websites", icon: Globe }, { id: "aplikasi", tk: "nav.apps", icon: Server }, { id: "database", tk: "nav.databases", icon: Database }, { id: "runtime", tk: "nav.runtimes", icon: Boxes }, { id: "docker", tk: "nav.docker", icon: Container }, { id: "tugas", tk: "nav.tasks", icon: Timer }] },
  { tk: "nav.access.group", items: [{ id: "keamanan", tk: "nav.security", icon: KeyRound }, { id: "waf", tk: "nav.waf", icon: ShieldAlert }, { id: "pengguna", tk: "nav.users", icon: UsersIcon }, { id: "aktivitas", tk: "nav.activity", icon: History }] },
  { tk: "nav.system.group", items: [{ id: "sistem", tk: "nav.system", icon: ShieldCheck }, { id: "backup", tk: "nav.backup", icon: DatabaseBackup }, { id: "pembaruan", tk: "nav.updates", icon: Download }, { id: "pengaturan", tk: "nav.settings", icon: SettingsIcon }, { id: "dokumen", tk: "nav.docs", icon: BookOpen }] },
];
const ALL = [...GROUPS.flatMap((g) => g.items), { id: "profil" } as { id: string }];

/** An address that was copied incompletely ("%E0%A4%A") must not crash the whole panel: it is used as it is. */
const decode = (s: string) => { try { return decodeURIComponent(s); } catch { return s; } };

/** An unknown page = an empty `page` (NotFound), not silently the Overview. */
function parseHash(): { page: string; sub: string; tab: string } {
  followMoved();
  const [page, sub = "", tab = ""] = location.hash.replace(/^#\/?/, "").split("/");
  // The address of the Overview stays behind when somebody signs out there; for a role without that page it means its own first page.
  return { page: page === "" || (page === "ringkasan" && !mayOpen(page)) ? homePage() : ALL.some((n) => n.id === page) ? page : "", sub: decode(sub), tab };
}

const navItem = (page: string) => GROUPS.flatMap((g) => g.items).find((n) => n.id === page);

/** `closed`: the page is there, but not for the role of this account. */
function NotFound({ closed = false }: { closed?: boolean }) {
  const t = useT();
  const home = homePage();
  return (
    <PageHead
      title={t(closed ? "nf.closed" : "nf.title")}
      desc={closed ? t("nf.closedD", { role: roleTitle(myRole()) }) : t("nf.body", { path: decode(location.hash) })}
      action={<a className="btn btn-primary" href={`#/${home}`}>{t("nf.go", { page: t(navItem(home)!.tk) })}</a>}
    />
  );
}

/** What is shown to a role that an admin made, in one sentence above every page. */
function RoleNote() {
  const t = useT();
  const sites = can("view");
  const dbs = can("dbBackup", "dbUsers");
  return <Alert tone="ok">{t(`manage.role.${sites && dbs ? "both" : sites ? "sites" : dbs ? "dbs" : "logins"}`, { role: roleTitle(myRole()) })}</Alert>;
}

function Shell({ role, onLogout }: { user: string; role: string; onLogout: () => void }) {
  const t = useT();
  const app = useRef<HTMLDivElement>(null);
  useReadOnlyLock(app, role === "viewer", t("common.readOnly"));
  const panelName = usePanelName();
  const version = usePanelVersion();
  // The request made at page load can come before the login form, and its answer then has no version.
  useEffect(() => { void loadPublicSettings(); }, []);
  const look = `${useSkin()}|${useAccent()}|${useThemePref()}`;
  useFavicon(look);
  const theme = useTheme();
  const [route, setRoute] = useState(parseHash());
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("panel-collapsed") === "1");
  const [sheet, setSheet] = useState(false);
  const side = useRef<HTMLElement>(null);
  const menuBtn = useRef<HTMLButtonElement>(null);
  // The menu drawer on a phone = a dialog: the focus moves in, the rest is `inert`, Esc closes it, the focus returns to its button.
  useEffect(() => {
    if (!sheet) return;
    const nav = side.current;
    const wide = matchMedia("(min-width: 761px)"); // the screen was rotated or widened: the drawer is a normal sidebar again
    const onWide = () => { if (wide.matches) setSheet(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setSheet(false); };
    nav?.querySelector<HTMLElement>(".sheet-close")?.focus();
    document.body.classList.add("modal-open");
    document.addEventListener("keydown", esc);
    wide.addEventListener("change", onWide);
    return () => {
      document.body.classList.remove("modal-open");
      document.removeEventListener("keydown", esc);
      wide.removeEventListener("change", onWide);
      const at = document.activeElement;
      if (at === document.body || nav?.contains(at)) menuBtn.current?.focus();
    };
  }, [sheet]);
  useEffect(() => {
    const h = () => {
      setRoute(parseHash());
      if (takeQuiet()) return;
      setSheet(false);
      document.getElementById("main")?.focus();
      window.scrollTo(0, 0);
    };
    addEventListener("hashchange", h);
    return () => removeEventListener("hashchange", h);
  }, []);
  useEffect(() => {
    localStorage.setItem("panel-collapsed", collapsed ? "1" : "0");
  }, [collapsed]);
  useEffect(() => { showCurrent(side.current); }, [route.page, role, collapsed, sheet]);
  const names = useSideTip(collapsed);

  const ThemeIcon = theme.pref === "dark" ? Moon : theme.pref === "light" ? Sun : Monitor;
  const themeLabel = t(theme.pref === "dark" ? "theme.dark" : theme.pref === "light" ? "theme.light" : "theme.system");
  const page = (() => {
    if (route.page && !mayOpen(route.page, role)) return <NotFound closed={isOperator()} />;
    switch (route.page) {
      case "pantau": return <Monitoring />;
      case "analitik": return <Analytics />;
      case "website": return <Sites sub={route.sub} tab={route.tab} />;
      case "aplikasi": return <Apps sub={route.sub} />;
      case "database": return <Databases sub={route.sub} />;
      case "runtime": return <Runtimes sub={route.sub} />;
      case "docker": return <Docker goto={(id) => { location.hash = `#/${id}`; }} />;
      case "tugas": return <Tasks sub={route.sub} />;
      case "sistem": return <System sub={route.sub} />;
      case "backup": return route.sub === "pulihkan" ? <RestorePage /> : <Backups sub={route.sub} />;
      case "pembaruan": return <Updates sub={route.sub} />;
      case "aktivitas": return <ActivityPage />;
      case "pengaturan": return <Settings sub={route.sub} />;
      case "keamanan": return <Security />;
      case "waf": return <WafPage sub={route.sub} />;
      case "pengguna": return <Users sub={route.sub} tab={route.tab} />;
      case "profil": return <Profile />;
      case "dokumen": return <Docs sub={route.sub} />;
      case "ringkasan": return <Overview />;
      default: return <NotFound />;
    }
  })();
  const here = navItem(route.page);
  usePageTitle(t(here ? here.tk : route.page === "profil" ? "profile.mine" : "nf.title"));

  return (
    <div ref={app} className={`app ${collapsed ? "is-collapsed" : ""} ${sheet ? "sheet-open" : ""}`}>
      <a href="#main" className="skip" inert={sheet} onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>
        {t("common.skip")}
      </a>
      <nav className="side" ref={side} aria-label={t("common.nav")} {...names.handlers}>
        <div className="side-top">
          <span className="brand">
            <span className="brand-ic">
              <BrandMark size={18} />
            </span>
            <span className="brand-text">{panelName}</span>
          </span>
          <button data-read className="btn btn-ghost btn-icon sheet-close" onClick={() => setSheet(false)} aria-label={t("common.menu.close")}>
            <X size={18} aria-hidden="true" />
          </button>
        </div>
        <div className="side-scroll">
          {GROUPS.filter((g) => g.items.some((n) => mayOpen(n.id, role))).map((g) => (
            <div key={g.tk} className="side-group">
              <p className="side-label">{t(g.tk)}</p>
              <ul>
                {g.items.filter((n) => mayOpen(n.id, role)).map((n) => (
                  <li key={n.id}>
                    <a href={`#/${n.id}`} className={route.page === n.id ? "on" : ""} aria-current={route.page === n.id ? "page" : undefined} onClick={() => setSheet(false)}>
                      <n.icon size={20} aria-hidden="true" />
                      <span className="side-text">{t(n.tk)}</span>
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <div className="side-bottom">
          <button data-read className="side-collapse" onClick={() => setCollapsed((c) => !c)} aria-expanded={!collapsed} aria-label={collapsed ? t("common.expand") : t("common.collapse.aria")}>
            {collapsed ? <PanelLeftOpen size={20} aria-hidden="true" /> : <PanelLeftClose size={20} aria-hidden="true" />}
            <span className="side-text">{t(collapsed ? "common.expand.short" : "common.collapse")}</span>
          </button>
          {version && role !== "operator" && <a className="side-ver mono" href="#/pengaturan/tentang" title={version} aria-label={t("common.version", { v: version })} onClick={() => setSheet(false)}>{version}</a>}
        </div>
      </nav>
      {names.tip}
      <div className="col" inert={sheet}>
        <header className="top">
          <button data-read ref={menuBtn} className="btn btn-ghost btn-icon menu-btn" onClick={() => setSheet(true)} aria-label={t("common.menu.open")} aria-expanded={sheet}>
            <Menu size={20} aria-hidden="true" />
          </button>
          <GlobalSearch role={role} />
          <span className="top-info" />
          <div className="top-actions">
            <RefreshButton />
            {role !== "operator" && <AlertMenu />}
            <ProcessMenu />
            <button data-read className="btn theme-btn" onClick={theme.next} aria-label={t("theme.aria", { name: themeLabel })} title={t("theme.aria", { name: themeLabel })}>
              <ThemeIcon size={18} aria-hidden="true" />
              <span className="btn-text">{themeLabel}</span>
            </button>
            <ProfileMenu role={role} onLogout={onLogout} />
          </div>
        </header>
        <main id="main" className="main" tabIndex={-1}>
          {role !== "admin" && <div id={NOTE_ID} className="viewer-note">{role === "operator" ? <RoleNote /> : <Alert tone="warn">{t("manage.viewer")}</Alert>}</div>}
          <ErrorBoundary resetKey={`${route.page}/${route.sub}/${route.tab}`}>{page}</ErrorBoundary>
        </main>
      </div>
      <button data-read className="scrim-side" aria-label={t("common.menu.close")} tabIndex={-1} onClick={() => setSheet(false)} />
      <JobTray />
    </div>
  );
}

function ForcedChange({ onLogout }: { onLogout: () => void }) {
  const t = useT();
  const panelName = usePanelName();
  usePageTitle(t("settings.acct.pwTitle"));
  return (
    <main id="main" className="forced" tabIndex={-1}>
      <div className="stack">
        <h1>{t("forced.title", { name: panelName })}</h1>
        <Alert tone="warn">{t("forced.body")}</Alert>
        <Account forced onDone={() => location.reload()} />
        <TwoFactor />
        <div className="row-end">
          <button className="btn" onClick={onLogout}>{t("common.logout")}</button>
        </div>
      </div>
    </main>
  );
}

export default function App() {
  const lang = useLang();
  useEffect(() => { document.documentElement.lang = lang; }, [lang]); // index.html contains "id"; the stored or the browser language can differ
  const [user, setUser] = useState<string | null | undefined>(undefined);
  const [role, setRoleState] = useState("admin");
  const [stepUp, setStepUp] = useState<null | ((ok: boolean) => void)>(null);
  const [mustChange, setMustChange] = useState(false);
  const [notice, setNotice] = useState<LoginNotice>("");
  const [idleMin, setIdleMin] = useState(0);
  const [boot, setBoot] = useState<{ error: string; busy: boolean }>({ error: "", busy: false });
  const [tries, setTries] = useState(0);
  const signedIn = useRef(false);
  const pending = useRef<null | ((ok: boolean) => void)>(null);
  /** Only 401 means "not signed in". A server error or a broken network is no reason to ask for the password: the session may still be valid. */
  const loadMe = useCallback(async (apply: (r: MeResp) => { role: string; mustChange: boolean }) => {
    setBoot((b) => ({ ...b, busy: true }));
    try {
      const r = await get<MeResp>("/api/me");
      const s = apply(r);
      setMustChange(s.mustChange);
      setRoleState(s.role);
      signedIn.current = true;
      setNotice("");
      setUser(r.user);
      setBoot({ error: "", busy: false });
    } catch (e) {
      const out = e instanceof ApiError && e.status === 401;
      if (out) setUser(null);
      setBoot({ error: out ? "" : errText(e), busy: false });
    }
  }, []);
  useEffect(() => {
    setStepUpHandler(() => new Promise<boolean>((resolve) => {
      const done = (ok: boolean) => { pending.current = null; setStepUp(null); resolve(ok); };
      pending.current = done;
      setStepUp(() => done);
    }));
    const un = () => {
      pending.current?.(false); // the password dialog must not stay on top of the sign-in page
      if (signedIn.current) {
        const left = timeLeft();
        const idle = left?.why === "idle" && left.sec <= 5; // the server counts from the last refresh, so it can be a few seconds ahead
        setNotice(idle ? "idle" : "expired");
        setIdleMin(left ? left.limit / 60 : 0);
      }
      signedIn.current = false;
      forgetSession();
      clearSharedPolls();
      clearMe();
      setUser(null);
    };
    addEventListener(UNAUTH, un);
    return () => removeEventListener(UNAUTH, un);
  }, []);
  useEffect(() => { void loadMe((r) => applyMe(r)); }, [tries, loadMe]);
  // Signing in from another tab replaces the cookie that all tabs use: a tab waiting at the sign-in form signs in too, to its own page, and one that is still
  // open fetches the new CSRF token.
  useEffect(() => {
    const on = (e: StorageEvent) => { if (e.key === SIGNED) setTries((n) => n + 1); };
    addEventListener("storage", on);
    return () => removeEventListener("storage", on);
  }, []);
  // Recovers by itself: retries every 5 seconds and when the network comes back. `boot` is a new object on every failure, so the delay starts again.
  useEffect(() => {
    if (!boot.error || boot.busy) return;
    const again = () => setTries((n) => n + 1);
    const h = setTimeout(again, 5000);
    addEventListener("online", again);
    return () => { clearTimeout(h); removeEventListener("online", again); };
  }, [boot]);
  const logout = useCallback(async () => {
    signedIn.current = false;
    let failed = false;
    try { await api("POST", "/api/auth/logout", {}); } catch (e) { failed = !(e instanceof ApiError && e.status === 401); /* 401: the session is over anyway */ }
    setNotice(failed ? "logoutFailed" : "");
    forgetSession();
    clearSharedPolls();
    clearMe();
    setUser(null);
  }, []);
  if (user === undefined && boot.error) return <Unreachable error={boot.error} busy={boot.busy} onRetry={() => setTries((n) => n + 1)} />;
  if (user === undefined)
    return (
      <main className="sk-boot" id="main">
        <Skeleton />
      </main>
    );
  return (
    <ErrorBoundary>
      {user && mustChange ? <ForcedChange onLogout={logout} /> : user ? <Shell key={roleKey()} user={user} role={role} onLogout={logout} /> : <Login onDone={() => { tellOtherTabs(); setUser(undefined); void loadMe((r) => applyMe(r)); }} notice={notice} idleMin={idleMin} />}
      {stepUp && <StepUpDialog resolve={stepUp} />}
      {/* Last, so that it is on top of any other dialog that is open. */}
      {user && <IdleWarning onLogout={logout} />}
    </ErrorBoundary>
  );
}
