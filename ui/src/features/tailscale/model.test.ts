import { describe, expect, it } from "vitest";
import { ACTIONS, actionsFor, phase, shortName, sortDevices, type Phase, type TsDevice, type TsInfo } from "./model";

const info = (o: Partial<TsInfo> & { state?: string }): TsInfo => ({ formula: true, daemon_plist: true, error: null, tailnet: o.state ? { state: o.state, self_online: true, peers: 1, peers_online: 1, health: [], ip: null, name: null, version: null } : null, ...o });
const all = Object.values(ACTIONS);

describe("tailscale", () => {
  it("fase dari status", () => {
    expect(phase(info({ formula: false }))).toBe("missing");
    expect(phase(info({ state: "Running" }))).toBe("running");
    expect(phase(info({ state: "Stopped" }))).toBe("stopped");
    expect(phase(info({ state: "NeedsLogin" }))).toBe("login");
    expect(phase(info({}))).toBe("unknown");
  });
  it("hanya tindakan yang berlaku untuk keadaan sekarang", () => {
    const ids = (p: Phase) => Object.fromEntries(Object.entries(actionsFor(p)).map(([k, v]) => [k, v.map((a) => a.id)]));
    expect(ids("running")).toEqual({ now: [], other: ["restart"], cut: ["down", "stop", "uninstall"] }); // sudah tersambung: tidak menawarkan login
    expect(ids("missing")).toEqual({ now: ["install"], other: [], cut: [] });
    expect(ids("stopped").now).toEqual(["login"]);
    expect(ids("login").now).toEqual(["login"]);
    expect(ids("unknown").now).toEqual(["start"]);
    for (const p of ["missing", "running", "stopped", "login", "unknown"] as const) {
      const a = actionsFor(p);
      expect(a.cut.every((x) => x.danger) && [...a.now, ...a.other].every((x) => !x.danger), p).toBe(true);
    }
  });
  it("semua yang memutus akses bertanda danger; lab tidak pernah menjalankan tailscale up; rencana tanpa --apply", () => {
    expect(all.filter((a) => a.danger).map((a) => a.id).sort()).toEqual(["down", "stop", "uninstall"]);
    expect(all.filter((a) => a.run.startsWith("lab ")).every((a) => !/\bup\b/.test(a.run))).toBe(true);
    expect(all.filter((a) => a.id !== "login").every((a) => a.run.includes("--apply") && !!a.plan && !a.plan.includes("--apply"))).toBe(true);
  });
  it("perangkat: online dulu, Mac ini paling atas", () => {
    const dev = (name: string, online: boolean, self = false): TsDevice => ({ name, dns: "", os: "", ips: ["100.64.0.1"], online, self });
    expect(sortDevices([dev("z", false), dev("b", true), dev("a", true), dev("mini", true, true)]).map((d) => d.name)).toEqual(["mini", "a", "b", "z"]);
    expect(shortName("mac-mini.tail1.ts.net")).toBe("mac-mini");
    expect(shortName(null)).toBe("");
  });
});
