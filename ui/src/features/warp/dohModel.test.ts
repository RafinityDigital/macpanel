import { describe, expect, it } from "vitest";
import { defaultProvider, dohPhase, servicesLabel, testVerdict, type DohStatus, type DohTest } from "./dohModel";

const st = (o: Partial<DohStatus>): DohStatus => ({ installed: true, enabled: false, provider: "", providers: ["cloudflare", "quad9", "google"], agent: false, guard: false, snippet: false, upstream_ok: false, system_ok: false, services: [], ...o });
const tr = (o: Partial<DohTest>): DohTest => ({ provider: "cloudflare", plain: "182.0.*.*", doh: "104.22.*.*", system: "", intercepted: true, system_uses_doh: false, ...o });

describe("dohPhase", () => {
  it("mati bila belum dinyalakan, walau bagian-bagiannya kebetulan menjawab", () => {
    expect(dohPhase(st({ enabled: false, upstream_ok: true, system_ok: true }))).toBe("off");
  });
  it("menyala hanya bila DoH DAN resolver sistem sama-sama menjawab", () => {
    expect(dohPhase(st({ enabled: true, upstream_ok: true, system_ok: true }))).toBe("on");
    expect(dohPhase(st({ enabled: true, upstream_ok: true, system_ok: false }))).toBe("broken");
    expect(dohPhase(st({ enabled: true, upstream_ok: false, system_ok: true }))).toBe("broken");
    expect(dohPhase(st({ enabled: true }))).toBe("broken");
  });
  it("tertahan: penjaga memakai DNS biasa untuk sementara; tidak berlaku bila sudah dimatikan", () => {
    expect(dohPhase(st({ enabled: true, held: true, upstream_ok: true, system_ok: true }))).toBe("held");
    expect(dohPhase(st({ enabled: false, held: true }))).toBe("off");
  });
});

describe("testVerdict", () => {
  it("dicegat hanya bila kedua jalur terbaca dan berbeda", () => {
    expect(testVerdict(tr({}))).toBe("intercepted");
    expect(testVerdict(tr({ intercepted: false, doh: "182.0.*.*" }))).toBe("clean");
  });
  it("tidak menyimpulkan apa pun bila salah satu jalur tidak menjawab", () => {
    expect(testVerdict(tr({ doh: "", intercepted: false }))).toBe("unknown");
    expect(testVerdict(tr({ plain: "", intercepted: false }))).toBe("unknown");
    expect(testVerdict(tr({ plain: "", doh: "" }))).toBe("unknown");
  });
  it("selama Semua aplikasi menyala tidak ada yang diuji, apa pun isi jalurnya", () => {
    expect(testVerdict(tr({ plain: "", intercepted: false, carried: true }))).toBe("carried");
    expect(testVerdict(tr({ plain: "", doh: "", intercepted: false, carried: true }))).toBe("carried");
  });
});

describe("defaultProvider", () => {
  it("memakai penyedia yang sedang aktif bila dikenal", () => {
    expect(defaultProvider(st({ provider: "quad9" }))).toBe("quad9");
  });
  it("jatuh ke cloudflare, lalu ke yang pertama, tanpa mengarang nama", () => {
    expect(defaultProvider(st({ provider: "asing" }))).toBe("cloudflare");
    expect(defaultProvider(st({ providers: ["google"] }))).toBe("google");
    expect(defaultProvider(st({ providers: [] }))).toBe("");
  });
});

describe("servicesLabel", () => {
  it("membedakan milik panel, otomatis, dan diatur sendiri", () => {
    expect(servicesLabel({ name: "Wi-Fi", dns: ["127.0.0.1"], ours: true })).toBe("ours");
    expect(servicesLabel({ name: "Wi-Fi", dns: [], ours: false })).toBe("auto");
    expect(servicesLabel({ name: "Wi-Fi", dns: ["1.1.1.1"], ours: false })).toBe("custom");
  });
});
