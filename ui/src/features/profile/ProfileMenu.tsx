import { useEffect, useState } from "react";
import { ChevronDown, LogOut, Monitor, Moon, Settings, Sun, UserRound } from "lucide-react";
import { Avatar, useMe } from "./avatar";
import LanguageSelect from "./LanguageSelect";
import { useT } from "../../i18n";
import { setDevicePref, useThemePref } from "../../settings";
import { myRole } from "../../role";
import { roleTitle } from "../roles/model";
import { usePopover } from "../ui/usePopover";

/** Profile in the top right corner: avatar + name, and a menu with My profile, Settings and Sign out.
 *  On screens < 375 px the theme button in the top bar is hidden (CSS) and this menu holds the theme switch (.pmenu-theme). */
export default function ProfileMenu({ role, onLogout }: { role: string; onLogout: () => void }) {
  const me = useMe();
  const t = useT();
  const [open, setOpen] = useState(false);
  const { box, btn } = usePopover(open, () => setOpen(false));
  useEffect(() => {
    if (open) box.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
  }, [open, box]);
  const shown = me.display_name || me.user;
  const pref = useThemePref();
  const ThemeIcon = pref === "dark" ? Moon : pref === "light" ? Sun : Monitor;
  const themeLabel = t(pref === "dark" ? "theme.dark" : pref === "light" ? "theme.light" : "theme.system");
  const nextTheme = () => setDevicePref(pref === "system" ? "light" : pref === "light" ? "dark" : "system");
  const arrows = (e: React.KeyboardEvent) => {
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) return;
    e.preventDefault();
    const items = [...(box.current?.querySelectorAll<HTMLElement>("[role=menuitem]") ?? [])].filter((el) => getComputedStyle(el).display !== "none");
    const i = items.indexOf(document.activeElement as HTMLElement);
    const to = e.key === "Home" ? 0 : e.key === "End" ? items.length - 1 : (i + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
    items[to]?.focus();
  };
  return (
    <div className="pmenu" ref={box}>
      <button data-read ref={btn} className="pmenu-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)} aria-label={t("profile.menu.aria", { name: shown })}>
        <Avatar name={me.user} display={me.display_name} avatar={me.avatar} size={32} />
        <span className="pmenu-name">{shown}</span>
        <ChevronDown size={16} aria-hidden="true" className="pmenu-chev" />
      </button>
      {open && (
        <div className="pmenu-pop" data-pop tabIndex={-1}>
          <div className="pmenu-head">
            <Avatar name={me.user} display={me.display_name} avatar={me.avatar} size={40} />
            <div>
              <p className="pmenu-title">{shown}</p>
              <p className="small muted mono wrap-any">@{me.user} · {roleTitle(myRole())}</p>
            </div>
          </div>
          <div className="pmenu-lang"><LanguageSelect /></div>
          {/* role="menu" wraps only its items: the language choice above them is not a menuitem, and its arrow keys belong to the <select>. */}
          <div role="menu" aria-label={t("profile.menu")} onKeyDown={arrows}>
            <a role="menuitem" className="pmenu-item" href="#/profil" onClick={() => setOpen(false)}><UserRound size={18} aria-hidden="true" /> {t("profile.mine")}</a>
            <button data-read role="menuitem" className="pmenu-item pmenu-theme" onClick={nextTheme} aria-label={t("theme.aria", { name: themeLabel })}>
              <ThemeIcon size={18} aria-hidden="true" /> {t("settings.theme.device")}
              <span className="pmenu-theme-val">{themeLabel}</span>
            </button>
            {role !== "operator" && <a role="menuitem" className="pmenu-item" href="#/pengaturan" onClick={() => setOpen(false)}><Settings size={18} aria-hidden="true" /> {t("profile.settings")}</a>}
            <button data-own role="menuitem" className="pmenu-item" onClick={() => { setOpen(false); onLogout(); }}><LogOut size={18} aria-hidden="true" /> {t("common.logout")}</button>
          </div>
        </div>
      )}
    </div>
  );
}
