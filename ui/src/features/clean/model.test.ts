import { describe, expect, it } from "vitest";
import { setLang } from "../../i18n";
import { ageLabel, appUsedMb, estimate, group, groupName, isOld, isStale, jobSummary, memLevel, parseRun, runSummary, suggestionText, scanAge, sizeLabel, skipList, type Scan } from "./model";

const row = (id: string, tier: "safe" | "careful" | "show", bytes: number, complete = true) => ({ id, label: id, tier, bytes, complete, why: "", cost: "", paths: [] });
const scan: Scan = { at: 1000, safe_bytes: 0, careful_bytes: 0, disk_free: 1, rows: [row("a", "safe", 100), row("b", "safe", 50), row("bk:x", "careful", 1000), row("hermes", "show", 99999)] };

describe("disk analysis", () => {
  it("groups by tier", () => {
    const g = group(scan);
    expect(g.safe.map((r) => r.id)).toEqual(["a", "b"]);
    expect(g.careful).toHaveLength(1);
    expect(g.show).toHaveLength(1);
    expect(group(null)).toEqual({ safe: [], careful: [], show: [], detected: [] });
  });
  it("a Docker that is not installed is told apart from a Docker that is off", () => {
    const docker = [row("docker-prune", "safe", 0, false), row("docker-build-all", "careful", 0, false)];
    const ids = (colima: number) => {
      const g = group({ ...scan, rows: [...docker, row("colima-data", "show", colima)] });
      return [...g.safe, ...g.careful].map((r) => r.id);
    };
    expect(ids(5e9)).toEqual(["docker-prune", "docker-build-all"]); // there is data: Docker is only off
    expect(ids(0)).toEqual([]);
    expect(group({ ...scan, rows: [row("docker-prune", "safe", 700), row("colima-data", "show", 0)] }).safe).toHaveLength(1); // readable without Colima
  });
  it("the estimate adds up what is selected and ignores show and stale ids", () => {
    expect(estimate(scan, ["a", "b"])).toBe(150);
    expect(estimate(scan, ["a", "hermes"])).toBe(100);
    expect(estimate(scan, ["tidak-ada"])).toBe(0);
    expect(estimate(null, ["a"])).toBe(0);
  });
  it("age of the analysis, and stale", () => {
    expect(scanAge(1000, 1030)).toBe("baru saja");
    expect(scanAge(1000, 1000 + 600)).toBe("10 menit lalu");
    expect(scanAge(1000, 1000 + 7200)).toBe("2 jam lalu");
    expect(scanAge(1000, 1000 + 3 * 86400)).toBe("3 hari lalu");
    expect(isStale(0, 86401)).toBe(true);
    expect(isStale(0, 86400)).toBe(false);
    expect(isOld(0, 6 * 3600 + 1)).toBe(true);
    expect(isOld(0, 6 * 3600)).toBe(false);
  });
  it("age and size labels are honest about what cannot be read", () => {
    expect(ageLabel(null)).toBe("umur tidak terbaca");
    expect(ageLabel(0)).toBe("dibuat hari ini");
    expect(ageLabel(5)).toBe("5 hari lalu");
    expect(sizeLabel({ bytes: 2048, complete: false })).toContain("≥");
    expect(sizeLabel({ bytes: 2048, complete: true })).not.toContain("≥");
  });
});

describe("cleanup result", () => {
  it("the list of skipped entries gives their names, not ids", () => {
    setLang("id");
    expect(skipList([{ id: "docker-prune", reason: "x", code: "docker_down" }])).toMatch(/^Image Docker yatim/);
    expect(skipList([{ id: "ap:0123456789ab", reason: "sebab", code: "" }])).toBe("1 aplikasi (sebab)");
  });
  it("a size that could not be read at all is not written as 0", () => {
    setLang("id");
    expect(sizeLabel({ bytes: 0, complete: false })).toBe("Tidak terbaca");
    expect(sizeLabel({ bytes: 0, complete: true })).toBe("0 B");
  });
  it("a failed job without a result is not done (`Selesai`); a partial result is still itemized", () => {
    const part = JSON.stringify({ items: [{ id: "a", bytes: 5, error: "izin" }], skipped: [], bytes: 0 });
    for (const st of ["gagal", "timeout", "terputus"] as const) expect(jobSummary("", st)).toEqual({ tone: "bad", text: expect.stringMatching(/^Pembersihan tidak selesai/) });
    expect(jobSummary(part, "sebagian").tone).toBe("warn");
    expect(jobSummary("", "ok").text).toMatch(/^Selesai/);
  });
  const ok = JSON.stringify({ dry_run: false, items: [{ id: "a", label: "a", tier: "safe", bytes: 1048576, error: null }], skipped: [], bytes: 1048576 });
  it("reads the JSON on the last line and refuses garbage", () => {
    expect(parseRun("log awal\n" + ok)?.bytes).toBe(1048576);
    expect(parseRun("bukan json")).toBeNull();
    expect(parseRun("")).toBeNull();
    expect(parseRun('{"items":1}')).toBeNull();
  });
  it("the summary warns when something failed or was skipped", () => {
    expect(runSummary(parseRun(ok)).tone).toBe("ok");
    const r = parseRun(JSON.stringify({ dry_run: false, items: [{ id: "a", label: "a", tier: "safe", bytes: 5, error: "izin" }], skipped: [{ id: "b", reason: "proses go berjalan" }], bytes: 5 }));
    const s = runSummary(r);
    expect(s.tone).toBe("warn");
    expect(s.text).toContain("sebagian gagal");
    expect(s.text).toContain("proses go berjalan");
    expect(runSummary(null).tone).toBe("warn");
  });
  it("what was moved to the Trash has not freed space yet; scheduled jobs have no size", () => {
    const run = (id: string, bytes: number, error: string | null = null) => runSummary({ dry_run: false, items: [{ id, label: id, tier: "careful", bytes, error }], skipped: [], bytes: error ? 0 : bytes } as never).text;
    for (const id of ["in:0123456789ab", "ap:0123456789ab"]) expect(run(id, 5_000_000)).toBe("1 entri (5 MB) dipindah ke Tempat Sampah. Ruangnya kembali setelah Tempat Sampah dikosongkan.");
    expect(run("la:0123456789ab", 0)).toBe("1 jadwal otomatis diperbarui.");
    for (const id of ["go-build", "pg:0123456789ab", "op:saved-state"]) expect(run(id, 5_000_000)).toBe("5 MB dibebaskan dari 1 entri.");
    expect(run("in:0123456789ab", 5_000_000, "izin")).toBe("1 entri sebagian gagal."); // nothing was moved: the Trash is not mentioned
  });
});

describe("memori", () => {
  it("one verdict: the macOS level first, the free percentage is only a fallback", () => {
    const at = (pct?: number, level?: "normal" | "warn" | "critical") => memLevel({ mem: { pressure_free_pct: pct }, swap: level ? { level, used_mb: 0, total_mb: 0, free_pct: pct ?? null, holders: [], holders_ok: true, min_mb: 20 } : undefined });
    expect([at(80), at(40), at(39), at(20), at(19), at()]).toEqual(["ok", "ok", "warn", "warn", "bad", null]);
    expect(at(10, "normal")).toBe("ok");
    expect(at(80, "critical")).toBe("bad");
  });
  it("suggestions and group names carry no Indonesian text from the CLI", () => {
    const s = (id: string, code?: "php_unused" | "optional") => suggestionText({ id, label: id, action: "stop", mb: null, code });
    expect(s("php-8.2")).toBe(s("x", "php_unused"));
    expect(s("docker")).toBe(s("x", "optional"));
    expect(groupName("Peramban")).toBe("Browser");
    expect(groupName("Netdata")).toBe("Netdata");
  });
  it("app memory does not count the cache (inactive)", () => {
    expect(appUsedMb({ wired_mb: 1000, active_mb: 2000, compressed_mb: 500, inactive_mb: 9000 })).toBe(3500);
    expect(appUsedMb({ wired_mb: 1000 })).toBeNull();
  });
});

import { SMALL_BYTES, canPick, pickableIds, sumBytes, DETECTED_FACETS, type ScanRow } from "./model";

const d = (id: string, cls: "aman" | "tinjau" | "terkunci", bytes: number, extra: Partial<ScanRow> = {}): ScanRow =>
  ({ id, label: id, tier: "detected", cls, src: "app", bytes, paths: [], why: "", cost: "", ...extra }) as ScanRow;

describe("detected caches", () => {
  const rows = [d("lc:a", "aman", 9e7, { orphan: true }), d("lc:b", "tinjau", 6e7), d("lc:c", "terkunci", 5e8, { src: "apple" })];
  it("a locked row can never be selected", () => {
    expect(rows.map(canPick)).toEqual([true, true, false]);
    expect(pickableIds(rows)).toEqual(["lc:a", "lc:b"]);
  });
  it("the byte sum covers only what can be selected, unknown ids are ignored", () => {
    expect(sumBytes(rows, ["lc:a", "lc:b", "lc:c", "zz"])).toBe(1.5e8);
  });
  it("filters by class, orphaned, and Apple", () => {
    const n = (id: string) => rows.filter(DETECTED_FACETS.find((f) => f.id === id)!.test).map((r) => r.id);
    expect(n("aman")).toEqual(["lc:a"]);
    expect(n("tinjau")).toEqual(["lc:b"]);
    expect(n("terkunci")).toEqual(["lc:c"]);
    expect(n("yatim")).toEqual(["lc:a"]);
    expect(n("apple")).toEqual(["lc:c"]);
  });
  it("the threshold for small uses base 1000", () => {
    expect(SMALL_BYTES).toBe(50_000_000);
  });
});

import { whyKey } from "./model";
describe("reason for being detected", () => {
  it("derived from the class", () => {
    expect(whyKey(d("a", "terkunci", 1, { src: "apple" }))).toBe("apple");
    expect(whyKey(d("a", "terkunci", 1, { running: true }))).toBe("running");
    expect(whyKey(d("a", "terkunci", 1))).toBe("unreadable");
    expect(whyKey(d("a", "aman", 1))).toBe("orphan");
    expect(whyKey(d("a", "tinjau", 1))).toBe("review");
  });
});

import { isBusy } from "./model";
describe("rows blocked by a running process", () => {
  it("isBusy and a summary of 0 B", () => {
    expect(isBusy({ ...d("a", "aman", 1), busy: ["Google Chrome"] })).toBe(true);
    expect(isBusy({ ...d("a", "aman", 1), busy: [] })).toBe(false);
    expect(isBusy(d("a", "aman", 1))).toBe(false);
    const r = runSummary({ dry_run: false, items: [], skipped: [{ id: "x", reason: "proses terkait sedang berjalan: node" }], bytes: 0 });
    expect(r.tone).toBe("warn");
    expect(r.text).toMatch(/node/);
    expect(r.text).not.toMatch(/dibebaskan|freed/);
  });
  it("a blocked row cannot be selected in detected caches", () => {
    expect(canPick({ ...d("lc:a", "aman", 1), busy: ["X"] })).toBe(false);
  });
});
