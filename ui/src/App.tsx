import { useCallback, useEffect, useRef, useState } from "react";
import { Activity, BookOpen, Boxes, Container, Database, DatabaseBackup, Download, Globe, History, KeyRound, LayoutDashboard, Menu, Monitor, Moon, PanelLeftClose, PanelLeftOpen, Server, Settings as SettingsIcon, Users as UsersIcon, ShieldCheck, Sun, Timer, X, type LucideIcon } from "lucide-react";
import { clearSharedPolls } from "./sharedPoll";
import { followMoved, takeQuiet } from "./route";
import { ApiError, UNAUTH, api, errText, get, post, setCsrf, setStepUpHandler } from "./api";
import { Skeleton, Alert, Chip, Field, Modal, sentence, statusTone } from "./ui";
import ErrorBoundary from "./ErrorBoundary";
import { setDevicePref, useAccent, usePanelName, useSkin, useThemePref } from "./settings";
import { BrandMark, useFavicon } from "./features/appearance/logo";
import { t, useT, type Key } from "./i18n";
import GlobalSearch from "./features/search/Search";
import LanguageSelect from "./features/profile/LanguageSelect";
import ProfileMenu from "./features/profile/ProfileMenu";
import ProcessMenu from "./features/jobs/ProcessMenu";
import AlertMenu from "./features/alerts/AlertMenu";
import RefreshButton from "./features/refresh/RefreshButton";
import { applyMe, clearMe, type MeResp } from "./session";
import Profile from "./pages/Profile";
import Settings, { TwoFactor } from "./pages/Settings";
import Users from "./pages/Users";
import Account from "./pages/Account";
import Security from "./pages/Security";
import Docs from "./pages/Docs";
import { dismissJob, elapsedSec, fmtDur, isActive, jobStatusText, lastLineText, syncActiveJobs, useTrackedJobs } from "./jobs";
import { JobSummary } from "./features/jobs/JobDetail";
import Overview from "./pages/Overview";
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

// ---------- masuk ----------

type LoginNotice = "" | "expired" | "logoutFailed";

/** /api/me tidak terjawab (jaringan putus, server galat): jelaskan dan coba lagi sendiri, jangan tampilkan formulir masuk. */
function Unreachable({ error, busy, onRetry }: { error: string; busy: boolean; onRetry: () => void }) {
  const t = useT();
  const panelName = usePanelName();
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
        <button className="btn btn-primary" disabled={busy} onClick={onRetry}>
          {busy ? t("boot.trying") : t("state.retry")}
        </button>
      </div>
    </main>
  );
}

/** Server sengaja tidak membedakan nama yang salah dari kata sandi yang salah; pesannya menyebut keduanya. */
const loginError = (x: unknown) => (x instanceof ApiError && x.status === 429 ? t("login.locked") : x instanceof ApiError && x.data?.code === "err.auth.login_failed" ? t("login.failed") : sentence(errText(x)));

function Login({ onDone, notice }: { onDone: () => void; notice: LoginNotice }) {
  const t = useT();
  const panelName = usePanelName();
  const [step, setStep] = useState<"pwd" | "totp">("pwd");
  const [name, setName] = useState("");
  const [pw, setPw] = useState("");
  const [code, setCode] = useState("");
  const [trust, setTrust] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const submitPwd = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr("");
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
      setErr(loginError(x));
    } finally {
      setBusy(false);
    }
  };
  const submitCode = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr("");
    try {
      const r = await post<{ csrf: string }>("/api/auth/totp", { code: code.trim(), trust });
      setCsrf(r.csrf);
      onDone();
    } catch (x) {
      // Tahap kata sandi hanya berlaku sebentar. Bila sudah habis, kode apa pun ditolak: kembali ke kata sandi.
      const over = x instanceof ApiError && x.status === 401 && x.data?.code === "err.common.not_signed";
      if (over) setStep("pwd");
      setErr(over ? t("login.stepExpired") : loginError(x));
      setCode("");
      setBusy(false);
    }
  };
  return (
    <main className="login" id="main">
      <div className="login-lang"><LanguageSelect signedIn={false} compact /></div>
      <div className="login-card card">
        <div className="brand">
          <span className="brand-ic">
            <BrandMark size={20} />
          </span>
          <span>{panelName}</span>
        </div>
        <h1>{step === "pwd" ? t("login.title") : t("login.title2")}</h1>
        {step === "pwd" && notice && !err && <Alert tone="warn">{t(`login.notice.${notice}`)}</Alert>}
        {step === "pwd" ? (
          <form onSubmit={submitPwd} className="stack">
            <Field label={t("login.user")}>{(id) => <input id={id} autoFocus autoComplete="username" placeholder={t("login.user.ph")} value={name} onChange={(e) => setName(e.target.value)} required />}</Field>
            <Field label={t("login.pw")}>{(id) => <input id={id} type="password" autoComplete="current-password" placeholder={t("login.pw.ph")} value={pw} onChange={(e) => setPw(e.target.value)} required />}</Field>
            {err && <Alert>{err}</Alert>}
            <button className="btn btn-primary" disabled={busy || !name || !pw}>
              {busy ? t("login.checking") : t("login.next")}
            </button>
          </form>
        ) : (
          <form onSubmit={submitCode} className="stack">
            <p className="muted small">{t("login.code.hint")}</p>
            <Field label={t("login.code")}>{(id) => <input id={id} autoFocus autoComplete="one-time-code" className="mono code-input" placeholder={t("login.code.ph")} value={code} onChange={(e) => setCode(e.target.value)} required spellCheck={false} />}</Field>
            <label className="check"><input type="checkbox" checked={trust} onChange={(e) => setTrust(e.target.checked)} />{t("login.trust")}</label>
            {err && <Alert>{err}</Alert>}
            <div className="row-end">
              <button type="button" className="btn" onClick={() => { setStep("pwd"); setErr(""); }}>
                {t("login.back")}
              </button>
              <button className="btn btn-primary" disabled={busy || code.trim().length < 6}>
                {busy ? t("login.checking") : t("login.title")}
              </button>
            </div>
          </form>
        )}
        <p className="small muted">{t("login.tailnet")}</p>
      </div>
    </main>
  );
}

function StepUpDialog({ resolve }: { resolve: (ok: boolean) => void }) {
  const t = useT();
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr("");
    try {
      await post("/api/auth/stepup", { password: pw });
      resolve(true);
    } catch (x) {
      setErr(errText(x));
      setPw("");
      setBusy(false);
    }
  };
  return (
    <Modal title={t("stepup.title")} onClose={() => resolve(false)}>
      <form onSubmit={submit} className="stack">
        <p className="small">{t("stepup.body")}</p>
        <Field label={t("login.pw")}>{(id) => <input id={id} data-autofocus type="password" placeholder={t("login.pw.ph")} value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" maxLength={256} required />}</Field>
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          <button type="button" className="btn" onClick={() => resolve(false)}>
            {t("common.cancel")}
          </button>
          <button className="btn btn-primary" disabled={busy || !pw}>
            {busy ? t("login.checking") : t("stepup.verify")}
          </button>
        </div>
      </form>
    </Modal>
  );
}

/** Detik yang berdetak tiap 1 dtk selama ada yang perlu ditampilkan (lama job berjalan). */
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
  // Pulihkan pemantauan setelah halaman dimuat ulang atau job dimulai dari tab/perangkat lain.
  useEffect(() => {
    void syncActiveJobs();
    const h = setInterval(() => void syncActiveJobs(), 5000);
    return () => clearInterval(h);
  }, []);
  if (!jobs.length) return null;
  // Yang sedang berjalan selalu terlihat, lalu hasil yang baru selesai, lalu antrean. Di HP hanya dua kartu, supaya baki tidak menutupi halaman.
  const rank = (s: string) => (s === "berjalan" ? 0 : isActive(s) ? 2 : 1);
  const shown = [...jobs].sort((a, b) => rank(a.status) - rank(b.status)).slice(0, matchMedia("(max-width: 760px)").matches ? 2 : 4);
  return (
    <div className="tray" aria-live="polite" aria-label={t("tray.aria")}>
      {shown.map((j) => {
        const live = isActive(j.status) ? lastLineText(j.output) : "";
        return (
          <div key={j.id} className="tray-item">
            <div className="tray-top">
              <Chip tone={statusTone(j.status)} busy={j.status === "berjalan"}>
                {jobStatusText(j.status)}
              </Chip>
              <span className="tray-label" title={j.label}>{j.label}</span>
              {isActive(j.status) && elapsedSec(j) > 0 && <span className="tray-time mono small muted">{fmtDur(elapsedSec(j))}</span>}
              <button className="btn btn-ghost btn-icon btn-sm" onClick={() => dismissJob(j.id)} aria-label={t("tray.hide", { label: j.label })}>
                <X size={16} aria-hidden="true" />
              </button>
            </div>
            {j.status === "antre" && <p className="small muted tray-note">{t("tray.queuedNote")}</p>}
            {live && <p className="mono small muted tray-live" title={live}>{live}</p>}
            {!isActive(j.status) && j.status !== "ok" && j.output && <JobSummary output={j.output} compact />}
            {!isActive(j.status) && j.status !== "ok" && j.output && <pre className="tray-out">{j.output.slice(-600)}</pre>}
          </div>
        );
      })}
      <a className="tray-all small" href="#/aktivitas">{t("tray.all")}{jobs.length > shown.length ? ` (+${jobs.length - shown.length})` : ""}</a>
    </div>
  );
}

// ---------- kerangka ----------

interface NavItem {
  id: string;
  tk: Key;
  icon: LucideIcon;
}
const GROUPS: { tk: Key; items: NavItem[] }[] = [
  { tk: "nav.overview.group", items: [{ id: "ringkasan", tk: "nav.overview", icon: LayoutDashboard }, { id: "pantau", tk: "nav.monitor", icon: Activity }] },
  { tk: "nav.manage.group", items: [{ id: "website", tk: "nav.websites", icon: Globe }, { id: "aplikasi", tk: "nav.apps", icon: Server }, { id: "database", tk: "nav.databases", icon: Database }, { id: "runtime", tk: "nav.runtimes", icon: Boxes }, { id: "docker", tk: "nav.docker", icon: Container }, { id: "tugas", tk: "nav.tasks", icon: Timer }] },
  { tk: "nav.system.group", items: [{ id: "sistem", tk: "nav.system", icon: ShieldCheck }, { id: "backup", tk: "nav.backup", icon: DatabaseBackup }, { id: "pembaruan", tk: "nav.updates", icon: Download }, { id: "aktivitas", tk: "nav.activity", icon: History }, { id: "pengaturan", tk: "nav.settings", icon: SettingsIcon }, { id: "keamanan", tk: "nav.security", icon: KeyRound }, { id: "pengguna", tk: "nav.users", icon: UsersIcon }, { id: "dokumen", tk: "nav.docs", icon: BookOpen }] },
];
const ALL = [...GROUPS.flatMap((g) => g.items), { id: "profil" } as { id: string }];

function parseHash(): { page: string; sub: string } {
  followMoved();
  const [page, sub = ""] = location.hash.replace(/^#\/?/, "").split("/");
  return { page: ALL.some((n) => n.id === page) ? page : "ringkasan", sub: decodeURIComponent(sub) };
}

function Shell({ role, onLogout }: { user: string; role: string; onLogout: () => void }) {
  const t = useT();
  const panelName = usePanelName();
  const look = `${useSkin()}|${useAccent()}|${useThemePref()}`;
  useFavicon(look);
  const theme = useTheme();
  const [route, setRoute] = useState(parseHash());
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("panel-collapsed") === "1");
  const [sheet, setSheet] = useState(false);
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

  const ThemeIcon = theme.pref === "dark" ? Moon : theme.pref === "light" ? Sun : Monitor;
  const themeLabel = t(theme.pref === "dark" ? "theme.dark" : theme.pref === "light" ? "theme.light" : "theme.system");
  const page = (() => {
    switch (route.page) {
      case "pantau": return <Monitoring />;
      case "website": return <Sites sub={route.sub} />;
      case "aplikasi": return <Apps sub={route.sub} />;
      case "database": return <Databases />;
      case "runtime": return <Runtimes />;
      case "docker": return <Docker goto={(id) => { location.hash = `#/${id}`; }} />;
      case "tugas": return <Tasks sub={route.sub} />;
      case "sistem": return <System sub={route.sub} />;
      case "backup": return route.sub === "pulihkan" ? <RestorePage /> : <Backups />;
      case "pembaruan": return <Updates key={route.sub} sub={route.sub} />;
      case "aktivitas": return <ActivityPage />;
      case "pengaturan": return <Settings sub={route.sub} />;
      case "keamanan": return <Security />;
      case "pengguna": return <Users />;
      case "profil": return <Profile />;
      case "dokumen": return <Docs sub={route.sub} />;
      default: return <Overview />;
    }
  })();

  return (
    <div className={`app ${collapsed ? "is-collapsed" : ""} ${sheet ? "sheet-open" : ""}`}>
      <a href="#main" className="skip" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>
        {t("common.skip")}
      </a>
      <nav className="side" aria-label={t("common.nav")}>
        <div className="side-top">
          <span className="brand">
            <span className="brand-ic">
              <BrandMark size={18} />
            </span>
            <span className="brand-text">{panelName}</span>
          </span>
          <button className="btn btn-ghost btn-icon sheet-close" onClick={() => setSheet(false)} aria-label={t("common.menu.close")}>
            <X size={18} aria-hidden="true" />
          </button>
        </div>
        {GROUPS.map((g) => (
          <div key={g.tk} className="side-group">
            <p className="side-label">{t(g.tk)}</p>
            <ul>
              {g.items.filter((n) => n.id !== "pengguna" || role === "admin").map((n) => (
                <li key={n.id}>
                  <a href={`#/${n.id}`} className={route.page === n.id ? "on" : ""} aria-current={route.page === n.id ? "page" : undefined}>
                    <n.icon size={20} aria-hidden="true" />
                    <span className="side-text">{t(n.tk)}</span>
                  </a>
                </li>
              ))}
            </ul>
          </div>
        ))}
        <div className="side-bottom">
          <button className="side-collapse" onClick={() => setCollapsed((c) => !c)} aria-expanded={!collapsed} aria-label={collapsed ? t("common.expand") : t("common.collapse.aria")}>
            {collapsed ? <PanelLeftOpen size={20} aria-hidden="true" /> : <PanelLeftClose size={20} aria-hidden="true" />}
            <span className="side-text">{t("common.collapse")}</span>
          </button>
        </div>
      </nav>
      <div className="col">
        <header className="top">
          <button className="btn btn-ghost btn-icon menu-btn" onClick={() => setSheet(true)} aria-label={t("common.menu.open")} aria-expanded={sheet}>
            <Menu size={20} aria-hidden="true" />
          </button>
          <GlobalSearch role={role} />
          <span className="top-info" />
          <div className="top-actions">
            <RefreshButton />
            <AlertMenu role={role} />
            <ProcessMenu />
            <button className="btn theme-btn" onClick={theme.next} aria-label={t("theme.aria", { name: themeLabel })} title={t("theme.aria", { name: themeLabel })}>
              <ThemeIcon size={18} aria-hidden="true" />
              <span className="btn-text">{themeLabel}</span>
            </button>
            <ProfileMenu role={role} onLogout={onLogout} />
          </div>
        </header>
        <main id="main" className="main" tabIndex={-1}>
          {role !== "admin" && <div className="viewer-note"><Alert tone="warn">{t("manage.viewer")}</Alert></div>}
          <ErrorBoundary resetKey={`${route.page}/${route.sub ?? ""}`}>{page}</ErrorBoundary>
        </main>
      </div>
      <button className="scrim-side" aria-label={t("common.menu.close")} tabIndex={-1} onClick={() => setSheet(false)} />
      <JobTray />
    </div>
  );
}

function ForcedChange({ onLogout }: { onLogout: () => void }) {
  const t = useT();
  const panelName = usePanelName();
  return (
    <main id="main" tabIndex={-1} style={{ maxWidth: 720, margin: "0 auto", padding: "24px 16px" }}>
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
  const [user, setUser] = useState<string | null | undefined>(undefined);
  const [role, setRoleState] = useState("admin");
  const [stepUp, setStepUp] = useState<null | ((ok: boolean) => void)>(null);
  const [mustChange, setMustChange] = useState(false);
  const [notice, setNotice] = useState<LoginNotice>("");
  const [boot, setBoot] = useState<{ error: string; busy: boolean }>({ error: "", busy: false });
  const [tries, setTries] = useState(0);
  const signedIn = useRef(false);
  const pending = useRef<null | ((ok: boolean) => void)>(null);
  /** Hanya 401 yang berarti "belum masuk". Server galat atau jaringan putus bukan alasan meminta kata sandi: sesinya mungkin masih sah. */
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
      pending.current?.(false); // dialog kata sandi tidak boleh tertinggal di atas halaman masuk
      if (signedIn.current) setNotice("expired");
      signedIn.current = false;
      clearSharedPolls();
      clearMe();
      setUser(null);
    };
    addEventListener(UNAUTH, un);
    return () => removeEventListener(UNAUTH, un);
  }, []);
  useEffect(() => { void loadMe((r) => applyMe(r)); }, [tries, loadMe]);
  // Pulih sendiri: coba lagi tiap 5 detik dan saat jaringan kembali. `boot` objek baru tiap kegagalan, jadi jedanya mulai lagi.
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
    try { await api("POST", "/api/auth/logout", {}); } catch (e) { failed = !(e instanceof ApiError && e.status === 401); /* 401: sesi memang sudah habis */ }
    setNotice(failed ? "logoutFailed" : "");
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
      {user && mustChange ? <ForcedChange onLogout={logout} /> : user ? <Shell user={user} role={role} onLogout={logout} /> : <Login onDone={() => { setUser(undefined); void loadMe((r) => applyMe(r)); }} notice={notice} />}
      {stepUp && <StepUpDialog resolve={stepUp} />}
    </ErrorBoundary>
  );
}
