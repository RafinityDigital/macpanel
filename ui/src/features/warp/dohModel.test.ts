import { describe, expect, it } from "vitest";
import { defaultProvider, dohPhase, servicesLabel, testVerdict, type DohStatus, type DohTest } from "./dohModel";

const st = (o: Partial<DohStatus>): DohStatus => ({ installed: true, enabled: false, provider: "", providers: ["cloudflare", "quad9", "google"], agent: false, guard: false, snippet: false, upstream_ok: false, system_ok: false, services: [], ...o });
const tr = (o: Partial<DohTest>): DohTest => ({ provider: "cloudflare", plain: "182.0.*.*", doh: "104.22.*.*", system: "", intercepted: true, system_uses_doh: false, ...o });

describe("dohPhase", () => {
  it("off when it has not been turned on, even if its parts happen to answer", () => {
    expect(dohPhase(st({ enabled: false, upstream_ok: true, system_ok: true }))).toBe("off");
  });
  it("on only when DoH AND the system resolver both answer", () => {
    expect(dohPhase(st({ enabled: true, upstream_ok: true, system_ok: true }))).toBe("on");
    expect(dohPhase(st({ enabled: true, upstream_ok: true, system_ok: false }))).toBe("broken");
    expect(dohPhase(st({ enabled: true, upstream_ok: false, system_ok: true }))).toBe("broken");
    expect(dohPhase(st({ enabled: true }))).toBe("broken");
  });
  it("held: the guard uses plain DNS for the time being; does not apply once it is turned off", () => {
    expect(dohPhase(st({ enabled: true, held: true, upstream_ok: true, system_ok: true }))).toBe("held");
    expect(dohPhase(st({ enabled: false, held: true }))).toBe("off");
  });
});

describe("testVerdict", () => {
  it("intercepted only when both paths could be read and differ", () => {
    expect(testVerdict(tr({}))).toBe("intercepted");
    expect(testVerdict(tr({ intercepted: false, doh: "182.0.*.*" }))).toBe("clean");
  });
  it("draws no conclusion when one of the paths does not answer", () => {
    expect(testVerdict(tr({ doh: "", intercepted: false }))).toBe("unknown");
    expect(testVerdict(tr({ plain: "", intercepted: false }))).toBe("unknown");
    expect(testVerdict(tr({ plain: "", doh: "" }))).toBe("unknown");
  });
  it("while All apps is on nothing is tested, whatever the paths contain", () => {
    expect(testVerdict(tr({ plain: "", intercepted: false, carried: true }))).toBe("carried");
    expect(testVerdict(tr({ plain: "", doh: "", intercepted: false, carried: true }))).toBe("carried");
  });
});

describe("defaultProvider", () => {
  it("uses the currently active provider when it is known", () => {
    expect(defaultProvider(st({ provider: "quad9" }))).toBe("quad9");
  });
  it("falls back to cloudflare, then to the first one, without making up a name", () => {
    expect(defaultProvider(st({ provider: "asing" }))).toBe("cloudflare");
    expect(defaultProvider(st({ providers: ["google"] }))).toBe("google");
    expect(defaultProvider(st({ providers: [] }))).toBe("");
  });
});

describe("servicesLabel", () => {
  it("tells apart the panel's own, automatic, and set by hand", () => {
    expect(servicesLabel({ name: "Wi-Fi", dns: ["127.0.0.1"], ours: true })).toBe("ours");
    expect(servicesLabel({ name: "Wi-Fi", dns: [], ours: false })).toBe("auto");
    expect(servicesLabel({ name: "Wi-Fi", dns: ["1.1.1.1"], ours: false })).toBe("custom");
  });
});
