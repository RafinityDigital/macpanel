import { describe, expect, it } from "vitest";
import type { EgressSource, EgressStatus } from "./egressModel";
import type { IpCheck, WarpStatus } from "./model";
import { appsStillOn, carriesProxy, choice, isReady, knownIp, needsAttention, proxyView } from "./proxyModel";

const w = (o: Partial<WarpStatus> = {}, on = false, port = 0): WarpStatus => ({
  installed: true, cli: true, registered: true, state: "connected", reason: "", mode: "proxy", mode_raw: "", mode_safe: true, proxy_port: 40000, proxy_alive: true,
  sysproxy: { enabled: on, services: [{ service: "Wi-Fi", enabled: on, server: "", port, foreign: false }], guard: on, bypass: [] },
  safe_modes: [], proxy_url: "", docker_proxy_url: "", ...o,
});
const vps: EgressSource = { id: "vps", kind: "ssh", port: 40100, alive: true, running: true };
const warp: EgressSource = { id: "warp", kind: "warp", port: 40000, alive: true, running: true };
const e = (active: string | null, ...sources: EgressSource[]): EgressStatus => ({ active, sources: sources.length ? sources : [warp, vps] });

describe("proxyView", () => {
  it("jalur keluar: langsung, lewat koneksi, tidak menjawab, proxy lain", () => {
    expect(proxyView(w(), e("vps")).exit).toBe("direct");
    expect(proxyView(w({}, true), e("vps")).exit).toBe("via");
    expect(proxyView(w({}, true), e("vps", { ...vps, alive: false })).exit).toBe("down");
    const f = w();
    f.sysproxy.services[0].foreign = true;
    expect(proxyView(f, e("vps")).exit).toBe("foreign");
  });
  it("tidak ada yang dipilih, atau id yang tidak ada di daftar: tidak pernah memilihkan WARP", () => {
    for (const a of [null, "hilang"]) expect(proxyView(w(), e(a))).toMatchObject({ chosen: null, ready: false });
    expect(proxyView(w({}, true), e(null)).exit).toBe("down");
  });
});

it("WARP siap hanya dalam mode proxy, walau portnya menjawab", () => {
  expect(isReady(warp, w())).toBe(true);
  expect(isReady(warp, w({ mode: "doh" }))).toBe(false);
  expect(isReady(vps, w({ state: "disconnected", proxy_alive: false }))).toBe(true);
});

it("Dipakai hanya saat proxy sistem menyala, selain itu Dipilih", () => {
  expect(choice(vps, proxyView(w({}, true), e("vps")))).toBe("used");
  expect(choice(vps, proxyView(w(), e("vps")))).toBe("chosen");
  expect(choice(warp, proxyView(w(), e("vps")))).toBe("");
});

it("carriesProxy: yang dipilih, atau yang portnya masih ditunjuk proxy sistem", () => {
  expect(carriesProxy(vps, w(), e("vps"))).toBe(false);
  expect(carriesProxy(vps, w({}, true, 40100), e("vps"))).toBe(true);
  expect(carriesProxy(vps, w({}, true, 40100), e("warp"))).toBe(true);
  expect(carriesProxy(vps, w({}, true, 40000), e("warp"))).toBe(false);
});

it("rincian terbuka sendiri hanya bila ada yang harus dikerjakan", () => {
  expect(needsAttention(vps, w(), e("vps"))).toBe(false);
  expect(needsAttention({ ...vps, alive: false }, w(), e("vps"))).toBe(true);
  expect(needsAttention({ ...vps, alive: false }, w(), e("warp"))).toBe(false);
  expect(needsAttention(warp, w({ mode_safe: false }), e("vps"))).toBe(true);
});

it("knownIp memakai ukuran terbaru untuk jalur yang sedang dipakai, bukan hasil koneksi lain", () => {
  const side = (ip: string) => ({ ip, colo: "", warp: "", error: "" });
  const ip: IpCheck = { source: "vps", direct: side("198.51.*.*"), proxy: side("203.0.*.*"), hidden: true, at: 20 };
  const c = { ...vps, check: { via: "192.0.*.*", at: 10 } };
  const on = proxyView(w({}, true), e("vps", c));
  expect(knownIp(on, ip)).toEqual({ ip: "203.0.*.*", at: 20 });
  expect(knownIp(on, { ...ip, at: 5 })).toEqual({ ip: "192.0.*.*", at: 10 });
  expect(knownIp(on, { ...ip, source: "warp" })).toEqual({ ip: "192.0.*.*", at: 10 });
  expect(knownIp(proxyView(w(), e("vps", c)), ip)).toEqual({ ip: "198.51.*.*", at: 20 });
  expect(knownIp(proxyView(w(), e("vps", c)), null)).toBeNull();
});

it("appsStillOn hanya aplikasi yang memakai proxy dari panel", () => {
  expect(appsStillOn(undefined)).toEqual([]);
  const a = { id: "a", uses_warp: true } as never;
  expect(appsStillOn([a, { id: "b", uses_warp: false, other: true } as never])).toEqual([a]);
});
