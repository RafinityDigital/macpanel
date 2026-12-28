// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../i18n";
import { net64, type Waf } from "../features/waf/model";
import { takeQuiet } from "../route";

const base: Waf = {
  days: 7, on: true, rates: [2, 5], ips: [{ ip: "203.0.113.9", act: "allow", note: "kantor", at: 1798131600 }],
  sites: [{ name: "toko", mode: "log", rate: 0, login: false }],
  by_rule: [{ name: "secret", stopped: 2, seen: 3 }, { name: "aturan-baru", stopped: 0, seen: 1 }], by_site: [], by_ip: [{ name: "198.51.100.7", stopped: 2, seen: 4 }],
  recent: [
    { site: "toko", ip: "198.51.100.7", rule: "secret", verdict: "log", n: 3, last: 1798131600, path: "GET /.env", ua: "x" },
    { site: "toko", ip: "203.0.113.9", rule: "secret", verdict: "block", n: 2, last: 1798131500, path: "GET /.git/config", ua: "x" },
  ],
};
let data: Waf;
let wait: Promise<void> | null = null; // a slow server
const posts: [string, unknown][] = [];
vi.mock("../api", async (orig) => ({
  ...(await orig<typeof import("../api")>()),
  get: async (u: string) => { const r = data; if (wait) await wait; return { ...r, days: Number(/days=(\d+)/.exec(u)?.[1] ?? r.days) }; },
  post: async (path: string, body: unknown) => { posts.push([path, body]); return {}; },
}));
import WafPage from "./Waf";

beforeEach(() => { setLang("id"); data = structuredClone(base); posts.length = 0; wait = null; });
afterEach(() => { cleanup(); setLang("id"); });

it("a hit can be blocked after confirming, but not when its address is already on the list", async () => {
  render(<WafPage />);
  const b = await screen.findAllByRole("button", { name: /^Blokir ?\d/ });
  expect(b.map((x) => x.textContent)).toEqual(["Blokir 198.51.100.7"]);
  fireEvent.click(b[0]);
  const dialog = await screen.findByRole("dialog");
  expect(posts).toEqual([]);
  expect(within(dialog).getAllByRole("radio").length).toBe(2); // all sites, or only this one
  fireEvent.click(within(dialog).getByRole("button", { name: "Blokir" }));
  await waitFor(() => expect(posts).toEqual([["/api/waf/ip", { action: "block", ip: "198.51.100.7", sites: [] }]]));
});

it("changing one setting sends only that setting", async () => {
  render(<WafPage sub="situs" />);
  fireEvent.change(await screen.findByLabelText("Aturan"), { target: { value: "block" } });
  await screen.findByText("Pengaturan toko disimpan.");
  fireEvent.change(screen.getByLabelText("Batas per pengunjung"), { target: { value: "5" } });
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/waf", { mode: "block" }], ["/api/sites/toko/waf", { rate: 5 }]]));
});

it("an address is checked before it is sent", async () => {
  render(<WafPage sub="blokir" />);
  const f = await screen.findByLabelText("Alamat IP atau rentang");
  fireEvent.change(f, { target: { value: "toko.lab" } });
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Tambahkan" }).disabled).toBe(true);
  fireEvent.change(f, { target: { value: "2001:db8::/32" } });
  fireEvent.click(screen.getByRole("button", { name: "Tambahkan" }));
  await waitFor(() => expect(posts).toEqual([["/api/waf/ip", { action: "block", ip: "2001:db8::/32", note: "", sites: [] }]]));
});

it("not set up yet: one button, in English too", async () => {
  setLang("en");
  data.on = false;
  render(<WafPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Set up the WAF" }));
  await waitFor(() => expect(posts).toEqual([["/api/waf/install", {}]]));
  expect(screen.queryByText("Settings per site")).toBeNull();
  expect(document.body.textContent).not.toMatch(/waf\.|Pasang|situs/);
});

it("a visitor is blocked from the list with the address that the site really sees", async () => {
  data.visitors = [
    { ip: "2001:db8:39f4:137d::1f1:1fb", sites: ["toko"], n: 919, last: 1798131600, ua: "Mozilla/5.0", act: "" },
    { ip: "100.64.0.9", sites: ["blog"], n: 2, last: 1798131500, ua: "", act: "" },
    { ip: "203.0.113.5", sites: ["blog"], n: 2, last: 1798131400, ua: "", act: "deny" },
    { ip: "127.0.0.1", sites: ["blog"], n: 1, last: 1798131300, ua: "", act: "" },
  ];
  data.recent = [];
  render(<WafPage sub="blokir" />);
  const b = await screen.findAllByRole("button", { name: /^Blokir ?\d/ });
  expect(b.map((x) => x.textContent)).toEqual(["Blokir 2001:db8:39f4:137d::1f1:1fb", "Blokir 100.64.0.9"]);
  expect(document.body.textContent).toContain("Lewat Tailscale");
  fireEvent.click(b[0]);
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getAllByRole<HTMLInputElement>("radio").map((x) => x.checked)).toEqual([true, false, true, false]);
  fireEvent.click(within(dialog).getByRole("radio", { name: "Hanya toko" }));
  expect(dialog.textContent).toContain("Situs lain tetap bisa dibuka");
  fireEvent.click(within(dialog).getByRole("button", { name: "Blokir" }));
  await waitFor(() => expect(posts).toEqual([["/api/waf/ip", { action: "block", ip: "2001:db8:39f4:137d::/64", sites: ["toko"] }]]));
});

it("says whether a blocked address ever met a visitor", async () => {
  data.ips = [
    { ip: "104.28.213.128", act: "deny", note: "", at: 1, stopped: 0, last: 0, seen: false },
    { ip: "203.0.113.5", act: "deny", note: "", at: 1, stopped: 12, last: 1798131600, seen: true },
  ];
  render(<WafPage sub="blokir" />);
  await screen.findByText(/belum pernah terlihat membuka situs Anda/);
  expect(document.body.textContent).toContain("Menolak 12 permintaan");
});

it("a site that the WAF does not see is named and can be covered", async () => {
  data.sites = [{ name: "toko", mode: "log", rate: 0, login: false, covered: true }, { name: "khusus", mode: "log", rate: 0, login: false, covered: false }];
  render(<WafPage />);
  await screen.findByText(/Belum dijaga WAF: khusus\./);
  fireEvent.click(screen.getByRole("button", { name: "Jaga situs ini" }));
  await waitFor(() => expect(posts).toEqual([["/api/waf/install", {}]]));
});

it("the /64 of an address", () => {
  expect(["2001:db8:1:2:3:4:5:6", "2001:db8::1", "2a09:bac5:39f4:137d::1f1:1fb", "::1", "203.0.113.5"].map(net64)).toEqual(["2001:db8:1:2::/64", "2001:db8:0:0::/64", "2a09:bac5:39f4:137d::/64", "0:0:0:0::/64", ""]);
});

it("a page is closed on the chosen sites only, and an entry says where it holds", async () => {
  data.sites = [{ name: "toko", mode: "log", rate: 0, login: false }, { name: "blog", mode: "log", rate: 0, login: false }];
  data.blocks = [{ id: "a1", kind: "country", act: "only", value: "ID", note: "", at: 2, sites: [] }, { id: "a2", kind: "ua", act: "deny", value: "AhrefsBot", note: "bot", at: 3, sites: ["blog"], stopped: 7, last: 1798131600 }];
  render(<WafPage sub="blokir" />);
  await screen.findAllByText("Indonesia"); // the name, and what the button says to a screen reader
  expect(document.body.textContent).toContain("Hanya ini yang boleh masuk");
  expect(document.body.textContent).toMatch(/Hanya blog · bot/);
  expect(document.body.textContent).toContain("Menolak 7 permintaan");
  fireEvent.change(screen.getByLabelText("Yang diblokir"), { target: { value: "path" } });
  const add = screen.getByRole<HTMLButtonElement>("button", { name: "Tambahkan" });
  const f = screen.getByLabelText("Alamat halaman");
  for (const bad of ["admin", "/a?b=1", "/"]) {
    fireEvent.change(f, { target: { value: bad } });
    expect(add.disabled).toBe(true);
  }
  fireEvent.change(f, { target: { value: "/admin" } });
  expect(add.disabled).toBe(false);
  fireEvent.change(screen.getByLabelText("Berlaku di"), { target: { value: "some" } });
  expect(add.disabled).toBe(true);
  fireEvent.click(screen.getByRole("checkbox", { name: "toko" }));
  fireEvent.click(add);
  await waitFor(() => expect(posts).toEqual([["/api/waf/rule", { action: "add", kind: "path", value: "/admin", only: false, note: "", sites: ["toko"] }]]));
  const out = () => screen.getByRole<HTMLButtonElement>("button", { name: /^Keluarkan ?Indonesia/ });
  await waitFor(() => expect(out().disabled).toBe(false));
  fireEvent.click(out());
  await waitFor(() => expect(posts[1]).toEqual(["/api/waf/rule", { action: "remove", kind: "country", value: "ID" }]));
});

it("a country is chosen by its name", async () => {
  render(<WafPage sub="blokir" />);
  fireEvent.change(await screen.findByLabelText("Yang diblokir"), { target: { value: "country" } });
  const list = screen.getByLabelText<HTMLSelectElement>("Negara");
  expect(list.options.length).toBeGreaterThan(240);
  fireEvent.change(list, { target: { value: "RU" } });
  fireEvent.change(screen.getByLabelText("Tindakan"), { target: { value: "only" } });
  fireEvent.click(screen.getByRole("button", { name: "Tambahkan" }));
  await waitFor(() => expect(posts).toEqual([["/api/waf/rule", { action: "add", kind: "country", value: "RU", only: true, note: "", sites: [] }]]));
});

it("the summary of an older server, without charts and countries, still opens", async () => {
  render(<WafPage />);
  await screen.findByText("Menurut jenis");
  expect(document.body.textContent).not.toMatch(/undefined|NaN/);
});

it("a hit from a blocked range says so, and an address that is blocked elsewhere can still be blocked here", async () => {
  data.ips = [
    { ip: "2001:db8:39f4:137d::/64", act: "deny", note: "", at: 1 },
    { ip: "198.51.100.0/24", act: "deny", note: "", at: 1, sites: ["blog"] },
  ];
  data.recent = [
    { site: "toko", ip: "2001:db8:39f4:137d::1f1:1fb", rule: "secret", verdict: "log", n: 1, last: 3, path: "GET /.env", ua: "x" },
    { site: "toko", ip: "198.51.100.7", rule: "secret", verdict: "log", n: 1, last: 2, path: "GET /.env", ua: "x" },
    { site: "blog", ip: "198.51.100.8", rule: "secret", verdict: "log", n: 1, last: 1, path: "GET /.env", ua: "x" },
  ];
  render(<WafPage />);
  const b = await screen.findAllByRole("button", { name: /^Blokir ?\d/ });
  expect(b.map((x) => x.textContent)).toEqual(["Blokir 198.51.100.7"]);
  expect(screen.getAllByText("IP diblokir").length).toBe(2);
});

it("another period does not show the numbers of the old one below its button", async () => {
  render(<WafPage />);
  await screen.findByText("Menurut jenis");
  let go = () => {};
  wait = new Promise((r) => { go = r; });
  fireEvent.click(screen.getByRole("button", { name: "1 tahun" }));
  await waitFor(() => expect(screen.queryByText("Menurut jenis")).toBeNull());
  go();
  await screen.findByText("Menurut jenis");
});

it("another period leaves the form for a block as it was", async () => {
  render(<WafPage sub="blokir" />);
  fireEvent.change(await screen.findByLabelText("Alamat IP atau rentang"), { target: { value: "203.0.113.7" } });
  wait = new Promise(() => {});
  fireEvent.click(screen.getByRole("button", { name: "30 hari" }));
  expect(screen.getByLabelText<HTMLInputElement>("Alamat IP atau rentang").value).toBe("203.0.113.7");
});

it("the arrow keys move through the tabs without sending the focus to the page", async () => {
  location.hash = "#/waf";
  takeQuiet();
  render(<WafPage />);
  fireEvent.keyDown(await screen.findByRole("tab", { name: "Ringkasan" }), { key: "ArrowRight" });
  expect(location.hash).toBe("#/waf/blokir");
  expect(takeQuiet()).toBe(true); // App keeps the focus and the scroll position
});

it("says what is wrong with a page or a browser name that cannot be added", async () => {
  render(<WafPage sub="blokir" />);
  fireEvent.change(await screen.findByLabelText("Yang diblokir"), { target: { value: "path" } });
  fireEvent.change(screen.getByLabelText("Alamat halaman"), { target: { value: "admin" } });
  expect(document.body.textContent).toContain("Awali dengan / dan jangan sertakan tanda tanya atau #");
  fireEvent.change(screen.getByLabelText("Yang diblokir"), { target: { value: "ua" } });
  fireEvent.change(screen.getByLabelText("Browser (user agent)"), { target: { value: "ab" } });
  expect(document.body.textContent).toContain("Tulis paling sedikit 3 huruf");
});

it("the block list names the sites where it does not hold, and writes numbers like the rest of the page", async () => {
  data.sites = [{ name: "toko", mode: "log", rate: 0, login: false }, { name: "blog", mode: "off", rate: 0, login: false }];
  data.ips = [{ ip: "203.0.113.5", act: "deny", note: "", at: 1, stopped: 1284, last: 1798131600, seen: true }];
  data.visitors = [{ ip: "198.51.100.9", sites: ["toko"], n: 1284, last: 1798131600, ua: "", act: "" }];
  const view = render(<WafPage sub="blokir" />);
  await screen.findByText(/Daftar ini tidak berlaku di blog, karena aturannya Mati\./);
  expect(screen.getByRole("link", { name: "Atur per situs" }).getAttribute("href")).toBe("#/waf/situs");
  expect(document.body.textContent).toContain("Menolak 1.284 permintaan");
  view.unmount();
  data.sites[1].mode = "log";
  data.recent[0].n = 1284;
  const again = render(<WafPage sub="blokir" />);
  await screen.findByText("Daftar blokir");
  expect(document.body.textContent).not.toContain("tidak berlaku di");
  again.unmount();
  render(<WafPage />);
  await screen.findByText(/198\.51\.100\.7 · 1\.284×/);
});

it("the settings of a site are announced with its name", async () => {
  data.sites = [{ name: "toko", mode: "log", rate: 0, login: false }, { name: "blog", mode: "log", rate: 0, login: false }];
  render(<WafPage sub="situs" />);
  const blog = await screen.findByRole("group", { name: "blog" });
  fireEvent.change(within(blog).getByLabelText("Aturan"), { target: { value: "off" } });
  await waitFor(() => expect(posts).toEqual([["/api/sites/blog/waf", { mode: "off" }]]));
});

it("after an entry is removed the keyboard focus is on the result, not at the start of the page", async () => {
  render(<WafPage sub="blokir" />);
  const b = await screen.findByRole("button", { name: /^Keluarkan/ });
  b.focus();
  data = { ...data, ips: [] };
  fireEvent.click(b);
  await waitFor(() => expect(document.activeElement?.textContent).toBe("203.0.113.9 dikeluarkan dari daftar."));
});

it("the parts of a long list are parts of the whole, not of the eight names that are shown", async () => {
  data.by_site = Array.from({ length: 10 }, (_, i) => ({ name: `s${i}`, stopped: 10, seen: 0 }));
  render(<WafPage />);
  const row = (await screen.findByText("s0")).closest("li")!;
  expect(row.textContent).toContain("10%");
});
