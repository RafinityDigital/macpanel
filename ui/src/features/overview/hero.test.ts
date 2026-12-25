import { describe, expect, it } from "vitest";
import { heroOf, type HeroSvc } from "./hero";

const s = (label: string, o: Partial<HeroSvc> = {}): HeroSvc => ({ label, installed: true, optional: false, state: "running", ...o });

describe("heroOf", () => {
  it("everything running: all", () => {
    const h = heroOf([s("nginx"), s("php"), s("mailpit", { optional: true })]);
    expect(h).toMatchObject({ kind: "all", running: 3, total: 3 });
  });
  it("optional ones off on purpose: core, not all (the case of 17 out of 19 that contradicted the heading)", () => {
    const h = heroOf([s("nginx"), s("Apache", { optional: true, state: "stopped" }), s("Docker", { optional: true, state: "stopped" })]);
    expect(h.kind).toBe("core");
    expect(h.running).toBe(1);
    expect(h.total).toBe(3);
    expect(h.off.map((x) => x.label)).toEqual(["Apache", "Docker"]);
  });
  it("a core service that Stop turned off: no problem, but the heading does not say that the core services run", () => {
    const h = heroOf([s("nginx"), s("MariaDB", { state: "stopped", off: true }), s("Apache", { optional: true, state: "stopped" })]);
    expect(h.kind).toBe("chosen");
    expect(h.bad).toEqual([]);
    expect(h.off.map((x) => x.label)).toEqual(["MariaDB", "Apache"]);
    expect(heroOf([s("MariaDB", { state: "stopped", off: true }), s("Redis", { state: "error" })]).kind).toBe("bad");
  });
  it("core service down: bad, even when optional ones are off too", () => {
    const h = heroOf([s("nginx", { state: "stopped" }), s("Apache", { optional: true, state: "stopped" })]);
    expect(h.kind).toBe("bad");
    expect(h.bad.map((x) => x.label)).toEqual(["nginx"]);
  });
  it("what is not installed does not count", () => {
    const h = heroOf([s("nginx"), s("Redis", { installed: false, state: "running" }), s("Memcached", { installed: false, optional: true, state: "stopped" })]);
    expect(h).toMatchObject({ kind: "all", total: 1, running: 1 });
  });
});
