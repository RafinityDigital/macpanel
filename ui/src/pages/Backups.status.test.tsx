// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../i18n";

const DAY = 86400;
const now = () => Math.floor(Date.now() / 1000);
const EXT = "/Volumes/Arsip";
const row = (name: string, days: number, o: object = {}) => ({ name, at: now() - days * DAY, size: 5e8, files: ["developer.tar.gz", "SHA256SUMS"], loc: EXT, available: true, ...o });
let backups: ReturnType<typeof row>[];
let cfg = { time: "03:00", keep: 7, days: 0, extra_days: 0, enabled: true, every_days: 1 };
let reads = 0;
let offsite = true;
let active = EXT;
let down = false;
const posts: [string, unknown][] = [];
vi.mock("../api", () => ({
  get: async (u: string) => {
    if (u === "/api/backups") { reads++; if (down) throw new Error("putus"); return { backups, active, offsite }; }
    if (u === "/api/backups/locations") return { active, locations: [] };
    if (u === "/api/backups/config") return cfg;
    if (u === "/api/backups/secrets") return { key: "", ok: false, installed: true };
    if (u === "/api/backups/extras") return { db: { count: 0, kb: 0, oldest: 0 }, restore: { count: 0, kb: 0, oldest: 0 }, retired: { kb: 0, note: "" } };
    if (u.startsWith("/api/backups/prune-preview")) return { keep: 1, days: 0, kept: 1, remove: [{ name: "x", reason: "salinan yang terputus", kb: 10 }] };
    return {};
  },
  post: async (u: string, b: unknown) => { posts.push([u, b]); return {}; },
  errText: (e: unknown) => String(e),
  getRole: () => "admin",
  fmtTime: (n: number) => `t${n}`,
}));

import Backups from "./Backups";

const card = () => screen.getByRole("heading", { name: /^Backup terakhir|^Latest backup/ }).closest("section") as HTMLElement;
/** Kartunya sudah ada sejak memuat; isinya (`dl`) baru muncul setelah daftar terbaca. */
const status = async () => { await waitFor(() => expect(card().querySelector("dl")).not.toBeNull()); return card(); };

describe("kartu Backup terakhir", () => {
  beforeEach(() => { setLang("id"); reads = 0; offsite = true; active = EXT; down = false; cfg = { ...cfg, enabled: true, every_days: 1 }; });
  afterEach(() => { cleanup(); setLang("id"); });

  it("daftar gagal dibaca: kartunya tetap ada dan mengatakannya, bukan hilang; Coba lagi memulihkannya", async () => {
    backups = [row("a", 1)];
    down = true;
    render(<Backups />);
    await waitFor(() => expect(card().textContent).toContain("Gagal memuat"));
    down = false;
    fireEvent.click(within(card()).getByRole("button", { name: "Coba lagi" }));
    expect((await status()).textContent).toContain("Arsip");
  });

  it("satu-satunya backup ada di disk yang sama dengan datanya: tidak pernah hijau", async () => {
    backups = [row("a", 0.5, { loc: "internal" })];
    offsite = false;
    render(<Backups />);
    const c = await status();
    expect(within(c).getByText("Satu disk dengan datanya").className).toContain("chip-warn");
    expect(c.textContent).toContain("disk yang sama dengan datanya");
    expect(c.querySelector(".chip-ok")).toBeNull();
    cleanup();
    offsite = true; // ada salinan terbaru di disk lain
    render(<Backups />);
    expect(within(await status()).getByText("Bisa dibaca")).toBeTruthy();
  });

  it(".env dan kata sandi yang tidak ikut dikatakan, dengan tautan ke caranya; isi ditulis dengan kata, bukan nama berkas", async () => {
    backups = [row("a", 1, { files: ["developer.tar.gz", "postgres-all.sql.gz", "SHA256SUMS"] })];
    render(<Backups />);
    const c = await status();
    expect(c.textContent).toContain("Tidak ikut, karena kunci enkripsinya belum diatur");
    expect(within(c).getByRole("link", { name: "Cara mengaturnya" }).getAttribute("href")).toBe("#/backup/rahasia");
    expect(screen.getByText("PostgreSQL, semua situs")).toBeTruthy();
    cleanup();
    backups = [row("a", 1, { files: ["developer.tar.gz", "secrets.tar.gz.age", "SHA256SUMS"] })];
    render(<Backups />);
    expect((await status()).textContent).toContain("Ikut, dalam arsip terenkripsi");
  });

  it("the same backup on two disks: each copy can be picked, and the server is told which disk", async () => {
    const [NEW, TWIN, OLD] = ["20260109-020000", "20260105-020000", "20260101-020000"];
    backups = [row(NEW, 1), row(NEW, 1, { loc: "internal" }), row(TWIN, 5), row(TWIN, 5, { loc: "internal" }), row(OLD, 9, { loc: "internal" })];
    render(<Backups />);
    await status();
    const boxes = (name: string) => screen.getAllByRole("checkbox", { name: new RegExp(name) }) as HTMLInputElement[];
    expect(boxes(NEW).map((b) => b.disabled)).toEqual([true, false]); // one copy of the newest stays: the one at the active location
    expect(boxes(TWIN).map((b) => b.disabled)).toEqual([false, false]);
    expect(boxes(TWIN).map((b) => b.getAttribute("aria-label"))).toEqual([`Pilih backup ${TWIN} (Arsip)`, `Pilih backup ${TWIN} (Disk internal)`]);
    fireEvent.click(boxes(TWIN)[1]);
    fireEvent.click(boxes(OLD)[0]);
    expect(boxes(TWIN).map((b) => b.checked)).toEqual([false, true]);
    fireEvent.click(screen.getByRole("button", { name: "Hapus 2 terpilih" }));
    const d = screen.getByRole("dialog");
    expect(within(d).getAllByRole("listitem").map((l) => l.textContent)).toEqual([`t${backups[3].at} (Disk internal)`, `t${backups[4].at} (Disk internal)`]);
    const word = within(d).getByRole("textbox") as HTMLInputElement;
    fireEvent.change(word, { target: { value: word.placeholder } });
    fireEvent.click(within(d).getByRole("button", { name: "Hapus 2 backup" }));
    await waitFor(() => expect(posts).toEqual([["/api/backups/delete", { names: [TWIN, OLD], locs: ["internal", "internal"] }]]));
  });

  it("backup sebagian tidak disebut aman: yang tidak ikut disebut, dengan jalan memperbaikinya; backup lengkap tidak diberi keterangan", async () => {
    backups = [row("a", 0.5, { skipped: ["mariadb", "pgsql"] })];
    render(<Backups />);
    const c = await status();
    expect(within(c).getByText("Sebagian").className).toContain("chip-warn");
    expect(c.querySelector(".chip-ok")).toBeNull();
    expect(c.textContent).toContain("MariaDB, PostgreSQL. Tidak bisa disalin saat backup dibuat");
    expect(within(c).getByRole("link", { name: "Buka Aplikasi" }).getAttribute("href")).toBe("#/aplikasi");
    cleanup();
    backups = [row("a", 0.5, { skipped: [] })];
    render(<Backups />);
    expect((await status()).textContent).not.toMatch(/yang tidak ikut|Sebagian|Tidak bisa disalin/);
  });

  it("menjawab kapan, di disk mana, dan jadwalnya", async () => {
    backups = [row("a", 0.5)];
    render(<Backups />);
    const c = await status();
    await waitFor(() => expect(c.textContent).toContain("Tiap hari pukul 03:00"));
    expect(c.textContent).toContain("Arsip");
    expect(c.textContent).toContain("12 jam lalu");
    expect(c.textContent).toContain("Bisa dibaca");
  });

  it("disk dicabut: dikatakan, menyebut backup yang masih bisa dibaca, dan Periksa lagi benar-benar membaca ulang", async () => {
    backups = [row("a", 1, { available: false }), row("b", 5, { loc: "internal" })];
    render(<Backups />);
    const c = await status();
    expect(c.textContent).toContain("Disk tidak terpasang");
    expect(c.textContent).toContain(`t${backups[1].at}, di disk internal`);
    const before = reads;
    fireEvent.click(screen.getByRole("button", { name: "Periksa lagi" }));
    await waitFor(() => expect(reads).toBeGreaterThan(before));
  });

  it("salinan yang terputus tidak dihitung sebagai backup terakhir dan ditandai di daftar", async () => {
    backups = [row("putus", 0.1, { files: ["developer.tar.gz"] }), row("utuh", 9)];
    render(<Backups />);
    const c = await status();
    await waitFor(() => expect(c.textContent).toContain("Terlambat"));
    expect(c.textContent).toContain("9 hari lalu");
    expect(screen.getByText("Terputus").className).toContain("chip-warn");
    // yang dilindungi dari penghapusan adalah backup utuh terbaru, bukan sisa salinan yang terputus
    expect(screen.getByRole("checkbox", { name: /utuh \(terbaru, tidak bisa dihapus\)/ })).toHaveProperty("disabled", true);
    expect(screen.getByRole("checkbox", { name: "Pilih backup putus" })).toHaveProperty("disabled", false);
  });

  it("belum ada backup utuh, jadwal mati, dan jadwal tiap beberapa hari ditulis apa adanya", async () => {
    backups = [];
    cfg = { ...cfg, enabled: false };
    render(<Backups />);
    const c = await status();
    expect(c.textContent).toContain("Belum ada backup yang utuh");
    await waitFor(() => expect(c.textContent).toContain("Backup otomatis mati"));
    cleanup();
    backups = [row("a", 5)];
    cfg = { ...cfg, enabled: true, every_days: 7 };
    render(<Backups />);
    const d = await status();
    await waitFor(() => expect(d.textContent).toContain("Tiap 7 hari pukul 03:00"));
    expect(d.textContent).not.toContain("Terlambat");
    expect(document.body.textContent).not.toMatch(/Berjalan otomatis tiap hari/);
  });

  it("pembersihan menyebut disk yang dibersihkan, dan pratinjaunya gugur saat lokasi aktif berganti", async () => {
    backups = [row("a", 1, { available: false }), row("b", 2, { loc: "internal" })];
    render(<Backups />);
    await status();
    await screen.findByText(/^Hapus backup di Arsip yang melebihi jumlah simpanan/);
    fireEvent.click(await screen.findByRole("button", { name: "Lihat yang akan dihapus" }));
    fireEvent.click(await screen.findByRole("button", { name: "Hapus 1 backup" }));
    const d = screen.getByRole("dialog");
    expect(d.textContent).toContain("dihapus permanen dari Arsip");
    fireEvent.click(within(d).getByRole("button", { name: "Batal" }));
    active = "internal"; // lokasi diganti: server akan menghitung ulang di disk internal, bukan daftar yang sedang tampil
    fireEvent.click(screen.getByRole("button", { name: "Periksa lagi" }));
    await waitFor(() => expect(document.body.textContent).toContain("Hapus backup di disk internal yang"));
    expect(screen.queryByRole("button", { name: "Hapus 1 backup" })).toBeNull();
  });

  it("alasan 'salinan yang terputus' diterjemahkan di pratinjau pembersihan", async () => {
    setLang("en");
    backups = [row("a", 1)];
    render(<Backups />);
    await status();
    fireEvent.click(await screen.findByRole("button", { name: /Preview/ }));
    expect(await screen.findByText("interrupted copy, cannot be restored")).toBeTruthy();
  });
});
