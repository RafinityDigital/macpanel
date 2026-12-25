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
  it("ready only when connected, in proxy mode, and the proxy is serving", () => {
    expect(phase(base)).toBe("ready");
    expect(phase(w({ proxy_alive: false }))).toBe("dns");
    expect(phase(w({ mode: "doh" }))).toBe("dns");
  });
  it("an unsafe mode wins over the connected state", () => {
    expect(phase(w({ mode: "warp", mode_safe: false }))).toBe("unsafe");
    expect(phase(w({ mode: "warp", mode_safe: false, state: "disconnected" }))).toBe("unsafe");
  });
  it("not installed or not registered", () => {
    expect(phase(w({ installed: false }))).toBe("notinstalled");
    expect(phase(w({ cli: false }))).toBe("notinstalled");
    expect(phase(w({ registered: false }))).toBe("unregistered");
  });
  it("disconnected and connecting", () => {
    expect(phase(w({ state: "disconnected" }))).toBe("off");
    expect(phase(w({ state: "unavailable" }))).toBe("off");
    expect(phase(w({ state: "connecting" }))).toBe("connecting");
  });
});

describe("canSysproxy", () => {
  it("needs to be connected, in proxy mode, and the proxy alive, all at once", () => {
    expect(canSysproxy(base)).toBe(true);
    expect(canSysproxy(w({ state: "disconnected" }))).toBe(false);
    expect(canSysproxy(w({ mode: "doh" }))).toBe(false);
    expect(canSysproxy(w({ proxy_alive: false }))).toBe(false);
  });
});

describe("foreignServices", () => {
  it("lists the services that already use someone else's proxy", () => {
    const x = w({ sysproxy: { ...base.sysproxy, services: [{ service: "Wi-Fi", enabled: false, server: "p", port: 1, foreign: true }, { service: "Ethernet", enabled: false, server: "", port: 0, foreign: false }] } });
    expect(foreignServices(x)).toEqual(["Wi-Fi"]);
    expect(foreignServices(base)).toEqual([]);
  });
});

describe("notice that the system proxy was off for a while", () => {
  const sp = (enabled: boolean, last_off: WarpStatus["sysproxy"]["last_off"]) => ({ ...base.sysproxy, enabled, last_off });
  const OFF = 1_000_000, ON = OFF + 3600;

  it("back on not long ago: returns the period it was off", () => {
    expect(recentOutage(sp(true, { off_at: OFF, on_at: ON }), ON + 60)).toEqual({ from: OFF, to: ON });
    expect(recentOutage(sp(true, { off_at: OFF, on_at: ON }), ON + BACK_ON_NOTICE_S)).toEqual({ from: OFF, to: ON });
  });

  it("past the display limit: no notice", () => {
    expect(recentOutage(sp(true, { off_at: OFF, on_at: ON }), ON + BACK_ON_NOTICE_S + 1)).toBeNull();
  });

  it("still off, no record, or the proxy is not on now: no 'back on' notice", () => {
    expect(recentOutage(sp(true, { off_at: OFF, on_at: null }), ON)).toBeNull();
    expect(recentOutage(sp(true, null), ON)).toBeNull();
    expect(recentOutage(sp(true, undefined), ON)).toBeNull();
    expect(recentOutage(sp(false, { off_at: OFF, on_at: ON }), ON + 60)).toBeNull();
  });

  it("a record that makes no sense (on before off, or in the future) is ignored", () => {
    expect(recentOutage(sp(true, { off_at: ON, on_at: OFF }), ON + 60)).toBeNull();
    expect(recentOutage(sp(true, { off_at: OFF, on_at: ON }), ON - 3600)).toBeNull();
  });
});

describe("ipVerdict", () => {
  const side = (ip: string, error = "") => ({ ip, colo: "", warp: "", error });
  const base = { source: "warp", at: 0, hidden: false };
  it("a failed path = cannot be determined (regression: used to show a red 'not hidden')", () => {
    expect(ipVerdict({ ...base, direct: side("109.123.*.*"), proxy: side("", "waktu habis (curl 28)") })).toBe("unknown");
    expect(ipVerdict({ ...base, unknown: true, direct: side(""), proxy: side("104.28.*.*") })).toBe("unknown");
    expect(IP_VERDICT_TONE.unknown).toBe("warn");
  });
  it("two IPs that are there but not hidden stay red; hidden is green", () => {
    expect(ipVerdict({ ...base, unknown: false, direct: side("109.123.*.*"), proxy: side("109.123.*.*") })).toBe("notHidden");
    expect(ipVerdict({ ...base, hidden: true, direct: side("109.123.*.*"), proxy: side("104.28.*.*") })).toBe("hidden");
  });
});
