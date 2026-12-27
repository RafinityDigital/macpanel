import { t, currentTld } from "../../i18n";
import { errMsg } from "../../serverText";

// Pure logic for the phone notification settings (ntfy). The rules for the topic and the server are the same as on the server.

export interface NotifyCfg {
  enabled: boolean;
  server: string;
  min: "bad" | "warn";
  /** Message language. "" = never set; absent on an old server. */
  lang?: string;
  topic_set: boolean;
  last: { at: number; ok: boolean; error?: string };
  default_server: string;
  /** Absent on an old server. */
  telegram?: TelegramCfg;
}

export interface TelegramCfg {
  enabled: boolean;
  token_set: boolean;
  bot: string;
  chat: string;
  chat_name: string;
  last: NotifyCfg["last"];
}

export interface TelegramChat {
  id: string;
  name: string;
  type: string;
}

/** Same rule as on the server (internal/overview/telegram.go). */
export const TG_TOKEN_RE = /^[0-9]{6,12}:[A-Za-z0-9_-]{30,50}$/;

export const chatType = (type: string): string => t(type === "private" ? "settings.tg.t.private" : type === "channel" ? "settings.tg.t.channel" : "settings.tg.t.group");

export const TOPIC_RE = /^[A-Za-z0-9_-]{16,64}$/;

export const topicError = (topic: string): string => (TOPIC_RE.test(topic) ? "" : t("settings.notify.topicErr"));

/** Server address: must be https and not an internal address. The server still checks again; this only makes errors appear before saving. */
export function serverError(raw: string): string {
  let u: URL;
  try {
    u = new URL(raw.trim());
  } catch {
    return t("settings.notify.srvInvalid");
  }
  if (u.protocol !== "https:") return t("settings.notify.srvHttps");
  if (u.username || u.password) return t("settings.notify.srvCreds");
  if (u.search || u.hash) return t("settings.notify.srvQuery");
  const h = u.hostname.toLowerCase();
  if (h === "localhost" || h.endsWith(".local") || h.endsWith(".lab") || h.endsWith(".internal") || h.endsWith(`.${currentTld()}`)) return t("settings.notify.srvInternalName");
  if (/^(127\.|10\.|192\.168\.|169\.254\.|0\.)/.test(h) || /^172\.(1[6-9]|2\d|3[01])\./.test(h) || h === "[::1]") return t("settings.notify.srvInternalIp");
  return "";
}

const ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-";

/** Random topic of 24 characters (144 bits) from a secure random source. The alphabet has 64 characters, so the byte mapping has no bias (64 divides 256). */
export function genTopic(rand: (n: number) => Uint8Array = (n) => crypto.getRandomValues(new Uint8Array(n))): string {
  return Array.from(rand(24), (b) => ALPHABET[b % 64]).join("");
}

export function lastText(l: NotifyCfg["last"] | undefined, nowSec: number): string {
  if (!l || !l.at) return t("settings.notify.never");
  const ago = Math.max(0, nowSec - l.at);
  const when = ago < 60 ? t("fmt.ago", { span: t("fmt.sec", { n: Math.floor(ago) }) }) : ago < 3600 ? t("fmt.ago", { span: t("fmt.min", { n: Math.floor(ago / 60) }) }) : t("fmt.ago", { span: t("fmt.hour", { n: Math.floor(ago / 3600) }) });
  return l.ok ? t("settings.notify.lastOk", { when }) : t("settings.notify.lastFail", { when, reason: l.error ? errMsg(l.error) : t("settings.notify.unknown") });
}
