// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

type State = "ok" | "served" | "running" | "procs" | "nolock" | "recent";
type Row = { id: string; project: string; kind: "node" | "php"; bytes: number; idle_days: number; state: State };
const row = (i: number, state: State = "ok", bytes = 1000 * (50 - i)): Row => ({ id: `pg:${String(i).padStart(12, "0")}`, project: `~/work/proj-${i}`, kind: i % 2 ? "php" : "node", bytes, idle_days: 60 + i, state });
const scanOf = (rows: Row[], over: object = {}) => ({
  at: Math.floor(Date.now() / 1000) - 120,
  rows,
  total: rows.reduce((a, r) => a + r.bytes, 0),
  ok_total: rows.filter((r) => r.state === "ok").reduce((a, r) => a + r.bytes, 0),
  dirs: 100,
  unreadable: [],
  complete: true,
  truncated: false,
  procs_ok: true,
  nginx_ok: true,
  days: 30,
  ...over,
});
let reply: unknown;
const posts: { u: string; b: unknown }[] = [];
let postErr: Error | null = null;
let jobDone: ((j: { output: string; status?: string }) => void) | null = null as ((j: { output: string; status?: string }) => void) | null;
vi.mock("../../api", () => ({
  get: async () => {
    if (reply instanceof Error) throw reply;
    return { purge: reply };
  },
  post: async (u: string, b: unknown) => {
    posts.push({ u, b });
    if (postErr) throw postErr;
    return { job: 5 };
  },
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => String(n),
}));
vi.mock("../../jobs", () => ({ trackJob: (_id: number, _l: string, cb: (j: { output: string; status?: string }) => void) => { jobDone = cb; } }));

import { PURGE_PAGE, PurgeSection } from "./PurgeSection";

const names = () => [...document.querySelectorAll(".crow .clean-name")].map((e) => e.textContent);
const boxes = () => [...document.querySelectorAll<HTMLInputElement>(".crow input[type=checkbox]")];
const primary = () => document.querySelector(".card > header .btn-primary, .btn-primary") as HTMLButtonElement;
const btn = (re: RegExp) => screen.getAllByRole("button").find((b) => re.test(b.textContent ?? "")) as HTMLButtonElement;
const ui = (en: string, id: string) => new RegExp(`${en}|${id}`);

describe("PurgeSection", () => {
  beforeEach(() => { reply = null; posts.length = 0; postErr = null; jobDone = null; });
  afterEach(cleanup);

  it("belum pernah dicari: ajakan, tanpa daftar dan tanpa bar hapus", async () => {
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(screen.getByText(ui("has been run yet", "belum pernah dijalankan"))).toBeTruthy());
    expect(document.querySelector(".crow")).toBeNull();
    expect(document.querySelector(".sticky-bar")).toBeNull();
    expect(primary().textContent).toMatch(ui("Find folders", "Cari folder"));
  });

  it("baris tidak layak tampil dengan alasan tertulis, tanpa bisa dipilih lewat jalur apa pun", async () => {
    reply = scanOf([row(0, "ok"), row(1, "served"), row(2, "running"), row(3, "procs"), row(4, "nolock"), row(5, "recent")]);
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(6));
    const b = boxes();
    expect(b.map((x) => x.disabled)).toEqual([false, true, true, true, true, true]);
    for (const w of ["Can be removed|Bisa dihapus", "served by nginx|dilayani nginx", "In use by a process|dipakai sebuah proses", "could not check running processes|tidak bisa memeriksa proses", "No lockfile|Tidak ada lockfile", "within the last 30 days|Belum 30 hari tanpa perubahan"]) {
      expect(document.querySelector(".fold")!.textContent).toMatch(new RegExp(w));
    }
    for (const x of b.slice(1)) fireEvent.click(x);
    fireEvent.click(btn(ui("Select all removable", "Pilih semua yang bisa dihapus")));
    expect(boxes().map((x) => x.checked)).toEqual([true, false, false, false, false, false]);
    expect(document.querySelector(".sticky-bar")!.textContent).toMatch(/1/);
  });

  it("tanpa baris layak tidak ada bar hapus sama sekali", async () => {
    reply = scanOf([row(0, "served"), row(1, "recent")]);
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    expect(document.querySelector(".sticky-bar")).toBeNull();
  });

  it("memilih, ringkasan, konfirmasi ketik kata, POST hanya berisi id layak, lalu muat ulang", async () => {
    reply = scanOf([row(0), row(1, "served"), row(2)]);
    const done = vi.fn();
    const { rerender } = render(<PurgeSection onDone={done} />);
    await waitFor(() => expect(names().length).toBe(3));
    fireEvent.click(btn(ui("Select all removable", "Pilih semua yang bisa dihapus")));
    expect((document.querySelector(".sticky-bar .btn-danger") as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(document.querySelector(".btn-danger") as HTMLButtonElement);
    const dlg = await screen.findByRole("dialog");
    expect(dlg.textContent).toMatch(/permanently|permanen/);
    expect(dlg.textContent).toMatch(/npm install/);
    expect(dlg.textContent).toMatch(/proj-0/);
    expect(dlg.textContent).not.toMatch(/proj-1/);
    const input = dlg.querySelector("input") as HTMLInputElement;
    const go = dlg.querySelector(".btn-danger") as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(input, { target: { value: input.placeholder } }); // kata konfirmasi mengikuti bahasa UI
    expect(go.disabled).toBe(false);
    fireEvent.click(go);
    await waitFor(() => expect(posts.map((p) => p.u)).toEqual(["/api/clean/purge/run"]));
    expect(posts[0].b).toEqual({ ids: ["pg:000000000000", "pg:000000000002"] });
    await waitFor(() => expect(jobDone).toBeTruthy());
    reply = scanOf([row(1, "served")]);
    jobDone!({ output: "selesai", status: "ok" });
    await waitFor(() => expect(done).toHaveBeenCalledWith("selesai", "ok"));
    await waitFor(() => expect(names().length).toBe(1));
    expect(document.querySelector(".sticky-bar")).toBeNull();
    // proyek yang sama muncul lagi (dipasang ulang): tidak boleh tercentang sendiri oleh seleksi lama
    reply = scanOf([row(0), row(1, "served"), row(2)]);
    rerender(<PurgeSection tick={1} onDone={done} />);
    await waitFor(() => expect(names().length).toBe(3));
    expect(boxes().every((x) => !x.checked)).toBe(true);
  });

  it("cari pertama kali: POST scan, tombol sibuk, lalu daftarnya tampil", async () => {
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(primary()).toBeTruthy());
    fireEvent.click(primary());
    await waitFor(() => expect(posts).toEqual([{ u: "/api/clean/purge/scan", b: {} }]));
    await waitFor(() => expect(jobDone).toBeTruthy());
    expect(primary().disabled).toBe(true);
    expect(primary().textContent).toMatch(/Bekerja|Working/);
    reply = scanOf([row(0), row(2)]);
    jobDone!({ output: "" });
    await waitFor(() => expect(names().length).toBe(2));
  });

  it("Analisis ulang di halaman (tick): daftar dimuat lagi dan pilihan lama dikosongkan", async () => {
    reply = scanOf([row(0)]);
    const { rerender } = render(<PurgeSection tick={0} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(1));
    fireEvent.click(boxes()[0]);
    expect(boxes()[0].checked).toBe(true);
    reply = scanOf([row(0), row(2)], { at: Math.floor(Date.now() / 1000) });
    rerender(<PurgeSection tick={1} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    expect(boxes().every((x) => !x.checked)).toBe(true);
  });

  it("galat memulai pencarian ditampilkan dan tombol aktif lagi", async () => {
    postErr = new Error("hanya admin");
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(primary()).toBeTruthy());
    fireEvent.click(primary());
    await waitFor(() => expect(document.body.textContent).toMatch(/hanya admin/));
    expect(primary().disabled).toBe(false);
  });

  it("peringatan: tidak lengkap, folder tak terbaca, proses tak terperiksa, nginx tak terbaca, terpotong", async () => {
    reply = scanOf([row(0, "procs")], { complete: false, unreadable: ["Desktop"], procs_ok: false, nginx_ok: false, truncated: true });
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(1));
    const txt = document.body.textContent ?? "";
    expect(txt).toMatch(/time limit|batas waktunya/);
    expect(txt).toMatch(/Desktop/);
    expect(txt).toMatch(/check which processes|memeriksa proses/);
    expect(txt).toMatch(/nginx configuration|konfigurasi nginx/);
    expect(txt).toMatch(/Only the largest 1|Hanya 1 terbesar/);
  });

  it("hasil bersih tanpa peringatan; kosong menampilkan pesan tidak ada folder", async () => {
    reply = scanOf([]);
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(screen.getByText(ui("No node_modules or vendor", "Tidak ditemukan folder"))).toBeTruthy());
    expect(document.querySelector(".alert")).toBeNull();
  });

  it("berhalaman PURGE_PAGE baris", async () => {
    reply = scanOf(Array.from({ length: 20 }, (_, i) => row(i)));
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(PURGE_PAGE));
    expect(PURGE_PAGE).toBe(8);
  });

  it("bentuk salah atau galat jaringan: tidak terbaca, tanpa undefined", async () => {
    const ok = scanOf([row(0)]);
    for (const badv of ["x", { rows: [] }, { ...ok, procs_ok: undefined }, { ...ok, nginx_ok: "ya" }, { ...ok, rows: [{ ...row(0), state: "boleh" }] }, { ...ok, rows: [{ ...row(0), kind: "ruby" }] }, new Error("putus")]) {
      reply = badv;
      const { unmount } = render(<PurgeSection onDone={() => {}} />);
      await waitFor(() => expect(screen.getByText(ui("could not be read", "tidak terbaca"))).toBeTruthy());
      expect(document.body.textContent).not.toContain("undefined");
      expect(document.querySelector(".crow")).toBeNull();
      expect(document.querySelector(".sticky-bar")).toBeNull();
      unmount();
    }
  });

  it("centang tetap ada saat pemindaian lain selesai, dan baru dikosongkan bila hasil pencariannya baru", async () => {
    reply = scanOf([row(0), row(2)], { at: 1000 });
    const { rerender } = render(<PurgeSection tick={0} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    fireEvent.click(boxes()[0]);
    rerender(<PurgeSection tick={1} onDone={() => {}} />); // pembersihan atau pemindaian bagian lain selesai
    await new Promise((r) => setTimeout(r, 20));
    expect(boxes().map((b) => b.checked)).toEqual([true, false]);
    reply = scanOf([row(0), row(2), row(4)], { at: 2000 });
    rerender(<PurgeSection tick={2} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(3));
    expect(boxes().map((b) => b.checked)).toEqual([false, false, false]);
  });
});
