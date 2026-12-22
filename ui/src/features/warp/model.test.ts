import { describe, expect, it } from "vitest";
import { BACK_ON_NOTICE_S, ipVerdict, IP_VERDICT_TONE, recentOutage, canSysproxy, foreignServices, phase, type WarpStatus } from "./model";

const base: WarpStatus = {
  installed: true, cli: true, registered: true, state: "connected", reason: "", mode: "proxy", mode_raw: "WarpProxy on port 40000", mode_safe: true,
  proxy_port: 40000, proxy_alive: true,
  sysproxy: { enabled: false, services: [{ service: "Wi-Fi", enabled: false, server: "", port: 0, foreign: false }], guard: false, bypass: ["*.lab"] },
  safe_modes: ["proxy", "doh", "dot"], proxy_url: "socks5://127.0.0.1:40000", docker_proxy_url: "socks5://host.docker.internal:40000",
};
const w = (o: Partial<WarpStatus>): WarpStatus => ({ ...base, ...o });

describe("phase", () => {
  it("siap hanya bila tersambung, mode proxy, dan proxy melayani", () => {
    expect(phase(base)).toBe("ready");
    expect(phase(w({ proxy_alive: false }))).toBe("dns");
    expect(phase(w({ mode: "doh" }))).toBe("dns");
  });
  it("mode tidak aman mengalahkan status tersambung", () => {
    expect(phase(w({ mode: "warp", mode_safe: false }))).toBe("unsafe");
    expect(phase(w({ mode: "warp", mode_safe: false, state: "disconnected" }))).toBe("unsafe");
  });
  it("belum terpasang atau belum terdaftar", () => {
    expect(phase(w({ installed: false }))).toBe("notinstalled");
    expect(phase(w({ cli: false }))).toBe("notinstalled");
    expect(phase(w({ registered: false }))).toBe("unregistered");
  });
  it("terputus dan menyambung", () => {
    expect(phase(w({ state: "disconnected" }))).toBe("off");
    expect(phase(w({ state: "unavailable" }))).toBe("off");
    expect(phase(w({ state: "connecting" }))).toBe("connecting");
  });
});

describe("canSysproxy", () => {
  it("butuh tersambung, mode proxy, dan proxy hidup sekaligus", () => {
    expect(canSysproxy(base)).toBe(true);
    expect(canSysproxy(w({ state: "disconnected" }))).toBe(false);
    expect(canSysproxy(w({ mode: "doh" }))).toBe(false);
    expect(canSysproxy(w({ proxy_alive: false }))).toBe(false);
  });
});

describe("foreignServices", () => {
  it("mendaftar layanan yang sudah memakai proxy milik orang lain", () => {
    const x = w({ sysproxy: { ...base.sysproxy, services: [{ service: "Wi-Fi", enabled: false, server: "p", port: 1, foreign: true }, { service: "Ethernet", enabled: false, server: "", port: 0, foreign: false }] } });
    expect(foreignServices(x)).toEqual(["Wi-Fi"]);
    expect(foreignServices(base)).toEqual([]);
  });
});

describe("pemberitahuan proxy sistem sempat mati", () => {
  const sp = (enabled: boolean, last_off: WarpStatus["sysproxy"]["last_off"]) => ({ ...base.sysproxy, enabled, last_off });
  const OFF = 1_000_000, ON = OFF + 3600;

  it("menyala lagi belum lama: rentang mati dikembalikan", () => {
    expect(recentOutage(sp(true, { off_at: OFF, on_at: ON }), ON + 60)).toEqual({ from: OFF, to: ON });
    expect(recentOutage(sp(true, { off_at: OFF, on_at: ON }), ON + BACK_ON_NOTICE_S)).toEqual({ from: OFF, to: ON });
  });

  it("sudah lewat batas tampil: tidak ada pemberitahuan", () => {
    expect(recentOutage(sp(true, { off_at: OFF, on_at: ON }), ON + BACK_ON_NOTICE_S + 1)).toBeNull();
  });

  it("masih mati, tanpa catatan, atau proxy sedang tidak menyala: tidak ada pemberitahuan 'sudah menyala'", () => {
    expect(recentOutage(sp(true, { off_at: OFF, on_at: null }), ON)).toBeNull();
    expect(recentOutage(sp(true, null), ON)).toBeNull();
    expect(recentOutage(sp(true, undefined), ON)).toBeNull();
    expect(recentOutage(sp(false, { off_at: OFF, on_at: ON }), ON + 60)).toBeNull();
  });

  it("catatan tidak masuk akal (nyala sebelum mati, atau di masa depan) diabaikan", () => {
    expect(recentOutage(sp(true, { off_at: ON, on_at: OFF }), ON + 60)).toBeNull();
    expect(recentOutage(sp(true, { off_at: OFF, on_at: ON }), ON - 3600)).toBeNull();
  });
});

describe("ipVerdict", () => {
  const side = (ip: string, error = "") => ({ ip, colo: "", warp: "", error });
  const base = { source: "warp", at: 0, hidden: false };
  it("jalur gagal = tidak bisa dipastikan (regresi: dulu tampil merah 'tidak tersembunyi')", () => {
    expect(ipVerdict({ ...base, direct: side("109.123.*.*"), proxy: side("", "waktu habis (curl 28)") })).toBe("unknown");
    expect(ipVerdict({ ...base, unknown: true, direct: side(""), proxy: side("104.28.*.*") })).toBe("unknown");
    expect(IP_VERDICT_TONE.unknown).toBe("warn");
  });
  it("dua IP ada tetapi tidak tersembunyi tetap merah; tersembunyi hijau", () => {
    expect(ipVerdict({ ...base, unknown: false, direct: side("109.123.*.*"), proxy: side("109.123.*.*") })).toBe("notHidden");
    expect(ipVerdict({ ...base, hidden: true, direct: side("109.123.*.*"), proxy: side("104.28.*.*") })).toBe("hidden");
  });
});
