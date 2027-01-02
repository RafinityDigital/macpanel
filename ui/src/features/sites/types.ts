import type { Tone } from "../../ui";
import { t } from "../../i18n";
import { isOperator } from "../../role";

export interface Site {
  name: string;
  host: string;
  mode: string;
  target: string;
  php?: string;
  system: boolean;
  enabled: boolean;
  http: number;
  ms: number;
  ssl_days: number | null;
  maint?: boolean;
  /** A test copy of another site; the panel does not check whether it answers. */
  copy?: SiteCopy;
}
export interface SiteCopy { parent: string; branch: string; state: string }
export interface Rewrite {
  from: string;
  to: string;
  flag: string;
}
export interface Model {
  mode: string;
  target: string;
  php?: string;
  preset?: string;
  rewrites: Rewrite[];
  max_body_mb: number;
  read_timeout_s: number;
  force_https: boolean;
  gzip: boolean;
  aliases?: string[];
  public_ack?: boolean;
  auth?: boolean;
  allow_ips?: string[];
}

export const MODE_LABEL: Record<string, string> = {
  php: "PHP",
  proxy: "Proxy",
  get statis() { return t("dev.site.mode.statis"); },
  apache: "Apache",
  get kustom() { return t("dev.site.mode.kustom"); },
};

export function health(s: Site): { tone: Tone; text: string } {
  if (!s.enabled) return { tone: "mute", text: t("dev.site.paused") };
  if (s.http === 0) return { tone: "bad", text: t("dev.site.noReply") };
  if (s.http >= 500) return { tone: "bad", text: t("dev.site.httpErr", { code: s.http }) };
  // Asking for a password means that the site answers and its lock works; that is not a problem.
  if (s.http === 401) return { tone: "mute", text: t("dev.site.http401") };
  if (s.http >= 400) return { tone: "warn", text: s.http === 403 ? t("dev.site.http403") : s.http === 404 ? t("dev.site.http404") : `${s.http}` };
  if (s.http >= 300) return { tone: "mute", text: `${s.http} · ${s.ms} ms` };
  return { tone: "ok", text: `${s.http} · ${s.ms} ms` };
}

/** The next step for an unhealthy site. null = nothing needs to be done (healthy, paused, redirected or asking for a password). A role that an admin made cannot open
 *  the pages for it, nor change the folder or port of the site, so there the step is to ask an admin. */
export function healthHelp(s: Site): { text: string; href?: string; link?: string } | null {
  if (!s.enabled || s.http === 401 || (s.http > 0 && s.http < 400)) return null;
  const ask = isOperator();
  const apps = (text: string, asked: string, id: string) => (ask ? { text: asked } : { text, href: `#/aplikasi/${id}`, link: t("manage.db.openApps") });
  if (s.http === 0) return apps(t("dev.site.help.noReply"), t("dev.site.help.noReplyAsk"), "nginx");
  if (s.http === 502 && s.mode === "php" && s.php) return apps(t("dev.site.help.fpm", { php: s.php }), t("dev.site.help.fpmAsk", { php: s.php }), `php-${s.php}`);
  if (s.http === 502 && s.mode === "apache") return apps(t("dev.site.help.apache"), t("dev.site.help.apacheAsk"), "httpd");
  if (s.http === 502 && s.mode === "proxy") return isOperator() ? { text: t("dev.site.help.proxyAsk", { port: s.target }) } : { text: t("dev.site.help.proxy", { port: s.target }), href: "#/tugas/worker", link: t("nav.tasks") };
  if (s.http >= 500) return { text: t(ask ? "dev.site.help.appAsk" : "dev.site.help.app") };
  if (s.http === 403) return { text: t(ask ? "dev.site.help.403Ask" : "dev.site.help.403") };
  return s.http === 404 ? { text: t(ask ? "dev.site.help.404Ask" : "dev.site.help.404") } : null;
}

/** Certificates in the site list and summary. Same threshold as the server alert and the Machine health card, so a site is not yellow here and "OK" there. */
export const CERT_WARN_DAYS = 14;
export function cert(days: number): { tone: Tone; text: string } {
  if (days <= 0) return { tone: "bad", text: t("dev.ssl.expired") };
  return { tone: days < CERT_WARN_DAYS ? "warn" : "ok", text: t("fmt.day", { n: days }) };
}

