import { describe as d, expect, it } from "vitest";
import { DEFAULT_PICK, describe, fromSpec, nextRuns, parseCron, toBody, type Pick } from "./schedule";

const P = (o: Partial<Pick>): Pick => ({ ...DEFAULT_PICK, ...o });

d("toBody: pilihan -> kolom API", () => {
  it("every N minutes/hours uses every, the range is guarded", () => {
    expect(toBody(P({ mode: "minutes", n: "15" }))).toEqual({ body: { every: "15m" } });
    expect(toBody(P({ mode: "hours", n: "6" }))).toEqual({ body: { every: "6h" } });
    for (const n of ["0", "60", "", "x", "-1", "1.5"]) expect("error" in toBody(P({ mode: "minutes", n })), n).toBe(true);
    expect("error" in toBody(P({ mode: "hours", n: "1000" }))).toBe(true);
  });
  it("daily uses at; weekly and monthly become cron", () => {
    expect(toBody(P({ mode: "daily", time: "07:30" }))).toEqual({ body: { at: "07:30" } });
    expect(toBody(P({ mode: "weekly", time: "08:05", days: [5, 1, 3] }))).toEqual({ body: { cron: "5 8 * * 1,3,5" } });
    expect(toBody(P({ mode: "monthly", time: "00:00", dom: "15" }))).toEqual({ body: { cron: "0 0 15 * *" } });
    expect(toBody(P({ mode: "hourly", minute: "20" }))).toEqual({ body: { cron: "20 * * * *" } });
    expect(toBody(P({ mode: "boot" }))).toEqual({ body: { cron: "@reboot" } });
  });
  it("rejects invalid input", () => {
    expect("error" in toBody(P({ mode: "weekly", days: [] }))).toBe(true);
    expect("error" in toBody(P({ mode: "monthly", dom: "32" }))).toBe(true);
    expect("error" in toBody(P({ mode: "daily", time: "" }))).toBe(true);
    expect("error" in toBody(P({ mode: "custom", cron: "0 9 15 * 1" }))).toBe(true);
  });
});

d("parseCron: sama dengan cronspec.py", () => {
  const ok = ["* * * * *", "*/5 * * * *", "0 3 * * *", "30 8-17/3 * * mon-fri", "0 0 1 * *", "0 0 * * 7", "@reboot", "@weekly", "1,2,3 * * * *", "0 9 * jan,jul *"];
  const bad = ["", "* * * *", "* * * * * *", "61 * * * *", "* 24 * * *", "* * 0 * *", "* * * 13 *", "*/0 * * * *", "5-1 * * * *", "a * * * *", "0 9 15 * 1", ",1 * * * *", "*/2 */2 1-31/2 * *"];
  it.each(ok)("sah: %s", (e) => expect("error" in parseCron(e)).toBe(false));
  it.each(bad)("rejected: %s", (e) => expect("error" in parseCron(e)).toBe(true));
  it("day 7 is the same as Sunday", () => {
    const r = parseCron("0 0 * * 7");
    expect("sets" in r && r.sets[4]).toEqual([0]);
  });
});

d("describe", () => {
  it.each([
    ["every 5m", "Setiap 5 menit"],
    ["every 1m", "Setiap menit"],
    ["every 60s", "Setiap menit"],
    ["every 300s", "Setiap 5 menit"],
    ["every 7200s", "Setiap 2 jam"],
    ["every 90s", "Setiap 90 detik"],
    ["every 2h", "Setiap 2 jam"],
    ["0,15 * * * *", "Setiap jam pada menit 0, 15"],
    ["*/15 8-17 * * 1-5", "Setiap 15 menit pada jam 08–17, hari Senin–Jumat"],
    ["0,10 8 * * *", "Menit 0, 10 pada jam 08"],
    ["* * * * *", "Setiap menit"],
    ["*/5 * * * *", "Setiap 5 menit"],
    ["0 * * * *", "Setiap jam tepat"],
    ["20 * * * *", "Setiap jam pada menit 20"],
    ["30 3 * * *", "Setiap hari pukul 03:30"],
    ["0 8 * * 1-5", "Pukul 08:00, hari Senin–Jumat"],
    ["0 9 * * 1,3", "Pukul 09:00, hari Senin, Rabu"],
    ["0 0 1 * *", "Pukul 00:00, tanggal 1"],
    ["0 6 * jan *", "Setiap hari pukul 06:00, bulan Januari"],
    ["@reboot", "Saat Mac ini menyala (setelah login)"],
    ["@weekly", "Pukul 00:00, hari Minggu"],
  ])("%s", (spec, text) => expect(describe(spec)).toBe(text));
  it("does not throw for strange input", () => {
    expect(describe("???")).toBe("???");
    expect(describe("")).toBe("");
  });
});

d("nextRuns", () => {
  const from = new Date(2026, 0, 5, 10, 7, 30); // Monday 5 Jan 2026 10:07:30
  it("computes the next three times", () => {
    const r = nextRuns("*/15 * * * *", 3, from);
    expect(r.map((x) => `${x.getHours()}:${x.getMinutes()}`)).toEqual(["10:15", "10:30", "10:45"]);
  });
  it("weekdays skip the weekend", () => {
    const fri = new Date(2026, 0, 9, 9, 0, 0);
    const r = nextRuns("0 8 * * 1-5", 2, fri);
    expect(r.map((x) => x.getDate())).toEqual([12, 13]);
  });
  it("day 31 skips short months; @reboot and errors are empty", () => {
    const r = nextRuns("0 0 31 * *", 2, new Date(2026, 0, 31, 12, 0, 0));
    expect(r.map((x) => `${x.getMonth() + 1}/${x.getDate()}`)).toEqual(["3/31", "5/31"]);
    expect(nextRuns("@reboot")).toEqual([]);
    expect(nextRuns("bukan cron")).toEqual([]);
  });
});

d("fromSpec: a stored schedule back into the form", () => {
  it.each([
    ["every 5m", "minutes", { every: "5m" }],
    ["every 2h", "hours", { every: "2h" }],
    ["15 * * * *", "hourly", { cron: "15 * * * *" }],
    ["30 03 * * *", "daily", { at: "03:30" }],
    ["@daily", "daily", { at: "00:00" }],
    ["0 8 * * 1-5", "weekly", { cron: "0 8 * * 1,2,3,4,5" }],
    ["5 4 15 * *", "monthly", { cron: "5 4 15 * *" }],
    ["@reboot", "boot", { cron: "@reboot" }],
    ["*/15 8-17 * * 1-5", "custom", { cron: "*/15 8-17 * * 1-5" }],
    ["0 8 * 1 *", "custom", { cron: "0 8 * 1 *" }],
    ["* * * * *", "custom", { cron: "* * * * *" }],
  ])("%s is shown as %s and means the same when it is sent again", (spec, mode, body) => {
    const p = fromSpec(spec);
    expect(p?.mode).toBe(mode);
    expect(toBody(p as Pick)).toEqual({ body });
  });
  it.each(["every 90s", "every 90m", "", "bukan jadwal"])("%j has no pattern in the form", (spec) => {
    expect(fromSpec(spec)).toBeNull();
  });
});
