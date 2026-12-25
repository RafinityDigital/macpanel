import { useCallback, useEffect, useRef, useState } from "react";
import { Activity, BookOpen, Boxes, Container, Database, DatabaseBackup, Download, Globe, History, KeyRound, LayoutDashboard, Menu, Monitor, Moon, PanelLeftClose, PanelLeftOpen, Server, Settings as SettingsIcon, Users as UsersIcon, ShieldCheck, Sun, Timer, X, type LucideIcon } from "lucide-react";
import { clearSharedPolls } from "./sharedPoll";
import { followMoved, takeQuiet } from "./route";
import { ApiError, UNAUTH, api, errText, get, post, setCsrf, setStepUpHandler } from "./api";
import { Skeleton, Alert, Chip, Field, Modal, PageHead, sentence, statusTone } from "./ui";
import ErrorBoundary from "./ErrorBoundary";
import { loadPublicSettings, setDevicePref, useAccent, usePanelName, usePanelVersion, useSkin, useThemePref } from "./settings";
import { BrandMark, useFavicon } from "./features/appearance/logo";
import { t, useLang, useT, type Key } from "./i18n";
import GlobalSearch from "./features/search/Search";
import LanguageSelect from "./features/profile/LanguageSelect";
import ProfileMenu from "./features/profile/ProfileMenu";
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
import Docs from "./pages/Docs";
import { dismissJob, elapsedSec, fmtDur, isActive, jobStatusText, jobSummary, lastLineText, syncActiveJobs, useTrackedJobs } from "./jobs";
import { labOutput } from "./serverText";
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

/** Judul tab browser "Website · MacPanel": riwayat dan deretan tab bisa dibedakan, dan pembaca layar menyebut halaman yang terbuka. */
function usePageTitle(label: string) {
  const name = usePanelName();
  useEffect(() => { document.title = label ? `${label} · ${name}` : name; }, [label, name]);
}

// ---------- masuk ----------

type LoginNotice = "" | "expired" | "idle" | "logoutFailed";

/** Penanda bersama antar-tab: ditulis setiap kali berhasil masuk lewat formulir. */
const SIGNED = "panel-signed";
const tellOtherTabs = () => {
  try {
    localStorage.setItem(SIGNED, String(Date.now()));
  } catch {
    /* penyimpanan terblokir: tab lain masuk sendiri-sendiri */
  }
};

/** /api/me tidak terjawab (jaringan putus, server galat): jelaskan dan coba lagi sendiri, jangan tampilkan formulir masuk. */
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

/** Server sengaja tidak membedakan nama yang salah dari kata sandi yang salah; pesannya menyebut keduanya. */
const loginError = (x: unknown) => (x instanceof ApiError && x.status === 429 ? t("login.locked") : x instanceof ApiError && x.data?.code === "err.auth.login_failed" ? t("login.failed") : sentence(errText(x)));

function Login({ onDone, notice, idleMin }: { onDone: () => void; notice: LoginNotice; idleMin: number }) {
  const t = useT();
  const panelName = usePanelName();
  const [step, setStep] = useState<"pwd" | "totp">("pwd");
  const [name, setName] = useState("");
  const [pw, setPw] = useState("");
  const [code, setCode] = useState("");
  const [trust, setTrust] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  usePageTitle(t("login.title"));
  const card = useErrorFocus<HTMLDivElement>(err);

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
      <div className="login-card card" ref={card}>
        <div className="brand">
          <span className="brand-ic">
            <BrandMark size={20} />
          </span>
          <span>{panelName}</span>
        </div>
        <h1>{step === "pwd" ? t("login.title") : t("login.title2")}</h1>
        {step === "pwd" && notice && !err && <Alert tone="warn">{t(`login.notice.${notice}`, { span: idleSpan(idleMin) })}</Alert>}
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

/** Isian ditolak: kursor kembali ke kolom rahasianya (kata sandi atau kode), siap diketik ulang. */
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
  const [err, setErr] = useState("");
  const box = useErrorFocus<HTMLFormElement>(err);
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
      <form ref={box} onSubmit={submit} className="stack">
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
    const sync = () => { if (document.visibilityState === "visible") void syncActiveJobs(); }; // tab di belakang tidak menanyai server tiap 5 detik
    void syncActiveJobs();
    const h = setInterval(sync, 5000);
    document.addEventListener("visibilitychange", sync);
    return () => { clearInterval(h); document.removeEventListener("visibilitychange", sync); };
  }, []);
  // Yang sedang berjalan selalu terlihat, lalu hasil yang baru selesai, lalu antrean. Di HP hanya dua kartu, supaya baki tidak menutupi halaman.
  const rank = (s: string) => (s === "berjalan" ? 0 : isActive(s) ? 2 : 1);
  const shown = [...jobs].sort((a, b) => rank(a.status) - rank(b.status)).slice(0, matchMedia("(max-width: 760px)").matches ? 2 : 4);
  // Yang diumumkan hanya pergantian status: jam dan baris keluaran berubah tiap detik, jadi baki sendiri bukan aria-live.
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
                <button className="btn btn-ghost btn-icon btn-sm" onClick={() => dismissJob(j.id)} aria-label={t("tray.hide", { label: j.label })}>
                  <X size={16} aria-hidden="true" />
                </button>
              </div>
              {j.status === "antre" && <p className="small muted tray-note">{t("tray.queuedNote")}</p>}
              {live && <p className="mono small muted tray-live" title={live}>{live}</p>}
              {/* Ringkasan sudah memuat pesan dan sarannya; keluaran mentah hanya bila tidak ada yang bisa diringkas. */}
              {failed && (jobSummary(failed, 2).length ? <JobSummary output={failed} compact /> : <pre className="tray-out">{labOutput(failed.slice(-600))}</pre>)}
            </div>
          );
        })}
        <a className="tray-all small" href="#/aktivitas">{t("tray.all")}{jobs.length > shown.length ? ` (+${jobs.length - shown.length})` : ""}</a>
      </div>
    </>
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

/** Alamat yang tersalin tidak utuh ("%E0%A4%A") tidak boleh menjatuhkan seluruh panel: dipakai apa adanya. */
const decode = (s: string) => { try { return decodeURIComponent(s); } catch { return s; } };

/** Halaman yang tidak dikenal = `page` kosong (NotFound), bukan diam-diam Ringkasan. */
function parseHash(): { page: string; sub: string } {
  followMoved();
  const [page, sub = ""] = location.hash.replace(/^#\/?/, "").split("/");
  return { page: page === "" ? "ringkasan" : ALL.some((n) => n.id === page) ? page : "", sub: decode(sub) };
}

function NotFound() {
  const t = useT();
  return <PageHead title={t("nf.title")} desc={t("nf.body", { path: decode(location.hash) })} action={<a className="btn btn-primary" href="#/ringkasan">{t("nf.go")}</a>} />;
}

function Shell({ role, onLogout }: { user: string; role: string; onLogout: () => void }) {
  const t = useT();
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
  // Laci menu di ponsel = dialog: fokus masuk, sisanya `inert`, Esc menutup, fokus kembali ke tombolnya.
  useEffect(() => {
    if (!sheet) return;
    const nav = side.current;
    const wide = matchMedia("(min-width: 761px)"); // layar diputar atau dilebarkan: lacinya kembali jadi sidebar biasa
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

  const ThemeIcon = theme.pref === "dark" ? Moon : theme.pref === "light" ? Sun : Monitor;
  const themeLabel = t(theme.pref === "dark" ? "theme.dark" : theme.pref === "light" ? "theme.light" : "theme.system");
  const page = (() => {
    switch (route.page) {
      case "pantau": return <Monitoring />;
      case "website": return <Sites sub={route.sub} />;
      case "aplikasi": return <Apps sub={route.sub} />;
      case "database": return <Databases sub={route.sub} />;
      case "runtime": return <Runtimes sub={route.sub} />;
      case "docker": return <Docker goto={(id) => { location.hash = `#/${id}`; }} />;
      case "tugas": return <Tasks sub={route.sub} />;
      case "sistem": return <System sub={route.sub} />;
      case "backup": return route.sub === "pulihkan" ? <RestorePage /> : <Backups sub={route.sub} />;
      case "pembaruan": return <Updates key={route.sub} sub={route.sub} />;
      case "aktivitas": return <ActivityPage />;
      case "pengaturan": return <Settings sub={route.sub} />;
      case "keamanan": return <Security />;
      case "pengguna": return <Users />;
      case "profil": return <Profile />;
      case "dokumen": return <Docs sub={route.sub} />;
      case "ringkasan": return <Overview />;
      default: return <NotFound />;
    }
  })();
  const here = GROUPS.flatMap((g) => g.items).find((n) => n.id === route.page);
  usePageTitle(t(here ? here.tk : route.page === "profil" ? "profile.mine" : "nf.title"));

  return (
    <div className={`app ${collapsed ? "is-collapsed" : ""} ${sheet ? "sheet-open" : ""}`}>
      <a href="#main" className="skip" inert={sheet} onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>
        {t("common.skip")}
      </a>
      <nav className="side" ref={side} aria-label={t("common.nav")}>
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
                  <a href={`#/${n.id}`} className={route.page === n.id ? "on" : ""} aria-current={route.page === n.id ? "page" : undefined} onClick={() => setSheet(false)}>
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
            <span className="side-text">{t(collapsed ? "common.expand.short" : "common.collapse")}</span>
          </button>
          {version && <a className="side-ver mono" href="#/pengaturan/tentang" title={version} aria-label={t("common.version", { v: version })} onClick={() => setSheet(false)}>{version}</a>}
        </div>
      </nav>
      <div className="col" inert={sheet}>
        <header className="top">
          <button ref={menuBtn} className="btn btn-ghost btn-icon menu-btn" onClick={() => setSheet(true)} aria-label={t("common.menu.open")} aria-expanded={sheet}>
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
  useEffect(() => { document.documentElement.lang = lang; }, [lang]); // index.html berisi "id"; bahasa tersimpan atau bahasa browser bisa lain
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
      if (signedIn.current) {
        const left = timeLeft();
        const idle = left?.why === "idle" && left.sec <= 5; // server menghitung dari penyegaran terakhir, jadi bisa beberapa detik lebih dulu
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
  // Masuk di tab lain mengganti cookie yang dipakai semua tab: tab yang menunggu di formulir masuk ikut masuk ke halamannya sendiri, dan yang
  // masih terbuka mengambil token CSRF yang baru.
  useEffect(() => {
    const on = (e: StorageEvent) => { if (e.key === SIGNED) setTries((n) => n + 1); };
    addEventListener("storage", on);
    return () => removeEventListener("storage", on);
  }, []);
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
      {user && mustChange ? <ForcedChange onLogout={logout} /> : user ? <Shell user={user} role={role} onLogout={logout} /> : <Login onDone={() => { tellOtherTabs(); setUser(undefined); void loadMe((r) => applyMe(r)); }} notice={notice} idleMin={idleMin} />}
      {stepUp && <StepUpDialog resolve={stepUp} />}
      {/* Terakhir, supaya di atas dialog lain yang sedang terbuka. */}
      {user && <IdleWarning onLogout={logout} />}
    </ErrorBoundary>
  );
}
