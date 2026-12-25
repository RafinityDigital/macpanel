import { describe, expect, it } from "vitest";
import { keyOnly, sshState, type SecInfo, type SshKind } from "./ssh";

const st = (kind: SshKind, value: string, is_default = false) => sshState(kind, { value, is_default });

describe("sshState", () => {
  it("a raw sshd value is never shown as it is when the value is known", () => {
    for (const [kind, v] of [["root", "no"], ["kbd", "no"], ["root", "yes"], ["kbd", "yes"], ["root", "prohibit-password"], ["root", "without-password"], ["root", "forced-commands-only"], ["password", "no"], ["password", "yes"]] as const) {
      expect(st(kind, v).text, `${kind}=${v}`).not.toBe(v);
    }
  });
  it("tone: safe = ok, root login or password enabled = bad, kbd enabled = warn", () => {
    expect(st("root", "no").tone).toBe("ok");
    expect(st("root", "prohibit-password").tone).toBe("ok");
    expect(st("root", "yes").tone).toBe("bad");
    expect(st("password", "yes").tone).toBe("bad");
    expect(st("password", "no").tone).toBe("ok");
    expect(st("kbd", "no").tone).toBe("ok");
    expect(st("kbd", "yes").tone).toBe("warn");
  });
  it("a default value is judged the same and called the default ('yes (bawaan)' used to show yellow, not red)", () => {
    expect(st("password", "yes", true)).toEqual({ text: "Diizinkan (bawaan)", tone: "bad" });
    expect(st("root", "prohibit-password", true)).toEqual({ text: "Hanya kunci (bawaan)", tone: "ok" });
  });
  it("empty and unknown: does not falsely claim to be safe", () => {
    expect(st("root", "").tone).toBe("warn");
    expect(st("root", "").text).not.toBe("");
    expect(st("kbd", "banana")).toEqual({ text: "banana", tone: "warn" });
  });
});

describe("keyOnly", () => {
  const info = (pw: string, kbd: string, unreadable: string[] = []): SecInfo => ({ firewall: true, ssh: { password_auth: { value: pw, is_default: false }, root_login: { value: "no", is_default: false }, kbd_interactive: { value: kbd, is_default: false }, unreadable } });
  it("key only when the password AND the interactive code are refused; unreadable = unknown", () => {
    expect(keyOnly(info("no", "no"))).toBe(true);
    expect(keyOnly(info("no", "yes"))).toBe(false);
    expect(keyOnly(info("yes", "no"))).toBe(false);
    expect(keyOnly(info("no", "no", ["/etc/ssh/sshd_config.d/x.conf"]))).toBeNull();
    expect(keyOnly(null)).toBeNull();
  });
});
