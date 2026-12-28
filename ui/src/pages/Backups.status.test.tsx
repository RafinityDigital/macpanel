// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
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
    if (u === "/api/backups/folders") return { folders: [], max: 20 };
    if (u === "/api/restore/drill") return { every: 7, last: null, running: false };
    if (u === "/api/repos") return { at: 1, repos: [], roots: [] };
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

import { openTab, renderBackups } from "./backups.testkit";

const card = () => screen.getByRole("heading", { name: /^Backup terakhir|^Latest backup/ }).closest("section") as HTMLElement;
/** The card is there from loading on; its content (`dl`) only appears once the list has been read. */
const status = async () => { await waitFor(() => expect(card().querySelector("dl")).not.toBeNull()); return card(); };

describe("Latest backup card", () => {
  beforeEach(() => { setLang("id"); reads = 0; offsite = true; active = EXT; down = false; cfg = { ...cfg, enabled: true, every_days: 1 }; });
  afterEach(() => { cleanup(); setLang("id"); });

  it("the list cannot be read: the card stays and says so instead of disappearing; Try again restores it", async () => {
    backups = [row("a", 1)];
    down = true;
    renderBackups();
    await waitFor(() => expect(card().textContent).toContain("Gagal memuat"));
    down = false;
    fireEvent.click(within(card()).getByRole("button", { name: "Coba lagi" }));
    expect((await status()).textContent).toContain("Arsip");
  });

  it("the only backup is on the same disk as the data: never green", async () => {
    backups = [row("a", 0.5, { loc: "internal" })];
    offsite = false;
    renderBackups();
    const c = await status();
    expect(within(c).getByText("Satu disk dengan datanya").className).toContain("chip-warn");
    expect(c.textContent).toContain("disk yang sama dengan datanya");
    expect(c.querySelector(".chip-ok")).toBeNull();
    cleanup();
    offsite = true; // there is a recent copy on another disk
    renderBackups();
    expect(within(await status()).getByText("Bisa dibaca")).toBeTruthy();
  });

  it(".env and passwords that are left out are mentioned, with a link to the instructions; the contents are described in words, not file names", async () => {
    backups = [row("a", 1, { files: ["developer.tar.gz", "postgres-all.sql.gz", "SHA256SUMS"] })];
    renderBackups();
    const c = await status();
    expect(c.textContent).toContain("Tidak ikut, karena kunci enkripsinya belum diatur");
    expect(within(c).getByRole("link", { name: "Cara mengaturnya" }).getAttribute("href")).toBe("#/backup/rahasia");
    expect(screen.getByText("PostgreSQL, semua situs")).toBeTruthy();
    cleanup();
    backups = [row("a", 1, { files: ["developer.tar.gz", "secrets.tar.gz.age", "SHA256SUMS"] })];
    renderBackups();
    expect((await status()).textContent).toContain("Ikut, dalam arsip terenkripsi");
  });

  it("the same backup on two disks: each copy can be picked, and the server is told which disk", async () => {
    const [NEW, TWIN, OLD] = ["20260109-020000", "20260105-020000", "20260101-020000"];
    backups = [row(NEW, 1), row(NEW, 1, { loc: "internal" }), row(TWIN, 5), row(TWIN, 5, { loc: "internal" }), row(OLD, 9, { loc: "internal" })];
    renderBackups();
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

  it("a partial backup is not called safe: what was left out is named, with a way to fix it; a complete backup gets no note", async () => {
    backups = [row("a", 0.5, { skipped: ["mariadb", "pgsql"] })];
    renderBackups();
    const c = await status();
    expect(within(c).getByText("Sebagian").className).toContain("chip-warn");
    expect(c.querySelector(".chip-ok")).toBeNull();
    expect(c.textContent).toContain("MariaDB, PostgreSQL. Tidak bisa disalin saat backup dibuat");
    expect(within(c).getByRole("link", { name: "Buka Aplikasi" }).getAttribute("href")).toBe("#/aplikasi");
    expect(within(c).queryByRole("link", { name: "Buka Docker" })).toBeNull();
    cleanup();
    backups = [row("a", 0.5, { skipped: ["docker:toko"] })];
    renderBackups();
    const app = await status();
    expect(app.textContent).toContain("toko (Docker). Tidak bisa disalin saat backup dibuat");
    expect(app.textContent).not.toContain("docker:");
    expect(within(app).getByRole("link", { name: "Buka Docker" }).getAttribute("href")).toBe("#/docker");
    expect(within(app).queryByRole("link", { name: "Buka Aplikasi" })).toBeNull();
    cleanup();
    backups = [row("a", 0.5, { skipped: [] })];
    renderBackups();
    expect((await status()).textContent).not.toMatch(/yang tidak ikut|Sebagian|Tidak bisa disalin/);
  });

  it("answers when, on which disk, and on what schedule", async () => {
    backups = [row("a", 0.5)];
    renderBackups();
    const c = await status();
    await waitFor(() => expect(c.textContent).toContain("Tiap hari pukul 03:00"));
    expect(c.textContent).toContain("Arsip");
    expect(c.textContent).toContain("12 jam lalu");
    expect(c.textContent).toContain("Bisa dibaca");
  });

  it("disk unplugged: says so, names the backup that can still be read, and Check again really reads again", async () => {
    backups = [row("a", 1, { available: false }), row("b", 5, { loc: "internal" })];
    renderBackups();
    const c = await status();
    expect(c.textContent).toContain("Disk tidak terpasang");
    expect(c.textContent).toContain(`t${backups[1].at}, di disk internal`);
    const before = reads;
    fireEvent.click(screen.getByRole("button", { name: "Periksa lagi" }));
    await waitFor(() => expect(reads).toBeGreaterThan(before));
  });

  it("an interrupted copy does not count as the latest backup and is marked in the list", async () => {
    backups = [row("putus", 0.1, { files: ["developer.tar.gz"] }), row("utuh", 9)];
    renderBackups();
    const c = await status();
    await waitFor(() => expect(c.textContent).toContain("Terlambat"));
    expect(c.textContent).toContain("9 hari lalu");
    expect(screen.getByText("Terputus").className).toContain("chip-warn");
    // what is protected from deletion is the latest intact backup, not the remains of an interrupted copy
    expect(screen.getByRole("checkbox", { name: /utuh \(terbaru, tidak bisa dihapus\)/ })).toHaveProperty("disabled", true);
    expect(screen.getByRole("checkbox", { name: "Pilih backup putus" })).toHaveProperty("disabled", false);
  });

  it("no intact backup yet, schedule off, and a schedule every few days are written as they are", async () => {
    backups = [];
    cfg = { ...cfg, enabled: false };
    renderBackups();
    const c = await status();
    expect(c.textContent).toContain("Belum ada backup yang utuh");
    await waitFor(() => expect(c.textContent).toContain("Backup otomatis mati"));
    cleanup();
    backups = [row("a", 5)];
    cfg = { ...cfg, enabled: true, every_days: 7 };
    renderBackups();
    const d = await status();
    await waitFor(() => expect(d.textContent).toContain("Tiap 7 hari pukul 03:00"));
    expect(d.textContent).not.toContain("Terlambat");
    expect(document.body.textContent).not.toMatch(/Berjalan otomatis tiap hari/);
  });

  it("the cleanup names the disk being cleaned, and its preview is dropped when the active location changes", async () => {
    backups = [row("a", 1, { available: false }), row("b", 2, { loc: "internal" })];
    renderBackups();
    await status();
    await openTab("bersihkan");
    await screen.findByText(/^Hapus backup di Arsip yang melebihi jumlah simpanan/);
    fireEvent.click(await screen.findByRole("button", { name: "Lihat yang akan dihapus" }));
    fireEvent.click(await screen.findByRole("button", { name: "Hapus 1 backup" }));
    const d = screen.getByRole("dialog");
    expect(d.textContent).toContain("dihapus permanen dari Arsip");
    fireEvent.click(within(d).getByRole("button", { name: "Batal" }));
    active = "internal"; // location changed: the server will recalculate on the internal disk, not use the list on the screen
    const { refreshAll } = await import("../refresh");
    await act(async () => { await refreshAll(); });
    await waitFor(() => expect(document.body.textContent).toContain("Hapus backup di disk internal yang"));
    expect(screen.queryByRole("button", { name: "Hapus 1 backup" })).toBeNull();
  });

  it("the reason 'interrupted copy' is translated in the cleanup preview", async () => {
    setLang("en");
    backups = [row("a", 1)];
    renderBackups();
    await status();
    await openTab("bersihkan");
    fireEvent.click(await screen.findByRole("button", { name: /Preview/ }));
    expect(await screen.findByText("interrupted copy, cannot be restored")).toBeTruthy();
  });
});
