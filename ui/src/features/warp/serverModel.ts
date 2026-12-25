// Pure model (no React) for proxy accounts and subscriptions. Tested in serverModel.test.ts.
import { matchServerText } from "../../serverText";

export interface ProxyServer {
  key: string;
  name: string;
  type: string;
  /** The address, already masked by the server. */
  host: string;
  ms: number | null;
  /** null = not tested yet, false = did not answer in the last test. */
  ok: boolean | null;
  /** This failure is old and is being retested in the background. */
  retest?: boolean;
  /** The account asks not to check the certificate: allowed by the user, or the request was refused. */
  insecure: "" | "allowed" | "refused";
  plain: boolean;
  blocked: boolean;
}

export interface ServerList {
  id: string;
  pick: string;
  now: string;
  running: boolean;
  servers: ProxyServer[];
}

const LABEL: Record<string, string> = { trojan: "Trojan", vless: "VLESS", vmess: "VMess", ss: "Shadowsocks", hysteria2: "Hysteria2" };
export const typeLabel = (t: string) => LABEL[t] ?? t;
export const typeList = (types: Record<string, number> | undefined) => Object.keys(types ?? {}).map(typeLabel).join(", ");

/** The ones that answer, fastest first, then the untested, then the failed; the original order is kept within each group. */
export function bySpeed(rows: readonly ProxyServer[]): ProxyServer[] {
  const rank = (s: ProxyServer) => (s.blocked ? 3 : s.ok === false ? 2 : s.ok ? 0 : 1);
  return [...rows].sort((a, b) => rank(a) - rank(b) || (a.ms ?? 0) - (b.ms ?? 0));
}

/** The pasted text is a single http subscription URL without encryption: needs consent before it is sent. */
export const isPlainHttp = (text: string) => /^http:\/\/\S+$/i.test(text.trim());

/** The refusal by lab because an account asks not to check the certificate; null for other errors. */
export function asksInsecure(e: unknown): { n: string; m: string } | null {
  const out = (e as { data?: { output?: unknown } } | null)?.data?.output;
  if (typeof out !== "string") return null;
  for (const line of out.split("\n")) {
    const hit = matchServerText("err.", line.trim().replace(/^lab: /, ""));
    if (hit?.key === "err.px.asks_insecure") return { n: hit.args.n, m: hit.args.m };
  }
  return null;
}

const HASH = /^(?=.*[0-9])(?=.*[a-f])[0-9a-f][0-9a-f-]{7,}$/i;

function linkName(line: string): string {
  try {
    const vmess = /^vmess:\/\/([A-Za-z0-9+/=_-]+)$/i.exec(line);
    if (vmess) {
      const bytes = Uint8Array.from(atob(vmess[1].replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
      return String((JSON.parse(new TextDecoder().decode(bytes)) as { ps?: unknown }).ps ?? "");
    }
    return decodeURIComponent(line.split("#").slice(1).join("#"));
  } catch {
    return "";
  }
}

/** The name already in the pasted text, for the name field. "" if there is none, or if it is random or a subscription URL (lab gets it from the provider). */
export function suggestName(text: string): string {
  const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  const links = lines.filter((l) => /^(trojan|vless|vmess|ss|hysteria2|hy2):\/\//i.test(l));
  const yaml = /(?:^|[{,\s-])name:\s*(?:"([^"]+)"|'([^']+)'|([^,}\n]+))/.exec(text.slice(Math.max(0, text.indexOf("proxies:"))));
  const count = links.length || (text.match(/(?:^|[{,\s-])server:/g) ?? []).length;
  const raw = links.length ? linkName(links[0]) : text.includes("proxies:") && yaml ? (yaml[1] ?? yaml[2] ?? yaml[3]) : "";
  const name = raw.replace(/\s+/g, " ").trim();
  if (!name || HASH.test(name) || name.includes("://")) return "";
  const more = count > 1 ? ` +${count - 1}` : "";
  return name.slice(0, 40 - more.length).trim() + more;
}

/** Search and filter are only useful for a long list. */
export const LONG_LIST = 10;
