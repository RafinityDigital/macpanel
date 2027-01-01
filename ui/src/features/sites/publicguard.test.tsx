// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const NOW = 1798600000;
let state: Record<string, unknown>;
let items: { id: string; level: string; detail?: string }[] | null; // null = the check fails
let users: string[];
let posts: [string, unknown][];
vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    if (u.endsWith("/auth")) return { users: [...users] };
    if (u.endsWith("/waf/body")) return BODY;
    if (u.endsWith("/attack")) return { public: !!state.tunnel, on: false, free: [] };
    if (u.endsWith("/isolate")) return { state: "none", why: "static", allow: [] };
    if (!u.endsWith("/check")) return structuredClone(state);
    if (!items) throw new Error("gagal memeriksa situs");
    return { items: structuredClone(items) };
  },
  post: async (u: string, b: unknown) => { posts.push([u, b]); return {}; },
}));
vi.mock("../../jobs", async (orig) => ({ ...(await orig<typeof import("../../jobs")>()), serverNow: () => NOW }));

import { setLang } from "../../i18n";
import { BODY } from "../waf/body.mock";
import { PublicAccess } from "./Public";

const info = { installed: true, ttl_default: 120, ttl_min: 5, ttl_max: 1440, tunnel: null, active_total: 0, auth: { on: false, users: 0, site: false }, urgent: { level: "", at: 0 } };
const tunnel = { site: "toko", active: true, url: "https://a-b.trycloudflare.com", expires: NOW + 7200, seconds_left: 7200, forever: false, adjustable: true, kind: "temp", reach: true, wait_since: 0 };
beforeEach(() => { setLang("id"); state = info; items = []; users = []; posts = []; });
afterEach(cleanup);
const text = () => document.body.textContent ?? "";
const titles = () => [...document.querySelectorAll(".card-title")].map((x) => x.textContent);
const card = (title: string) => [...document.querySelectorAll<HTMLElement>(".card")].find((x) => x.querySelector(".card-title")?.textContent === title)!;
const show = (tabs?: string[]) => render(<PublicAccess name="toko" tabs={tabs} />);
const flip = async () => fireEvent.click(await screen.findByRole("switch", { name: "Minta kata sandi di alamat publik" }));

// ---------- the page ----------

it("checking, opening and settings are cards of their own, with a line between the settings, and a switch answers in its own card", async () => {
  state = { ...info, https: true, auth: { on: false, users: 1, site: false } };
  show();
  await screen.findByText("Tidak ada yang perlu diperbaiki");
  expect(titles()).toEqual(["Pemeriksaan sebelum dibuka", "Akses publik", "Isi formulir", "Pengaturan alamat publik"]);
  const set = card("Pengaturan alamat publik");
  expect([...set.querySelectorAll(":scope > .part h3")].map((x) => x.textContent)).toEqual(["Selalu pakai https", "Minta kata sandi di alamat publik"]);
  expect(card("Akses publik").querySelector("[role=switch]")).toBeNull();
  await flip();
  await waitFor(() => expect(set.textContent).toContain("Alamat publik sekarang meminta kata sandi."));
  expect(card("Akses publik").textContent).not.toContain("sekarang meminta kata sandi");
  cleanup();
  state = { ...state, tunnel: { ...tunnel, reach: false } };
  show();
  await screen.findByText("Menunggu Cloudflare");
  await screen.findByRole("button", { name: "Nyalakan" });
  expect(titles()).toEqual(["Akses publik", "Sedang diserang", "Isi formulir", "Pengaturan alamat publik"]);
});

// ---------- before it is opened ----------

it("what was found is advice: the site can be opened whatever the check says, also when it failed", async () => {
  for (const found of [[{ id: "debug", level: "bad", detail: "APP_DEBUG" }], null]) {
    posts = [];
    items = found;
    show();
    await screen.findByText(found ? "Mode debug menyala" : /memeriksa situs/);
    fireEvent.click(screen.getByRole("checkbox"));
    const go = screen.getByRole<HTMLButtonElement>("button", { name: "Buka ke publik" });
    expect(go.disabled).toBe(false);
    fireEvent.click(go);
    await waitFor(() => expect(posts.map((p) => p[0])).toEqual(["/api/sites/toko/public/on"]));
    cleanup();
  }
});

it("the worst comes first with its way out, and what is fine takes one line", async () => {
  items = [{ id: "waf", level: "warn", detail: "log" }, { id: "auto", level: "ok", detail: "" }, { id: "unreadable", level: "bad", detail: "env, git" }, { id: "hot", level: "ok", detail: "" }, { id: "aturan-baru", level: "warn", detail: "x" }];
  show(["publik", "config"]);
  await screen.findByText("Berkas rahasia bisa dibaca");
  expect([...card("Pemeriksaan sebelum dibuka").querySelectorAll("li b")].map((x) => x.textContent)).toEqual(["Berkas rahasia bisa dibaca", "WAF hanya mencatat serangan", "aturan-baru"]);
  expect(text()).toContain(".env, .git");
  expect(screen.getByRole("link", { name: "Buka config nginx" }).getAttribute("href")).toBe("#/website/toko/config");
  expect(text()).toContain("Sudah baik: blokir otomatis, hasil build.");
});

it("the WAF and automatic blocking are put right on the spot, then checked again", async () => {
  items = [{ id: "waf", level: "warn", detail: "off" }, { id: "auto", level: "warn", detail: "" }];
  show();
  await screen.findByText("WAF situs ini mati");
  items = [{ id: "waf", level: "ok" }, { id: "auto", level: "warn" }];
  fireEvent.click(screen.getByRole("button", { name: "Ubah ke Blokir" }));
  await waitFor(() => expect(screen.queryByText("WAF situs ini mati")).toBeNull());
  items = [{ id: "waf", level: "ok" }, { id: "auto", level: "ok" }];
  fireEvent.click(screen.getByRole("button", { name: "Nyalakan" }));
  await screen.findByText("Tidak ada yang perlu diperbaiki");
  expect(posts).toEqual([["/api/sites/toko/waf", { mode: "block" }], ["/api/waf/auto", { on: true }]]);
});

it("no way out leads to a tab that this site does not have, and an old Laravel copy leads to Deploy instead of .env", async () => {
  items = [{ id: "debug", level: "bad", detail: "APP_DEBUG" }];
  show(["publik"]);
  await screen.findByText("Mode debug menyala");
  expect(screen.queryByRole("link", { name: "Buka .env" })).toBeNull();
  cleanup();
  items = [{ id: "debug", level: "bad", detail: "bootstrap/cache/config.php" }];
  show(["publik", "env", "deploy"]);
  expect((await screen.findByRole("link", { name: "Buka Deploy" })).getAttribute("href")).toBe("#/website/toko/deploy");
  expect(screen.queryByRole("link", { name: "Buka .env" })).toBeNull();
});

// ---------- the password of the public address ----------

it("without a user the switch first asks for one, and turns on only once it is saved", async () => {
  show();
  await flip();
  expect(posts).toEqual([]);
  await screen.findByText(/Tambahkan satu pengguna dulu/);
  fireEvent.change(screen.getByLabelText("Nama pengguna"), { target: { value: "klien" } });
  fireEvent.change(screen.getByLabelText("Kata sandi"), { target: { value: "kata-sandi-uji" } });
  fireEvent.click(screen.getByRole("button", { name: "Tambah atau ganti" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/auth/users", { user: "klien", password: "kata-sandi-uji" }], ["/api/sites/toko/public/auth", { on: true }]]));
});

it("with a user it turns on at once; turning it off asks only while the site is open", async () => {
  state = { ...info, auth: { on: false, users: 1, site: false } };
  show();
  await flip();
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/public/auth", { on: true }]]));
  cleanup();
  for (const open of [false, true]) {
    posts = [];
    state = { ...info, tunnel: open ? tunnel : null, auth: { on: true, users: 1, site: false } };
    show();
    await flip();
    if (open) {
      const d = within(await screen.findByRole("dialog"));
      expect(posts).toEqual([]);
      fireEvent.click(d.getByRole("button", { name: "Buka tanpa kata sandi" }));
    }
    await waitFor(() => expect(posts).toEqual([["/api/sites/toko/public/auth", { on: false }]]));
    cleanup();
  }
});

it("a site with its own password has no second switch, and visitors are not said to come in freely", async () => {
  state = { ...info, tunnel, auth: { on: false, users: 1, site: true } };
  show();
  await screen.findByText(/sudah meminta kata sandi di semua alamat/);
  expect(screen.queryByRole("switch", { name: "Minta kata sandi di alamat publik" })).toBeNull();
  expect(text()).toContain("Pengunjung dari internet diminta nama dan kata sandi dulu.");
  expect(text()).not.toContain("oleh siapa pun yang tahu alamatnya");
});

it("https cannot be turned off while the public address asks for a password, whatever was chosen before", async () => {
  state = { ...info, https: false, auth: { on: true, users: 1, site: false } };
  show();
  const https = await screen.findByRole<HTMLButtonElement>("switch", { name: "Selalu pakai https" });
  expect([https.getAttribute("aria-checked"), https.disabled]).toEqual(["true", true]);
  expect(text()).toContain("tidak pernah dikirim lewat http://");
});

// ---------- the address ----------

it("an address that Cloudflare has not announced is not called open, is no link, and can be copied", async () => {
  state = { ...info, tunnel: { ...tunnel, reach: false, wait_since: NOW - 250 } };
  show();
  await screen.findByText("Menunggu Cloudflare");
  expect(text()).toContain("sudah 4 menit");
  expect(text()).toContain("Baru berjalan sesudah alamatnya terbuka");
  expect(text()).not.toContain("sedang terjangkau dari internet");
  expect(text()).not.toMatch(/2 jam/); // the time does not run yet, so there is nothing to change either
  expect(screen.queryByRole("link", { name: tunnel.url })).toBeNull();
  expect(screen.getByRole("button", { name: "Salin alamat" })).toBeTruthy();
  cleanup();
  state = { ...info, tunnel: { ...tunnel, reach: false, wait_since: NOW - 1100 } };
  show();
  await screen.findByText(/lebih lama dari biasanya/);
});

it("an address that could not be checked is shown as before, with a word about the wait", async () => {
  state = { ...info, tunnel: { ...tunnel, reach: null } };
  show();
  await screen.findByText(/Panel tidak bisa memeriksa/);
  expect(screen.getByRole("link", { name: tunnel.url })).toBeTruthy();
});

it("while everything is cut off nothing can be opened here and no address is called open", async () => {
  for (const t of [null, { ...tunnel, kind: "fixed", url: "https://toko.contoh.com", active: false }]) {
    state = { ...info, tunnel: t, urgent: { level: "cut", at: NOW } };
    show();
    await screen.findByText("Semua alamat publik sedang diputus");
    expect(screen.queryByRole("button", { name: /^(Buka ke publik|Matikan sekarang)$/ })).toBeNull();
    expect(text()).not.toContain("toko.contoh.com");
    expect(screen.getByRole("link", { name: "Buka WAF" }).getAttribute("href")).toBe("#/waf");
    cleanup();
  }
  state = { ...info, tunnel, urgent: { level: "maint", at: NOW } };
  show();
  await screen.findByText(/pengunjung hanya melihat halaman perawatan/);
  expect(text()).not.toContain("sedang terjangkau dari internet");
});
