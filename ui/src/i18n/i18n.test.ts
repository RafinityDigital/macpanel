/// <reference types="node" />
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { LOCALES, DEFAULT_LANG, currentTld, format, setTld, translate } from "./index";

const ph = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort().join(",");

describe("i18n", () => {
  const base = LOCALES[DEFAULT_LANG].messages;
  for (const [code, l] of Object.entries(LOCALES)) {
    it(`${code}: kunci dan placeholder sama dengan bahasa dasar, tanpa teks kosong`, () => {
      expect(Object.keys(l.messages).sort()).toEqual(Object.keys(base).sort());
      for (const k of Object.keys(base)) {
        expect(l.messages[k].trim(), `${code}:${k}`).not.toBe("");
        expect(ph(l.messages[k]), `${code}:${k}`).toBe(ph(base[k]));
      }
    });
  }
  it("format mengganti placeholder dan membiarkan yang tak dikenal", () => {
    expect(format("{n} a {x}", { n: 3 })).toBe("3 a {x}");
  });
  it("bahasa tak dikenal jatuh ke bahasa dasar", () => {
    expect(translate("zz", "nav.apps")).toBe("Aplikasi");
    expect(translate("en", "nav.apps")).toBe("Apps");
  });
  it("tiap bahasa punya nama asli untuk dropdown", () => {
    for (const l of Object.values(LOCALES)) expect(l.native.length).toBeGreaterThan(1);
  });
  it("jamak: en memakai bentuk .one untuk 1; id tidak membedakan", () => {
    expect(translate("en", "common.alerts", { n: 1 })).toBe("1 alert");
    expect(translate("en", "common.alerts", { n: 2 })).toBe("2 alerts");
    expect(translate("en", "fmt.day", { n: 1 })).toBe("1 day");
    expect(translate("id", "common.alerts", { n: 1 })).toBe("1 peringatan");
  });
  it("en: angka diikuti kata benda jamak punya bentuk tunggal, supaya tidak tertulis '1 services'", () => {
    // Nilainya tetap atau selalu lebih dari satu, atau dikirim sebagai teks.
    const always = new Set(["ov.chip.sites", "jobsum.tun_trial", "manage.traffic.lines", "ops.hist.keepMin", "alert.net.internet.d", "alert.login.failures.d", "alert.login.locked.d", "audit.det.bytes", "settings.tok.full", "system.cl.ap.limit"]);
    const en = LOCALES.en.messages;
    const bad = Object.keys(en).filter((k) => !/^(err|lab|policy)\.|\.one$/.test(k) && !always.has(k) && !(`${k}.one` in en) && /\{n\} (?:[a-z-]+ ){0,2}?(?!others|this|its|has|was|does)[a-z]{3,}s\b/.test(en[k]));
    expect(bad).toEqual([]);
    expect(translate("en", "ov.attention", { n: 1 })).toBe("1 service needs attention");
  });
  it("kode bahasa aneh tidak membuat galat", () => {
    expect(translate("xx-yy", "common.alerts", { n: 3 })).toBe("3 peringatan");
  });
  it("setiap t(\"kunci\") di kode ada di kamus dasar (id)", () => {
    const walk = (d: string): string[] => readdirSync(d).flatMap((n) => (statSync(join(d, n)).isDirectory() ? (n === "i18n" ? [] : walk(join(d, n))) : /\.tsx?$/.test(n) && !n.includes("test") ? [join(d, n)] : []));
    const missing: string[] = [];
    for (const f of walk("src")) for (const m of readFileSync(f, "utf8").matchAll(/(?<![\w.])t\("([a-z0-9][\w.-]*)"/g)) if (!(m[1] in base)) missing.push(`${f}: ${m[1]}`);
    expect(missing).toEqual([]);
  });
  it("tidak ada locale yang ditanam di luar i18n (id-ID/en-US)", () => {
    const walk = (d: string): string[] => readdirSync(d).flatMap((n) => (statSync(join(d, n)).isDirectory() ? (n === "i18n" ? [] : walk(join(d, n))) : /\.tsx?$/.test(n) && !/\.test\./.test(n) ? [join(d, n)] : []));
    const bad: string[] = [];
    for (const f of walk("src")) for (const m of readFileSync(f, "utf8").matchAll(/["'](id-ID|en-US|en-GB)["']/g)) bad.push(`${f}: ${m[1]}`);
    expect(bad).toEqual([]);
  });
  it("{tld} terisi akhiran global bila tidak diberikan, dan vars eksplisit menang", () => {
    expect(format("situs .{tld} dan {n}", { n: 1 })).toBe("situs .lab dan 1");
    expect(format("a.{tld}")).toBe("a.lab");
    setTld("test");
    try {
      expect(format("https://{name}.{tld}", { name: "x" })).toBe("https://x.test");
      expect(format("a.{tld}", { tld: "zz" })).toBe("a.zz");
      expect(translate("en", "dev.site.nameHint", { name: "api" })).toContain("https://api.test");
      expect(translate("id", "dev.site.nameHint", { name: "api" })).toContain("https://api.test");
    } finally {
      setTld("lab");
    }
    expect(currentTld()).toBe("lab");
  });
  it("setTld menolak nilai tak sah dan semua teks .lab sudah memakai {tld}", () => {
    setTld("lab");
    setTld("Bad Value");
    setTld("../x");
    expect(currentTld()).toBe("lab");
    const walk = (d: string): string[] => readdirSync(d).flatMap((n) => (statSync(join(d, n)).isDirectory() ? walk(join(d, n)) : /\.ts$/.test(n) ? [join(d, n)] : []));
    const bad: string[] = [];
    for (const f of walk("src/i18n/locales")) readFileSync(f, "utf8").split("\n").forEach((l, i) => /\.lab\b/.test(l) && bad.push(`${f}:${i + 1}`));
    expect(bad).toEqual([]);
  });
});
