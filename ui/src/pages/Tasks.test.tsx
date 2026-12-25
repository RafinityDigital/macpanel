// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../i18n";

type Row = { name: string; status: string; pid: string; exit: string; schedule: string; cmd: string };
let rows: Record<string, Row[]>;
const posts: string[] = [];
vi.mock("../api", () => ({
  get: async (u: string) => {
    if (u.startsWith("/api/tasks/")) return { tasks: rows[u.split("/")[3]] };
    if (u === "/api/php") return { php: [{ version: "8.2", installed: true }, { version: "8.4", installed: true }, { version: "8.5", installed: false }] };
    if (u === "/api/php/default") return { brew_linked: "8.4" };
    return { projects: [] };
  },
  post: async (u: string) => { posts.push(u); return {}; },
  errText: (e: unknown) => String(e),
  fmtTime: String,
}));

import Tasks from "./Tasks";

const W = { name: "toko-queue", status: "terjadwal", pid: "-", exit: "1", schedule: "KeepAlive", cmd: "/opt/homebrew/bin/php artisan queue:work" };
const J = { name: "bersih", status: "terjadwal", pid: "-", exit: "1", schedule: "0 3 * * *", cmd: "[shell] bersih.sh" };
const rowOf = async (name: string) => (await screen.findByRole("rowheader", { name: new RegExp(`^${name}`) })).closest("tr") as HTMLElement;

describe("halaman Worker dan cron", () => {
  beforeEach(() => { setLang("id"); posts.length = 0; rows = { worker: [W, { ...W, name: "toko-sync", status: "jalan", pid: "9", exit: "-" }], job: [J, { ...J, name: "laporan", exit: "0" }, { ...J, name: "baru", exit: "-", schedule: "every 5m" }] }; });
  afterEach(() => { cleanup(); setLang("id"); });

  it("worker yang mati tidak disebut Terjadwal: tertulis Berhenti, dengan kode keluar dan ke mana mencari sebabnya", async () => {
    render(<Tasks />);
    const r = await rowOf("toko-queue");
    expect(r.textContent).not.toContain("Terjadwal");
    expect(within(r).getByText("Berhenti").className).toContain("chip-bad");
    expect(r.textContent).toContain("Gagal (kode 1)");
    expect(r.textContent).toMatch(/Dinyalakan lagi otomatis.*Log/);
    expect(within(await rowOf("toko-sync")).getByText("Berjalan")).toBeTruthy();
  });

  it("cron: menunggu jadwal itu wajar, hasil jalan terakhir ditulis dengan kata, dan yang gagal bisa disaring", async () => {
    render(<Tasks sub="job" />);
    const r = await rowOf("bersih");
    expect(within(r).getByText("Terjadwal")).toBeTruthy();
    expect(within(r).getByText("Gagal (kode 1)").className).toContain("chip-bad");
    expect((await rowOf("laporan")).textContent).toContain("Berhasil");
    const neu = await rowOf("baru");
    expect(neu.textContent).toContain("Belum ada");
    expect(neu.textContent).not.toContain("every 5m");
    fireEvent.click(screen.getByRole("button", { name: /Jalan terakhir gagal/ }));
    await waitFor(() => expect(screen.getAllByRole("rowheader")).toHaveLength(1));
  });

  it("tugas yang tidak dimuat macOS: akibat dan jalan keluarnya disebut, untuk worker maupun cron", async () => {
    rows = { worker: [{ ...W, status: "tidak dimuat", exit: "-" }], job: [{ ...J, status: "tidak dimuat", exit: "-" }] };
    for (const [sub, name] of [["worker", "toko-queue"], ["job", "bersih"]] as const) {
      render(<Tasks sub={sub} />);
      const r = await rowOf(name);
      expect(within(r).getByText("Tidak dimuat").className).toContain("chip-bad");
      expect(r.textContent).toMatch(/tidak berjalan.*login lagi/);
      cleanup();
    }
  });

  it("pindah tab lewat alamat atau tombol Kembali: pesan tentang worker tidak ikut ke tab cron", async () => {
    const { rerender } = render(<Tasks sub="worker" />);
    fireEvent.click(await screen.findByRole("button", { name: /^Mulai ulang toko-queue/ }));
    expect(await screen.findByText(/^toko-queue dimulai ulang/)).toBeTruthy();
    rerender(<Tasks sub="job" />);
    await rowOf("bersih");
    expect(screen.queryByText(/^toko-queue dimulai ulang/)).toBeNull();
  });

  it("cron dijalankan sekarang, worker dimulai ulang: satu rute, dua kata yang sesuai artinya", async () => {
    render(<Tasks sub="job" />);
    fireEvent.click(await screen.findByRole("button", { name: "Jalankan bersih sekarang" }));
    await waitFor(() => expect(posts).toEqual(["/api/tasks/job/bersih/restart"]));
    expect(await screen.findByText(/bersih dijalankan di luar jadwal/)).toBeTruthy();
    cleanup();
    render(<Tasks />);
    expect(await screen.findByRole("button", { name: "Mulai ulang toko-queue" })).toBeTruthy();
  });

  it("form: semua versi PHP yang terpasang bisa dipilih, termasuk 8.2 yang diterima server; tanpa pilihan, versi yang benar-benar dipakai disebut", async () => {
    render(<Tasks sub="job" />);
    fireEvent.click(screen.getAllByRole("button", { name: /Tambah cron job/ })[0]);
    const dlg = await screen.findByRole("dialog");
    await waitFor(() => expect(within(dlg).getByRole("option", { name: "8.2" })).toBeTruthy());
    expect(within(dlg).queryByRole("option", { name: "8.5" })).toBeNull();
    expect(within(dlg).getByRole("option", { name: "Otomatis (di luar folder situs: 8.4)" })).toBeTruthy();
  });

  it("form: Buat tidak pernah mati tanpa sebab; kolom yang belum diisi ditunjuk browser, dan tidak ada yang terkirim", async () => {
    render(<Tasks sub="job" />);
    fireEvent.click(screen.getAllByRole("button", { name: /Tambah cron job/ })[0]);
    const dlg = await screen.findByRole("dialog");
    const go = within(dlg).getByRole("button", { name: "Buat" }) as HTMLButtonElement;
    expect(go.disabled).toBe(false);
    expect([...dlg.querySelectorAll(":invalid")].filter((e) => e.matches("input,textarea")).length).toBeGreaterThanOrEqual(3);
    fireEvent.click(go);
    expect(posts).toEqual([]);
  });

  it("form jadwal: padanan crontab untuk yang terbiasa crontab, dan penjelasan bahwa tiap N menit bukan jam dinding", async () => {
    render(<Tasks sub="job" />);
    fireEvent.click(screen.getAllByRole("button", { name: /Tambah cron job/ })[0]);
    const dlg = await screen.findByRole("dialog");
    expect(dlg.textContent).toContain("bukan menurut jam dinding");
    fireEvent.change(within(dlg).getByLabelText("Pola"), { target: { value: "daily" } });
    expect(dlg.textContent).toContain("Setiap hari pukul 03:00");
    expect(dlg.textContent).toContain("Sama dengan crontab: 0 3 * * *");
    fireEvent.change(within(dlg).getByLabelText("Pola"), { target: { value: "custom" } });
    fireEvent.change(within(dlg).getByLabelText("Ekspresi cron"), { target: { value: "*/5 * * * * cd /srv/www && php artisan schedule:run" } });
    expect(dlg.textContent).toContain("satu baris crontab utuh");
  });
});
