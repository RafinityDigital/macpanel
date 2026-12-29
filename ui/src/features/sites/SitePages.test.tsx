// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { get } from "../../api";
import { setLang } from "../../i18n";
import { refreshAll } from "../../refresh";
import { NumberCard } from "../waf/NumberCard";
import Sites from "../../pages/Sites";
import { SitePages } from "./SitePages";

const posts: [string, unknown][] = [];
let pages = { maint: false, note: "", html: {} as Record<string, string>, public: false, max: 65536, note_max: 300 };
let found: unknown = { row: null, days: 7 };
let fail = "";
let keeps = false; // the server remembers the text, as the real one does
let settings: unknown = {};
vi.mock("../../api", async (orig) => ({
  ...(await orig<object>()),
  get: vi.fn(async (u: string) => (u.includes("/pages") ? pages : u.endsWith("/settings") ? settings : u === "/api/sites" ? { sites: [] } : u.includes("/uptime") ? new Promise(() => {}) : found)),
  post: vi.fn(async (u: string, b: unknown) => {
    if (fail) throw new Error(fail);
    posts.push([u, b]);
    if (keeps && u.endsWith("/maintenance")) pages = { ...pages, maint: (b as { on: boolean }).on, note: (b as { note: string }).note.trim() };
    return {};
  }),
}));

beforeEach(() => {
  setLang("id");
  posts.length = 0;
  fail = "";
  keeps = false;
  pages = { maint: false, note: "", html: {}, public: false, max: 65536, note_max: 300 };
});
afterEach(cleanup);
const show = () => render(<SitePages name="toko" host="toko.lab" />);

test("maintenance mode is turned on with its text, and says when nobody can see it", async () => {
  show();
  await screen.findByText(/belum dibuka ke publik/);
  fireEvent.change(screen.getByLabelText("Teks untuk pengunjung"), { target: { value: "Kembali pukul 10.00" } });
  fireEvent.click(screen.getByRole("button", { name: "Nyalakan" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/maintenance", { on: true, note: "Kembali pukul 10.00" }]]));
  await screen.findByText("Mode perawatan menyala.");
});

test("while it is on, the text can be saved without turning it off", async () => {
  pages = { ...pages, maint: true, note: "Lama", public: true };
  show();
  expect(await screen.findByText("Menyala")).toBeTruthy();
  expect(screen.queryByText(/belum dibuka ke publik/)).toBeNull();
  expect(screen.queryByRole("button", { name: "Simpan teks" })).toBeNull();
  fireEvent.change(screen.getByLabelText("Teks untuk pengunjung"), { target: { value: "Baru" } });
  fireEvent.click(screen.getByRole("button", { name: "Simpan teks" }));
  await waitFor(() => expect(posts[0]).toEqual(["/api/sites/toko/maintenance", { on: true, note: "Baru" }]));
  fireEvent.click(screen.getByRole("button", { name: "Matikan" }));
  await waitFor(() => expect(posts[1]?.[1]).toMatchObject({ on: false }));
});

test("a page of one's own is saved, viewed as a visitor, and taken back", async () => {
  pages = { ...pages, html: { "404": "<p>lama</p>" } };
  show();
  const row = (await screen.findByText("404 Tidak ada")).closest("li")!;
  expect(within(row).getByText("Buatan sendiri")).toBeTruthy();
  expect(within(row).getByRole("link", { name: /Lihat\s*404/ }).getAttribute("href")).toBe("https://toko.lab/.macpanel-page/404");
  fireEvent.click(within(row).getByRole("button", { name: /Ganti\s*404/ }));
  const box = screen.getByLabelText("HTML halaman");
  const save = screen.getByRole("button", { name: "Simpan" }) as HTMLButtonElement;
  expect((box as HTMLTextAreaElement).value).toBe("<p>lama</p>");
  expect(save.disabled).toBe(true);
  fireEvent.change(box, { target: { value: "<p>" + "é".repeat(40000) } });
  expect(screen.getByText(/maksimal 64 KB\.$/)).toBeTruthy();
  expect(save.disabled).toBe(true);
  fireEvent.change(box, { target: { value: "<p>baru</p>" } });
  fail = "isinya bukan HTML";
  fireEvent.click(save);
  await screen.findByText(/bukan HTML/i);
  fail = "";
  fireEvent.click(save);
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/pages", { code: "404", html: "<p>baru</p>" }]]));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  fireEvent.click(within(row).getByRole("button", { name: /Ganti\s*404/ }));
  fireEvent.click(screen.getByRole("button", { name: "Kembalikan bawaan" }));
  const ask = await screen.findByRole("dialog", { name: "Hapus halaman 404 buatan Anda?" }); // there is no other copy of it
  expect(posts.length).toBe(1);
  fireEvent.click(within(ask).getByRole("button", { name: "Kembalikan bawaan" }));
  await waitFor(() => expect(posts[1]?.[1]).toEqual({ code: "404", html: "" }));
});

test("a page is read from a file, and one that is too large is refused at once", async () => {
  show();
  const row = (await screen.findByText("503 Perawatan")).closest("li")!;
  fireEvent.click(within(row).getByRole("button", { name: /Ganti\s*503/ }));
  expect(screen.queryByRole("button", { name: "Kembalikan bawaan" })).toBeNull();
  const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
  const pick = (f: File) => fireEvent.change(input, { target: { files: [f] } });
  const big = new File(["x"], "a.html");
  Object.defineProperty(big, "size", { value: 70000 });
  pick(big);
  await screen.findByText(/terlalu besar/);
  const small = new File([""], "b.html");
  Object.defineProperty(small, "text", { value: async () => "<p>dari berkas</p>" });
  pick(small);
  await waitFor(() => expect((screen.getByLabelText("HTML halaman") as HTMLTextAreaElement).value).toBe("<p>dari berkas</p>"));
});

test("an address can name the tab, and one that the site does not have opens the first tab", async () => {
  settings = { kind: "static", model: null, system: false };
  const view = render(<Sites sub="toko" tab="halaman" />);
  await screen.findByText("Halaman galat");
  expect(screen.getByRole("tab", { name: "Halaman" }).getAttribute("aria-selected")).toBe("true");
  expect(screen.queryByText("Ketersediaan")).toBeNull();
  view.rerender(<Sites sub="toko" tab="antrean" />);
  await waitFor(() => expect(screen.getByRole("tab", { name: "Umum" }).getAttribute("aria-selected")).toBe("true"));
  expect(screen.getByRole("heading", { name: "Ketersediaan" })).toBeTruthy(); // part of the first tab
  view.rerender(<Sites sub="toko" tab="<script>" />);
  await waitFor(() => expect(screen.getByRole("tab", { name: "Umum" }).getAttribute("aria-selected")).toBe("true"));
});

test("a request number leads to the reason of a refusal", async () => {
  render(<NumberCard />);
  const box = screen.getByLabelText("Nomor permintaan");
  const find = screen.getByRole("button", { name: "Cari" }) as HTMLButtonElement;
  expect(find.disabled).toBe(true);
  fireEvent.change(box, { target: { value: " 7F3A91C0" } });
  fireEvent.click(find);
  await screen.findByText("Nomor 7f3a91c0 tidak ditemukan");
  found = { days: 7, row: { t: 1798440000, site: "toko", ip: "203.0.113.7", m: "GET", path: "/masuk", s: 403, cc: "ID", agent: "Chrome · Linux", rule: "ip" } };
  fireEvent.click(find);
  await screen.findByText(/Ditolak WAF: IP yang diblokir\./);
  expect(screen.getByRole("link", { name: "Buka daftar blokir" }).getAttribute("href")).toBe("#/waf/blokir");
  expect(screen.queryByText(/tidak ditemukan/)).toBeNull();
  found = { days: 7, row: { t: 1798440000, site: "toko", ip: "203.0.113.7", m: "GET", path: "/.env", s: 403, cc: "", agent: "curl", rule: "secret" } };
  fireEvent.click(find);
  expect((await screen.findByRole("link", { name: "Atur WAF per situs" })).getAttribute("href")).toBe("#/waf/situs");
});

test("the result stays readable when the server gives the new text back, and the text is not asked to be saved again", async () => {
  keeps = true;
  show();
  const box = () => screen.getByLabelText("Teks untuk pengunjung") as HTMLTextAreaElement;
  await screen.findByText("Mati");
  fireEvent.change(box(), { target: { value: " Kembali pukul 10.00 " } });
  fireEvent.click(screen.getByRole("button", { name: "Nyalakan" }));
  await screen.findByText("Menyala");
  expect(screen.getByText("Mode perawatan menyala.")).toBeTruthy();
  expect(box().value).toBe("Kembali pukul 10.00");
  expect(screen.queryByRole("button", { name: "Simpan teks" })).toBeNull();
});

test("a reload does not replace a text that is still being written", async () => {
  show();
  fireEvent.change(await screen.findByLabelText("Teks untuk pengunjung"), { target: { value: "Sedang ditulis" } });
  pages = { ...pages, note: "Dari perangkat lain" };
  await act(async () => { await refreshAll(); });
  expect((screen.getByLabelText("Teks untuk pengunjung") as HTMLTextAreaElement).value).toBe("Sedang ditulis");
});

test("HTML that is not saved yet is not thrown away by one press on Escape", async () => {
  show();
  const row = (await screen.findByText("404 Tidak ada")).closest("li")!;
  const open = () => fireEvent.click(within(row).getByRole("button", { name: /Ganti\s*404/ }));
  open();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog")).toBeNull(); // nothing typed: closes at once
  open();
  fireEvent.change(screen.getByLabelText("HTML halaman"), { target: { value: "<p>panjang</p>" } });
  fireEvent.keyDown(document, { key: "Escape" });
  await screen.findByText("Perubahan belum disimpan");
  fireEvent.click(screen.getByRole("button", { name: "Tetap di sini" }));
  expect((screen.getByLabelText("HTML halaman") as HTMLTextAreaElement).value).toBe("<p>panjang</p>");
  fireEvent.click(screen.getByRole("button", { name: "Batal" }));
  fireEvent.click(screen.getByRole("button", { name: "Buang perubahan" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

test("another tab asks first while the text for visitors is not saved", async () => {
  settings = { kind: "static", model: null, system: false };
  render(<Sites sub="toko" tab="halaman" />);
  fireEvent.change(await screen.findByLabelText("Teks untuk pengunjung"), { target: { value: "Belum disimpan" } });
  fireEvent.click(screen.getByRole("tab", { name: "SSL" }));
  await screen.findByRole("dialog", { name: "Perubahan belum disimpan" });
});

test("a number is found when it is pasted with the words around it, and an unknown browser is not a question mark", async () => {
  found = { days: 7, row: { t: 1798440000, site: "toko", ip: "203.0.113.7", m: "GET", path: "/", s: 403, cc: "", agent: "? · Linux", rule: "ip" } };
  render(<NumberCard />);
  const box = screen.getByLabelText("Nomor permintaan") as HTMLInputElement;
  expect(box.maxLength === -1 || box.maxLength > 40).toBe(true);
  fireEvent.change(box, { target: { value: "Nomor permintaan: 7F3A91C0" } });
  fireEvent.click(screen.getByRole("button", { name: "Cari" }));
  await screen.findByText("tidak dikenal · Linux");
  expect(vi.mocked(get).mock.lastCall?.[0]).toBe("/api/waf/request?id=7f3a91c0");
});

test("a refusal that is not from the WAF says so and leads to the log of the site", async () => {
  found = { days: 7, row: { t: 1798440000, site: "toko", ip: "203.0.113.7", m: "GET", path: "/", s: 502, cc: "", agent: "curl", rule: "" } };
  render(<NumberCard />);
  fireEvent.change(screen.getByLabelText("Nomor permintaan"), { target: { value: "7f3a91c0" } });
  fireEvent.click(screen.getByRole("button", { name: "Cari" }));
  await screen.findByText(/Bukan ditolak WAF/);
  expect(screen.getByRole("link", { name: "Buka log situs" }).getAttribute("href")).toBe("#/website/toko/log");
});
