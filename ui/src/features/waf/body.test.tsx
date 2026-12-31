// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

let one: BodySite;
let all: BodyAll;
let fail: string; // why the server refuses
let posts: [string, unknown][];
vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => structuredClone(u === "/api/waf/body" ? all : one),
  post: async (u: string, b: unknown) => {
    posts.push([u, b]);
    if (fail) throw new Error(fail);
    return {};
  },
}));

import { setLang } from "../../i18n";
import { BodyCard } from "./BodyCard";
import { BodySites } from "./BodySites";
import { SignList } from "./SignList";
import { BODY } from "./body.mock";
import { allowedGroups, checkedFor, kindLabel, kindOf, ready, summary, whereText, type BodyAll, type BodyFound, type BodyRow, type BodySite } from "./body";

const DAY = 86400;
const found = (o: Partial<BodyFound> = {}): BodyFound => ({ page: "/tulisan/*/simpan", allow: "/tulisan/*", field: "isi", kind: "xss", rules: [941100, 941160], n: 34, last: 1798700000, result: "would", usual: false, ...o });
const site = (o: Partial<BodySite["site"]> = {}, rest: Partial<BodySite> = {}): BodySite => ({ ...BODY, ...rest, site: { ...BODY.site, public: true, logged: 9 * DAY, ...o } });
const row = (o: Partial<BodyRow> = {}): BodyRow => ({ site: "toko", mode: "log", chosen: false, public: true, profile: "common", logged: 9 * DAY, would: 0, blocked: 0, ...o });
const every = (sites: BodyRow[], o: Partial<BodyAll> = {}): BodyAll => ({ running: true, why: "", limit: 131072, rules: "", more: false, since: 1798700000, sites, read: true, counts: { checked: 12044, blocked: 11, would: 3, skipped: { big: 14, fields: 0, busy: 2, encoded: 0 }, dropped: 1 }, ...o });

beforeEach(() => { setLang("id"); one = site(); all = every([row()]); posts = []; fail = ""; });
afterEach(() => { cleanup(); setLang("id"); location.hash = ""; });
const text = () => document.body.textContent ?? "";
const show = async (d: BodySite) => {
  one = d;
  render(<BodyCard name="toko" open />);
  return screen.findByRole<HTMLSelectElement>("combobox", { name: "Isi formulir toko" });
};
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const dialog = async () => within(await screen.findByRole("dialog"));

// ---------- one site ----------

it("a site that is not open says when the check begins, and shows nothing else", async () => {
  const pick = await show(site({ public: false }, { running: false, why: "unused" }));
  expect(pick.value).toBe("log");
  expect(text()).toContain("Begitu situs ini dibuka ke internet, yang mirip serangan mulai dicatat sendiri.");
  expect(text()).not.toMatch(/Siap memakai Blokir|Yang ditemukan|tidak berjalan/);
});

it("off: one sentence, and what was allowed before is not listed", async () => {
  await show(site({ mode: "off", allow: [{ rule: 0, page: "/hook", field: "" }] }, { running: false, why: "unused" }));
  expect(text()).toContain("Mati: yang dikirim pengunjung lewat formulir tidak diperiksa.");
  expect(text()).not.toMatch(/Siap memakai Blokir|Yang ditemukan|\/hook/);
});

it("ready for Block: no, wait, or yes", () => {
  const say = (o: Partial<BodySite>, logged = 9 * DAY) => ready({ ...BODY, ...o, site: { ...BODY.site, logged } });
  expect(say({ found: [found(), found({ field: "judul" }), found({ result: "low" })] })).toEqual({ state: "no", text: "2 jenis kiriman di bawah akan ditolak. Izinkan dulu yang memang dari situs Anda." });
  expect(say({ found: [found({ usual: true })] }).state).toBe("no"); // ordinary or not, Block refuses it
  expect(say({ found: [found({ result: "low" })] }).state).toBe("yes");
  expect(say({}, 5 * 3600)).toMatchObject({ state: "wait", text: expect.stringContaining("Baru diperiksa 5 jam") });
  expect(say({}, 60).text).toContain("kurang dari 1 jam");
  expect(say({ more: true }).state).toBe("wait");
  expect(say({}).text).toContain("Sudah diperiksa 9 hari");
  expect(say({ found: null }).state).toBe("unread");
});

it("what was found is one row per page, field and kind, in everyday words, and never says what was sent", async () => {
  await show(site({}, { found: [found({ usual: true }), found({ page: "/kontak", field: "", kind: "baru", rules: [1], n: 1, result: "low" })], skipped: { big: 14, fields: 0, busy: 0, encoded: 0 } }));
  const cells = (name: string) => [...screen.getByText(name).closest("tr")!.children].map((c) => c.textContent);
  expect(cells("Mirip skrip untuk halaman web")).toEqual(["Mirip skrip untuk halaman web/tulisan/*/simpanKemungkinan isi biasa", "isi", "Akan ditolak", "34", expect.any(String), expect.stringMatching(/^Izinkan/)]);
  expect(cells("Tanda serangan lain").slice(1, 4)).toEqual(["Seluruh kiriman", "Tetap diterima", "1"]);
  expect(text()).toContain("Tidak dihitung untuk blokir otomatis, tetapi tetap ditolak dalam mode Blokir sampai Anda mengizinkannya.");
  expect(text()).toContain("Isi yang dikirim pengunjung tidak pernah dicatat");
  expect(screen.getByText("Lebih dari 128 KB").closest("div")!.textContent).toBe("Lebih dari 128 KB14");
  expect(text()).not.toContain("Terlalu banyak kolom"); // a reason that did not occur
  expect(document.querySelector(".alert")).toBeNull(); // that something was not checked is no failure
});

it("Allow says exactly what is no longer checked, and sends one entry for each rule", async () => {
  await show(site({}, { found: [found()] }));
  press(/^Izinkan/);
  let d = await dialog();
  expect(d.getByRole<HTMLInputElement>("radio", { name: /Temuan ini saja/ }).checked).toBe(true);
  expect(document.querySelector("[role=dialog]")!.textContent).toContain('"Mirip skrip untuk halaman web" pada kolom isi, di semua halaman yang diawali /tulisan/. Kolom, temuan, dan halaman lain tetap diperiksa.');
  expect(document.querySelector("[role=dialog]")!.textContent).toContain("Nomor aturan: 941100, 941160");
  expect(posts).toEqual([]);
  fireEvent.click(d.getByRole("button", { name: "Izinkan" }));
  await screen.findByText("Diizinkan. Kiriman seperti itu tidak ditandai lagi.");
  expect(posts).toEqual([941100, 941160].map((rule) => ["/api/sites/toko/waf/body/allow", { rule, page: "/tulisan/*", field: "isi" }]));
  posts = [];
  press(/^Izinkan/);
  d = await dialog();
  fireEvent.click(d.getByRole("radio", { name: /Semua isi halaman ini/ }));
  fireEvent.click(d.getByRole("button", { name: "Izinkan" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/waf/body/allow", { rule: 0, page: "/tulisan/*", field: "" }]]));
});

it("one press allows a field in every row, and says what the star is", async () => {
  await show(site({}, { found: [found({ page: "/impor", allow: "/impor", field: "json.baris.*.catatan", rules: [941100] })] }));
  expect(text()).toContain("Tanda * berarti nomor");
  press(/^Izinkan/);
  fireEvent.click((await dialog()).getByRole("button", { name: "Izinkan" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/waf/body/allow", { rule: 941100, page: "/impor", field: "json.baris.*.catatan" }]]));
  cleanup();
  await show(site({}, { found: [found({ page: "/kontak", allow: "/kontak" })] }));
  expect(text()).not.toContain("Tanda *");
});

it("a field without a usable name is allowed on the whole page, the whole site only for one finding, and an odd page not at all", async () => {
  await show(site({}, { found: [found({ page: "/*", allow: "/*", field: "?" })] }));
  press(/^Izinkan/);
  let d = await dialog();
  expect(d.getAllByRole("radio").length).toBe(1);
  expect(document.querySelector("[role=dialog]")!.textContent).toContain("di semua halaman situs ini, pada kolom mana pun");
  fireEvent.click(d.getByRole("button", { name: "Izinkan" }));
  await waitFor(() => expect(posts[0]).toEqual(["/api/sites/toko/waf/body/allow", { rule: 941100, page: "/*", field: "" }]));
  cleanup();
  await show(site({}, { found: [found({ page: "/a b", allow: "" })] }));
  expect(screen.queryByRole("button", { name: /^Izinkan/ })).toBeNull();
});

it("a refusal is shown, also when only a part was done", async () => {
  await show(site({}, { found: [found()] }));
  fail = "nginx menolak pengaturannya";
  press(/^Izinkan/);
  fireEvent.click((await dialog()).getByRole("button", { name: "Izinkan" }));
  await screen.findByText("nginx menolak pengaturannya");
  expect(posts.length).toBe(1);
});

it("before Block it shows what would be refused; back to Log needs no question; Off says what stops", async () => {
  const many = Array.from({ length: 7 }, (_, i) => found({ page: `/h${i}`, n: i + 1 }));
  const pick = await show(site({}, { found: [...many, found({ page: "/lemah", result: "low" })] }));
  fireEvent.change(pick, { target: { value: "block" } });
  let d = await dialog();
  expect(d.getAllByRole("listitem").map((x) => x.textContent)).toEqual([...many.slice(0, 5).map((x, i) => `Mirip skrip untuk halaman web: kolom isi, di ${x.page} (${i + 1} kali)`), "dan 2 lainnya"]);
  expect(posts).toEqual([]);
  fireEvent.click(d.getByRole("button", { name: "Ubah ke Blokir" }));
  await screen.findByText("Yang mirip serangan sekarang ditolak.");
  expect(posts).toEqual([["/api/sites/toko/waf/body", { mode: "block" }]]);
  cleanup();
  posts = [];
  const now = await show(site({ mode: "block", chosen: true }));
  expect(text()).not.toContain("Siap memakai Blokir?");
  fireEvent.change(now, { target: { value: "log" } });
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/waf/body", { mode: "log" }]]));
  await waitFor(() => expect(now.disabled).toBe(false));
  fireEvent.change(now, { target: { value: "off" } });
  d = await dialog();
  expect(document.querySelector("[role=dialog]")!.textContent).toContain("Yang sudah Anda izinkan tetap disimpan.");
  fireEvent.click(d.getByRole("button", { name: "Batal" }));
  expect(posts.length).toBe(1);
});

it("without findings the question before Block says for how long it was checked, or that nothing is known", async () => {
  const ask = async (d: BodySite) => {
    cleanup();
    fireEvent.change(await show(d), { target: { value: "block" } });
    return (await screen.findByRole("dialog")).textContent!;
  };
  expect(await ask(site())).toContain("Sudah diperiksa 9 hari, dan tidak ada kiriman yang akan ditolak.");
  expect(await ask(site())).not.toContain("Itu belum lama");
  expect(await ask(site({ logged: 3 * DAY }))).toContain("Itu belum lama");
  expect(await ask(site({}, { found: null }))).toContain("tidak diketahui apa yang akan ditolak");
});

it("the program is down: a site in Block is told that it stays open and is not checked; an older program leads to Updates", async () => {
  await show(site({ mode: "block" }, { running: false, why: "stuck" }));
  expect(document.querySelector(".alert")!.textContent).toMatch(/tidak berjalan.*tetap terbuka.*tanpa diperiksa/);
  cleanup();
  await show(site({}, { running: false, why: "missing" }));
  expect(document.querySelector(".alert")!.textContent).toContain("Perbarui MacPanel");
  expect(screen.getByRole("link", { name: "Pembaruan" }).getAttribute("href")).toBe("#/pembaruan");
  expect(text()).not.toMatch(/Siap memakai Blokir|Yang ditemukan/); // it never looked at anything
});

it("what was allowed with one press is one row, and is taken back with one press", async () => {
  await show(site({ allow: [{ rule: 941100, page: "/admin", field: "isi" }, { rule: 0, page: "/hook/*", field: "" }, { rule: 941160, page: "/admin", field: "isi" }, { rule: 942100, page: "/admin", field: "isi" }] }));
  const list = screen.getAllByRole("button", { name: /^Periksa lagi/ });
  expect(list.map((b) => b.closest("li")!.textContent)).toEqual(["Mirip skrip untuk halaman web/admin · isiPeriksa lagi /admin isi", "Tidak diperiksa sama sekali/hook/*Periksa lagi /hook/* ", "Mirip perintah database/admin · isiPeriksa lagi /admin isi"]);
  fireEvent.click(list[0]);
  await screen.findByText("Diperiksa lagi.");
  expect(posts).toEqual([941100, 941160].map((rule) => ["/api/sites/toko/waf/body/revoke", { rule, page: "/admin", field: "isi" }]));
});

// ---------- all sites ----------

it("WAF: every open site with what matters now, and the way to its setting", async () => {
  all = every([row({ would: 2 }), row({ site: "blog", mode: "block", blocked: 1 }), row({ site: "baru", logged: 3600 }), row({ site: "lama", mode: "off" }), row({ site: "tutup", public: false })]);
  render(<BodySites />);
  const link = await screen.findByRole("link", { name: /^Kelola ?toko/ });
  expect(link.getAttribute("href")).toBe("#/website/toko/publik/formulir");
  expect([...document.querySelectorAll("li")].map((x) => x.querySelector(".muted")!.textContent)).toEqual([
    "2 jenis kiriman akan ditolak bila diubah ke Blokir", "1 jenis kiriman pernah ditolak", "Belum ada yang akan ditolak, baru diperiksa 1 jam", "Tidak diperiksa"]);
  expect(text()).toContain("12.044 diperiksa, 11 ditolak, 17 diteruskan tanpa diperiksa.");
  cleanup();
  all = every([row({ public: false })], { running: false, why: "unused" });
  render(<BodySites />);
  await screen.findByText("Tidak ada situs yang terbuka ke internet");
  cleanup();
  all = every([row(), row({ site: "blog", mode: "block" })], { running: false, why: "stopped" });
  render(<BodySites />);
  await waitFor(() => expect(document.querySelector(".alert")!.textContent).toMatch(/memakai Blokir tetap terbuka/));
  expect(summary(row({ would: 3 }), false)).toBe("Temuannya tidak bisa dibaca sekarang");
});

// ---------- words ----------

it("a blocked address: the page, the field and the kind, not what was sent", () => {
  render(<SignList signs={[{ t: 2, site: "toko", what: "form", path: "/masuk", status: 403, field: "email", kind: "sqli" }, { t: 1, site: "toko", what: "form", path: "/xmlrpc.php", status: 0, field: "", kind: "protocol" }]} />);
  const rows = [...document.querySelectorAll("li")].map((x) => x.textContent!);
  expect(rows[0]).toMatch(/^Mirip perintah database\/masuk, kolom emailtoko, dijawab 403, /);
  expect(rows[1]).toMatch(/^Bentuk kirimannya tidak lazim\/xmlrpc\.php, seluruh kirimantoko, hanya dicatat, /);
});

it("every kind and rule has a name in both languages", () => {
  for (const lang of ["id", "en"] as const) {
    setLang(lang);
    for (const k of ["sqli", "xss", "rce", "lfi", "rfi", "php", "java", "scanner", "session", "upload", "protocol", "other", "baru", "constructor"]) expect(kindLabel(k)).not.toMatch(/body\.|^$/);
    for (const d of [0, 3600, 2 * DAY]) expect(checkedFor(d)).not.toMatch(/\{|fmt\./);
    for (const p of ["/*", "/a/*", "/a"]) expect(whereText(p)).not.toMatch(/\{|body\./);
  }
  expect([941100, 942100, 930120, 920420, 5].map(kindOf)).toEqual(["xss", "sqli", "lfi", "protocol", "other"]);
  expect(allowedGroups([])).toEqual([]);
});
