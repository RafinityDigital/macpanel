import { describe, expect, it } from "vitest";
import { blockState, helperReady, parsePort, protectedReason, revertFor, ruleState, secondsLeft, type FwStatus } from "./model";

const prot = { protected_any: [22], protected_none: [53, 80, 443, 9100, 9101, 41641] };

describe("ruleState", () => {
  it("aktif hanya bila helper membuktikannya di kernel", () => {
    expect(ruleState(8080, true, [8080])).toBe("active");
    expect(ruleState(8080, true, [])).toBe("down");
  });
  it("tanpa helper statusnya tidak terbukti", () => {
    expect(ruleState(8080, false, [8080])).toBe("pending");
  });
});

describe("parsePort", () => {
  it("menerima 1-65535 saja", () => {
    for (const ok of ["1", "80", " 8080 ", "65535"]) expect(parsePort(ok)).not.toBeNull();
    for (const bad of ["", "0", "65536", "-1", "80a", "1e3", "08080x", "123456", "80 80"]) expect(parsePort(bad)).toBeNull();
  });
});

describe("protectedReason", () => {
  it("SSH tidak boleh diblokir dengan mode apa pun", () => {
    expect(protectedReason(22, "tailnet", prot)).toBe("any");
    expect(protectedReason(22, "none", prot)).toBe("any");
  });
  it("port penting hanya boleh diblokir dari LAN, bukan total", () => {
    expect(protectedReason(443, "none", prot)).toBe("none");
    expect(protectedReason(443, "tailnet", prot)).toBe("");
  });
  it("port biasa boleh", () => expect(protectedReason(8080, "none", prot)).toBe(""));
});

describe("secondsLeft", () => {
  it("tidak negatif dan membulat ke atas", () => {
    expect(secondsLeft(100, 99_500)).toBe(1);
    expect(secondsLeft(100, 200_000)).toBe(0);
  });
});

describe("blockState: menurut aturan yang termuat, bukan berkasnya", () => {
  const st = (o: Partial<FwStatus["helper"]>, ports: number[] = [80], written = ports) => ({ helper: { installed: true, reachable: true, version: 1, outdated: false, pf_enabled: true, active: ports, pending: null, error: "", ...o }, ports: ports.map((port) => ({ port, mode: "tailnet" as const })), port_tertulis_diblokir: written });
  it("berlaku, tidak berlaku, tidak bisa dipastikan, dan tanpa aturan", () => {
    expect(blockState(80, false, st({}))).toBe("blocked");
    expect(blockState(80, true, st({ active: [] }))).toBe("off");
    expect(blockState(80, true, st({ pf_enabled: false }))).toBe("off");
    expect(blockState(80, true, st({ reachable: false, active: [] }))).toBe("unproven");
    expect(blockState(81, true, st({}))).toBe("none");
    expect(blockState(21118, true, st({}, [], [21118]))).toBe("unproven"); // kunci RustDesk lama
    expect(blockState(80, true, null)).toBe("unproven");
    expect(blockState(80, false, null)).toBe("none");
  });
});

describe("helperReady / revertFor", () => {
  const h = (o: Partial<FwStatus["helper"]>): Pick<FwStatus, "helper"> => ({ helper: { installed: true, reachable: true, version: 1, outdated: false, pf_enabled: true, active: [], pending: null, error: "", ...o } });
  it("siap bila menjawab dan versinya cocok", () => {
    expect(helperReady(h({}))).toBe(true);
    expect(helperReady(h({ reachable: false }))).toBe(false);
    expect(helperReady(h({ outdated: true }))).toBe(false);
  });
  it("blokir total dikembalikan otomatis, blokir dari LAN tidak", () => {
    expect(revertFor("none")).toBe(60);
    expect(revertFor("tailnet")).toBe(0);
  });
});
