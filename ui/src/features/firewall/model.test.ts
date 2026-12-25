import { describe, expect, it } from "vitest";
import { blockState, helperReady, parsePort, protectedReason, revertFor, ruleState, secondsLeft, type FwStatus } from "./model";

const prot = { protected_any: [22], protected_none: [53, 80, 443, 9100, 9101, 41641] };

describe("ruleState", () => {
  it("active only when the helper proves it in the kernel", () => {
    expect(ruleState(8080, true, [8080])).toBe("active");
    expect(ruleState(8080, true, [])).toBe("down");
  });
  it("without the helper the status is unproven", () => {
    expect(ruleState(8080, false, [8080])).toBe("pending");
  });
});

describe("parsePort", () => {
  it("accepts 1-65535 only", () => {
    for (const ok of ["1", "80", " 8080 ", "65535"]) expect(parsePort(ok)).not.toBeNull();
    for (const bad of ["", "0", "65536", "-1", "80a", "1e3", "08080x", "123456", "80 80"]) expect(parsePort(bad)).toBeNull();
  });
});

describe("protectedReason", () => {
  it("SSH must not be blocked in any mode", () => {
    expect(protectedReason(22, "tailnet", prot)).toBe("any");
    expect(protectedReason(22, "none", prot)).toBe("any");
  });
  it("an important port may only be blocked from the LAN, not completely", () => {
    expect(protectedReason(443, "none", prot)).toBe("none");
    expect(protectedReason(443, "tailnet", prot)).toBe("");
  });
  it("a normal port is allowed", () => expect(protectedReason(8080, "none", prot)).toBe(""));
});

describe("secondsLeft", () => {
  it("never negative and rounds up", () => {
    expect(secondsLeft(100, 99_500)).toBe(1);
    expect(secondsLeft(100, 200_000)).toBe(0);
  });
});

describe("blockState: by the rules that are loaded, not by the file", () => {
  const st = (o: Partial<FwStatus["helper"]>, ports: number[] = [80], written = ports) => ({ helper: { installed: true, reachable: true, version: 1, outdated: false, pf_enabled: true, active: ports, pending: null, error: "", ...o }, ports: ports.map((port) => ({ port, mode: "tailnet" as const })), port_tertulis_diblokir: written });
  it("in force, not in force, cannot be verified, and without a rule", () => {
    expect(blockState(80, false, st({}))).toBe("blocked");
    expect(blockState(80, true, st({ active: [] }))).toBe("off");
    expect(blockState(80, true, st({ pf_enabled: false }))).toBe("off");
    expect(blockState(80, true, st({ reachable: false, active: [] }))).toBe("unproven");
    expect(blockState(81, true, st({}))).toBe("none");
    expect(blockState(21118, true, st({}, [], [21118]))).toBe("unproven"); // the old RustDesk lock
    expect(blockState(80, true, null)).toBe("unproven");
    expect(blockState(80, false, null)).toBe("none");
  });
});

describe("helperReady / revertFor", () => {
  const h = (o: Partial<FwStatus["helper"]>): Pick<FwStatus, "helper"> => ({ helper: { installed: true, reachable: true, version: 1, outdated: false, pf_enabled: true, active: [], pending: null, error: "", ...o } });
  it("ready when it answers and its version matches", () => {
    expect(helperReady(h({}))).toBe(true);
    expect(helperReady(h({ reachable: false }))).toBe(false);
    expect(helperReady(h({ outdated: true }))).toBe(false);
  });
  it("a total block is rolled back automatically, a block from the LAN is not", () => {
    expect(revertFor("none")).toBe(60);
    expect(revertFor("tailnet")).toBe(0);
  });
});
