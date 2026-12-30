/// <reference types="node" />
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { LOCALES, DEFAULT_LANG, currentTld, format, setTld, translate } from "./index";

const ph = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort().join(",");

describe("i18n", () => {
  const base = LOCALES[DEFAULT_LANG].messages;
  for (const [code, l] of Object.entries(LOCALES)) {
    it(`${code}: the same keys and placeholders as the base language, and no empty texts`, () => {
      expect(Object.keys(l.messages).sort()).toEqual(Object.keys(base).sort());
      for (const k of Object.keys(base)) {
        expect(l.messages[k].trim(), `${code}:${k}`).not.toBe("");
        expect(ph(l.messages[k]), `${code}:${k}`).toBe(ph(base[k]));
      }
    });
  }
  it("format replaces placeholders and leaves unknown ones alone", () => {
    expect(format("{n} a {x}", { n: 3 })).toBe("3 a {x}");
  });
  it("an unknown language falls back to the base language", () => {
    expect(translate("zz", "nav.apps")).toBe("Aplikasi");
    expect(translate("en", "nav.apps")).toBe("Apps");
  });
  it("each language has its native name for the dropdown", () => {
    for (const l of Object.values(LOCALES)) expect(l.native.length).toBeGreaterThan(1);
  });
  it("plurals: en uses the .one form for 1; id makes no difference", () => {
    expect(translate("en", "common.alerts", { n: 1 })).toBe("1 alert");
    expect(translate("en", "common.alerts", { n: 2 })).toBe("2 alerts");
    expect(translate("en", "fmt.day", { n: 1 })).toBe("1 day");
    expect(translate("id", "common.alerts", { n: 1 })).toBe("1 peringatan");
  });
  it("en: a number followed by a plural noun has a singular form, so that it never reads '1 services'", () => {
    // The value is fixed or always more than one, or is sent as text.
    const always = new Set(["ov.chip.sites", "jobsum.tun_trial", "waf.rate.n", "ops.hist.keepMin", "alert.net.internet.d", "alert.login.failures.d", "alert.login.locked.d", "audit.det.bytes", "settings.tok.full", "system.cl.ap.limit", "jobsum.waf_auto_limit", "jobsum.public_limit_waits", "joblog.public.limit_waits", "sp.noteHint", "sp.noteOwn", "waf.no.noneD"]);
    const en = LOCALES.en.messages;
    const bad = Object.keys(en).filter((k) => !/^(err|lab|policy)\.|\.one$/.test(k) && !always.has(k) && !(`${k}.one` in en) && /\{n\} (?:[a-z-]+ ){0,2}?(?!others|this|its|has|was|does)[a-z]{3,}s\b/.test(en[k]));
    expect(bad).toEqual([]);
    expect(translate("en", "ov.todo", { n: 1 })).toBe("1 important problem");
  });
  it("an odd language code does not cause an error", () => {
    expect(translate("xx-yy", "common.alerts", { n: 3 })).toBe("3 peringatan");
  });
  it("every t(\"key\") in the code is in the base dictionary (id)", () => {
    const walk = (d: string): string[] => readdirSync(d).flatMap((n) => (statSync(join(d, n)).isDirectory() ? (n === "i18n" ? [] : walk(join(d, n))) : /\.tsx?$/.test(n) && !n.includes("test") ? [join(d, n)] : []));
    const missing: string[] = [];
    for (const f of walk("src")) for (const m of readFileSync(f, "utf8").matchAll(/(?<![\w.])t\("([a-z0-9][\w.-]*)"/g)) if (!(m[1] in base)) missing.push(`${f}: ${m[1]}`);
    expect(missing).toEqual([]);
  });
  it("no locale is hard-coded outside i18n (id-ID/en-US)", () => {
    const walk = (d: string): string[] => readdirSync(d).flatMap((n) => (statSync(join(d, n)).isDirectory() ? (n === "i18n" ? [] : walk(join(d, n))) : /\.tsx?$/.test(n) && !/\.test\./.test(n) ? [join(d, n)] : []));
    const bad: string[] = [];
    for (const f of walk("src")) for (const m of readFileSync(f, "utf8").matchAll(/["'](id-ID|en-US|en-GB)["']/g)) bad.push(`${f}: ${m[1]}`);
    expect(bad).toEqual([]);
  });
  it("{tld} is filled with the global suffix when it is not given, and explicit vars win", () => {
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
  it("setTld rejects invalid values, and every .lab text already uses {tld}", () => {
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
