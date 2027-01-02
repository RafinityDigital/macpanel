import { afterEach, describe, expect, it } from "vitest";
import { setLang, t } from "../../i18n";
import { changed, isDefault, parseNum, thrErrors, type Thr } from "./thresholds";

const D: Thr = { cpu_warn: 85, cpu_bad: 95, ssd_warn: 70, ssd_bad: 80, press_warn: 80, press_bad: 90, swap_mb: 2048 };
const m = (o: Partial<Thr>): Thr => ({ ...D, ...o });

describe("thrErrors", () => {
  const both = () => t("form.range", { lo: 40, hi: 120 });
  it("the defaults are valid", () => expect(thrErrors(D)).toEqual({}));
  it.each<[Partial<Thr>, Partial<Record<keyof Thr, () => string>>]>([
    [{ cpu_warn: 20 }, { cpu_warn: both }],
    [{ cpu_bad: 300 }, { cpu_bad: both }],
    [{ cpu_warn: 95 }, { cpu_warn: () => t("system.thr.order") }],
    [{ ssd_warn: 90, ssd_bad: 80 }, { ssd_warn: () => t("system.thr.order") }],
    [{ press_bad: 101 }, { press_bad: () => t("form.range", { lo: 30, hi: 100 }) }],
    [{ press_warn: 10, swap_mb: 0 }, { press_warn: () => t("form.range", { lo: 30, hi: 100 }), swap_mb: () => t("form.range", { lo: 256, hi: 65536 }) }],
    [{ swap_mb: 1e9 }, { swap_mb: () => t("form.range", { lo: 256, hi: 65536 }) }],
    [{ cpu_warn: NaN, swap_mb: Infinity }, { cpu_warn: () => t("system.thr.nan"), swap_mb: () => t("system.thr.nan") }], // not taken as 0
  ])("says it in the field that is wrong: %j", (o, want) => {
    expect(thrErrors(m(o))).toEqual(Object.fromEntries(Object.entries(want).map(([k, f]) => [k, f()])));
  });
  it("the valid lower and upper limits are accepted", () => {
    expect(thrErrors(m({ cpu_warn: 40, cpu_bad: 41, swap_mb: 256 }))).toEqual({});
    expect(thrErrors(m({ cpu_bad: 120, press_bad: 100, swap_mb: 65536 }))).toEqual({});
  });
});

describe("names of the alert levels", () => {
  afterEach(() => setLang("id"));
  it.each(["id", "en"])("the same in the bell, the thresholds card and the phone notifications (%s)", (l) => {
    setLang(l);
    const [warn, bad] = [t("alerts.tab.warn"), t("alerts.tab.bad")].map((x) => x.toLowerCase());
    for (const k of ["cpu", "ssd", "press"]) {
      expect(t(`system.thr.f.${k}_warn`)).toContain(`: ${warn}`);
      expect(t(`system.thr.f.${k}_bad`)).toContain(`: ${bad}`);
    }
    for (const k of ["settings.notify.levelWarn", "system.thr.order"]) expect(t(k).toLowerCase()).toMatch(new RegExp(`${warn}.*${bad}|${bad}.*${warn}`));
  });
});

describe("parseNum", () => {
  it("accepts the Indonesian decimal comma", () => expect(parseNum("72,5")).toBe(72.5));
  it("empty and text become NaN, not 0", () => {
    expect(parseNum("")).toBeNaN();
    expect(parseNum("   ")).toBeNaN();
    expect(parseNum("panas")).toBeNaN();
  });
  it("spaces are trimmed", () => expect(parseNum(" 80 ")).toBe(80));
});

describe("isDefault and changed", () => {
  it("isDefault", () => {
    expect(isDefault(D, D)).toBe(true);
    expect(isDefault(m({ cpu_warn: 80 }), D)).toBe(false);
  });
  it("changed sends only the fields that differ", () => {
    expect(changed(m({ cpu_warn: 70, cpu_bad: 78 }), D)).toEqual({ cpu_warn: 70, cpu_bad: 78 });
    expect(changed(D, D)).toEqual({});
  });
});
