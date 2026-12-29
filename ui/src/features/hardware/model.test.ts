import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { setLang } from "../../i18n";
import { backupStatus, certStatus, extraTemps, fanText, FC_REASONS, fcReason, forecastText, freshness, fmtTemp, hasPts, num, pressureStatus, smartStatus, tempStatus, throttleStatus, verdict, type HwData, type HwForecast } from "./model";

const th = { cpu_warn: 85, cpu_bad: 95, ssd_warn: 70, ssd_bad: 80, press_warn: 80, press_bad: 90, swap_mb: 2048 };

describe("num and fmtTemp", () => {
  it("uses a decimal comma", () => expect(num(10.84, 1)).toBe("10,8"));
  it("does not make up a number for empty values", () => {
    for (const v of [null, undefined, NaN, Infinity]) expect(num(v as number)).toBe("n/a");
    expect(fmtTemp(null)).toBe("n/a");
  });
  it("zero is a real number, not empty", () => {
    expect(num(0)).toBe("0");
    expect(fmtTemp(0)).toBe("0 °C");
  });
  it("rounds the temperature", () => expect(fmtTemp(43.7)).toBe("44 °C"));
});

describe("tempStatus", () => {
  it.each([
    [40, "ok", "Normal"],
    [84.9, "ok", "Normal"],
    [85, "warn", "Panas"],
    [94.9, "warn", "Panas"],
    [95, "bad", "Sangat panas"],
    [130, "bad", "Sangat panas"],
  ])("%s °C", (v, tone, text) => expect(tempStatus(v, 85, 95)).toEqual({ tone, text }));
  it("unreadable is not 'normal'", () => expect(tempStatus(null, 85, 95)).toEqual({ tone: "mute", text: "Tidak terbaca" }));
});

describe("pressureStatus", () => {
  it("uses the pressure labels, not the heat labels", () => {
    expect(pressureStatus(85, th.press_warn, th.press_bad).text).toBe("Tinggi");
    expect(pressureStatus(95, th.press_warn, th.press_bad).text).toBe("Sangat tinggi");
    expect(pressureStatus(39, th.press_warn, th.press_bad).tone).toBe("ok");
  });
});

describe("smartStatus", () => {
  it("only Verified is healthy", () => {
    expect(smartStatus("Verified").tone).toBe("ok");
    expect(smartStatus("Failing").tone).toBe("bad");
    expect(smartStatus("About to fail").tone).toBe("bad");
  });
  it("an unknown status is not labeled healthy", () => {
    for (const s of ["", null, undefined, "Not Supported"]) expect(smartStatus(s as string).tone).toBe("mute");
  });
});

describe("throttleStatus and fanText", () => {
  it("tells throttled from not throttled", () => {
    expect(throttleStatus({ speed_limit: 100, throttled: false }).tone).toBe("ok");
    expect(throttleStatus({ speed_limit: 70, throttled: true })).toEqual({ tone: "bad", text: "Dibatasi 70%" });
    expect(throttleStatus(null).tone).toBe("mute");
  });
  it("a fan at 0 rpm is still a real number", () => {
    expect(fanText({ rpm: 0, max: 4900 })).toBe("0 rpm (0% dari maks 4900)");
    expect(fanText({ rpm: 1000, max: 4900 })).toBe("1000 rpm (20% dari maks 4900)");
    expect(fanText({ rpm: 1200, max: null })).toBe("1200 rpm");
    expect(fanText(null)).toBe("n/a");
  });
});

const base = (over: Partial<HwData> = {}): HwData => ({
  now: { at: 1000, source: "macmon", temps: { cpu: 50 }, fan: null, power: null, mem: null, thermal: null, errors: [] },
  stale: false,
  ssd: null,
  forecast: { ok: false, reason: "data belum cukup", pct_per_day: 0, r2: 0, span_days: 0 },
  range: "1h",
  bucket: 30,
  interval: 30,
  series: {},
  peak: {},
  samples: 1,
  throttled_samples: 0,
  thresholds: th,
  ...over,
});

describe("freshness", () => {
  it("no sample yet", () => {
    expect(freshness(null, 5).tone).toBe("mute");
    expect(freshness(base({ now: null }), 5).text).toContain("Belum ada sampel");
  });
  it("stale data gets a warning instead of looking current", () => {
    const f = freshness(base({ stale: true }), 1000 + 600);
    expect(f.tone).toBe("warn");
    expect(f.text).toContain("10 menit");
  });
  it("without a source it uses the last error message", () => {
    const d = base();
    d.now = { ...d.now!, source: "none", errors: ["a", "pasang macmon"] };
    expect(freshness(d, 1010)).toEqual({ tone: "warn", text: "pasang macmon" });
  });
  it("Netdata as the fallback gets a note about the scale", () => {
    const d = base();
    d.now = { ...d.now!, source: "netdata" };
    expect(freshness(d, 1010).text).toContain("Skala suhu berbeda");
  });
  it("normal states the source and the age of the data", () => {
    expect(freshness(base(), 1010)).toEqual({ tone: "ok", text: "Sumber: macmon. Diperbarui 10 detik lalu." });
    expect(freshness(base(), 1000 + 150).text).toContain("2 menit");
  });
});

describe("forecastText", () => {
  const f = (o: Partial<HwForecast>): HwForecast => ({ ok: true, pct_per_day: 1, r2: 0.9, span_days: 5, ...o });
  it("shows no number without enough data", () => {
    const r = forecastText({ ok: false, reason: "data belum cukup (butuh minimal 24 jam)", pct_per_day: 0, r2: 0, span_days: 0.2 });
    expect(r.tone).toBe("mute");
    expect(r.text).not.toMatch(/\d+ hari lagi/);
  });
  it("the reason from the server (Indonesian text) is translated through a key: no Indonesian text leaks into the English UI", () => {
    setLang("en");
    try {
      for (const [reason, re] of [
        ["data belum cukup (butuh minimal 24 jam)", /^not enough data yet/],
        ["data tidak valid", /^data is not valid/],
        ["stabil atau menurun", /^stable or decreasing/],
        ["lebih dari 10 tahun", /^more than 10 years/],
      ] as [string, RegExp][]) {
        expect(forecastText({ ok: false, reason, pct_per_day: 0, r2: 0, span_days: 0 }).text).toMatch(re);
      }
      expect(fcReason("alasan baru yang belum dikenal")).toBe("alasan baru yang belum dikenal");
    } finally {
      setLang("id");
    }
  });
  it("every reason the server can send (forecast.go) has a translation", () => {
    const go = readFileSync(join(__dirname, "../../../../internal/hardware/forecast.go"), "utf8");
    const reasons = [...go.matchAll(/f\.Reason = "([^"]+)"/g)].map((m) => m[1]);
    expect(reasons.length).toBeGreaterThanOrEqual(4);
    for (const r of reasons) expect(Object.keys(FC_REASONS), `reason without a translation: ${r}`).toContain(r);
  });
  it("stable", () => expect(forecastText(f({ pct_per_day: 0, reason: "stabil atau menurun" })).tone).toBe("ok"));
  it("states the days and the rate", () => {
    const r = forecastText(f({ days_to_full: 20, pct_per_day: 2, gb_per_day: 4.9 }));
    expect(r.text).toContain("sekitar 20 hari lagi");
    expect(r.text).toContain("2,00%/hari");
    expect(r.text).toContain("4,9 GB/hari");
    expect(r.tone).toBe("ok");
  });
  it("the tone follows the server's thresholds (3 and 14 days)", () => {
    expect(forecastText(f({ days_to_full: 2 })).tone).toBe("bad");
    expect(forecastText(f({ days_to_full: 10 })).tone).toBe("warn");
    expect(forecastText(f({ days_to_full: 14 })).tone).toBe("ok");
  });
  it("a noisy trend (low R2) raises no warning and gets a note", () => {
    const r = forecastText(f({ days_to_full: 2, r2: 0.2 }));
    expect(r.tone).toBe("ok");
    expect(r.text).toContain("kasar");
  });
});

describe("verdict", () => {
  const s = (tone: "ok" | "warn" | "bad" | "mute") => ({ tone, text: "x" });
  it("bad wins over warn", () => expect(verdict([s("ok"), s("warn"), s("bad"), s("bad")])).toEqual({ tone: "bad", text: "2 komponen perlu dicek sekarang" }));
  it("warn when there is no bad", () => expect(verdict([s("ok"), s("warn")])).toEqual({ tone: "warn", text: "1 komponen perlu diperhatikan" }));
  it("all normal", () => expect(verdict([s("ok"), s("ok")])).toEqual({ tone: "ok", text: "Semua komponen normal" }));
  it("partly unreadable is not called 'all normal'", () => expect(verdict([s("ok"), s("mute")]).text).toBe("Yang terbaca normal, sebagian belum terbaca"));
  it("no data at all is not normal", () => {
    expect(verdict([]).tone).toBe("mute");
    expect(verdict([s("mute"), s("mute")])).toEqual({ tone: "mute", text: "Belum ada data komponen" });
  });
});

describe("certStatus", () => {
  it.each([
    [null, "mute"],
    [undefined, "mute"],
    [NaN, "mute"],
    [-3, "bad"],
    [0, "bad"],
    [1, "warn"],
    [13, "warn"],
    [14, "ok"],
    [800, "ok"],
  ])("%s days", (d, tone) => expect(certStatus(d as number | null).tone).toBe(tone));
});

describe("backupStatus", () => {
  const now = 1_000_000;
  const b = (hoursAgo: number, local = false) => ({ at: now - hoursAgo * 3600, count: 5, local_only: local, name: "x" });
  it("without a backup", () => expect(backupStatus(null, now).st.tone).toBe("warn"));
  it("fresh and offsite = OK", () => expect(backupStatus(b(2), now).st).toEqual({ tone: "ok", text: "Aman" }));
  it("local only is never called OK", () => {
    const r = backupStatus(b(2, true), now);
    expect(r.st.tone).toBe("warn");
    expect(r.text).toContain("disk yang sama");
  });
  it("past 36 hours = overdue (same as the server)", () => {
    expect(backupStatus(b(36), now).st.tone).toBe("ok");
    expect(backupStatus(b(37), now).st).toEqual({ tone: "warn", text: "Sudah lama" });
  });
  it("a backup for an update does not hide that the schedule is late (same as the server)", () => {
    const both = (last: number, regular: number, auto = true) => backupStatus({ ...b(last), auto, every_days: 1, regular_at: now - regular * 3600 }, now);
    expect(both(1, 37)).toEqual({ st: { tone: "warn", text: "Sudah lama" }, text: "Backup terjadwal terlambat. Yang terakhir dibuat untuk pembaruan." });
    expect(both(1, 36).st.tone).toBe("ok");
    expect(both(1, 99, false).st.tone).toBe("ok");
    expect(both(40, 99).text).toBe("Backup terakhir 40 jam lalu.");
  });
  it("age units", () => {
    expect(backupStatus(b(0), now).text).toContain("kurang dari 1 jam");
    expect(backupStatus(b(30), now).text).toContain("30 jam lalu");
    expect(backupStatus(b(72), now).text).toContain("3 hari lalu");
  });
});

describe("extraTemps and hasPts", () => {
  it("only extra sensors that have points are drawn", () => {
    expect(extraTemps({ cpu: [[1, 40]], memory: [[1, 35]], ambient: [] })).toEqual(["memory"]);
    expect(extraTemps({ memory: [[1, 35]], ambient: [[1, 28]] })).toEqual(["memory", "ambient"]);
    expect(extraTemps({ cpu: [[1, 40]] })).toEqual([]);
  });
  it("hasPts is true when one of the series is not empty", () => {
    expect(hasPts(undefined, [])).toBe(false);
    expect(hasPts()).toBe(false);
    expect(hasPts([], [[1, 2]])).toBe(true);
  });
});
