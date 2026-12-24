/// <reference types="node" />
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { canReview, COLLISION, confirmMatches, keptNames, leavingHost, PUBLIC, parseResult, phaseOf, RECOMMENDED, RESERVED, validateTld } from "./domainModel";

const py = readFileSync("../cli/labcli/domain.py", "utf8");
const pyTuple = (name: string) => [...new RegExp(`${name} = \\(([^)]*)\\)`).exec(py)![1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
const pySet = (name: string) => [...new RegExp(`${name} = \\{([^}]*)\\}`).exec(py)![1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
const pyWords = (name: string) => new RegExp(`${name} = set\\(\\s*((?:"[^"]*"\\s*)+)\\.split\\(\\)`, "s").exec(py)![1].replace(/"\s*"/g, " ").replace(/"/g, "").trim().split(/\s+/);

describe("domainModel", () => {
  it("daftar dan aturan sama dengan server (cli/labcli/domain.py)", () => {
    expect([...RECOMMENDED]).toEqual(pyTuple("RECOMMENDED"));
    expect([...RESERVED].sort()).toEqual(pySet("RESERVED").sort());
    expect([...COLLISION].sort()).toEqual(pySet("COLLISION").sort());
    expect([...new Set(PUBLIC)].sort()).toEqual([...new Set(pyWords("PUBLIC"))].sort());
  });
  it.each([
    ["lab", "ok", "recommended"], [".TEST", "ok", "recommended"], ["home.arpa", "ok", "recommended"], ["internal", "ok", "recommended"],
    ["corp", "warn", "collision"], ["mycompany", "warn", "custom"], ["dev", "bad", "public"], ["id", "bad", "public"], ["zz", "bad", "public"], ["lab.dev", "bad", "public"],
    ["local", "bad", "reserved"], ["foo.local", "bad", "reserved"], ["", "bad", "empty"], ["a b", "bad", "format"], ["-x", "bad", "format"],
    ["a.b.c.d", "bad", "format"], ["x".repeat(41), "bad", "format"], ["aaaaaaaaaaaaaaa.bbbbbbbbbbbbbbb.ccccccccccccccc", "bad", "format"], ["lab;rm", "bad", "format"],
  ])("validateTld(%j) -> %s/%s", (raw, level, code) => {
    const v = validateTld(raw);
    expect([v.level, v.code]).toEqual([level, code]);
    expect(v.ok).toBe(level !== "bad");
  });
  it("canReview: sah, beda dari sekarang, risiko disetujui", () => {
    expect(canReview(validateTld("test"), "lab", false)).toBe(true);
    expect(canReview(validateTld("lab"), "lab", false)).toBe(false);
    expect(canReview(validateTld("dev"), "lab", true)).toBe(false);
    expect(canReview(validateTld("mycompany"), "lab", false)).toBe(false);
    expect(canReview(validateTld("mycompany"), "lab", true)).toBe(true);
  });
  it("konfirmasi harus persis sama", () => {
    expect(confirmMatches("test", "test")).toBe(true);
    for (const x of ["", " ", "tes", "TEST", " test", "test "]) expect(confirmMatches(x, "test")).toBe(false);
  });
  it("parseResult mengambil JSON dari baris OK terakhir dan tahan keluaran rusak", () => {
    const out = 'langkah\n  - cadangan: /x\nOK: {"old":"lab","new":"test","backup":"/b","manual":[{"code":"relogin","host":"panel.test"}],"warn_certs":[],"panel_restart":true}\n';
    expect(parseResult(out)?.new).toBe("test");
    expect(parseResult(out)?.manual[0].code).toBe("relogin");
    expect(parseResult("OK: {rusak")).toBeNull();
    expect(parseResult("tidak ada")).toBeNull();
  });
  it("keptNames: daftar yang dipertahankan rollback, kosong bila tidak disebut atau rusak", () => {
    expect(keptNames('OK: {"restored": 3, "kept": ["a", "b"], "tld": "lab"}')).toEqual(["a", "b"]);
    for (const out of ['OK: {"restored": 3, "tld": "lab"}', "OK: {rusak", ""]) expect(keptNames(out)).toEqual([]);
  });
  it("leavingHost: hanya bila alamat halaman ini yang akan dimatikan", () => {
    const d = { tld: "test", old: "lab" };
    expect(leavingHost("panel.lab", "finish", d)).toEqual({ host: "panel.lab", next: "panel.test" });
    expect(leavingHost("panel.test", "finish", d)).toBeNull();
    expect(leavingHost("panel.test", "rollback", d)).toEqual({ host: "panel.test", next: "panel.lab" });
    expect(leavingHost("panel.lab", "rollback", d)).toBeNull();
    expect(leavingHost("localhost", "finish", d)).toBeNull();
    expect(leavingHost("panel.lab", "finish", { tld: "test", old: null })).toBeNull();
  });
  it("phaseOf", () => {
    expect(phaseOf({ old: null })).toBe("normal");
    expect(phaseOf({ old: "lab" })).toBe("transition");
  });
});
