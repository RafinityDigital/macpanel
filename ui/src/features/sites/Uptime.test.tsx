// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";
import type { UptimeData } from "./Uptime";

let data: UptimeData;
let wait: Promise<void> | null = null; // a slow server
const gets: string[] = [];
vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (path: string) => { gets.push(path); const d = data; if (wait) await wait; return d; },
}));
import { Uptime } from "./Uptime";

// Local times, so that the texts are the same in every time zone.
const at = (day: number, hour = 0, minute = 0): number => new Date(2026, 11, day, hour, minute).getTime() / 1000;
const full = { ok: 1440, fail: 0, pct: 100 };
const base = (): UptimeData => ({
  days: 7, pct: 99.99, ms: 84, ok: 8000, fail: 1, first: at(1), missing: 0,
  bars: [{ t: at(23), ...full }, { t: at(24), ...full }, { t: at(25), ok: 1200, fail: 240, pct: 83.33 }, { t: at(26), ok: 0, fail: 0, pct: null }, { t: at(27), ok: 0, fail: 1440, pct: 0 }, { t: at(28), ...full }, { t: at(29), ...full }],
  outages: [], outages_total: 0,
});
const text = () => document.body.textContent ?? "";

beforeEach(() => { setLang("id"); data = base(); wait = null; gets.length = 0; });
afterEach(cleanup);

it("says in words and in shapes what every column means", async () => {
  render(<Uptime name="toko" />);
  await screen.findByText("99,99%");
  expect(gets).toEqual(["/api/sites/toko/uptime?days=7"]);
  const cols = [...document.querySelectorAll(".up-cols > li")] as HTMLElement[];
  expect(cols.map((c) => c.title)).toEqual(["23 Des: 100%", "24 Des: 100%", "25 Des: 83,33%, 240 dari 1.440 pemeriksaan gagal", "26 Des: tidak tercatat", "27 Des: 0%, 1.440 dari 1.440 pemeriksaan gagal", "28 Des: 100%", "29 Des: 100%"]);
  expect(cols.map((c) => c.querySelector(".sr")!.textContent)).toEqual(cols.map((c) => c.title));
  expect(cols.map((c) => c.querySelector(".up-bar")!.className.split("up-bar up-")[1])).toEqual(["ok", "ok", "bad", "none", "bad", "ok", "ok"]);
  expect((cols[2].querySelector(".up-bar") as HTMLElement).style.getPropertyValue("--f")).toBe("20%"); // small, but seen
  expect((cols[4].querySelector(".up-bar") as HTMLElement).style.getPropertyValue("--f")).toBe("100%");
  for (const x of ["84 ms", "Selalu menjawab", "Ada yang gagal", "Tidak tercatat"]) expect(text()).toContain(x);
  expect(text()).not.toMatch(/undefined|NaN|\bup\./);
});

it("a single failure is explained, because no outage is listed for it", async () => {
  render(<Uptime name="toko" />);
  await screen.findByText("Tidak ada gangguan dalam rentang ini");
  expect(text()).toContain("1 pemeriksaan gagal, tetapi tidak dua kali berturut-turut.");
  cleanup();
  data = { ...base(), pct: 100, fail: 0, bars: base().bars.map((b) => ({ ...b, ...full })) };
  render(<Uptime name="toko" />);
  await screen.findByText("Tidak ada gangguan dalam rentang ini");
  expect(text()).not.toMatch(/berturut-turut|Ada yang gagal|Tidak tercatat/);
});

it("an outage names its time, its length and its reason, and never claims an end that nobody saw", async () => {
  data = { ...base(), outages_total: 27, outages: [
    { start: at(29, 8, 30), last: at(29, 8, 39), back: 0, code: 502 },
    { start: at(28, 23, 40), last: at(29, 0, 38), back: at(29, 0, 39), code: 0 },
    { start: at(28, 12, 40), last: at(28, 14, 46), back: -1, code: 503 },
  ] };
  render(<Uptime name="toko" />);
  await screen.findByText("Gangguan terakhir");
  expect([...document.querySelectorAll(".up-row")].map((r) => r.textContent)).toEqual([
    "Sejak 29 Des 08:30 (9 menit)BerlangsungGalat 502",
    "28 Des 23:40 sampai 29 Des 00:39 (59 menit)Tidak menjawab",
    "28 Des 12:40 sampai 14:46, sesudahnya tidak tercatat (2 jam 6 menit)Galat 503",
  ]);
  expect(text()).toContain("3 terbaru dari 27 gangguan.");
});

it("no data is neither 100% nor 0%: a new site and a period without a check", async () => {
  data = { ...base(), pct: null, ms: null, ok: 0, fail: 0, first: 0, bars: base().bars.map((b) => ({ ...b, ok: 0, fail: 0, pct: null })) };
  render(<Uptime name="toko" />);
  await screen.findByText("Pencatatan baru dimulai");
  expect(text()).not.toMatch(/\d%/);
  cleanup();
  data = { ...data, first: at(1) };
  render(<Uptime name="toko" />);
  await screen.findByText("Tidak tercatat dalam rentang ini");
  expect(text()).not.toMatch(/\d%/);
});

it("says from when it was recorded, and how much is missing", async () => {
  data = { ...base(), first: at(25, 9), missing: 30 };
  render(<Uptime name="toko" />);
  await screen.findByText(/Dicatat sejak 25 Des 09:00\./);
  expect(text()).toContain("Tidak tercatat dan tidak dihitung: 30 jam,");
  cleanup();
  data = { ...base(), missing: 75 };
  render(<Uptime name="toko" />);
  await screen.findByText(/Tidak tercatat dan tidak dihitung: 3 hari,/);
  expect(text()).not.toContain("Dicatat sejak");
});

it("another period does not show the numbers of the one before", async () => {
  render(<Uptime name="toko" />);
  await screen.findByText("99,99%");
  let done = () => {};
  wait = new Promise((r) => { done = r; });
  data = { ...base(), days: 1, pct: 50, bars: [{ t: at(28, 13), ok: 30, fail: 30, pct: 50 }] };
  fireEvent.click(screen.getByRole("button", { name: "24 jam" }));
  await waitFor(() => expect(gets).toContain("/api/sites/toko/uptime?days=1"));
  expect(text()).not.toContain("99,99%");
  done();
  await screen.findByText("50%");
  expect((document.querySelector(".up-cols > li") as HTMLElement).title).toBe("13:00: 50%, 30 dari 60 pemeriksaan gagal");
  expect(screen.getByRole("button", { name: "24 jam" }).getAttribute("aria-pressed")).toBe("true");
});

it("reads completely in English", async () => {
  setLang("en");
  data = { ...base(), missing: 1, first: at(25, 9), outages_total: 2, outages: [{ start: at(28, 12, 40), last: at(28, 12, 46), back: -1, code: 503 }, { start: at(27, 8), last: at(27, 8, 1), back: at(27, 8, 2), code: 0 }] };
  render(<Uptime name="toko" />);
  await screen.findByText("99.99%");
  for (const x of ["Dec 25: 83.33%, 240 of 1,440 checks failed", "Dec 26: not recorded", "Dec 28 12:40 to 12:46, not recorded after that (6 min)", "No response", "Not recorded and not counted: 1 h,"]) expect(text()).toContain(x);
  expect(text()).not.toMatch(/undefined|NaN|\bup\.|Gangguan|tercatat|menit|jam\b|hari\b/);
});
