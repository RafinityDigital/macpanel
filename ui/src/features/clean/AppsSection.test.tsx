// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

type St = "ok" | "root" | "protected" | "unknown" | "procs" | "running" | "cask";
type Lf = { kind: string; path: string; bytes: number; readable: boolean; action: "trash" | "keep" };
const row = (i: number, state: St = "ok", over: object = {}) => ({
  id: `ap:${String(i).padStart(12, "0")}`,
  name: `App${i}`,
  version: "1.2",
  bundle_id: `com.example.app${i}`,
  path: `/Applications/App${i}.app`,
  bytes: 1000 * (60 - i),
  complete: true,
  state,
  leftovers: [
    { kind: "caches", path: `~/Library/Caches/com.example.app${i}`, bytes: 100, readable: true, action: "trash" },
    { kind: "preferences", path: `~/Library/Preferences/com.example.app${i}.plist`, bytes: 5, readable: true, action: "keep" },
  ] as Lf[],
  trash_bytes: 100,
  ...over,
});
const scanOf = (rows: ReturnType<typeof row>[], over: object = {}) => ({ at: Math.floor(Date.now() / 1000) - 60, rows, total: rows.length, procs_ok: true, ...over });
let reply: unknown;
const posts: { u: string; b: unknown }[] = [];
let postErr: Error | null = null;
let jobDone: ((j: { output: string; status?: string }) => void) | null = null as ((j: { output: string; status?: string }) => void) | null;
vi.mock("../../api", () => ({
  get: async () => {
    if (reply instanceof Error) throw reply;
    return { apps: reply };
  },
  post: async (u: string, b: unknown) => {
    posts.push({ u, b });
    if (postErr) throw postErr;
    return { job: 7 };
  },
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => String(n),
}));
vi.mock("../../jobs", () => ({ trackJob: (_i: number, _l: string, cb: (j: { output: string; status?: string }) => void) => { jobDone = cb; } }));

import { APPS_PAGE, AppsSection } from "./AppsSection";

const names = () => [...document.querySelectorAll(".crow .clean-name")].map((e) => e.textContent);
const boxes = () => [...document.querySelectorAll<HTMLInputElement>(".crow input[type=checkbox]")];
const primary = () => document.querySelector(".btn-primary") as HTMLButtonElement;
const ui = (en: string, id: string) => new RegExp(`${en}|${id}`);

describe("AppsSection", () => {
  beforeEach(() => { reply = null; posts.length = 0; postErr = null; jobDone = null; });
  afterEach(cleanup);

  it("belum pernah dicari: ajakan, tanpa daftar dan tanpa bar hapus", async () => {
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(screen.getByText(ui("has been run yet", "belum pernah dijalankan"))).toBeTruthy());
    expect(document.querySelector(".crow")).toBeNull();
    expect(document.querySelector(".sticky-bar")).toBeNull();
    expect(primary().textContent).toMatch(ui("Find apps", "Cari aplikasi"));
  });

  it("status ditulis dan hanya yang ok bisa dipilih lewat jalur apa pun", async () => {
    reply = scanOf([row(0, "ok"), row(1, "root"), row(2, "protected"), row(3, "unknown"), row(4, "procs"), row(5, "running")]);
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(6));
    expect(boxes().map((b) => b.disabled)).toEqual([false, true, true, true, true, true]);
    for (const b of boxes().slice(1)) fireEvent.click(b);
    expect(boxes().map((b) => b.checked)).toEqual([false, false, false, false, false, false]);
    const txt = document.querySelector(".fold")!.textContent ?? "";
    for (const w of ["Can be removed|Bisa dihapus", "Needs admin|Butuh admin", "Protected|Dilindungi", "Cannot read app|Aplikasi tidak terbaca", "Processes unchecked|Proses belum diperiksa", "Running now|Sedang berjalan"]) expect(txt).toMatch(new RegExp(w));
    // Yang terkunci bergembok dengan sebabnya; chip hanya untuk yang bisa dihapus.
    expect(document.querySelectorAll(".crow .chip").length).toBe(1);
    expect(document.querySelectorAll(".crow .is-locked svg.lucide-lock").length).toBe(5);
  });

  it("aplikasi yang dipasang lewat Homebrew terkunci dengan sebab dan tautan ke halaman Paket", async () => {
    reply = scanOf([row(0, "cask"), row(1)]);
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    expect(boxes().map((b) => b.disabled)).toEqual([true, false]);
    const why = document.querySelectorAll(".crow-why");
    expect(why.length).toBe(1);
    expect(why[0].textContent).toMatch(ui("Installed with Homebrew; remove it in System › Packages", "Dipasang lewat Homebrew; hapus di Sistem › Paket"));
    expect(why[0].querySelector("a")!.getAttribute("href")).toBe("#/sistem/terpasang");
    expect(why[0].closest("label")).toBeNull(); // tautan di dalam label ikut mencentang kotaknya
    expect(why[0].closest(".crow")!.textContent).toContain("App0");
  });

  it("tanpa aplikasi layak tidak ada bar hapus", async () => {
    reply = scanOf([row(0, "root"), row(1, "protected")]);
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    expect(document.querySelector(".sticky-bar")).toBeNull();
  });

  it("batas 10 pilihan: kotak lain terkunci, yang sudah dipilih tetap bisa dilepas", async () => {
    reply = scanOf(Array.from({ length: 12 }, (_, i) => row(i)));
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(APPS_PAGE));
    for (const b of boxes()) fireEvent.click(b);
    fireEvent.click(screen.getByRole("button", { name: /Next|Berikut/ }));
    await waitFor(() => expect(names()[0]).toBe("App8"));
    for (const b of boxes()) fireEvent.click(b);
    expect(boxes().filter((b) => b.checked).length).toBe(2);
    expect(boxes().filter((b) => !b.checked).every((b) => b.disabled)).toBe(true);
    expect(document.querySelector(".sticky-bar")!.textContent).toMatch(/10/);
    fireEvent.click(boxes()[0]);
    expect(boxes().filter((b) => b.checked).length).toBe(1);
  });

  it("dialog menulis apa yang dipindah dan dipertahankan; POST hanya id terpilih lalu muat ulang", async () => {
    reply = scanOf([row(0), row(1, "root"), row(2)]);
    const done = vi.fn();
    render(<AppsSection onDone={done} />);
    await waitFor(() => expect(names().length).toBe(3));
    fireEvent.click(boxes()[0]);
    fireEvent.click(boxes()[2]);
    fireEvent.click(document.querySelector(".sticky-bar .btn-danger") as HTMLButtonElement);
    const dlg = await screen.findByRole("dialog");
    const txt = dlg.textContent ?? "";
    expect(txt).toMatch(/App0/);
    expect(txt).toMatch(/App2/);
    expect(txt).not.toMatch(/App1/);
    expect(txt).toMatch(ui("Moved to the Trash", "Dipindah ke Tempat Sampah"));
    expect(txt).toMatch(ui("Kept \\(your data", "Dipertahankan \\(data"));
    expect(txt).toMatch(ui("settings \\(Preferences\\)", "pengaturan \\(Preferences\\)"));
    expect(txt).toMatch(ui("put them back", "mengembalikannya"));
    expect(txt).toMatch(ui("Kept items are not removed", "Yang dipertahankan tidak dihapus"));
    const input = dlg.querySelector("input") as HTMLInputElement;
    const go = dlg.querySelector(".btn-danger") as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(input, { target: { value: input.placeholder } });
    fireEvent.click(go);
    await waitFor(() => expect(posts).toEqual([{ u: "/api/clean/apps/remove", b: { ids: ["ap:000000000000", "ap:000000000002"] } }]));
    await waitFor(() => expect(jobDone).toBeTruthy());
    reply = scanOf([row(1, "root")]);
    jobDone!({ output: "ok", status: "ok" });
    await waitFor(() => expect(done).toHaveBeenCalledWith("ok", "ok"));
    await waitFor(() => expect(names().length).toBe(1));
    expect(document.querySelector(".sticky-bar")).toBeNull();
  });

  it("setelah hapus seleksi dikosongkan walau daftar yang sama masih memuat aplikasinya", async () => {
    reply = scanOf([row(0), row(2)]);
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    for (const b of boxes()) fireEvent.click(b);
    expect(boxes().map((b) => b.checked)).toEqual([true, true]);
    fireEvent.click(document.querySelector(".sticky-bar .btn-danger") as HTMLButtonElement);
    const dlg = await screen.findByRole("dialog");
    const input = dlg.querySelector("input") as HTMLInputElement;
    fireEvent.change(input, { target: { value: input.placeholder } });
    fireEvent.click(dlg.querySelector(".btn-danger") as HTMLButtonElement);
    await waitFor(() => expect(jobDone).toBeTruthy());
    jobDone!({ output: "" });
    await waitFor(() => expect(boxes().map((b) => b.checked)).toEqual([false, false]));
  });

  it("ringkasan memuat aplikasi ditambah sisa yang ikut dipindah", async () => {
    reply = scanOf([row(0, "ok", { bytes: 5_000_000, trash_bytes: 3_000_000 })]);
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(1));
    fireEvent.click(boxes()[0]);
    expect(document.querySelector(".sticky-bar")!.textContent).toMatch(/8(\.0)? MB/);
  });

  it("cari pertama kali: POST scan, tombol sibuk, lalu daftarnya tampil", async () => {
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(primary()).toBeTruthy());
    fireEvent.click(primary());
    await waitFor(() => expect(posts).toEqual([{ u: "/api/clean/apps/scan", b: {} }]));
    await waitFor(() => expect(jobDone).toBeTruthy());
    expect(primary().disabled).toBe(true);
    expect(primary().textContent).toMatch(/Bekerja|Working/);
    reply = scanOf([row(0), row(2)]);
    jobDone!({ output: "" });
    await waitFor(() => expect(names().length).toBe(2));
  });

  it("Analisis ulang di halaman (tick): daftar dimuat lagi dan pilihan lama dikosongkan", async () => {
    reply = scanOf([row(0)]);
    const { rerender } = render(<AppsSection tick={0} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(1));
    fireEvent.click(boxes()[0]);
    reply = scanOf([row(0), row(2)], { at: Math.floor(Date.now() / 1000) });
    rerender(<AppsSection tick={1} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    expect(boxes().every((b) => !b.checked)).toBe(true);
  });

  it("galat memulai pencarian ditampilkan dan tombol aktif lagi", async () => {
    postErr = new Error("hanya admin");
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(primary()).toBeTruthy());
    fireEvent.click(primary());
    await waitFor(() => expect(document.body.textContent).toMatch(/hanya admin/));
    expect(primary().disabled).toBe(false);
  });

  it("proses tak terperiksa diberi tahu; kosong menampilkan pesan", async () => {
    reply = scanOf([row(0, "procs")], { procs_ok: false });
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(1));
    expect(document.body.textContent).toMatch(/check which apps|memeriksa aplikasi/);
    cleanup();
    reply = scanOf([]);
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(screen.getByText(ui("No application was found", "Tidak ditemukan aplikasi"))).toBeTruthy());
    expect(document.querySelector(".alert")).toBeNull();
  });

  it("bentuk salah atau galat jaringan: tidak terbaca, tanpa undefined", async () => {
    const ok = scanOf([row(0)]);
    for (const b of ["x", { rows: [] }, { ...ok, procs_ok: "ya" }, { ...ok, rows: [{ ...row(0), state: "boleh" }] }, { ...ok, rows: [{ ...row(0), leftovers: {} }] }, { ...ok, rows: [{ ...row(0), leftovers: [{ kind: "caches", path: "x", bytes: 1, action: "hapus" }] }] }, { ...ok, rows: [{ ...row(0), bytes: "1" }] }, { ...ok, rows: [{ ...row(0), trash_bytes: "1" }] }, new Error("putus")]) {
      reply = b;
      const { unmount } = render(<AppsSection onDone={() => {}} />);
      await waitFor(() => expect(screen.getByText(ui("could not be read", "tidak terbaca"))).toBeTruthy());
      expect(document.body.textContent).not.toContain("undefined");
      expect(document.querySelector(".crow")).toBeNull();
      expect(document.querySelector(".sticky-bar")).toBeNull();
      unmount();
    }
  });

  it("centang tetap ada saat pemindaian lain selesai, dan baru dikosongkan bila hasil pindai aplikasinya baru", async () => {
    reply = scanOf([row(0), row(1)], { at: 1000 });
    const { rerender } = render(<AppsSection tick={0} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    fireEvent.click(boxes()[0]);
    rerender(<AppsSection tick={1} onDone={() => {}} />); // pembersihan atau pemindaian bagian lain selesai
    await new Promise((r) => setTimeout(r, 20));
    expect(boxes().map((b) => b.checked)).toEqual([true, false]);
    reply = scanOf([row(0), row(1), row(2)], { at: 2000 });
    rerender(<AppsSection tick={2} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(3));
    expect(boxes().map((b) => b.checked)).toEqual([false, false, false]);
  });
});
