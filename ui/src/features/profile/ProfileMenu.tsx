import { useEffect, useRef, useState } from "react";
import { ChevronDown, LogOut, Monitor, Moon, Settings, Sun, UserRound } from "lucide-react";
import { Avatar, useMe } from "./avatar";
import LanguageSelect from "./LanguageSelect";
import { useT } from "../../i18n";
import { setDevicePref, useThemePref } from "../../settings";

/** Profil di pojok kanan atas: avatar + nama, menu berisi Profil saya, Pengaturan, dan Keluar.
 *  Di layar < 375 px tombol tema di bilah atas disembunyikan (CSS) dan menu ini memuat pengganti tema (.pmenu-theme). */
export default function ProfileMenu({ role, onLogout }: { role: string; onLogout: () => void }) {
  const me = useMe();
  const t = useT();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); btn.current?.focus(); } };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    box.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  const shown = me.display_name || me.user;
  const pref = useThemePref();
  const ThemeIcon = pref === "dark" ? Moon : pref === "light" ? Sun : Monitor;
  const themeLabel = t(pref === "dark" ? "theme.dark" : pref === "light" ? "theme.light" : "theme.system");
  const nextTheme = () => setDevicePref(pref === "system" ? "light" : pref === "light" ? "dark" : "system");
  const arrows = (e: React.KeyboardEvent) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const items = [...(box.current?.querySelectorAll<HTMLElement>("[role=menuitem]") ?? [])].filter((el) => getComputedStyle(el).display !== "none");
    const i = items.indexOf(document.activeElement as HTMLElement);
    items[(i + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length]?.focus();
  };
  return (
    <div className="pmenu" ref={box}>
      <button ref={btn} className="pmenu-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)} aria-label={t("profile.menu.aria", { name: shown })}>
        <Avatar name={me.user} display={me.display_name} avatar={me.avatar} size={32} />
        <span className="pmenu-name">{shown}</span>
        <ChevronDown size={16} aria-hidden="true" className="pmenu-chev" />
      </button>
      {open && (
        <div className="pmenu-pop" role="menu" aria-label={t("profile.menu")} onKeyDown={arrows}>
          <div className="pmenu-head">
            <Avatar name={me.user} display={me.display_name} avatar={me.avatar} size={40} />
            <div>
              <p className="pmenu-title">{shown}</p>
              <p className="small muted mono">@{me.user} · {role === "admin" ? t("role.admin") : t("role.viewer")}</p>
            </div>
          </div>
          <div className="pmenu-lang"><LanguageSelect /></div>
          <a role="menuitem" className="pmenu-item" href="#/profil" onClick={() => setOpen(false)}><UserRound size={18} aria-hidden="true" /> {t("profile.mine")}</a>
          <button role="menuitem" className="pmenu-item pmenu-theme" onClick={nextTheme} aria-label={t("theme.aria", { name: themeLabel })}>
            <ThemeIcon size={18} aria-hidden="true" /> {t("settings.theme.device")}
            <span className="pmenu-theme-val">{themeLabel}</span>
          </button>
          <a role="menuitem" className="pmenu-item" href="#/pengaturan" onClick={() => setOpen(false)}><Settings size={18} aria-hidden="true" /> {t("profile.settings")}</a>
          <button role="menuitem" className="pmenu-item" onClick={() => { setOpen(false); onLogout(); }}><LogOut size={18} aria-hidden="true" /> {t("common.logout")}</button>
        </div>
      )}
    </div>
  );
}
