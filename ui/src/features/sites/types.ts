import type { Tone } from "../../ui";
import { t } from "../../i18n";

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
}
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
  // Minta kata sandi berarti situsnya menjawab dan kuncinya bekerja, bukan gangguan.
  if (s.http === 401) return { tone: "mute", text: t("dev.site.http401") };
  if (s.http >= 400) return { tone: "warn", text: s.http === 403 ? t("dev.site.http403") : s.http === 404 ? t("dev.site.http404") : `${s.http}` };
  if (s.http >= 300) return { tone: "mute", text: `${s.http} · ${s.ms} ms` };
  return { tone: "ok", text: `${s.http} · ${s.ms} ms` };
}

/** Langkah berikutnya untuk situs yang tidak sehat. null = tidak ada yang perlu dilakukan (sehat, dijeda, dialihkan, atau minta kata sandi). */
export function healthHelp(s: Site): { text: string; href?: string; link?: string } | null {
  if (!s.enabled || s.http === 401 || (s.http > 0 && s.http < 400)) return null;
  const apps = (text: string, id: string) => ({ text, href: `#/aplikasi/${id}`, link: t("manage.db.openApps") });
  if (s.http === 0) return apps(t("dev.site.help.noReply"), "nginx");
  if (s.http === 502 && s.mode === "php" && s.php) return apps(t("dev.site.help.fpm", { php: s.php }), `php-${s.php}`);
  if (s.http === 502 && s.mode === "apache") return apps(t("dev.site.help.apache"), "httpd");
  if (s.http === 502 && s.mode === "proxy") return { text: t("dev.site.help.proxy", { port: s.target }), href: "#/tugas/worker", link: t("nav.tasks") };
  if (s.http >= 500) return { text: t("dev.site.help.app") };
  if (s.http === 403) return { text: t("dev.site.help.403") };
  return s.http === 404 ? { text: t("dev.site.help.404") } : null;
}

/** Sertifikat di daftar dan ringkasan situs. Ambang sama dengan peringatan server dan kartu Kesehatan mesin, supaya situs yang sama tidak kuning di sini dan "Aman" di sana. */
export const CERT_WARN_DAYS = 14;
export function cert(days: number): { tone: Tone; text: string } {
  if (days <= 0) return { tone: "bad", text: t("dev.ssl.expired") };
  return { tone: days < CERT_WARN_DAYS ? "warn" : "ok", text: t("fmt.day", { n: days }) };
}

export interface Stats {
  exists: boolean;
  requests: number;
  bytes: number;
  days: { day: string; n: number }[];
  status: Record<string, number>;
  paths: { path: string; n: number }[];
  ips: { ip: string; n: number }[];
  note: string;
}
