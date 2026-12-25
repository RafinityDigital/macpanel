import { t } from "./i18n";
// Styles (skins) of the panel and accent colors. Pure (no React/DOM) so that it can be tested directly.
//
// A style replaces the tokens for colors, fonts, line shapes, and shadows through the data-skin attribute on <html>. Layout and functions do not change.
// The accent color chosen by the user is turned into tokens with SAFE CONTRAST: whatever the color, text on an accent button and accent text on the background
// of the chosen style always reach 4.5:1 (WCAG AA). The color is made lighter/darker until it passes, not refused.

export type Skin = "studio" | "kertas" | "bengkel" | "mesin" | "kaca" | "terakota" | "laut";
export type Mode = "light" | "dark";

export interface SkinInfo {
  id: Skin;
  label: string;
  desc: string;
  /** Sample colors for the preview on the choice card (per mode). Must match styles.css (guarded by a test). */
  preview: Record<Mode, { bg: string; surface: string; ink: string; accent: string }>;
}

/** Used by anyone who has not chosen a style. Its value and colors are mirrored in public/theme.js (guarded by skins.test.ts). */
export const DEFAULT_SKIN: Skin = "studio";

export const SKINS: SkinInfo[] = [
  {
    id: "studio",
    label: "Studio",
    get desc() {
      return t("settings.skin.studio");
    },
    preview: {
      light: { bg: "#e9e8e4", surface: "#f6f5f2", ink: "#1d1d1b", accent: "#e8590c" },
      dark: { bg: "#1a1a19", surface: "#232322", ink: "#ecebe6", accent: "#ff7a1a" },
    },
  },
  {
    id: "kertas",
    label: "Kertas Teknis",
    get desc() {
      return t("settings.skin.kertas");
    },
    preview: {
      light: { bg: "#f6f1e7", surface: "#fffaf0", ink: "#1c1a16", accent: "#c2410c" },
      dark: { bg: "#1b1813", surface: "#232018", ink: "#efe7d6", accent: "#fb923c" },
    },
  },
  {
    id: "bengkel",
    label: "Bengkel",
    get desc() {
      return t("settings.skin.bengkel");
    },
    preview: {
      light: { bg: "#fffdf5", surface: "#ffffff", ink: "#111111", accent: "#c6f432" },
      dark: { bg: "#14140f", surface: "#1e1e17", ink: "#f5f3e6", accent: "#c6f432" },
    },
  },
  {
    id: "mesin",
    label: "Ruang Mesin",
    get desc() {
      return t("settings.skin.mesin");
    },
    preview: {
      light: { bg: "#efeae0", surface: "#faf7f0", ink: "#25211a", accent: "#b45309" },
      dark: { bg: "#15130f", surface: "#1c1913", ink: "#ece6d8", accent: "#f2b13c" },
    },
  },
  {
    id: "kaca",
    label: "Kaca Dingin",
    get desc() {
      return t("settings.skin.kaca");
    },
    preview: {
      light: { bg: "#eef3f1", surface: "#ffffff", ink: "#10302c", accent: "#0f766e" },
      dark: { bg: "#0c1a18", surface: "#132624", ink: "#e3f2ef", accent: "#2dd4bf" },
    },
  },
  {
    id: "terakota",
    label: "Terakota",
    get desc() {
      return t("settings.skin.terakota");
    },
    preview: {
      light: { bg: "#f3ebe1", surface: "#fffaf4", ink: "#2b1d16", accent: "#b4532a" },
      dark: { bg: "#19110d", surface: "#231812", ink: "#f1e4d8", accent: "#e07a4f" },
    },
  },
  {
    id: "laut",
    label: "Laut Malam",
    get desc() {
      return t("settings.skin.laut");
    },
    preview: {
      light: { bg: "#f1efe8", surface: "#fbfaf6", ink: "#13233a", accent: "#9c6115" },
      dark: { bg: "#0a111c", surface: "#101a29", ink: "#e6e2d6", accent: "#d9a441" },
    },
  },
];

export const isSkin = (v: unknown): v is Skin => SKINS.some((s) => s.id === v);

export const ACCENTS: { id: string; label: string; hex: string }[] = [
  { id: "jingga", get label() { return t("settings.accent.jingga"); }, hex: "#c2410c" },
  { id: "limau", get label() { return t("settings.accent.limau"); }, hex: "#c6f432" },
  { id: "ambar", get label() { return t("settings.accent.ambar"); }, hex: "#f2b13c" },
  { id: "teal", get label() { return t("settings.accent.teal"); }, hex: "#0f766e" },
  { id: "biru", get label() { return t("settings.accent.biru"); }, hex: "#1d4ed8" },
  { id: "hijau", get label() { return t("settings.accent.hijau"); }, hex: "#15803d" },
  { id: "magenta", get label() { return t("settings.accent.magenta"); }, hex: "#be185d" },
  { id: "grafit", get label() { return t("settings.accent.grafit"); }, hex: "#374151" },
];

// ---------------------------------------------------------------- colors

const HEX = /^#[0-9a-f]{6}$/i;
export const isHex = (v: unknown): v is string => typeof v === "string" && HEX.test(v);
export const normHex = (v: string) => v.toLowerCase();

type RGB = [number, number, number];

export function toRgb(hex: string): RGB {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

export function toHex([r, g, b]: RGB): string {
  const c = (x: number) => Math.max(0, Math.min(255, Math.round(x))).toString(16).padStart(2, "0");
  return `#${c(r)}${c(g)}${c(b)}`;
}

export function luminance(hex: string): number {
  const f = (v: number) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  };
  const [r, g, b] = toRgb(hex);
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}

export function contrast(a: string, b: string): number {
  const la = luminance(a);
  const lb = luminance(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

/** Mixes two colors: t = the share of `b` (0..1). */
export function mix(a: string, b: string, t: number): string {
  const x = toRgb(a);
  const y = toRgb(b);
  return toHex([x[0] + (y[0] - x[0]) * t, x[1] + (y[1] - x[1]) * t, x[2] + (y[2] - x[2]) * t]);
}

function toHsl(hex: string): [number, number, number] {
  const [r, g, b] = toRgb(hex).map((v) => v / 255) as RGB;
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const l = (max + min) / 2;
  if (max === min) return [0, 0, l];
  const d = max - min;
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
  const h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [h * 60, s, l];
}

function fromHsl(h: number, s: number, l: number): string {
  const k = (n: number) => (n + h / 30) % 12;
  const a = s * Math.min(l, 1 - l);
  const f = (n: number) => l - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)));
  return toHex([f(0) * 255, f(8) * 255, f(4) * 255]);
}

/** The color closest to `hex` with a contrast of >= 4.5 against all backgrounds. Dark mode: lightened; light mode: darkened. */
export function readableOn(hex: string, backs: string[], dark: boolean): string {
  const ok = (c: string) => backs.every((b) => contrast(c, b) >= 4.5);
  if (ok(hex)) return hex;
  const [h, s, l] = toHsl(hex);
  for (let i = 1; i <= 50; i++) {
    const c = fromHsl(h, s, Math.max(0, Math.min(1, l + (dark ? 0.02 : -0.02) * i)));
    if (ok(c)) return c;
  }
  return dark ? "#ffffff" : "#111111";
}

export interface AccentTokens {
  accent: string;
  onAccent: string;
  /** The color mixed into an accent button on hover: the opposite of onAccent, so that the contrast goes up, not down. */
  hoverMix: string;
  primary: string;
  tint: string;
}

/** Accent tokens with safe contrast for the backgrounds of one style. `bg` and `surface` are the page and card background colors of the chosen style. */
export function accentTokens(hex: string, bg: string, surface: string, dark: boolean): AccentTokens {
  const accent = normHex(hex);
  // Soft ink first; for middle colors (luminance ~0.18) soft ink and white are both below 4.5, so pure black (>= 4.58 for any color).
  const onAccent = (contrast(accent, "#111111") >= 4.5 ? "#111111" : contrast(accent, "#ffffff") >= 4.5 ? "#ffffff" : "#000000") as string;
  const tint = mix(surface, accent, dark ? 0.22 : 0.14);
  const primary = readableOn(accent, [bg, surface, tint], dark);
  return { accent, onAccent, hoverMix: onAccent === "#ffffff" ? "#000000" : "#ffffff", primary, tint };
}

// ---------------------------------------------------------------- applying it to the DOM

/** The CSS variables filled from the chosen accent color. Removed when the user uses the default color of the style. */
export function accentVars(t: AccentTokens): Record<string, string> {
  return { "--accent": t.accent, "--on-accent": t.onAccent, "--hover-mix": t.hoverMix, "--primary": t.primary, "--on-tint": t.primary, "--focus": t.primary, "--tint": t.tint };
}

export const ACCENT_VAR_NAMES = Object.keys(accentVars({ accent: "", onAccent: "", hoverMix: "", primary: "", tint: "" }));

const JAKARTA = ['400 1em "Plus Jakarta Sans"', '600 1em "Plus Jakarta Sans"', '700 1em "Plus Jakarta Sans"'];
const PLEX = ['400 1em "IBM Plex Sans"', '600 1em "IBM Plex Sans"'];
/** The fonts visible on the first screen of each style; preloaded so that text does not change its font after it is shown. */
export const SKIN_FACES: Record<Skin, string[]> = {
  studio: ['400 1em "Archivo"', '600 1em "Archivo"'],
  kertas: [...JAKARTA, '700 1em "Fraunces"'],
  bengkel: ['400 1em "Archivo"', '600 1em "Archivo"', '800 1em "Archivo"'],
  mesin: PLEX,
  kaca: JAKARTA,
  terakota: JAKARTA,
  laut: PLEX,
};

/** Loads the fonts of a style (bundled locally, no CDN). The browser only downloads the fonts of the chosen style. Resolves when they are ready to use.
 *  Archivo 400/600 (Studio, the default style) and Plus Jakarta Sans are already in the main CSS (main.tsx), so they do not wait for a second CSS file. */
export async function loadSkinFonts(skin: Skin): Promise<void> {
  try {
    if (skin === "kertas") {
      await Promise.all([import("@fontsource/fraunces/latin-600.css"), import("@fontsource/fraunces/latin-700.css")]);
    } else if (skin === "bengkel") {
      await import("@fontsource/archivo/latin-800.css");
    } else if (skin === "mesin" || skin === "laut") {
      await Promise.all([import("@fontsource/ibm-plex-sans/latin-400.css"), import("@fontsource/ibm-plex-sans/latin-600.css")]);
    }
    const fonts = typeof document === "undefined" ? undefined : document.fonts;
    if (fonts) await Promise.all(SKIN_FACES[skin].map((f) => fonts.load(f)));
  } catch {
    /* the system fallback font is still used */
  }
}
