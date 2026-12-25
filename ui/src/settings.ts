import { useSyncExternalStore } from "react";
import { ACCENT_VAR_NAMES, accentTokens, accentVars, DEFAULT_SKIN, isHex, isSkin, loadSkinFonts, normHex, SKINS, type Skin } from "./skins";

export type Pref = "system" | "light" | "dark";
const KEY = "panel-theme";
const subs = new Set<() => void>();
const emit = () => subs.forEach((f) => f());
const valid = (v: unknown): v is Pref => v === "system" || v === "light" || v === "dark";

let serverDefault: Pref = "system";
let panelName = "MacPanel";
let version = ""; // the server sends it to signed-in users only

function stored(): Pref | null {
  const v = localStorage.getItem(KEY);
  return valid(v) ? v : null;
}

export function currentPref(): Pref {
  return stored() ?? serverDefault;
}

const SKIN_KEY = "panel-skin";
const ACCENT_KEY = "panel-accent";

/** The style in use: the stored choice of the user always wins; whoever has not chosen gets the default style. */
export function currentSkin(): Skin {
  const v = localStorage.getItem(SKIN_KEY);
  return isSkin(v) ? v : DEFAULT_SKIN;
}

/** The accent color chosen on this device, or null = use the default accent of the style. */
export function currentAccent(): string | null {
  const v = localStorage.getItem(ACCENT_KEY);
  return isHex(v) ? normHex(v) : null;
}

export function hasDeviceSkin(): boolean {
  return isSkin(localStorage.getItem(SKIN_KEY));
}

let fontsLoading: Promise<void> = Promise.resolve();
/** Resolves when the fonts of the active style are ready, or after `ms` (a slow network must not hold up the page). */
export const skinFontsReady = (ms = 400): Promise<void> => Promise.race([fontsLoading, new Promise<void>((r) => setTimeout(r, ms))]);

/** Applies the style and accent to <html>. The accent is recalculated whenever the style or mode changes, so that its contrast stays safe. */
export function applyAppearance() {
  const el = document.documentElement;
  const skin = currentSkin();
  const dark = el.getAttribute("data-theme") === "dark";
  el.setAttribute("data-skin", skin);
  fontsLoading = loadSkinFonts(skin);
  const pv = SKINS.find((x) => x.id === skin)!.preview[dark ? "dark" : "light"];
  // The browser bar on phones follows the background of the style. public/theme.js sets the first value before the page is drawn.
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", pv.bg);
  const a = currentAccent();
  if (!a) {
    ACCENT_VAR_NAMES.forEach((n) => el.style.removeProperty(n));
    return;
  }
  const vars = accentVars(accentTokens(a, pv.bg, pv.surface, dark));
  Object.entries(vars).forEach(([k, v]) => el.style.setProperty(k, v));
}

/** null = forget the choice of this device, back to the default style of the panel. */
export function setSkin(s: Skin | null) {
  if (s === null) localStorage.removeItem(SKIN_KEY);
  else localStorage.setItem(SKIN_KEY, s);
  applyAppearance();
  emit();
}

export function setAccent(hex: string | null) {
  if (hex === null) localStorage.removeItem(ACCENT_KEY);
  else if (isHex(hex)) localStorage.setItem(ACCENT_KEY, normHex(hex));
  applyAppearance();
  emit();
}

export function applyTheme(p: Pref) {
  const dark = p === "dark" || (p === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
  document.documentElement.setAttribute("data-pref", p);
  applyAppearance();
}

/** The theme choice of this device (stored in the browser). null = follow the default of the panel. */
export function setDevicePref(p: Pref | null) {
  if (p === null) localStorage.removeItem(KEY);
  else localStorage.setItem(KEY, p);
  applyTheme(currentPref());
  emit();
}

export function hasDevicePref(): boolean {
  return stored() !== null;
}

export function setPublicSettings(d: { name?: string; theme?: string; version?: string }) {
  if (typeof d.name === "string" && d.name) {
    panelName = d.name;
  }
  if (typeof d.version === "string") version = d.version;
  if (valid(d.theme)) serverDefault = d.theme;
  applyTheme(currentPref());
  emit();
}

export async function loadPublicSettings() {
  try {
    const r = await fetch("/api/settings/public", { credentials: "same-origin" });
    if (r.ok) setPublicSettings(await r.json());
  } catch {
    /* keep the default */
  }
}

const subscribe = (f: () => void) => {
  subs.add(f);
  return () => {
    subs.delete(f);
  };
};

export const useSkin = () => useSyncExternalStore(subscribe, currentSkin);
export const useHasDeviceSkin = () => useSyncExternalStore(subscribe, hasDeviceSkin);
export const useAccent = () => useSyncExternalStore(subscribe, currentAccent);
export const useThemePref = () => useSyncExternalStore(subscribe, currentPref);
export const usePanelName = () => useSyncExternalStore(subscribe, () => panelName);
/** "" = not known yet (not signed in, or no answer from the server). */
export const usePanelVersion = () => useSyncExternalStore(subscribe, () => version);
export const useServerTheme = () => useSyncExternalStore(subscribe, () => serverDefault);

matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
  if (currentPref() === "system") applyTheme("system");
});
applyTheme(currentPref());
loadPublicSettings();
