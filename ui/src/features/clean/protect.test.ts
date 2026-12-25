import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { OLD_DAYS, SKIP_CODES, installerBytes, olderThan, isMasked, parseHistory, parseLarge, parsePurge, purgeBytes, purgeable, parseApps, removableApps, appBytes, skipList, skipReason, tierBytes, type Scan } from "./model";
import en from "../../i18n/locales/parts/system.en";
import id from "../../i18n/locales/parts/system.id";

const row = (rid: string, tier: "safe" | "careful", bytes: number) => ({ id: rid, label: rid, tier, bytes, complete: true, why: "", cost: "", paths: [] });
const scan: Scan = { at: 1, safe_bytes: 0, careful_bytes: 0, disk_free: 1, rows: [row("a", "safe", 100), row("b", "safe", 40), row("bk:x", "careful", 7)] };

describe("skip reasons with a code", () => {
  it("uses the translation for known codes and falls back to the CLI text for others", () => {
    expect(skipReason({ id: "a", reason: "teks cli", code: "protected" })).not.toBe("teks cli");
    expect(skipReason({ id: "a", reason: "teks cli", code: "busy", args: { procs: "node" } })).toContain("node");
    expect(skipReason({ id: "a", reason: "teks cli", code: "refused" })).toBe("teks cli");
    expect(skipReason({ id: "a", reason: "teks cli", code: "kode-baru" })).toBe("teks cli");
    expect(skipReason({ id: "a", reason: "teks cli" })).toBe("teks cli");
    expect(skipList([{ id: "a", reason: "x", code: "protected" }, { id: "b", reason: "y" }])).toMatch(/^a \(.+\); b \(y\)$/);
  });
  it("SKIP_CODES is identical to the codes in cli/labcli/clean.py and has en + id translations", () => {
    const py = ["clean.py", "cleaninst.py", "cleanpurge.py", "cleanagents.py", "cleanapps.py"].map((f) => readFileSync(new URL(`../../../../cli/labcli/${f}`, import.meta.url), "utf8")).join("\n");
    const used = new Set<string>();
    for (const m of py.matchAll(/skip\(\w+, [^\n]*?"([a-z_]+)"(?:\)|,)/g)) used.add(m[1]);
    for (const m of py.matchAll(/APP_SKIP = \{([^}]*)\}/g)) for (const x of m[1].matchAll(/: "([a-z_]+)"/g)) used.add(x[1]);
    for (const m of py.matchAll(/AGENT_SKIP = \{([^}]*)\}/g)) for (const x of m[1].matchAll(/: "([a-z_]+)"/g)) used.add(x[1]);
    for (const m of py.matchAll(/INELIGIBLE = \(([^)]*)\)/g)) for (const x of m[1].matchAll(/"([a-z_]+)"/g)) used.add(x[1]);
    for (const m of py.matchAll(/CleanError\([^\n]*?, "([a-z_]+)"/g)) used.add(m[1]);
    used.add("refused");
    expect([...used].filter((c) => c !== "refused").sort()).toEqual([...SKIP_CODES].sort());
    for (const c of SKIP_CODES) {
      expect(Object.keys(en)).toContain(`system.cl.skip.${c}`);
      expect(Object.keys(id)).toContain(`system.cl.skip.${c}`);
    }
  });
});

describe("tierBytes and history", () => {
  it("does not count protected ones", () => {
    expect(tierBytes(scan, "safe", new Set())).toBe(140);
    expect(tierBytes(scan, "safe", new Set(["a"]))).toBe(40);
    expect(tierBytes(scan, "careful", new Set(["bk:x"]))).toBe(0);
    expect(tierBytes(null, "safe", new Set())).toBe(0);
  });
  it("parseHistory refuses a wrong shape instead of guessing", () => {
    const ok = { runs: 1, total_freed: 5, entries: [] };
    expect(parseHistory(ok)).toEqual(ok);
    for (const bad of [null, undefined, "x", 1, {}, { runs: 1, total_freed: 5 }, { runs: "1", total_freed: 5, entries: [] }, { runs: 1, total_freed: NaN, entries: [] }, { runs: 1, total_freed: 5, entries: {} }]) {
      expect(parseHistory(bad)).toBeNull();
    }
  });
});

describe("model installer", () => {
  const rows = [{ id: "in:a", name: "a", where: "Downloads", bytes: 100, age_days: 30 }, { id: "in:b", name: "b", where: "Downloads", bytes: 7, age_days: 29 }];
  it("olderThan uses a >= limit and the size ignores foreign ids", () => {
    expect(OLD_DAYS).toBe(30);
    expect(olderThan(rows, 30)).toEqual(["in:a"]);
    expect(olderThan(rows, 0)).toEqual(["in:a", "in:b"]);
    expect(olderThan([], 30)).toEqual([]);
    expect(installerBytes(rows, ["in:a", "in:b"])).toBe(107);
    expect(installerBytes(rows, ["in:zzz"])).toBe(0);
    expect(installerBytes(rows, [])).toBe(0);
  });
});

describe("parseLarge", () => {
  const ok = { at: 1, rows: [{ path: "~/a", bytes: 5, age_days: 1 }], total: 5, dirs: 1, unreadable: [], complete: true, truncated: false };
  it("accepts a right shape and refuses a wrong one without guessing", () => {
    expect(parseLarge(ok)).toEqual(ok);
    expect(parseLarge({ ...ok, rows: [] })).toEqual({ ...ok, rows: [] });
    for (const bad of [null, undefined, "x", 1, {}, { ...ok, rows: {} }, { ...ok, unreadable: "Desktop" }, { ...ok, unreadable: undefined }, { ...ok, complete: "ya" }, { ...ok, at: "1" }, { ...ok, total: NaN }, { ...ok, dirs: undefined }, { ...ok, rows: [{ path: 1, bytes: 5, age_days: 1 }] }, { ...ok, rows: [{ path: "~/a", bytes: "5", age_days: 1 }] }, { ...ok, rows: [{ path: "~/a", bytes: 5 }] }, { ...ok, rows: [null] }]) {
      expect(parseLarge(bad)).toBeNull();
    }
  });
});

describe("isMasked", () => {
  it("recognizes the masking marker of the server anywhere in a path", () => {
    expect(isMasked("~/a/[disamarkan].gguf")).toBe(true);
    expect(isMasked("~/[disamarkan]")).toBe(true);
    expect(isMasked("~/Movies/film.mov")).toBe(false);
    expect(isMasked("")).toBe(false);
  });
});

describe("parsePurge, purgeable, purgeBytes", () => {
  const row = (id: string, state: string, bytes = 10) => ({ id, project: "~/a", kind: "node", bytes, idle_days: 40, state });
  const ok = { at: 1, rows: [row("pg:a", "ok")], total: 10, ok_total: 10, dirs: 1, unreadable: [], complete: true, truncated: false, procs_ok: true, nginx_ok: true, days: 30 };
  it("accepts a right shape and refuses a wrong one without guessing", () => {
    expect(parsePurge(ok)).toEqual(ok);
    expect(parsePurge({ ...ok, rows: [] })).toEqual({ ...ok, rows: [] });
    for (const bad of [null, undefined, "x", 1, {}, { ...ok, rows: {} }, { ...ok, unreadable: "x" }, { ...ok, complete: 1 }, { ...ok, procs_ok: undefined }, { ...ok, nginx_ok: "true" }, { ...ok, days: NaN }, { ...ok, ok_total: undefined }, { ...ok, rows: [row("pg:a", "boleh")] }, { ...ok, rows: [{ ...row("pg:a", "ok"), kind: "go" }] }, { ...ok, rows: [{ ...row("pg:a", "ok"), bytes: "1" }] }, { ...ok, rows: [{ ...row("pg:a", "ok"), idle_days: undefined }] }, { ...ok, rows: [null] }]) {
      expect(parsePurge(bad)).toBeNull();
    }
  });
  it("only status ok can be selected and counted", () => {
    const rows = ["ok", "served", "running", "procs", "nolock", "recent"].map((s, i) => row(`pg:${i}`, s, 100)) as never[];
    expect(purgeable(rows)).toEqual(["pg:0"]);
    expect(purgeBytes(rows, ["pg:0", "pg:1", "pg:2", "pg:3", "pg:4", "pg:5"])).toBe(100);
    expect(purgeBytes(rows, [])).toBe(0);
    expect(purgeBytes(rows, ["pg:9"])).toBe(0);
  });
});

describe("parseApps, removableApps, appBytes", () => {
  const app = (id: string, state: string, bytes = 100, trash = 30) => ({ id, name: "A", version: "1", bundle_id: "com.a.b", path: "/Applications/A.app", bytes, complete: true, state, leftovers: [], trash_bytes: trash });
  const ok = { at: 1, rows: [app("ap:a", "ok")], total: 1, procs_ok: true };
  it("accepts a right shape and refuses a wrong one", () => {
    expect(parseApps(ok)).toEqual(ok);
    for (const bad of [null, undefined, "x", {}, { ...ok, rows: {} }, { ...ok, procs_ok: 1 }, { ...ok, total: NaN }, { ...ok, at: undefined }, { ...ok, rows: [app("a", "boleh")] }, { ...ok, rows: [{ ...app("a", "ok"), trash_bytes: undefined }] }, { ...ok, rows: [{ ...app("a", "ok"), leftovers: {} }] }, { ...ok, rows: [{ ...app("a", "ok"), leftovers: [{ kind: "x", path: "p", bytes: 1, action: "x" }] }] }, { ...ok, rows: [null] }]) expect(parseApps(bad)).toBeNull();
  });
  it("only ok can be selected, and the total includes the app + its leftovers", () => {
    const rows = ["ok", "root", "protected", "unknown", "procs", "running"].map((s, i) => app(`ap:${i}`, s)) as never[];
    expect(removableApps(rows)).toEqual(["ap:0"]);
    expect(appBytes(rows, ["ap:0", "ap:1", "ap:5"])).toBe(130);
    expect(appBytes(rows, [])).toBe(0);
  });
});

