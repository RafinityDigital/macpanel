import { afterEach, expect, it } from "vitest";
import { fmtTime } from "../api";
import { fmtClock } from "../lib";
import { setLang } from "./index";

afterEach(() => setLang("id"));

it.each(["id", "en"] as const)("%s: every time has 24 hours and a colon, like the fields where a schedule is typed", (lang) => {
  setLang(lang);
  for (const [h, want] of [[0, "00:05"], [2, "02:05"], [14, "14:05"]] as const) {
    const at = new Date(2026, 11, 25, h, 5).getTime() / 1000;
    expect(fmtTime(at)).toMatch(new RegExp(`2026, ${want}$`));
    expect(fmtClock(at, false)).toBe(want);
    expect(fmtClock(at, true)).toMatch(new RegExp(` ${want}$`));
  }
  expect(fmtTime(0)).toBe("-");
});

it("no page formats a time by itself", () => {
  const files = import.meta.glob("../**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
  const own = Object.entries(files).filter(([f, s]) => !f.includes(".test.") && /toLocaleTimeString|timeStyle|hour: "/.test(s));
  expect(Object.keys(files).length).toBeGreaterThan(100);
  expect(own.map(([f]) => f)).toEqual([]);
});
