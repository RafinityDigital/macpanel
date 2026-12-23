import { t } from "../../i18n";

export type SshKind = "password" | "root" | "kbd";
export type SshTone = "ok" | "warn" | "bad";

/** `is_default`: tidak ada baris config yang mengaturnya, jadi yang berlaku bawaan OpenSSH. */
export interface SshOpt {
  value: string;
  is_default: boolean;
}

/** GET /api/sys/security. `unreadable`: berkas config yang tidak bisa dibaca panel; isinya bisa saja menang atas nilai di sini. */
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

/** Nilai sshd mentah (no, yes, prohibit-password, ...) -> teks dan nada yang bisa dipahami; nilai tak dikenal tampil apa adanya dengan nada waspada. */
export function sshState(kind: SshKind, o: SshOpt): { text: string; tone: SshTone } {
  const v = o.value.trim().toLowerCase();
  if (!v) return { text: t("fmt.na"), tone: "warn" };
  const s = known(kind, v) ?? { text: o.value, tone: "warn" as const };
  return o.is_default ? { ...s, text: t("system.sec.default", { v: s.text }) } : s;
}

/** Login hanya dengan kunci: true/false bila terbaca pasti, null bila ada config yang tidak terbaca. */
export function keyOnly(i: SecInfo | null): boolean | null {
  if (!i || i.ssh.unreadable.length > 0) return null;
  return i.ssh.password_auth.value === "no" && i.ssh.kbd_interactive.value === "no";
}
