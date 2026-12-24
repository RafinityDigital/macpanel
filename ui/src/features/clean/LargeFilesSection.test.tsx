// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

type Row = { path: string; bytes: number; age_days: number };
const row = (i: number, bytes = 1e9 - i * 1e6, age = 40): Row => ({ path: `~/Movies/film-${i}.mov`, bytes, age_days: age });
const scanOf = (rows: Row[], over: object = {}) => ({ at: Math.floor(Date.now() / 1000) - 120, rows, total: rows.reduce((a, r) => a + r.bytes, 0), dirs: 12, unreadable: [], complete: true, truncated: false, ...over });
let reply: unknown;
const posts: string[] = [];
let postErr: Error | null = null;
let jobDone: ((j: { status: string }) => void) | null = null as ((j: { status: string }) => void) | null;
vi.mock("../../api", () => ({
  get: async () => {
    if (reply instanceof Error) throw reply;
    return { large: reply };
  },
  post: async (u: string) => {
    posts.push(u);
    if (postErr) throw postErr;
    return { job: 3 };
  },
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => String(n),
}));
vi.mock("../../jobs", () => ({ trackJob: (_id: number, _l: string, cb: (j: { status: string }) => void) => { jobDone = cb; } }));

import { LARGE_PAGE, LargeFilesSection } from "./LargeFilesSection";

const rowsText = () => [...document.querySelectorAll(".crow .clean-name")].map((e) => e.textContent);
const findBtn = () => document.querySelector(".btn-primary") as HTMLButtonElement; // teksnya berubah saat sibuk

describe("LargeFilesSection", () => {
  beforeEach(() => { reply = null; posts.length = 0; postErr = null; jobDone = null; });
  afterEach(cleanup);

  it("belum pernah dipindai: ajakan mencari, tombol 'cari', tanpa daftar", async () => {
    render(<LargeFilesSection />);
    await waitFor(() => expect(screen.getByText(/belum pernah dijalankan|has been run yet/)).toBeTruthy());
    expect(/Cari file besar|Find large files/.test(findBtn().textContent ?? "")).toBe(true);
    expect(document.querySelector(".crow")).toBeNull();
  });

  it("menampilkan jalur, ukuran, umur, ringkasan, dan tidak punya tombol hapus", async () => {
    reply = scanOf([row(0), row(1, 5e8, 0), row(2, 4e8, 1)]);
    render(<LargeFilesSection />);
    await waitFor(() => expect(rowsText().length).toBe(3));
    const ages = [...document.querySelectorAll(".crow .small.muted")].map((e) => e.textContent ?? "");
    expect(ages[0]).toMatch(/^(modified|diubah) .*(40|hari|days)/);
    expect(ages[1]).toMatch(/^(modified today|diubah hari ini)$/);
    expect(ages[2]).toMatch(/^(modified|diubah) .*(1 day|1 hari)/); // tepat 1 hari bukan "hari ini"
    expect(ages[2]).not.toMatch(/today|hari ini/);
    expect(ages.join(" ")).not.toMatch(/created|dibuat/);
    expect(rowsText()[0]).toBe("~/Movies/film-0.mov");
    expect(document.body.textContent).toMatch(/3 file|3 files/);
    const labels = screen.queryAllByRole("button").map((b) => b.textContent ?? "");
    expect(labels.some((l) => /Hapus|Delete|Trash|Sampah|Remove/i.test(l))).toBe(false);
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("pencarian: POST scan lalu memuat ulang daftar setelah job selesai", async () => {
    render(<LargeFilesSection />);
    await waitFor(() => expect(findBtn()).toBeTruthy());
    fireEvent.click(findBtn());
    await waitFor(() => expect(posts).toEqual(["/api/clean/large/scan"]));
    await waitFor(() => expect(jobDone).toBeTruthy());
    expect(findBtn().disabled).toBe(true);
    expect(findBtn().textContent).toMatch(/Bekerja|Working/);
    reply = scanOf([row(0)]);
    jobDone!({ status: "ok" });
    await waitFor(() => expect(rowsText().length).toBe(1));
    expect(document.body.textContent).not.toMatch(/did not finish|tidak selesai/);
  });

  it("pencarian yang gagal dikatakan, bukan diam seolah belum pernah dijalankan", async () => {
    render(<LargeFilesSection />);
    await waitFor(() => expect(findBtn()).toBeTruthy());
    fireEvent.click(findBtn());
    await waitFor(() => expect(jobDone).toBeTruthy());
    jobDone!({ status: "gagal" });
    expect((await screen.findByRole("alert")).textContent).toMatch(/did not finish.*Jobs|tidak selesai.*Pekerjaan/);
    expect(findBtn().disabled).toBe(false);
  });

  it("daftar yang gagal dibaca bisa dicoba lagi dari tempatnya", async () => {
    reply = new Error("putus");
    render(<LargeFilesSection />);
    const again = await screen.findByRole("button", { name: /Coba lagi|Try again|Retry/ });
    reply = scanOf([row(0)]);
    fireEvent.click(again);
    await waitFor(() => expect(rowsText().length).toBe(1));
  });

  it("galat memulai pencarian ditampilkan dan tombol aktif kembali", async () => {
    postErr = new Error("hanya admin");
    render(<LargeFilesSection />);
    await waitFor(() => expect(findBtn()).toBeTruthy());
    fireEvent.click(findBtn());
    await waitFor(() => expect(document.body.textContent).toMatch(/hanya admin/));
    expect(findBtn().disabled).toBe(false);
  });

  it("tidak lengkap, folder tak terbaca, dan terpotong masing-masing diberi tahu", async () => {
    reply = scanOf([row(0)], { complete: false, unreadable: ["Desktop"], truncated: true });
    render(<LargeFilesSection />);
    await waitFor(() => expect(rowsText().length).toBe(1));
    expect(document.body.textContent).toMatch(/time limit|batas waktunya/);
    expect(document.body.textContent).toMatch(/Desktop/);
    expect(document.body.textContent).toMatch(/did not let the panel read|tidak mengizinkan panel membaca/);
    expect(document.body.textContent).toMatch(/Only the largest 1|Hanya 1 terbesar/);
  });

  it("lengkap dan bersih: tanpa peringatan; kosong: pesan tidak ada file", async () => {
    reply = scanOf([]);
    render(<LargeFilesSection />);
    await waitFor(() => expect(screen.getByText(/Tidak ditemukan file|No file of 200 MB/)).toBeTruthy());
    expect(document.querySelector(".alert")).toBeNull();
  });

  it("berhalaman LARGE_PAGE baris per halaman", async () => {
    reply = scanOf(Array.from({ length: 20 }, (_, i) => row(i)));
    render(<LargeFilesSection />);
    await waitFor(() => expect(rowsText().length).toBe(LARGE_PAGE));
    expect(LARGE_PAGE).toBe(8);
    fireEvent.click(screen.getByRole("button", { name: /Next|Berikut/ }));
    await waitFor(() => expect(rowsText()[0]).toBe("~/Movies/film-8.mov"));
  });

  it("salin jalur memakai clipboard dan melapor; gagal clipboard dilaporkan", async () => {
    reply = scanOf([row(0)]);
    const write = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText: write }, configurable: true });
    render(<LargeFilesSection />);
    await waitFor(() => expect(rowsText().length).toBe(1));
    fireEvent.click(screen.getByRole("button", { name: /film-0\.mov/ }));
    await waitFor(() => expect(write).toHaveBeenCalledWith("~/Movies/film-0.mov"));
    await waitFor(() => expect(document.body.textContent).toMatch(/Disalin|Copied/));
    write.mockRejectedValue(new Error("ditolak"));
    fireEvent.click(screen.getByRole("button", { name: /film-0\.mov/ }));
    await waitFor(() => expect(document.body.textContent).not.toMatch(/Disalin: ~|Copied: ~/));
  });

  it("bentuk salah atau galat jaringan: pesan tak terbaca, tanpa undefined", async () => {
    for (const bad of ["x", { rows: [] }, { ...scanOf([row(0)]), complete: "ya" }, { ...scanOf([row(0)]), rows: [{ path: 1 }] }, new Error("putus")]) {
      reply = bad;
      const { unmount } = render(<LargeFilesSection />);
      await waitFor(() => expect(screen.getByText(/tidak terbaca|could not be read/)).toBeTruthy());
      expect(document.body.textContent).not.toContain("undefined");
      expect(document.querySelector(".crow")).toBeNull();
      unmount();
    }
  });

  it("jalur yang disamarkan server tidak bisa disalin; jalur biasa tetap bisa", async () => {
    reply = scanOf([{ path: "~/.hermes/models/Qwen3.[disamarkan].gguf", bytes: 7e9, age_days: 1 }, row(1)]);
    render(<LargeFilesSection />);
    await waitFor(() => expect(rowsText().length).toBe(2));
    const copyBtns = screen.getAllByRole("button", { name: /film-1|Qwen/ });
    expect(copyBtns.length).toBe(1);
    expect(copyBtns[0].getAttribute("aria-label")).toMatch(/film-1/);
    expect(document.body.textContent).toMatch(/secret filter|filter rahasia/);
    expect(document.querySelectorAll(".crow button").length).toBe(1);
  });
});

