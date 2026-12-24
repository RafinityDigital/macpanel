// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";

const row = (id: string, tier: string, bytes: number, extra: object = {}) => ({ id, label: id, tier, bytes, complete: true, why: "w", cost: "", paths: [], ...extra });
let scan: unknown;
let wl: unknown;
const posts: [string, unknown][] = [];
vi.mock("../../api", () => ({
  get: async (u: string) => {
    if (u === "/api/clean") return { scan };
    if (u === "/api/clean/whitelist") {
      if (wl instanceof Error) throw wl;
      return wl;
    }
    if (u === "/api/clean/history") return { runs: 0, total_freed: 0, entries: [] };
    if (u === "/api/clean/installers") return { rows: [], total: 0, unreadable: [], truncated: false };
    if (u === "/api/clean/large") return { large: null };
    if (u === "/api/clean/purge") return { purge: null };
    if (u === "/api/clean/apps") return { apps: null };
    if (u === "/api/clean/optimize") return { agents: { at: 1, rows: [], total: 0, unreadable: false }, optimize: { at: 1, tasks: [{ id: "op:ql-cache", bytes: 0, count: 0, skipped: 0, procs_ok: true, days: 0 }] } };
    return {};
  },
  post: async (u: string, b: unknown) => {
    posts.push([u, b]);
    if (u === "/api/clean/whitelist") {
      const x = b as { id: string; protect: boolean };
      const s = new Set((wl as { ids: string[] }).ids);
      if (x.protect) s.add(x.id);
      else s.delete(x.id);
      wl = { ids: [...s] };
      return wl;
    }
    return { job: 7, preview: { dry_run: true, items: [], skipped: [], bytes: 0 } };
  },
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => String(n),
}));
let jobCb: ((j: { output: string; status: string }) => void) | null = null as ((j: { output: string; status: string }) => void) | null;
vi.mock("../../jobs", () => ({ trackJob: (_id: number, _l: string, cb: (j: { output: string; status: string }) => void) => { jobCb = cb; } }));

import Section from "./CleanSection";

const an = { tick: 0, round: 0, busy: false, error: "", all: () => {}, caches: () => {} };
const CleanSection = () => <Section an={an} />;

// Urutan baris tetap (ukuran menurun): 0 = go-build (100 B), 1 = npm-cache (40 B). Label diterjemahkan, jadi tidak dipilih lewat nama.
const GO = 0;
const NPM = 1;
const box = (i: number) => screen.getAllByRole("checkbox")[i] as HTMLInputElement;
const bar = (i: number) => document.querySelectorAll(".sticky-bar")[i]?.textContent ?? "";
const review = (i: number) => screen.getAllByRole("button", { name: /Review|Tinjau/ })[i] as HTMLButtonElement; // 0 = kartu Aman, 1 = Terdeteksi
const prots = () => screen.getAllByRole("button").filter((b) => b.hasAttribute("aria-pressed"));

describe("CleanSection: daftar perlindungan", () => {
  beforeEach(() => {
    posts.length = 0;
    wl = { ids: [] };
    scan = { at: Math.floor(Date.now() / 1000), disk_free: 1e9, safe_bytes: 140, careful_bytes: 0, rows: [row("go-build", "safe", 100), row("npm-cache", "safe", 40)] };
  });
  afterEach(cleanup);

  it("yang aplikasinya sedang berjalan tidak dijanjikan bisa dibersihkan sekarang", async () => {
    setLang("id");
    scan = { ...(scan as object), rows: [row("go-build", "safe", 3e9, { busy: ["go"] }), row("npm-cache", "safe", 4e6)] };
    render(<CleanSection />);
    expect(await screen.findByText(/^4 MB aman dibersihkan sekarang/)).toBeTruthy();
    expect(screen.getByText(/^3 GB lagi menunggu aplikasinya ditutup/)).toBeTruthy();
  });

  it("entri terlindungi: kotak dikunci, tidak ikut Pilih semua, total tidak memuatnya, status berupa teks", async () => {
    wl = { ids: ["go-build"] };
    render(<CleanSection />);
    await waitFor(() => expect(screen.getAllByRole("checkbox").length).toBe(2));
    expect(box(GO).disabled).toBe(true);
    expect(box(GO).checked).toBe(false);
    expect(screen.getAllByText(/Dilindungi|Protected/).length).toBeGreaterThan(0);
    expect(document.body.textContent).toMatch(/never cleaned|tidak pernah dibersihkan/);
    fireEvent.click(screen.getAllByRole("button", { name: /Select all|Pilih semua/ })[0]);
    expect(box(NPM).checked).toBe(true);
    expect(box(GO).checked).toBe(false);
    const pressed = prots().filter((b) => b.getAttribute("aria-pressed") === "true");
    expect(pressed).toHaveLength(1);
    expect(prots()[GO].textContent?.trim()).toMatch(/^(Dilindungi|Protected)$/); // status ditulis, bukan hanya warna
    expect(prots()[NPM].textContent?.trim()).toMatch(/^(Lindungi|Protect)$/);
    expect(prots()[NPM].getAttribute("aria-pressed")).toBe("false");
  });

  it("menekan Lindungi mengirim POST, mencabut pilihan, dan langsung menguncinya tanpa analisis ulang", async () => {
    render(<CleanSection />);
    await waitFor(() => expect(screen.getAllByRole("checkbox").length).toBe(2));
    fireEvent.click(box(GO));
    expect(box(GO).checked).toBe(true);
    fireEvent.click(prots()[GO]);
    await waitFor(() => expect(box(GO).disabled).toBe(true));
    expect(posts).toContainEqual(["/api/clean/whitelist", { id: "go-build", protect: true }]);
    expect(box(GO).checked).toBe(false);
    fireEvent.click(prots()[GO]);
    await waitFor(() => expect(box(GO).disabled).toBe(false));
    expect(posts).toContainEqual(["/api/clean/whitelist", { id: "go-build", protect: false }]);
  });

  it("Tinjau tidak dimatikan saat memuat, klik kedua diabaikan, dan Esc mengembalikan fokus ke tombolnya", async () => {
    render(<CleanSection />);
    await waitFor(() => expect(box(GO).disabled).toBe(false));
    fireEvent.click(box(GO));
    const b = review(0);
    b.focus();
    fireEvent.click(b);
    // Tombol mati tidak bisa memegang fokus: dialognya mencatat <body> sebagai pemicu.
    expect(b.disabled).toBe(false);
    expect(b.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(b);
    const dlg = await screen.findByRole("dialog");
    await waitFor(() => expect(dlg.contains(document.activeElement)).toBe(true)); // efeknya sudah berjalan: pendengar Esc terpasang
    expect(posts.filter(([u]) => u === "/api/clean/preview")).toHaveLength(1);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(b));
    expect(b.getAttribute("aria-disabled")).toBe("false");
  });

  it("daftar rusak (server menolak): peringatan jelas dan tombol tinjau dikunci", async () => {
    wl = new Error("502");
    render(<CleanSection />);
    await waitFor(() => expect(screen.getByText(/protection list cannot be read|Daftar perlindungan tidak terbaca/)).toBeTruthy());
    fireEvent.click(box(GO));
    expect(box(GO).checked).toBe(true);
    const review = screen.getAllByRole("button", { name: /Review|Tinjau/ })[0] as HTMLButtonElement; // kartu Aman selalu pertama
    expect(review.disabled).toBe(true);
  });

  it("whitelist_error dari analisis juga memunculkan peringatan", async () => {
    (scan as { whitelist_error: string }).whitelist_error = "rusak";
    render(<CleanSection />);
    await waitFor(() => expect(screen.getByText(/protection list cannot be read|Daftar perlindungan tidak terbaca/)).toBeTruthy());
  });

  it("baris Hati-hati terlindungi: tombol hapus dikunci; setelah dicabut aktif lagi", async () => {
    scan = { at: Math.floor(Date.now() / 1000), disk_free: 1e9, safe_bytes: 0, careful_bytes: 5, rows: [row("bk:migrasi-x", "careful", 5, { items: [], age_days: 30 })] };
    wl = { ids: ["bk:migrasi-x"] };
    render(<CleanSection />);
    const del = () => screen.getByRole("button", { name: /Delete|Hapus/ }) as HTMLButtonElement;
    await waitFor(() => expect(del()).toBeTruthy());
    expect(del().disabled).toBe(true);
    fireEvent.click(prots()[0]);
    await waitFor(() => expect(del().disabled).toBe(false));
  });

  it("cache terdeteksi terlindungi: tidak bisa dipilih dan tidak ikut 'pilih hasil'", async () => {
    scan = { at: Math.floor(Date.now() / 1000), disk_free: 1e9, safe_bytes: 0, careful_bytes: 0, rows: [row("lc:com.acme", "detected", 50e6, { cls: "aman", src: "app", loc: "~/Library/Caches/com.acme", label: "com.acme", orphan: false })] };
    wl = { ids: ["lc:com.acme"] };
    render(<CleanSection />);
    await waitFor(() => expect(screen.getAllByRole("checkbox").length).toBe(1));
    expect(box(0).disabled).toBe(true);
    const selFiltered = screen.getByRole("button", { name: /\(0\)/ }) as HTMLButtonElement;
    expect(selFiltered.disabled).toBe(true);
    fireEvent.click(prots()[0]);
    await waitFor(() => expect(box(0).disabled).toBe(false));
    expect((screen.getByRole("button", { name: /\(1\)/ }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("Pilih semua dengan satu terlindungi: hitungan terpilih hanya yang tidak terlindungi", async () => {
    wl = { ids: ["go-build"] };
    render(<CleanSection />);
    await waitFor(() => expect(screen.getAllByRole("checkbox").length).toBe(2));
    fireEvent.click(screen.getAllByRole("button", { name: /Select all|Pilih semua/ })[0]);
    expect(bar(0)).toMatch(/\b1\b/);
    expect(bar(0)).not.toMatch(/\b2\b/);
    await waitFor(() => expect(review(0).disabled).toBe(false));
  });

  it("memilih lalu melindungi satu-satunya pilihan: tidak ada yang tersisa untuk dibersihkan", async () => {
    render(<CleanSection />);
    await waitFor(() => expect(screen.getAllByRole("checkbox").length).toBe(2));
    fireEvent.click(box(GO));
    await waitFor(() => expect(review(0).disabled).toBe(false));
    fireEvent.click(prots()[GO]);
    await waitFor(() => expect(box(GO).disabled).toBe(true));
    expect(review(0).disabled).toBe(true);
    expect(bar(0)).not.toMatch(/\b1\b/);
  });

  it("total Aman tidak memuat entri terlindungi", async () => {
    render(<CleanSection />);
    await waitFor(() => expect(screen.getAllByRole("checkbox").length).toBe(2));
    const total = () => document.querySelector(".px-line")?.textContent ?? "";
    expect(total()).toMatch(/140/);
    fireEvent.click(prots()[GO]);
    await waitFor(() => expect(box(GO).disabled).toBe(true));
    expect(total()).not.toMatch(/140/);
    expect(total()).toMatch(/\b40\b/);
  });

  it("kartu installer lama tampil di halaman", async () => {
    render(<CleanSection />);
    await waitFor(() => expect(screen.getByText(/Installer lama|Old installers/)).toBeTruthy());
    await waitFor(() => expect(screen.getByText(/Tidak ada installer|No installers found/)).toBeTruthy());
  });

  it("kartu aplikasi tampil di halaman", async () => {
    render(<CleanSection />);
    await waitFor(() => expect(screen.getByText(/^Aplikasi$|^Applications$/)).toBeTruthy());
  });

  it("kartu pemeliharaan dan jadwal otomatis tampil di halaman", async () => {
    render(<CleanSection />);
    await waitFor(() => expect(screen.getByText(/Pemeliharaan|Maintenance/)).toBeTruthy());
    await waitFor(() => expect(screen.getByText(/Jadwal otomatis|Scheduled jobs/)).toBeTruthy());
  });

  it("kartu dependensi proyek tampil di halaman", async () => {
    render(<CleanSection />);
    await waitFor(() => expect(screen.getByText(/Dependensi proyek|Project dependencies/)).toBeTruthy());
  });

  it("kartu file besar tampil di halaman", async () => {
    render(<CleanSection />);
    await waitFor(() => expect(screen.getByText(/File besar|Large files/)).toBeTruthy());
    await waitFor(() => expect(screen.getAllByText(/belum pernah dijalankan|has been run yet/).length).toBeGreaterThanOrEqual(2)); // kartu pencarian: File besar, Dependensi, Aplikasi
  });

  it("kartu riwayat pembersihan tampil di halaman", async () => {
    render(<CleanSection />);
    await waitFor(() => expect(screen.getByText(/Riwayat pembersihan|Cleanup history/)).toBeTruthy());
    await waitFor(() => expect(screen.getByText(/Belum ada pembersihan|No cleanup has been run/)).toBeTruthy());
  });

  it("daftar rusak: hapus Hati-hati juga dikunci", async () => {
    scan = { at: Math.floor(Date.now() / 1000), disk_free: 1e9, safe_bytes: 0, careful_bytes: 5, rows: [row("bk:migrasi-x", "careful", 5, { items: [], age_days: 30 })] };
    wl = new Error("502");
    render(<CleanSection />);
    await waitFor(() => expect(screen.getByRole("button", { name: /Delete|Hapus/ })).toBeTruthy());
    await waitFor(() => expect((screen.getByRole("button", { name: /Delete|Hapus/ }) as HTMLButtonElement).disabled).toBe(true));
  });
});

describe("CleanSection: yang tidak terbaca dan hasil pembersihan", () => {
  beforeEach(() => {
    setLang("id");
    posts.length = 0;
    jobCb = null;
    wl = { ids: [] };
    scan = {
      at: Math.floor(Date.now() / 1000),
      disk_free: 1e9,
      safe_bytes: 100,
      careful_bytes: 0,
      rows: [row("go-build", "safe", 100), row("composer-cache", "safe", 0), row("docker-prune", "safe", 0, { complete: false }), row("trash", "safe", 0, { complete: false }), row("docker-build-all", "careful", 0, { complete: false })],
    };
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });
  const rowOf = (name: string) => screen.getByText(name, { selector: ".clean-name" }).closest<HTMLElement>(".crow")!;

  it("Docker mati atau Tempat Sampah tanpa izin: Tidak terbaca dengan sebabnya, bukan 'sudah kosong'", async () => {
    render(<CleanSection />);
    await waitFor(() => expect(screen.getAllByRole("checkbox").length).toBe(3));
    expect(screen.getByText("1 lokasi sudah kosong")).toBeTruthy();
    const docker = rowOf("Image Docker yatim dan cache build lama");
    expect(docker.textContent).toContain("Tidak terbaca");
    expect(docker.textContent).toContain("Docker tidak menjawab");
    expect(docker.textContent).not.toContain("0 B");
    expect(docker.querySelector<HTMLInputElement>("input")!.disabled).toBe(true);
    expect(rowOf("Tempat Sampah").textContent).toContain("Isinya tidak terbaca");
    fireEvent.click(screen.getAllByRole("button", { name: "Pilih semua" })[0]);
    expect(bar(0)).toMatch(/^1 dipilih/);
    const del = rowOf("Semua cache build Docker").querySelector<HTMLButtonElement>(".btn-danger")!;
    expect(del.disabled).toBe(true);
  });

  const cleanGo = async () => {
    await waitFor(() => expect(screen.getAllByRole("checkbox").length).toBe(3));
    fireEvent.click(rowOf("Cache build Go").querySelector("input")!);
    await waitFor(() => expect(review(0).disabled).toBe(false));
    fireEvent.click(review(0));
    const dlg = await screen.findByRole("dialog");
    fireEvent.change(dlg.querySelector("input")!, { target: { value: "bersihkan" } });
    fireEvent.click(dlg.querySelector(".btn-danger")!);
    await waitFor(() => expect(jobCb).toBeTruthy());
  };

  it("Mac tanpa Docker: tidak disuruh menyalakan Docker, dan tidak ada tombol Hapus untuk cache 0 B", async () => {
    const s = scan as { rows: object[] };
    s.rows.push(row("colima-cache", "careful", 0), row("colima-data", "show", 0), row("bk:kosong", "careful", 0, { items: [], age_days: 3 }));
    render(<CleanSection />);
    await waitFor(() => expect(screen.getAllByRole("checkbox").length).toBe(2)); // Cache build Go dan Tempat Sampah
    const names = [...document.querySelectorAll(".clean-name")].map((e) => e.textContent).join("|");
    expect(names).not.toMatch(/Docker|Colima/);
    expect(document.body.textContent).not.toContain("Docker tidak menjawab");
    expect(rowOf("kosong").querySelector<HTMLButtonElement>(".btn-danger")!.disabled).toBe(false); // folder backup kosong tetap bisa dihapus
  });

  it("Hanya ditampilkan: yang tidak ada di Mac ini tidak ditulis 0 B, yang tidak terbaca tetap disebut", async () => {
    scan = { at: Math.floor(Date.now() / 1000), disk_free: 1e9, safe_bytes: 0, careful_bytes: 0, rows: [row("zz-ada", "show", 5000), row("zz-tidak-ada", "show", 0), row("zz-gelap", "show", 0, { complete: false })] };
    const { container } = render(<CleanSection />);
    await waitFor(() => expect(container.querySelectorAll(".urow").length).toBe(2));
    const rows = [...container.querySelectorAll(".urow")].map((e) => e.textContent);
    expect(rows[0]).toContain("zz-ada");
    expect(rows[1]).toMatch(/zz-gelap.*(Tidak terbaca|Unreadable)/);
  });

  it("pekerjaan yang gagal tidak ditulis 'Selesai'", async () => {
    render(<CleanSection />);
    await cleanGo();
    act(() => jobCb!({ output: "lab: disk tidak bisa ditulisi", status: "gagal" }));
    expect(screen.getByText(/^Pembersihan tidak selesai/)).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/Selesai, tetapi/);
  });

  it("pesan hasil hilang sendiri", async () => {
    render(<CleanSection />);
    await cleanGo();
    vi.useFakeTimers();
    act(() => jobCb!({ output: JSON.stringify({ items: [{ id: "go-build", bytes: 100, error: null }], skipped: [], bytes: 100 }), status: "ok" }));
    expect(screen.getByText(/^100 B dibebaskan/)).toBeTruthy();
    act(() => void vi.advanceTimersByTime(11_000));
    expect(screen.queryByText(/^100 B dibebaskan/)).toBeNull();
  });

  it("hasilnya ditulis di kartu tempat tombolnya ditekan", async () => {
    scan = { ...(scan as object), rows: [row("go-build", "safe", 100), row("bk:migrasi-x", "careful", 5, { items: ["a"], age_days: 30 })] };
    render(<CleanSection />);
    await waitFor(() => expect(screen.getByRole("button", { name: /^Hapus…/ })).toBeTruthy());
    await waitFor(() => expect(screen.getByRole<HTMLButtonElement>("button", { name: /^Hapus…/ }).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: /^Hapus…/ }));
    const dlg = await screen.findByRole("dialog");
    fireEvent.change(dlg.querySelector("input")!, { target: { value: "migrasi-x" } });
    fireEvent.click(dlg.querySelector(".btn-danger")!);
    await waitFor(() => expect(jobCb).toBeTruthy());
    act(() => jobCb!({ output: "", status: "gagal" }));
    const card = screen.getByText(/^Pembersihan tidak selesai/).closest("section")!;
    expect(card.querySelector("h2")!.textContent!.trim()).toBe("Perlu Anda putuskan");
  });
});

describe("DetectedSection: perlindungan", () => {
  const det = (id: string) => row(`lc:${id}`, "detected", 50e6, { cls: "aman", src: "app", loc: `~/Library/Caches/${id}`, label: id, orphan: false });
  const dbox = (n: string) => screen.getByRole("checkbox", { name: new RegExp(n.replace(/\./g, "\\.")) }) as HTMLInputElement;
  beforeEach(() => {
    posts.length = 0;
    wl = { ids: [] };
    scan = { at: Math.floor(Date.now() / 1000), disk_free: 1e9, safe_bytes: 0, careful_bytes: 0, rows: [det("com.a"), det("com.b")] };
  });
  afterEach(cleanup);

  it("'pilih hasil' hanya memilih yang tidak terlindungi", async () => {
    wl = { ids: ["lc:com.a"] };
    render(<CleanSection />);
    await waitFor(() => expect(screen.getAllByRole("checkbox").length).toBe(2));
    fireEvent.click(screen.getByRole("button", { name: /\(1\)/ }));
    expect(dbox("com.b").checked).toBe(true);
    expect(dbox("com.a").checked).toBe(false);
    expect(bar(0)).toMatch(/\b1\b/);
    expect(bar(0)).not.toMatch(/\b2\b/);
  });

  it("dipilih lalu dilindungi: tidak ikut ditinjau", async () => {
    render(<CleanSection />);
    await waitFor(() => expect(screen.getAllByRole("checkbox").length).toBe(2));
    fireEvent.click(dbox("com.b"));
    // Tombol terkunci sampai daftar perlindungan selesai dimuat, dan itu bisa sesudah barisnya tampil.
    await waitFor(() => expect(review(0).disabled).toBe(false));
    fireEvent.click(prots()[1]);
    await waitFor(() => expect(dbox("com.b").disabled).toBe(true));
    expect(review(0).disabled).toBe(true);
  });

  it("daftar perlindungan belum selesai dimuat: tinjau tetap dikunci", async () => {
    wl = new Promise(() => {});
    render(<CleanSection />);
    await waitFor(() => expect(screen.getAllByRole("checkbox").length).toBe(2));
    fireEvent.click(dbox("com.a"));
    expect(review(0).disabled).toBe(true);
  });

  it("daftar rusak: tinjau terdeteksi dikunci walau ada yang dipilih", async () => {
    wl = new Error("502");
    render(<CleanSection />);
    await waitFor(() => expect(screen.getAllByRole("checkbox").length).toBe(2));
    fireEvent.click(dbox("com.a"));
    expect(dbox("com.a").checked).toBe(true);
    expect(review(0).disabled).toBe(true);
  });

  it("satu tombol tinjau untuk cache alat dan cache aplikasi lain; yang berstatus Tinjau menuntut persetujuan", async () => {
    (scan as { rows: unknown[] }).rows = [row("go-build", "safe", 100), { ...det("com.a"), cls: "tinjau" }];
    render(<CleanSection />);
    await waitFor(() => expect(screen.getAllByRole("checkbox").length).toBe(2));
    expect(screen.getAllByRole("button", { name: /Review cleanup|Tinjau pembersihan/ })).toHaveLength(1);
    fireEvent.click(box(0));
    fireEvent.click(dbox("com.a"));
    fireEvent.click(review(0));
    await waitFor(() => expect(posts).toContainEqual(["/api/clean/preview", { ids: ["go-build", "lc:com.a"] }]));
  });
});
