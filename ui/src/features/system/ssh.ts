import { t } from "../../i18n";

export type SshKind = "password" | "root" | "kbd";
export type SshTone = "ok" | "warn" | "bad";

/** `is_default`: no config line sets it, so the OpenSSH default applies. */
export interface SshOpt {
  value: string;
  is_default: boolean;
}

/** GET /api/sys/security. `unreadable`: config files that the panel cannot read; their content may well win over the values here. */
export interface SecInfo {
  firewall: boolean | null;
  ssh: { password_auth: SshOpt; root_login: SshOpt; kbd_interactive: SshOpt; unreadable: string[] };
}

function known(kind: SshKind, v: string): { text: string; tone: SshTone } | null {
  if (v === "no") return { text: kind === "password" ? t("system.sec.pwOff") : t("system.sec.ssh.no"), tone: "ok" };
  if (v === "yes") return { text: t("system.sec.ssh.yes"), tone: kind === "kbd" ? "warn" : "bad" };
  if (kind === "root" && (v === "prohibit-password" || v === "without-password")) return { text: t("system.sec.ssh.keyOnly"), tone: "ok" };
  if (kind === "root" && v === "forced-commands-only") return { text: t("system.sec.ssh.forced"), tone: "ok" };
  return null;
}

/** Raw sshd value (no, yes, prohibit-password, ...) -> an understandable text and tone; an unknown value is shown as it is with a caution tone. */
export function sshState(kind: SshKind, o: SshOpt): { text: string; tone: SshTone } {
  const v = o.value.trim().toLowerCase();
  if (!v) return { text: t("fmt.na"), tone: "warn" };
  const s = known(kind, v) ?? { text: o.value, tone: "warn" as const };
  return o.is_default ? { ...s, text: t("system.sec.default", { v: s.text }) } : s;
}

/** Login with a key only: true/false when it was read for certain, null when some config is unreadable. */
export function keyOnly(i: SecInfo | null): boolean | null {
  if (!i || i.ssh.unreadable.length > 0) return null;
  return i.ssh.password_auth.value === "no" && i.ssh.kbd_interactive.value === "no";
}
