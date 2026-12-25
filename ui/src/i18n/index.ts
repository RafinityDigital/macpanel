import { useSyncExternalStore } from "react";
import idBase from "./locales/id";
import enBase from "./locales/en";

// The dictionary is split: base files (locales/id.ts, en.ts) + parts per area (locales/parts/<area>.id.ts, <area>.en.ts), which are loaded automatically.
// One area = one file, so that many people can translate at the same time without conflicts. The keys are guarded by a test (i18n.test.ts), not by types.
const gather = (mods: Record<string, { default: Record<string, string> }>) => Object.assign({}, ...Object.values(mods).map((m) => m.default)) as Record<string, string>;
const id: Record<string, string> = { ...idBase, ...gather(import.meta.glob("./locales/parts/*.id.ts", { eager: true })) };
const en: Record<string, string> = { ...enBase, ...gather(import.meta.glob("./locales/parts/*.en.ts", { eager: true })) };

// To add a language: copy locales/id.ts to locales/<code>.ts, translate the values, then register one line in LOCALES. The test i18n.test.ts makes sure that
// every language has the same keys as id (the base language) and the same {x} placeholders.
export type Messages = Record<string, string>;
export const LOCALES: Record<string, { label: string; native: string; messages: Messages }> = {
  id: { label: "Indonesian", native: "Bahasa Indonesia", messages: id },
  en: { label: "English", native: "English", messages: en },
};
export const DEFAULT_LANG = "id";
const KEY = "panel-lang";
export type Key = string;

let mem: string | null = null; // fallback when storage is blocked
const subs = new Set<() => void>();
export const isLang = (v: unknown): v is string => typeof v === "string" && Object.prototype.hasOwnProperty.call(LOCALES, v);

/** Order: the choice stored in the browser (synchronized with the account at sign-in) > browser language > default. */
export function currentLang(): string {
  let s: string | null = null;
  try {
    s = localStorage.getItem(KEY);
  } catch {
    /* storage is blocked (private mode) */
  }
  if (!s) s = mem;
  if (isLang(s)) return s;
  const nav = (typeof navigator === "undefined" ? "" : navigator.language || "").slice(0, 2).toLowerCase();
  return isLang(nav) ? nav : DEFAULT_LANG;
}

export function setLang(l: string) {
  if (!isLang(l)) return;
  mem = l;
  try {
    localStorage.setItem(KEY, l);
  } catch {
    /* still applies to this session */
  }
  if (typeof document !== "undefined") document.documentElement.lang = l;
  subs.forEach((f) => f());
}

// The global local-domain suffix (.lab, .test, ...). It comes from the server (/api/me); before sign-in it is guessed from the address panel.<suffix>.
let tldMem = "";
const TLD_OK = /^[a-z]([a-z0-9-]{0,18}[a-z0-9])?(\.[a-z]([a-z0-9-]{0,18}[a-z0-9])?){0,2}$/;
const guessTld = () => {
  const m = typeof location === "undefined" ? null : /^panel\.(.+)$/.exec(location.hostname);
  return m && TLD_OK.test(m[1]) ? m[1] : "lab";
};
export const currentTld = () => tldMem || guessTld();
export function setTld(v: string | undefined | null) {
  if (v && TLD_OK.test(v) && v !== tldMem) {
    tldMem = v;
    subs.forEach((f) => f());
  }
}

/** Replaces {name} from vars; {tld} is filled automatically with the current local domain suffix when it is not given. */
export function format(msg: string, vars?: Record<string, string | number>): string {
  return msg.replace(/\{(\w+)\}/g, (m, k) => (vars && k in vars ? String(vars[k]) : k === "tld" ? currentTld() : m));
}

/** Plurals: if vars.n is a number and the key "<key>.one" exists, that form is used when Intl.PluralRules(language) says "one". Other languages may add
 *  ".few"/".many". */
export function translate(lang: string, key: Key, vars?: Record<string, string | number>): string {
  const msgs = LOCALES[lang]?.messages ?? LOCALES[DEFAULT_LANG].messages;
  let k: string = key;
  const n = vars?.n;
  if (typeof n === "number") {
    try {
      const form = new Intl.PluralRules(lang).select(n);
      if (form !== "other" && `${key}.${form}` in msgs) k = `${key}.${form}`;
    } catch {
      /* a language code Intl does not know: use the base form */
    }
  }
  const m = (msgs as Record<string, string>)[k] ?? (LOCALES[DEFAULT_LANG].messages as Record<string, string>)[k] ?? key;
  return format(m, vars);
}

export const t = (key: Key, vars?: Record<string, string | number>) => translate(currentLang(), key, vars);

/** Hook: the component is rendered again when the language changes. */
export function useT() {
  const lang = useSyncExternalStore((f) => (subs.add(f), () => void subs.delete(f)), currentLang);
  return (key: Key, vars?: Record<string, string | number>) => translate(lang, key, vars);
}
export const useLang = () => useSyncExternalStore((f) => (subs.add(f), () => void subs.delete(f)), currentLang);

/** Times always have 24 hours and a colon, like the fields where people type a schedule. */
export const clock = (d: Date) => [d.getHours(), d.getMinutes()].map((n) => String(n).padStart(2, "0")).join(":");

/** Locale tag for Intl/dates. id->id-ID, en->en-US; other languages use their own code. */
export const localeTag = () => ({ id: "id-ID", en: "en-US" } as Record<string, string>)[currentLang()] ?? currentLang();
/** Decimal separator of the current language (comma for id, period for en). */
export const decimalSep = () => (1.5).toLocaleString(localeTag()).charAt(1);
