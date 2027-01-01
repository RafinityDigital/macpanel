// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

let gets: Record<string, unknown>;
let posts: [string, unknown][];
let refuse: string; // what the server says when it refuses
let answer: unknown; // of a POST
let jobDone: ((j: { status: string; output: string }) => void) | undefined;
vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    const v = gets[u.split("?")[0]];
    if (v === undefined) throw new Error(`mock: ${u}`);
    return structuredClone(v);
  },
  post: async (u: string, b: unknown) => {
    posts.push([u, b]);
    if (refuse) throw new Error(refuse);
    return structuredClone(answer);
  },
}));
vi.mock("../../jobs", async (orig) => ({
  ...(await orig<typeof import("../../jobs")>()),
  trackJob: (_id: number, _l: string, done?: typeof jobDone) => void (jobDone = done),
  serverNow: () => NOW,
}));

import { setLang } from "../../i18n";
import WafPage from "../../pages/Waf";
import { EmergencyCard } from "./EmergencyCard";
import { afterCut, eventTitle, signLabel, someNames, timeLeft, type Ban, type Emergency, type GuardEvent, type GuardTest } from "./guard";

const NOW = 1798600000;
const open = [
  { site: "toko", url: "https://toko.contoh.com", kind: "fixed" as const, forever: true },
  { site: "blog", url: "https://a-b.trycloudflare.com", kind: "temp" as const, forever: true },
  { site: "demo", url: "https://c-d.trycloudflare.com", kind: "temp" as const, forever: false },
];
const calm: Emergency = { level: "", at: 0, open, lost: [] };
const ban: Ban = { ip: "203.0.113.7", cc: "SG", at: NOW - 600, until: NOW + 3000, again: false, why: "secret", sites: ["toko"], n: 23 };
const signs = Array.from({ length: 8 }, (_, i) => ({ t: NOW - 700 + i, site: "toko", what: i === 7 ? "login" : "secret", path: `/rahasia-${i}`, status: 403 }));
const blocked: GuardEvent = { id: "b1", t: NOW - 600, kind: "block", ip: ban.ip, cc: "SG", sites: ["toko"], n: 23, until: NOW + 3000, why: "secret", user: "", signs };
const waf = (auto: object = {}) => ({ days: 7, on: true, rates: [2, 5], ips: [], sites: [{ name: "toko", mode: "log", rate: 0, login: false }], by_rule: [], by_site: [], by_ip: [], recent: [], auto: { on: true, limit: 20, error: "", bans: [ban], ...auto }, urgent: { level: "", at: 0 } });

beforeEach(() => {
  setLang("id");
  posts = [];
  refuse = "";
  answer = { job: 1 };
  jobDone = undefined;
  gets = { "/api/waf": waf(), "/api/waf/events": { days: 7, more: false, events: [blocked] }, "/api/public/emergency": calm, "/api/waf/lists": { on: false, sources: [], next: 0 } };
});
afterEach(() => { cleanup(); setLang("id"); });
const text = () => document.body.textContent ?? "";
const button = (name: string | RegExp) => screen.findByRole<HTMLButtonElement>("button", { name });
const press = async (name: string | RegExp) => fireEvent.click(await button(name));
const dialog = async () => within(await screen.findByRole("dialog"));

// ---------- emergency mode ----------

it("shows the maintenance page only after saying what visitors get, and waits for the job", async () => {
  render(<EmergencyCard />);
  await screen.findByText("3 situs terbuka ke internet: toko, blog, demo.");
  const first = screen.getByText(/Nyalakan Sedang diserang dulu/); // what leaves the site open comes before what closes all of them
  expect(within(first).getAllByRole("link").map((x) => x.getAttribute("href"))).toEqual(["toko", "blog", "demo"].map((x) => `#/website/${x}/publik/diserang`));
  await press("Tampilkan halaman perawatan");
  const d = await dialog();
  expect(posts).toEqual([]);
  expect(d.getByText(/tetap membuka situs seperti biasa/)).toBeTruthy();
  fireEvent.click(d.getByRole("button", { name: "Tampilkan halaman perawatan" }));
  await waitFor(() => expect(jobDone).toBeTruthy());
  expect(posts).toEqual([["/api/public/emergency", { level: "maint" }]]);
  expect(text()).not.toContain("sekarang menampilkan halaman perawatan");
  gets["/api/public/emergency"] = { ...calm, level: "maint", at: NOW };
  await act(async () => jobDone!({ status: "ok", output: "" }));
  await screen.findByText("Semua situs publik sekarang menampilkan halaman perawatan.");
  expect((await button("Buka lagi")).disabled).toBe(false);
});

it("with no site on the internet there is nothing to close", async () => {
  gets["/api/public/emergency"] = { ...calm, open: [] };
  render(<EmergencyCard />);
  await screen.findByText("Sekarang tidak ada situs yang terbuka ke internet.");
  expect((await button("Tampilkan halaman perawatan")).disabled).toBe(true);
});

it("cutting off is offered after the maintenance page, and names the addresses that change or do not come back", async () => {
  render(<EmergencyCard />);
  await button("Tampilkan halaman perawatan");
  expect(screen.queryByRole("button", { name: "Putuskan total" })).toBeNull();
  cleanup();
  gets["/api/public/emergency"] = { ...calm, level: "maint", at: NOW };
  render(<EmergencyCard />);
  await press("Putuskan total");
  const d = await dialog();
  expect(posts).toEqual([]);
  for (const s of [/Webhook GitHub ikut berhenti/, "Kembali di alamat yang sama: toko.contoh.com", "Terbuka lagi dengan alamat baru: blog", /berbatas waktu: demo$/]) expect(d.getByText(s)).toBeTruthy();
  fireEvent.click(d.getByRole("button", { name: "Putuskan total" }));
  await waitFor(() => expect(posts).toEqual([["/api/public/emergency", { level: "cut" }]]));
});

it("a failed job says why, and the state that is shown stays the one of the server", async () => {
  gets["/api/public/emergency"] = { ...calm, level: "maint", at: NOW };
  render(<EmergencyCard />);
  await press("Buka lagi");
  await waitFor(() => expect(jobDone).toBeTruthy());
  await act(async () => jobDone!({ status: "gagal", output: "GAGAL: nginx tidak menjawab\n" }));
  await screen.findByText(/nginx tidak menjawab/);
  expect(screen.getByText("Perawatan")).toBeTruthy();
});

it("sites are sorted by what becomes of their address", () => {
  expect(afterCut({ open, lost: ["demo", "coba"] })).toEqual({ same: ["toko.contoh.com"], fresh: ["blog"], lost: ["demo", "coba"] });
  expect(someNames(["a", "b", "c", "d", "e", "f", "g"])).toBe("a, b, c, d, e, dan 2 lainnya");
});

// ---------- automatic blocking ----------

it("turning automatic blocking off says that the blocked addresses are let in, and asks first", async () => {
  render(<WafPage sub="blokir" />);
  fireEvent.click(await screen.findByRole("switch", { name: "Blokir otomatis" }));
  const d = await dialog();
  expect(posts).toEqual([]);
  expect(d.getByText(/1 alamat yang sedang diblokir langsung terbuka/)).toBeTruthy();
  fireEvent.click(d.getByRole("button", { name: "Matikan" }));
  await waitFor(() => expect(posts).toEqual([["/api/waf/auto", { on: false }]]));
});

it("turning it on needs no question, and the limit is sent alone", async () => {
  gets["/api/waf"] = waf({ on: false, bans: [] });
  render(<WafPage sub="blokir" />);
  fireEvent.click(await screen.findByRole("switch", { name: "Blokir otomatis" }));
  await waitFor(() => expect(posts).toEqual([["/api/waf/auto", { on: true }]]));
  cleanup();
  posts = [];
  gets["/api/waf"] = waf();
  render(<WafPage sub="blokir" />);
  fireEvent.change(await screen.findByLabelText("Blokir sesudah"), { target: { value: "50" } });
  await waitFor(() => expect(posts).toEqual([["/api/waf/auto", { limit: 50 }]]));
});

it("a blocked address can be let in, always allowed, or blocked for good", async () => {
  for (const [name, then] of [["Buka blokir", ""], ["Selalu izinkan", "allow"], ["Blokir tetap", "block"]]) {
    posts = [];
    render(<WafPage sub="blokir" />);
    await press(/^Kelola ?203/);
    const d = await dialog();
    await d.findByText("/rahasia-6");
    fireEvent.click(d.getByRole("button", { name }));
    await waitFor(() => expect(posts).toEqual([["/api/waf/auto/release", { ip: "203.0.113.7", then }]]));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    cleanup();
  }
});

it("a refusal stays in the dialog", async () => {
  render(<WafPage sub="blokir" />);
  await press(/^Kelola ?203/);
  refuse = "alamat ini perangkat Anda sendiri";
  fireEvent.click((await dialog()).getByRole("button", { name: "Blokir tetap" }));
  expect((await (await dialog()).findByText(/perangkat Anda sendiri/)).closest("[role=dialog]")).toBeTruthy();
});

it("the home is left out: its address and when it was checked, and switching it off sends only that", async () => {
  gets["/api/waf"] = waf({ home: { on: true, ip: "203.0.113.99", at: NOW - 300, why: "" } });
  render(<WafPage sub="blokir" />);
  const s = await screen.findByRole("switch", { name: "Jangan blokir internet rumah ini" });
  expect(s.getAttribute("aria-checked")).toBe("true");
  expect(document.getElementById(s.getAttribute("aria-describedby")!)!.textContent).toBe("203.0.113.99, diperiksa 5 menit lalu.");
  expect(text()).toContain("Pelanggan lain dengan alamat yang sama ikut dikecualikan");
  expect(text()).toContain("ditanyakan ke Cloudflare, di luar proxy, hanya saat ada yang akan diblokir");
  gets["/api/waf"] = waf({ home: { on: false, ip: "", at: 0, why: "" } });
  fireEvent.click(s);
  await screen.findByText(/^Mati: perangkat di rumah yang membuka alamat publik bisa ikut diblokir/);
  expect(posts).toEqual([["/api/waf/auto", { home: false }]]);
  expect(screen.queryByRole("button", { name: "Periksa sekarang" })).toBeNull();
  expect(text()).not.toContain("ditanyakan ke Cloudflare");
  posts = [];
  fireEvent.click(screen.getByRole("switch", { name: "Jangan blokir internet rumah ini" }));
  await waitFor(() => expect(posts).toEqual([["/api/waf/auto", { home: true }]]));
});

it("the address of the home is looked up when the owner asks for it, and the row shows what was found", async () => {
  gets["/api/waf"] = waf({ home: { on: true, ip: "", at: 0, why: "never" } });
  render(<WafPage sub="blokir" />);
  const b = await screen.findByRole("button", { name: "Periksa sekarang" });
  gets["/api/waf"] = waf({ home: { on: true, ip: "203.0.113.99", at: NOW, why: "" } });
  fireEvent.click(b);
  await screen.findByText(/^203\.0\.113\.99, diperiksa/);
  expect(posts).toEqual([["/api/waf/auto/look", {}]]);
  expect(text()).toContain("Selesai diperiksa. Hasilnya tampil di kartu Blokir otomatis.");
});

it("every reason for not knowing the address of the home has its own sentence, and never an address", async () => {
  const seen = new Set<string>();
  for (const [why, word] of [["vpn", /VPN lain, WARP untuk semua aplikasi, atau mode ketat/], ["offline", /Cloudflare tidak bisa ditanya/], ["never", /belum diperiksa dalam satu jam/], ["besok", /belum diperiksa dalam satu jam/]] as const) {
    gets["/api/waf"] = waf({ home: { on: true, ip: "", at: 0, why } });
    render(<WafPage sub="blokir" />);
    const s = await screen.findByRole("switch", { name: "Jangan blokir internet rumah ini" });
    const said = document.getElementById(s.getAttribute("aria-describedby")!)!.textContent!;
    expect(said).toMatch(word);
    expect(said).not.toMatch(/\d|lalu/);
    expect(text()).not.toContain("ikut dikecualikan"); // nobody is left out
    expect(text().includes("di luar proxy")).toBe(why !== "vpn"); // there it would contradict the reason
    seen.add(said);
    cleanup();
  }
  expect(seen.size).toBe(3);
});

it("only the switch of the home speaks about the home, whatever is known, in both languages", async () => {
  const homes = [{ on: true, ip: "203.0.113.99", at: NOW, why: "" }, { on: true, ip: "", at: NOW, why: "vpn" }, { on: true, ip: "", at: NOW, why: "offline" }, { on: true, ip: "", at: 0, why: "never" }, { on: false, ip: "", at: 0, why: "" }];
  for (const [lang, word, title, row] of [["id", /rumah|Mac ini/, "Blokir otomatis", "Jangan blokir internet rumah ini"], ["en", /home|this Mac/i, "Automatic blocking", "Do not block this home's internet connection"]] as const) {
    setLang(lang);
    for (const home of homes) {
      gets["/api/waf"] = waf({ home });
      render(<WafPage sub="blokir" />);
      const card = (await screen.findByRole("switch", { name: title })).closest(".card")!.cloneNode(true) as HTMLElement;
      card.querySelector("#waf-home")!.closest(".set-row")!.parentElement!.remove();
      expect(card.textContent).toContain("Tailscale");
      expect(card.textContent).not.toMatch(word);
      expect(screen.getByRole("switch", { name: row })).toBeTruthy();
      cleanup();
    }
  }
});

it("how blocking works and who is blocked now are two cards, with a line between the settings", async () => {
  gets["/api/waf"] = waf({ home: { on: true, ip: "203.0.113.99", at: NOW, why: "" } });
  render(<WafPage sub="blokir" />);
  const set = (await screen.findByRole("switch", { name: "Blokir otomatis" })).closest(".card")!;
  expect(set.querySelector("table")).toBeNull();
  expect(set.querySelectorAll(":scope > .part")).toHaveLength(2);
  const now = [...document.querySelectorAll(".card")].find((x) => x.querySelector(".card-title")?.textContent?.startsWith("Sedang diblokir otomatis ("))!;
  expect(now.querySelector("[role=switch], select")).toBeNull();
});

it("the home has no row while automatic blocking is off, or on a server that does not know it", async () => {
  const home = { on: true, ip: "203.0.113.99", at: NOW, why: "" };
  for (const auto of [{ on: false, bans: [], home }, {}]) {
    gets["/api/waf"] = waf(auto);
    render(<WafPage sub="blokir" />);
    await screen.findByRole("switch", { name: "Blokir otomatis" });
    expect(screen.queryByRole("switch", { name: "Jangan blokir internet rumah ini" })).toBeNull();
    cleanup();
  }
});

it("nobody blocked is a good state, and a server without this feature shows no card", async () => {
  gets["/api/waf"] = waf({ bans: [] });
  render(<WafPage sub="blokir" />);
  await screen.findByText("Tidak ada yang sedang diblokir");
  cleanup();
  gets["/api/waf"] = { ...waf(), auto: undefined };
  render(<WafPage sub="blokir" />);
  await button("Tambah ke daftar");
  expect(screen.queryByRole("switch", { name: "Blokir otomatis" })).toBeNull();
});

it("the time that is left has no empty minutes, and never runs below zero", () => {
  expect(timeLeft(NOW + 3590, NOW)).toBe("1 jam");
  expect(timeLeft(NOW + 30, NOW)).toBe("Kurang dari 1 menit");
  expect(timeLeft(NOW - 5, NOW)).toBe("Segera dibuka");
});

// ---------- history ----------

it("the history tells what happened and by whom, and opens the requests behind a block", async () => {
  const by = (id: string, kind: GuardEvent["kind"], o: Partial<GuardEvent> = {}): GuardEvent => ({ id, t: NOW - 900, kind, user: "rini", ...o });
  gets["/api/waf/events"] = { days: 7, more: true, events: [blocked, by("a1", "mode", { sites: ["toko"], why: "block" }), by("a2", "auto_off", { user: "" }), by("a3", "cut"), by("a4", "release", { user: "", ip: "203.0.113.99", why: "home" })] };
  render(<WafPage sub="riwayat" />);
  const row = async (s: string) => (await screen.findByText(s, { selector: "th" })).closest("tr")!.textContent;
  expect(await row("Aturan WAF diubah ke Blokir")).toContain("rini");
  expect(await row("Blokir otomatis dimatikan")).toContain("Terminal"); // nobody signed in, and not by itself
  expect(screen.getByText(/203\.0\.113\.7 diblokir 1 jam/).closest("tr")!.textContent).toContain("Otomatis");
  expect(await row("203.0.113.99 dibuka karena internet rumah ini")).toContain("Otomatis"); // the panel found out who that is
  expect(text()).toContain("Hanya 5 kejadian terbaru yang ditampilkan.");
  fireEvent.click(screen.getByRole("button", { name: /^Mode darurat/ }));
  await waitFor(() => expect(screen.queryByText("Aturan WAF diubah ke Blokir")).toBeNull());
  fireEvent.click(screen.getByRole("button", { name: /^Semua/ }));
  await press(/^Rincian ?203/);
  const d = await dialog();
  expect(d.queryByText("/rahasia-0")).toBeNull(); // the newest five first
  fireEvent.click(d.getByRole("button", { name: "Tampilkan semua (8)" }));
  expect(d.getByText("/rahasia-0")).toBeTruthy();
});

it("every kind of event has a sentence without a hole in both languages, and an unknown one shows its id", () => {
  const whys: Record<string, string[]> = { release: ["", "allow", "block", "home"], open: ["", "temp", "fixed"], mode: ["log", "block", "off"], body: ["log", "block", "off"], list: ["", "block", "allow", "remove", "add"], attack: ["", "1h", "6h", "24h", "manual", "off"], lists: ["", "on", "off", "sources"] };
  const kinds = ["block", "again", "release", "expire", "auto_on", "auto_off", "limit", "maint", "cut", "normal", "open", "close", "mode", "list", "body", "body_allow", "body_revoke", "attack", "attack_free", "lists"] as const;
  for (const lang of ["id", "en"] as const) {
    setLang(lang);
    for (const kind of kinds) for (const why of whys[kind] ?? [""]) {
      const s = eventTitle({ id: "x", t: NOW, kind, ip: "203.0.113.7", until: NOW + 86400, n: 20, why });
      expect(s, `${lang} ${kind} ${why}`).not.toMatch(/guard\.|[{}]| {2}|^\s|\s$/);
    }
  }
  setLang("id");
  expect(eventTitle({ id: "x", t: NOW, kind: "again", ip: "203.0.113.7", until: NOW + 86400 })).toBe("203.0.113.7 diblokir lagi 24 jam");
  expect(eventTitle({ id: "x", t: NOW, kind: "list", what: "RU", why: "add" })).toBe("Rusia masuk daftar blokir");
  expect(eventTitle({ id: "x", t: NOW, kind: "besok" as GuardEvent["kind"] })).toBe("besok");
  expect([signLabel("login"), signLabel(""), signLabel("aturan-baru"), signLabel("form")]).toEqual(["Login gagal", "Tidak diketahui", "aturan-baru", "Isi formulir yang mirip serangan"]);
});

// ---------- the test of a site ----------

const RULES = ["scanner", "secret", "traversal", "sqli", "xss", "code"];
const result = (mode: GuardTest["mode"], rules: string, files = "stopped"): GuardTest => ({ ok: true, mode, auto: true, checks: [...RULES.map((id) => ({ id, result: rules })), { id: "env", result: files }, { id: "git", result: "stopped" }] as GuardTest["checks"] });

it("a site that only logs can be changed to Block right in the result, and is tested again", async () => {
  answer = result("log", "logged");
  render(<WafPage sub="situs" />);
  await press(/^Uji/);
  const d = await dialog();
  await d.findByText(/tetap sampai ke aplikasi/);
  expect(d.getAllByText("Hanya dicatat").length).toBe(6);
  answer = result("block", "stopped");
  fireEvent.click(d.getByRole("button", { name: "Ubah ke Blokir" }));
  await d.findByText("Semua contoh serangan ditolak.");
  expect(posts.map((p) => p[0])).toEqual(["/api/sites/toko/waf/test", "/api/sites/toko/waf", "/api/sites/toko/waf/test"]);
  expect(posts[1][1]).toEqual({ mode: "block" });
  expect(d.queryByRole("button", { name: "Ubah ke Blokir" })).toBeNull();
});

it("a readable secret file is said before anything else, and a test that failed is never called safe", async () => {
  answer = result("log", "logged", "passed");
  render(<WafPage sub="situs" />);
  await press(/^Uji/);
  await (await dialog()).findByText(/Berkas rahasia situs ini bisa dibaca dari luar/);
  cleanup();
  answer = result("block", "stopped", "error");
  render(<WafPage sub="situs" />);
  await press(/^Uji/);
  await (await dialog()).findByText(/Sebagian tidak bisa diuji/);
  expect(text()).not.toContain("Semua contoh serangan ditolak.");
  cleanup();
  refuse = "situs ini sedang dijeda";
  render(<WafPage sub="situs" />);
  await press(/^Uji/);
  await (await dialog()).findByText("Situs ini sedang dijeda");
  expect((await button("Uji lagi")).disabled).toBe(false);
});
