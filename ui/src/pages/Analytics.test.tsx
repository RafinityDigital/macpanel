// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../i18n";
import { setRole } from "../role";
import { change, countries, nameOf, percent, type Report, type Storage } from "../features/analytics/model";

const T = 1798131600;
const base: Report = {
  on: true, days: 7, first: T - 9e5, since: T - 9e5, detail_days: 30, requests: 1200, views: 300, visitors: 12, bytes: 5e6, e4: 3, e5: 1, avg_ms: 80, blocked: 4,
  before: { requests: 600, requests_now: 1200, views: 400, views_now: 300 },
  series: [{ t: T - 86400, req: 200, views: 100, e5: 0 }, { t: T, req: 1000, views: 200, e5: 1 }],
  pages: [{ path: "/", n: 100, views: 90, e5: 0, avg_ms: 10, max_ms: 20 }], slow: [], failing: [], ips: [{ ip: "198.51.100.1", n: 900 }],
  by: { from: [{ name: "google.com", n: 3 }], country: [{ name: "ID", n: 9 }, { name: "T1", n: 1 }], browser: [{ name: "Chrome", n: 5 }, { name: "?", n: 1 }], system: [], device: [{ name: "phone", n: 2 }], who: [{ name: "human", n: 9 }, { name: "bot", n: 1 }], bot: [{ name: "?", n: 1 }], status: [{ name: "200", n: 1100 }] },
  sites: [{ site: "toko", req: 1200, views: 300, visitors: 12, bytes: 5e6, e5: 1, blocked: 4 }],
  recent: [
    { t: T, site: "toko", ip: "198.51.100.1", m: "GET", path: "/a", s: 200, ms: 5, cc: "ID", agent: "Chrome · Linux", bot: false, rule: "" },
    { t: T, site: "toko", ip: "198.51.100.2", m: "GET", path: "/.env", s: 403, ms: 0, cc: "", agent: "curl", bot: true, rule: "secret" },
  ],
};
const store: Storage = { keep: 30, keep_choices: [7, 30, 90, 365], raw: 7, raw_choices: [7, 14, 30], numbers: 400, rows: 1234, raw_bytes: 9e6, oldest: T, sites: ["blog", "toko"] };
let data: Report;
let sites: string[];
let kept: Partial<Storage>;
let wait: Promise<void> | null = null; // a slow server
const gets: string[] = [];
const posts: [string, unknown][] = [];
vi.mock("../api", async (orig) => ({
  ...(await orig<typeof import("../api")>()),
  get: async (path: string) => { gets.push(path); if (path.includes("storage")) return { ...store, ...kept, sites }; const r = data; if (wait) await wait; return r; },
  post: async (path: string, body: unknown) => { posts.push([path, body]); return {}; },
}));
import Analytics from "./Analytics";
import { AsViewer } from "../readonly.testkit";

beforeEach(() => { setLang("id"); setRole("admin"); data = structuredClone(base); sites = ["blog", "toko"]; kept = {}; wait = null; gets.length = 0; posts.length = 0; });
afterEach(() => { cleanup(); setLang("id"); setRole("admin"); });

it("shows the numbers with their change, and names instead of codes", async () => {
  render(<Analytics />);
  await screen.findByText("+100% dari periode sebelumnya");
  const text = document.body.textContent ?? "";
  for (const x of ["-25% dari periode sebelumnya", "Indonesia", "Tor", "Ponsel", "program lain", "tidak dikenal", "google.com", "4 permintaan ditolak"]) expect(text).toContain(x);
  expect(text).not.toMatch(/undefined|NaN|\ban\./);
  expect(screen.getByRole("link", { name: "toko" }).getAttribute("href")).toBe("#/website/toko/trafik");
  fireEvent.click(screen.getByRole("button", { name: "1 tahun" }));
  await waitFor(() => expect(gets).toContain("/api/traffic?days=365"));
});

it("reads completely in English", async () => {
  setLang("en");
  data.days = 90;
  data.since = 0;
  render(<Analytics />);
  fireEvent.click(screen.getByRole("button", { name: "3 months" }));
  await screen.findByText("Page views, sources, countries and browsers are counted from the next visit on.");
  expect(document.body.textContent).toContain("are kept for 30 days only");
  expect(document.body.textContent).not.toMatch(/undefined|NaN|\b(?:an|waf|dev)\.[a-z]|Halaman|Pengunjung|situs|hari\b/);
});

it("on the day of an update it says why today has requests without browsers", async () => {
  data = { ...data, days: 1, plain: 14100, by: { ...data.by, browser: [], system: [], device: [] } };
  const view = render(<Analytics />);
  fireEvent.click(screen.getByRole("button", { name: "Hari ini" }));
  await screen.findByText(/^14\.100 permintaan dalam rentang ini dicatat versi lama/);
  expect(screen.getAllByText("Belum ada halaman yang dibuka dalam rentang ini.").length).toBe(3);
  view.unmount();
  data = { ...data, plain: 0 };
  render(<Analytics />);
  fireEvent.click(screen.getByRole("button", { name: "Hari ini" }));
  await screen.findByText("Kunjungan");
  expect(document.body.textContent).not.toContain("versi lama");
});

it("nothing yet: it says what to do, and the storage can still be set", async () => {
  data = { ...data, requests: 0, blocked: 0, first: 0 };
  render(<Analytics />);
  await screen.findByText("Belum ada kunjungan yang tercatat");
  await screen.findByLabelText("Simpan log nginx selama");
});

it("the latest requests are filtered by what they are", async () => {
  render(<Analytics />);
  await screen.findByText("GET /a");
  fireEvent.click(screen.getByRole("button", { name: /^Ditolak/ }));
  expect(document.body.textContent).toContain("/.env");
  expect(document.body.textContent).not.toContain("GET /a");
});

it("keeping longer is saved at once, keeping shorter asks first", async () => {
  render(<Analytics />);
  const keep = () => screen.findByLabelText("Simpan alamat IP dan halaman selama");
  const save = () => screen.getByRole<HTMLButtonElement>("button", { name: "Simpan" });
  fireEvent.change(await keep(), { target: { value: "90" } });
  fireEvent.click(save());
  await waitFor(() => expect(posts).toEqual([["/api/traffic/storage", { keep: 90, raw: 7 }]]));
  await waitFor(() => expect(save().disabled).toBe(false));
  fireEvent.change(await keep(), { target: { value: "7" } });
  fireEvent.click(save());
  const dialog = await screen.findByRole("dialog");
  expect(posts.length).toBe(1);
  expect(dialog.textContent).toContain("7 hari");
});

it("deleting asks for the name of the site, or for a word when it is about all of them", async () => {
  render(<Analytics />);
  fireEvent.change(await screen.findByLabelText("Hapus catatan kunjungan"), { target: { value: "toko" } });
  fireEvent.click(screen.getByRole("button", { name: "Hapus log" }));
  const dialog = await screen.findByRole("dialog");
  const go = within(dialog).getByRole<HTMLButtonElement>("button", { name: "Hapus log" });
  const box = within(dialog).getByRole("textbox");
  fireEvent.change(box, { target: { value: "blog" } });
  expect(go.disabled).toBe(true);
  fireEvent.change(box, { target: { value: "toko" } });
  fireEvent.click(go);
  await waitFor(() => expect(posts).toEqual([["/api/traffic/clear", { site: "toko" }]]));
});

it("a viewer sees the times but cannot press the buttons", async () => {
  setRole("viewer");
  render(<AsViewer><Analytics /></AsViewer>);
  expect((await screen.findByLabelText<HTMLSelectElement>("Simpan log nginx selama")).disabled).toBe(true);
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Hapus log" }).disabled).toBe(true);
  expect(screen.getAllByRole<HTMLButtonElement>("button", { name: /hari$/ }).every((b) => !b.disabled)).toBe(true); // the period only reads
});

it("small helpers", () => {
  expect([change(150, 100), change(0, 100), change(5, 0)]).toEqual([50, -100, null]);
  expect([percent(0), percent(0.4), percent(99.6)]).toEqual(["0%", "<1%", "100%"]);
  expect([nameOf("from", ""), nameOf("country", "XX"), nameOf("browser", "Chrome")]).toEqual(["lainnya", "tidak dikenal", "Chrome"]);
  const c = countries();
  expect(new Set(c.map((x) => x.code)).size).toBe(c.length);
  expect(c.every((x) => x.name && (x.name !== x.code || x.code === "T1"))).toBe(true);
});

it("another period does not show the numbers of the old one below its button", async () => {
  render(<Analytics />);
  await screen.findByText("Kunjungan");
  let go = () => {};
  wait = new Promise((r) => { go = r; });
  data = { ...data, days: 365, requests: 98765 };
  fireEvent.click(screen.getByRole("button", { name: "1 tahun" }));
  await waitFor(() => expect(screen.queryByText("Kunjungan")).toBeNull());
  expect(screen.getByLabelText("Simpan log nginx selama")).toBeTruthy(); // the card below has nothing to do with the period
  go();
  await screen.findByText("98.765");
});

it("after a site was deleted from the log the choice is back at all sites", async () => {
  render(<Analytics />);
  const pick = () => screen.getByLabelText<HTMLSelectElement>("Hapus catatan kunjungan");
  await screen.findByLabelText("Hapus catatan kunjungan");
  fireEvent.change(pick(), { target: { value: "toko" } });
  fireEvent.click(screen.getByRole("button", { name: "Hapus log" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "toko" } });
  sites = ["blog"];
  fireEvent.click(within(dialog).getByRole("button", { name: "Hapus log" }));
  await waitFor(() => expect(pick().options.length).toBe(2));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  fireEvent.click(screen.getByRole("button", { name: "Hapus log" }));
  await screen.findByRole("dialog", { name: "Hapus catatan kunjungan semua situs?" });
});

it("saving the times keeps the fields, so that the keyboard focus has a place to go back to", async () => {
  render(<Analytics />);
  const raw = await screen.findByLabelText<HTMLSelectElement>("Simpan log nginx selama");
  raw.focus();
  fireEvent.change(raw, { target: { value: "30" } });
  kept = { raw: 30 };
  fireEvent.click(screen.getByRole("button", { name: "Simpan" }));
  await screen.findByText("Masa simpan disimpan.");
  await waitFor(() => expect(screen.getByRole<HTMLButtonElement>("button", { name: "Simpan" }).disabled).toBe(true));
  expect(raw.isConnected).toBe(true);
  expect(raw.value).toBe("30");
});

it("without the recording it says how to start it, not that a visit is enough", async () => {
  data = { ...data, on: false, requests: 0, blocked: 0, first: 0 };
  const view = render(<Analytics />);
  await screen.findByText("Kunjungan belum dicatat");
  expect(screen.getByRole("link", { name: "Pasang di halaman WAF" }).getAttribute("href")).toBe("#/waf");
  expect(document.body.textContent).not.toContain("tunggu paling lama setengah menit");
  view.unmount();
  setRole("viewer");
  render(<Analytics />);
  await screen.findByText("Minta admin memasangnya di halaman WAF.");
  expect(screen.queryByRole("link", { name: "Pasang di halaman WAF" })).toBeNull();
});

it("page views are not compared with a time when an older version did not count them", async () => {
  data = { ...data, since: T - 86400, before: { requests: 600, requests_now: 1200, views: 3, views_now: 300 } };
  render(<Analytics />);
  await screen.findByText("+100% dari periode sebelumnya"); // requests were always counted
  expect(document.body.textContent).not.toContain("9.900%");
});
