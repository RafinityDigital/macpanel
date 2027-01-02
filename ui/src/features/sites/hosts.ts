import { currentTld, t } from "../../i18n";

/** Tidies up a domain field: a pasted full URL becomes just the host name (without scheme, path, port or trailing dot), in lower case. */
export function normalizeHost(raw: string): string {
  let h = raw.trim().toLowerCase();
  h = h.replace(/^[a-z][a-z0-9+.-]*:\/\//, "");
  h = h.replace(/^[^@/]*@/, "");
  h = h.split(/[/?#]/)[0];
  h = h.replace(/:\d+$/, "");
  return h.replace(/\.+$/, "").trim();
}

export function normalizeHosts(text: string): string[] {
  return text.split("\n").map(normalizeHost).filter(Boolean);
}

/** What is wrong with the additional domains. The same rules as aliasOK and publicHostOK in internal/sites/access.go; what only the server knows (used by another site) it says itself. */
export function hostsErr(hosts: string[]): string {
  const own = new RegExp(`^[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?\\.${currentTld().replace(/\./g, "\\.")}$`);
  const fits = (h: string) => own.test(h) || (h.length <= 253 && !/\.(local|localhost)$/.test(h) && !h.endsWith(`.${currentTld()}`) && !/^[0-9.]+$/.test(h) && /^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/.test(h));
  const bad = hosts.find((h) => !fits(h));
  if (bad) return t("dev.set.domBad", { domain: bad });
  const twice = hosts.find((h, i) => hosts.indexOf(h) !== i);
  return twice ? t("dev.set.domTwice", { domain: twice }) : hosts.length > 10 ? t("dev.set.domMany") : "";
}

/** What is wrong with the addresses that may open the site: inTailnet in internal/sites/access.go. IPv6 is left to the server. */
export function ipsErr(ips: string[]): string {
  const fits = (s: string) => {
    if (s.includes(":")) return true;
    const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?:\/(\d{1,2}))?$/.exec(s);
    if (!m) return false;
    const [a, b, c, d] = m.slice(1, 5).map(Number);
    const bits = m[5] === undefined ? 32 : Number(m[5]);
    if (Math.max(a, b, c, d) > 255 || bits > 32) return false;
    const whole = bits === 32 || (a * 2 ** 24 + b * 2 ** 16 + c * 2 ** 8 + d) % 2 ** (32 - bits) === 0; // 100.64.0.1/16 is refused: the network is 100.64.0.0/16
    return whole && ((a === 127 && bits >= 8) || (a === 100 && b >= 64 && b < 128 && bits >= 10));
  };
  const bad = ips.find((s) => !fits(s));
  return bad ? t("dev.set.ipBad", { ip: bad }) : ips.length > 20 ? t("dev.set.ipMany") : "";
}
