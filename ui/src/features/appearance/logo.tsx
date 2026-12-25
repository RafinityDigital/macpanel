import { useEffect, useSyncExternalStore } from "react";
import { t } from "../../i18n";
import { Atom, Boxes, Cloud, Command, Cpu, Flame, Gem, Hexagon, KeyRound, Layers, Leaf, Orbit, Rocket, Server, ShieldCheck, Terminal, Zap, type LucideIcon } from "lucide-react";

// The panel logo: a built-in icon (follows the accent color) or your own image. Stored per browser, like the style and the accent.
// The other icons were chosen because they fit servers/ops; KeyRound stays the default (key = access).
export const LOGOS: { id: string; label: string; Icon: LucideIcon }[] = [
  { id: "key", get label() { return t("settings.logo.key"); }, Icon: KeyRound },
  { id: "server", label: "Server", Icon: Server },
  { id: "terminal", label: "Terminal", Icon: Terminal },
  { id: "cpu", get label() { return t("settings.logo.cpu"); }, Icon: Cpu },
  { id: "rocket", get label() { return t("settings.logo.rocket"); }, Icon: Rocket },
  { id: "shield", get label() { return t("settings.logo.shield"); }, Icon: ShieldCheck },
  { id: "zap", get label() { return t("settings.logo.zap"); }, Icon: Zap },
  { id: "boxes", get label() { return t("settings.logo.boxes"); }, Icon: Boxes },
  { id: "cloud", get label() { return t("settings.logo.cloud"); }, Icon: Cloud },
  { id: "hexagon", get label() { return t("settings.logo.hexagon"); }, Icon: Hexagon },
  { id: "layers", get label() { return t("settings.logo.layers"); }, Icon: Layers },
  { id: "command", label: "Command", Icon: Command },
  { id: "atom", label: "Atom", Icon: Atom },
  { id: "orbit", label: "Orbit", Icon: Orbit },
  { id: "flame", get label() { return t("settings.logo.flame"); }, Icon: Flame },
  { id: "leaf", get label() { return t("settings.logo.leaf"); }, Icon: Leaf },
  { id: "gem", get label() { return t("settings.logo.gem"); }, Icon: Gem },
];

const KEY = "panel-logo";
export const MAX_IMG_BYTES = 2 * 1024 * 1024;
export const IMG_TYPES = ["image/png", "image/jpeg", "image/webp"];

export type Logo = { kind: "icon"; id: string } | { kind: "img"; src: string };

const subs = new Set<() => void>();
const emit = () => subs.forEach((f) => f());
const subscribe = (f: () => void) => (subs.add(f), () => void subs.delete(f));

/** Only a data:image/png made by the panel itself is accepted back from storage (not just any URL). */
export const isImgSrc = (v: unknown): v is string => typeof v === "string" && /^data:image\/png;base64,[A-Za-z0-9+/=]{16,200000}$/.test(v);

export function parseLogo(raw: string | null): Logo {
  if (raw?.startsWith("img:") && isImgSrc(raw.slice(4))) return { kind: "img", src: raw.slice(4) };
  const id = raw?.startsWith("icon:") ? raw.slice(5) : "key";
  return { kind: "icon", id: LOGOS.some((l) => l.id === id) ? id : "key" };
}

let cache: { raw: string | null; logo: Logo } | null = null;
export function currentLogo(): Logo {
  const raw = localStorage.getItem(KEY);
  if (!cache || cache.raw !== raw) cache = { raw, logo: parseLogo(raw) }; // stable identity for useSyncExternalStore
  return cache.logo;
}

export function setLogo(l: Logo | null) {
  if (!l) localStorage.removeItem(KEY);
  else localStorage.setItem(KEY, l.kind === "icon" ? `icon:${l.id}` : `img:${l.src}`);
  emit();
}

export const useLogo = () => useSyncExternalStore(subscribe, currentLogo);

/** Uploaded image: cropped to a centered square, scaled down to 128 px, stored as a new PNG (original metadata and active content are left out). */
export async function fileToLogo(file: File, S = 128): Promise<Logo> {
  if (!IMG_TYPES.includes(file.type)) throw new Error(t("settings.logo.errType"));
  if (file.size > MAX_IMG_BYTES) throw new Error(t("settings.logo.errSize"));
  const bmp = await createImageBitmap(file).catch(() => null);
  if (!bmp) throw new Error(t("settings.logo.errRead"));
  const c = document.createElement("canvas");
  c.width = c.height = S;
  const g = c.getContext("2d");
  if (!g) throw new Error(t("settings.logo.errCanvas"));
  const side = Math.min(bmp.width, bmp.height);
  g.drawImage(bmp, (bmp.width - side) / 2, (bmp.height - side) / 2, side, side, 0, 0, S, S);
  bmp.close();
  const src = c.toDataURL("image/png");
  if (!isImgSrc(src)) throw new Error(t("settings.logo.errComplex"));
  return { kind: "img", src };
}

export function BrandMark({ size = 20 }: { size?: number }) {
  const l = useLogo();
  if (l.kind === "img") return <img className="brand-img" src={l.src} width={size + 8} height={size + 8} alt="" />;
  const I = LOGOS.find((x) => x.id === l.id)!.Icon;
  return <I size={size} aria-hidden="true" />;
}

function setFavicon(href: string, type: string) {
  let el = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
  if (!el) {
    el = document.createElement("link");
    el.rel = "icon";
    document.head.appendChild(el);
  }
  el.type = type;
  el.href = href;
}

/** The favicon follows the logo: your own image as it is; an icon is redrawn with the active accent color on a rounded square. */
export function useFavicon(deps: string) {
  const l = useLogo();
  useEffect(() => {
    if (l.kind === "img") return setFavicon(l.src, "image/png");
    const css = getComputedStyle(document.documentElement);
    // --accent is paired with --on-accent (a test guarantees the contrast); --primary is not: a dark icon on it has only 2.9:1 in light Studio.
    const bg = (css.getPropertyValue("--accent").trim() || "#e8590c").replace(/[^#\w(),.% -]/g, "");
    const fg = (css.getPropertyValue("--on-accent").trim() || "#1d1d1b").replace(/[^#\w(),.% -]/g, "");
    const svg = document.querySelector(".side .brand-ic svg");
    if (!svg) return;
    const inner = svg.innerHTML;
    const out = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="${bg}"/><g transform="translate(6 6) scale(.8333)" fill="none" stroke="${fg}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${inner}</g></svg>`;
    setFavicon(`data:image/svg+xml;charset=utf-8,${encodeURIComponent(out)}`, "image/svg+xml");
  }, [l, deps]);
}
