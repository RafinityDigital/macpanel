import { cutName, matchServerText } from "../../serverText";

/** GET /api/public/domain: the domain of the owner at Cloudflare and what is open on it. */
export interface PublicDomain {
  installed: boolean;
  domain: string;
  state: "none" | "login" | "ready" | "broken";
  message: string;
  nameservers: string[];
  login: { url: string; expires: number };
  /** connected: null = could not be read. */
  tunnel: { running: boolean; connected: boolean | null };
  hook: { on: boolean; host: string; url: string };
  hosts: { site: string; host: string; url: string; since: number; ready: boolean }[];
  leftover: string[];
}

export const CF_DASH = "https://dash.cloudflare.com";
export const PD_LINK = "#/pengaturan/domain-publik";

/** The same rules as ValidDomain and HostLabelRE in internal/core/publicdomain.go. */
const DOMAIN = /^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$/;
const HOST = /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/;
export const validDomain = (d: string) => d.length <= 253 && DOMAIN.test(d);
export const validHost = (h: string) => HOST.test(h);

/** People paste the address from the browser: only the name of the domain is kept. */
export const cleanDomain = (raw: string) =>
  raw
    .trim()
    .toLowerCase()
    .replace(/^https?:\/\//, "")
    .replace(/[/?#].*$/, "")
    .replace(/\.$/, "");

/** The sign-in link: usable now, or its time is over. "" = none was made. */
export function linkState(d: PublicDomain, now = Date.now()): "" | "open" | "over" {
  const over = d.login.expires > 0 && d.login.expires * 1000 <= now;
  return over ? "over" : d.login.url ? "open" : "";
}

/** The output of lab after a failed command (from the error) or a good one (from the answer). */
const outputOf = (r: unknown): string[] => {
  const out = (r as { output?: unknown } | null | undefined)?.output;
  return typeof out === "string" ? out.split("\n").map((l) => l.trim()) : [];
};

/** `macpanel public domain set` refused a domain because it is not at Cloudflare: its nameservers now. null = refused for another reason. */
export function otherNameservers(e: unknown): string[] | null {
  for (const line of outputOf((e as { data?: unknown } | null)?.data)) {
    const m = matchServerText("lab.public.", cutName(line));
    if (m?.key === "lab.public.not_at_cloudflare") return m.args.names.split(", ").filter(Boolean);
  }
  return null;
}

/** What `macpanel public domain remove` could not delete at Cloudflare. Only its answer tells: afterwards nothing is left that could remember it. */
export const leftBehind = (r: unknown): string[] =>
  outputOf(r).flatMap((line) => {
    const m = matchServerText("jobsum.", line.replace(/^PERINGATAN: /, ""));
    return m?.key === "jobsum.public_left_behind" ? [m.args.name] : [];
  });
