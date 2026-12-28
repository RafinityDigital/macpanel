// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { setLang } from "../../i18n";
import { NumberCard } from "../waf/NumberCard";
import Sites from "../../pages/Sites";
import { SitePages } from "./SitePages";

const posts: [string, unknown][] = [];
let pages = { maint: false, note: "", html: {} as Record<string, string>, public: false, max: 65536, note_max: 300 };
let found: unknown = { row: null, days: 7 };
let fail = "";
let settings: unknown = {};
vi.mock("../../api", async (orig) => ({
  ...(await orig<object>()),
  get: vi.fn(async (u: string) => (u.includes("/pages") ? pages : u.endsWith("/settings") ? settings : u === "/api/sites" ? { sites: [] } : found)),
  post: vi.fn(async (u: string, b: unknown) => {
    if (fail) throw new Error(fail);
    posts.push([u, b]);
    return {};
  }),
}));

beforeEach(() => {
  setLang("id");
  posts.length = 0;
  fail = "";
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
  view.rerender(<Sites sub="toko" tab="antrean" />);
  await waitFor(() => expect(screen.getByRole("tab", { name: "Umum" }).getAttribute("aria-selected")).toBe("true"));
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
