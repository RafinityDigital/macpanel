// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const NOW = 1798600000;
let state: Attack | Error;
let posts: [string, unknown][];
let refuse: string; // what the server says when it refuses
vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async () => { if (state instanceof Error) throw state; return structuredClone(state); },
  post: async (u: string, b: unknown) => { posts.push([u, b]); if (refuse) throw new Error(refuse); return {}; },
}));
vi.mock("../../jobs", async (orig) => ({ ...(await orig<typeof import("../../jobs")>()), serverNow: () => NOW }));

import { setLang } from "../../i18n";
import attackEn from "../../i18n/locales/parts/attack.en";
import attackId from "../../i18n/locales/parts/attack.id";
import { AttackCard } from "./AttackCard";
import { freeProblem, heldText, type Attack } from "./attack";

const off: Attack = { site: "toko", public: true, on: false, since: 0, until: 0, page: false, free: [], asked: 0, passed: 0, held: 0, down: 0, why: "" };
const on: Attack = { ...off, on: true, page: true, since: NOW - 600, until: NOW + 3000, asked: 1300, passed: 1284, held: 12350, free: ["/api"] };
beforeEach(() => { setLang("id"); state = off; posts = []; refuse = ""; location.hash = ""; });
afterEach(() => { cleanup(); setLang("id"); });
const show = (open = true) => render(<AttackCard name="toko" open={open} />);
const text = () => document.body.textContent ?? "";
const press = async (name: string | RegExp) => fireEvent.click(await screen.findByRole("button", { name }));
const dialog = async () => within(await screen.findByRole("dialog"));
const rows = () => Object.fromEntries(screen.getAllByRole("term").map((x) => [x.textContent, x.nextElementSibling!.textContent]));

it("switching it on says first what visitors get, and one hour is chosen", async () => {
  show();
  await press("Nyalakan");
  const d = await dialog();
  expect(posts).toEqual([]);
  expect(d.getAllByRole("radio").map((x) => x.closest("label")!.textContent)).toEqual(["1 jam", "6 jam", "24 jam", "Sampai saya matikan"]);
  expect(d.getByRole<HTMLInputElement>("radio", { name: "1 jam" }).checked).toBe(true);
  for (const s of [/halaman pemeriksa sebentar/, /JavaScript tidak bisa masuk/, /API dan webhook ikut tertahan\. Masukkan/, /Mesin pencari tidak bisa/]) expect(d.getByText(s)).toBeTruthy();
  expect(text()).not.toContain("diingatkan");
  state = on;
  fireEvent.click(d.getByRole("button", { name: "Nyalakan" }));
  await screen.findByText("Sedang diserang menyala.");
  expect(posts).toEqual([["/api/sites/toko/attack", { on: true, for: "1h" }]]);
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("without an end it says that there is a reminder, and addresses that are left out are named", async () => {
  state = { ...off, free: ["/api", "/webhook"] };
  show();
  await press("Nyalakan");
  const d = await dialog();
  expect(d.getByText("API dan webhook ikut tertahan, kecuali di /api, /webhook.")).toBeTruthy();
  fireEvent.click(d.getByRole("radio", { name: "Sampai saya matikan" }));
  expect(d.getByText(/diingatkan bila masih menyala sesudah 24 jam/)).toBeTruthy();
  fireEvent.click(d.getByRole("button", { name: "Nyalakan" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/attack", { on: true, for: "manual" }]]));
});

it("while it is on, the card says until when and what it did, and one press ends it", async () => {
  state = on;
  show();
  await screen.findByText("Menyala");
  const r = rows();
  expect(r.Berakhir).toMatch(/^50 menit lagi \(.+\), mati sendiri$/);
  expect([r["Lolos pemeriksaan"], r.Ditahan]).toEqual(["1.284 kali", "Sekitar 12.350 permintaan"]);
  expect(screen.queryByRole("button", { name: "Nyalakan" })).toBeNull();
  state = off;
  await press("Matikan");
  await screen.findByText(/^Sedang diserang mati\./);
  expect(posts).toEqual([["/api/sites/toko/attack", { on: false }]]);
  expect(screen.getByRole("button", { name: "Nyalakan" })).toBeTruthy();
});

it("more time starts again from now, and without an end a limit can be set", async () => {
  state = on;
  show();
  await press("Perpanjang");
  let d = await dialog();
  expect(d.getByText("Waktunya dihitung ulang dari sekarang.")).toBeTruthy();
  expect(d.queryByText("Selama menyala")).toBeNull(); // visitors notice nothing new
  fireEvent.click(d.getByRole("radio", { name: "6 jam" }));
  fireEvent.click(d.getByRole("button", { name: "Simpan" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/attack", { on: true, for: "6h" }]]));
  cleanup();
  state = { ...on, until: 0 };
  show();
  await press("Batasi waktunya");
  d = await dialog();
  expect(rows().Berakhir).toBe("Sampai Anda matikan");
});

it("without the check page it says what still works, and does not make up how many passed", async () => {
  state = { ...on, down: NOW - 60, why: "stuck", passed: null, asked: null };
  show();
  const alert = (await screen.findByText(/hanya pembatas kecepatan yang bekerja/)).closest(".alert")!;
  expect(alert.textContent).toContain("mode darurat");
  expect(text()).not.toContain("melihat halaman pemeriksa sebentar"); // that would contradict it
  expect(alert.querySelector("a")!.getAttribute("href")).toBe("#/waf");
  expect(rows()["Lolos pemeriksaan"]).toBe("Tidak terbaca sekarang");
  cleanup();
  state = { ...on, down: NOW - 60, why: "missing" };
  show();
  expect((await screen.findByText(/Perbarui MacPanel/)).closest(".alert")!.querySelector("a")!.getAttribute("href")).toBe("#/pembaruan");
  cleanup();
  state = { ...off, down: NOW - 60, why: "stuck" }; // of another site
  show();
  await screen.findByText("Mati");
  expect(document.querySelector(".alert")).toBeNull();
});

it("a site with signed links of its own is told that visitors see no check page", async () => {
  state = { ...on, page: false, passed: 0, asked: 0, held: 0 };
  show();
  const alert = (await screen.findByText(/hanya pembatas kecepatan yang bekerja/)).closest(".alert")!;
  expect(alert.textContent).toContain("ubah Isi formulir ke Blokir");
  expect(text()).not.toContain("melihat halaman pemeriksa sebentar");
  expect(Object.keys(rows())).toEqual(["Berakhir"]); // nobody is held, so there is nothing to count
});

it("a site that is not on the internet has the card only while addresses are saved", async () => {
  state = { ...off, public: false };
  const view = show(false);
  await waitFor(() => expect(view.container.textContent).toBe(""));
  cleanup();
  state = { ...off, public: false, free: ["/api"] };
  show(false);
  await screen.findByText(/belum terbuka ke internet/);
  expect(screen.queryByRole("button", { name: "Nyalakan" })).toBeNull();
  expect(screen.queryByText("Mati")).toBeNull();
  expect(screen.getByRole("button", { name: /^Hapus ?\/api$/ })).toBeTruthy();
});

it("addresses are left out one by one, also before it is on", async () => {
  show();
  await press("Tambah alamat");
  let d = await dialog();
  const box = d.getByLabelText<HTMLInputElement>("Alamat di situs ini");
  const add = d.getByRole<HTMLButtonElement>("button", { name: "Tambah" });
  expect(add.disabled).toBe(true);
  for (const [bad, why] of [["api", /Tulis mulai dari \//], ["/a b", /Tulis mulai dari \//], ["/", /mencakup seluruh situs/]] as const) {
    fireEvent.change(box, { target: { value: bad } });
    fireEvent.blur(box);
    expect(d.getByText(why)).toBeTruthy();
    expect(add.disabled).toBe(true);
  }
  refuse = "alamat ini ditolak";
  fireEvent.change(box, { target: { value: " /api " } });
  fireEvent.click(add);
  await d.findByText(/lamat ini ditolak/);
  expect(box.value).toBe(" /api "); // nothing has to be typed again
  refuse = "";
  state = { ...off, free: ["/api"] };
  fireEvent.click(d.getByRole("button", { name: "Tambah" }));
  await screen.findByText("/api dikecualikan.");
  expect(posts.at(-1)).toEqual(["/api/sites/toko/attack/free", { pages: ["/api"] }]);
  expect(screen.queryByRole("dialog")).toBeNull();
  await press("Tambah alamat");
  d = await dialog();
  fireEvent.change(d.getByLabelText("Alamat di situs ini"), { target: { value: "/webhook" } });
  fireEvent.click(d.getByRole("button", { name: "Tambah" }));
  await waitFor(() => expect(posts.at(-1)).toEqual(["/api/sites/toko/attack/free", { pages: ["/api", "/webhook"] }]));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  state = off;
  await press(/^Hapus ?\/api$/);
  await screen.findByText("/api tidak dikecualikan lagi.");
  expect(posts.at(-1)).toEqual(["/api/sites/toko/attack/free", { pages: [] }]);
});

it("a refusal is said on the card, and the state stays the one of the server", async () => {
  refuse = "situs ini belum terbuka ke internet";
  show();
  await press("Nyalakan");
  fireEvent.click((await dialog()).getByRole("button", { name: "Nyalakan" }));
  await screen.findByText(/itus ini belum terbuka ke internet/);
  expect(screen.getByText("Mati")).toBeTruthy();
});

it("a state that cannot be read is no state", async () => {
  state = new Error("gagal membaca mode Sedang diserang");
  show();
  await screen.findByRole("button", { name: "Coba lagi" });
  expect(screen.queryByRole("button", { name: "Nyalakan" })).toBeNull();
  expect(screen.queryByText("Mati")).toBeNull();
});

it("what an address may look like, and how many there can be", () => {
  expect(["/api", "/webhook/bayar", "/wp-json/wc/v3", "/é"].map((x) => freeProblem(x, []))).toEqual([null, null, null, null]);
  expect(["api", "/a,b", "/a?b", "/a#b", "/a*", "/a$b", `/${"a".repeat(200)}`].map((x) => freeProblem(x, []))).toEqual(Array(7).fill("attack.free.bad"));
  expect([freeProblem("/", []), freeProblem("/api", ["/api"]), freeProblem("/b", Array(50).fill("/a"))]).toEqual(["attack.free.all", "attack.free.twice", "attack.free.full"]);
});

it("counts are about right and never zero, in both languages", () => {
  expect([heldText(0), heldText(50)]).toEqual(["Kurang dari 50 permintaan", "Sekitar 50 permintaan"]);
  setLang("en");
  expect([heldText(0), heldText(12350)]).toEqual(["Fewer than 50 requests", "About 12,350 requests"]);
});

it("no word of the inside reaches the screen", () => {
  for (const s of [...Object.values(attackId), ...Object.values(attackEn)]) expect(s).not.toMatch(/challenge|proof.of.work|\bgate|\bfeed|siege|nginx|cookie|\u2014/i);
});
