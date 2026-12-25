// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useSyncExternalStore } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { backupTime, extractKey, initialChoice, missingTools, outcomes, prune, unpaired, verdict, type BackupRow, type Plan, type PlanDb, type PlanSite, type PlanTask, type RestoreList } from "./model";

let list: RestoreList;
let plan: Plan;
let jobEnd: { status: string; output: string };
const posts: { u: string; b: any }[] = [];
vi.mock("../../api", () => ({
  get: async (u: string) => (u.startsWith("/api/restore/plan") ? plan : list),
  post: async (u: string, b: unknown) => {
    posts.push({ u, b });
    return { job: 1 };
  },
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => `waktu-${n}`,
}));
const subs = new Set<() => void>();
let jobs: { id: number; status: string; output: string; action: string }[] = [];
const setJobs = (j: typeof jobs) => act(() => { jobs = j; subs.forEach((f) => f()); });
vi.mock("../../jobs", async (orig) => ({
  jobReason: (await orig<typeof import("../../jobs")>()).jobReason,
  trackJob: (_id: number, _l: string, done: (j: unknown) => void) => setTimeout(() => done(jobEnd), 0),
  isActive: (s: string) => s === "antre" || s === "berjalan",
  useTrackedJobs: () => useSyncExternalStore((cb) => { subs.add(cb); return () => subs.delete(cb); }, () => jobs),
}));

import RestorePage from "./RestorePage";

const KEY = `AGE-SECRET-KEY-1${"Q".repeat(58)}`;
const item = { blocked: "", done: false, result: {} };
const site = (o: Partial<PlanSite> = {}): PlanSite => ({ ...item, id: "toko", name: "toko", kind: "php", enabled: true, folder: "toko", php: "8.4", size: 2e6, steps: ["composer"], envs: [".env"], dbs: ["mariadb:toko"], app: true, needs: [], ...o });
const db = (o: Partial<PlanDb> = {}): PlanDb => ({ ...item, id: "mariadb:toko", name: "toko", engine: "mariadb", label: "MariaDB", size: 10, tables: 3, sites: ["toko"], how: "env", hint: null, engine_up: true, ...o });
const task = (o: Partial<PlanTask> = {}): PlanTask => ({ ...item, id: "com.lab.job.kirim", name: "kirim", kind: "job", cmd: "php artisan schedule:run", schedule: "every 1m", on: false, ...o });
const mk = (o: Partial<Plan> = {}): Plan => ({ id: "x", name: "20261223-023000", checked: 1, secrets: true, unlocked: true, missing: [], old_tld: "lab", tld: "lab", same_home: true, free: 1e11, running: false, run: null, sites: [site()], databases: [db()], tasks: [task()], ...o });
const row = (o: Partial<BackupRow> = {}): BackupRow => ({ loc: "/Volumes/SSD - Ext", disk: "SSD - Ext", name: "20261223-023000", at: 1, size: 5e6, available: true, complete: true, old: false, secrets: true, ...o });
const mkList = (o: Partial<RestoreList> = {}): RestoreList => ({ backups: [row()], active: { loc: "/Volumes/SSD - Ext", disk: "SSD - Ext", mounted: true }, running: false, last: null, ...o });
const text = () => document.body.textContent ?? "";
const btn = (re: RegExp) => screen.getByRole("button", { name: re }) as HTMLButtonElement;
const opened = async () => {
  render(<RestorePage />);
  await waitFor(() => btn(/^(Periksa backup|Check backup)$/));
  fireEvent.click(btn(/^(Periksa backup|Check backup)$/));
  await waitFor(() => expect(screen.queryByRole("button", { name: /Lihat rencana|Show the plan/ })).toBeTruthy());
};

beforeEach(() => {
  posts.length = 0;
  jobs = [];
  jobEnd = { status: "ok", output: "OK" };
  list = mkList();
  plan = mk();
  window.scrollTo = () => {};
});
afterEach(cleanup);

describe("aturan pilihan", () => {
  it("kunci dicari di teks yang ditempel, juga saat baris-barisnya tergabung", () => {
    expect(extractKey(`# created: x# public key: age1abc${KEY}`)).toBe(KEY);
    expect(extractKey(` ${KEY}\n`)).toBe(KEY);
    expect(extractKey("salah")).toBe("salah"); // ditolak server dengan alasannya
    expect(extractKey("  ")).toBe("");
  });
  it("waktu dari nama folder", () => {
    expect(backupTime("20261223-023000")).toBe(new Date(2026, 11, 23, 2, 30, 0).getTime() / 1000);
    expect(backupTime("lain")).toBe(0);
  });
  it("yang terhalang atau selesai tidak ikut terpilih, juga setelah dimuat ulang", () => {
    const p = mk({ sites: [site(), site({ id: "a", blocked: "sudah ada" }), site({ id: "b", done: true })] });
    expect(initialChoice(p).sites).toEqual(["toko"]);
    expect(prune({ ...initialChoice(p), sites: ["toko", "a", "b"] }, p).sites).toEqual(["toko"]);
  });
  it("database tanpa pasangan harus dijawab; 'tanpa situs' adalah jawaban", () => {
    const p = mk({ databases: [db({ how: "unknown", sites: [], hint: "toko" })] });
    const c = initialChoice(p);
    expect(unpaired(p, c)).toHaveLength(1);
    expect(unpaired(p, { ...c, pairs: { "mariadb:toko": "" } })).toHaveLength(0);
  });
  it("alat yang kurang hanya menghalangi bila paket dan build dipilih", () => {
    const p = mk({ sites: [site({ needs: [{ what: "Composer", ok: false, must: false, fix: "", page: "php" }] })] });
    expect(missingTools(p, initialChoice(p))).toHaveLength(1);
    expect(missingTools(p, { ...initialChoice(p), build: false })).toHaveLength(0);
  });
  it("hasil: yang gagal di atas, dan putusannya jujur", () => {
    const p = mk({ run: { at: 1, ended: 2, sites: ["toko"], dbs: ["mariadb:toko"], tasks: [] }, sites: [site({ result: { status: "ok" } })], databases: [db({ result: { status: "fail" } })] });
    expect(outcomes(p).map((o) => o.kind)).toEqual(["db", "site"]);
    expect(verdict(outcomes(p))).toBe("partial");
    const one = (status: "ok" | "todo" | "fail") => [{ kind: "site" as const, id: "a", name: "a", result: { status } }];
    expect([verdict(one("ok")), verdict(one("todo")), verdict(one("fail"))]).toEqual(["ok", "todo", "fail"]);
  });
});

describe("halaman", () => {
  it("disk backup belum terhubung: menyebut nama disknya dan langkahnya, dan yang tidak ikut tetap tampil", async () => {
    list = mkList({ backups: [], active: { loc: "/Volumes/SSD - Ext", disk: "SSD - Ext", mounted: false } });
    render(<RestorePage />);
    await waitFor(() => expect(text()).toMatch(/SSD - Ext (belum terhubung|is not connected)/));
    btn(/Periksa lagi|Check again/);
    for (const w of [/Tailscale/, /DNS/, /2FA/, /sertifikat|certificate/, /Docker/]) expect(text()).toMatch(w);
  });
  it("backup di disk yang dicabut atau tidak lengkap tampil dengan alasannya dan tidak bisa dipilih", async () => {
    list = mkList({ backups: [row({ available: false }), row({ name: "20261222-023000", complete: false })] });
    render(<RestorePage />);
    await waitFor(() => expect(document.querySelectorAll("input[type=radio]")).toHaveLength(2));
    expect([...document.querySelectorAll<HTMLInputElement>("input[type=radio]")].every((r) => r.disabled)).toBe(true);
    expect(text()).toMatch(/Disk tidak terhubung|Disk not connected/);
    expect(text()).toMatch(/terhenti sebelum selesai|stopped before it finished/);
    expect(screen.queryByRole("button", { name: /^(Periksa backup|Check backup)$/ })).toBeNull();
  });
  it("backup sebagian bisa dipilih dan menyebut database yang tidak ada di dalamnya", async () => {
    list = mkList({ backups: [row({ skipped: ["mariadb"] }), row({ name: "20261222-023000", skipped: [] })] });
    render(<RestorePage />);
    await waitFor(() => expect(document.querySelectorAll("input[type=radio]")).toHaveLength(2));
    const [part, whole] = [...document.querySelectorAll<HTMLInputElement>("input[type=radio]")];
    expect(part.disabled).toBe(false);
    expect(part.closest("label")!.textContent).toMatch(/Tidak memuat MariaDB|Does not include MariaDB/);
    expect(whole.closest("label")!.textContent).not.toMatch(/Tidak memuat|Does not include/);
  });
  it("backup rusak: alasannya tampil, isinya tidak", async () => {
    jobEnd = { status: "gagal", output: "Memeriksa 20261223-023000\nlab: backup rusak atau tidak lengkap: developer.tar.gz" };
    render(<RestorePage />);
    await waitFor(() => btn(/^(Periksa backup|Check backup)$/));
    fireEvent.click(btn(/^(Periksa backup|Check backup)$/));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/^backup rusak atau tidak lengkap: developer.tar.gz$/));
    expect(screen.queryByRole("button", { name: /Lihat rencana|Show the plan/ })).toBeNull();
  });
  it("rencana tampil sebelum setuju; kunci dikirim sekali lalu kolomnya kosong", async () => {
    render(<RestorePage />);
    await waitFor(() => btn(/^(Periksa backup|Check backup)$/));
    const key = document.querySelector<HTMLInputElement>("input[type=password]")!;
    fireEvent.change(key, { target: { value: KEY } });
    fireEvent.click(btn(/^(Periksa backup|Check backup)$/));
    await waitFor(() => btn(/Lihat rencana|Show the plan/));
    fireEvent.click(btn(/Lihat rencana|Show the plan/));
    const dlg = screen.getByRole("dialog");
    expect(dlg.textContent).toMatch(/kode proyek|project code/);
    expect(dlg.textContent).toMatch(/keadaan mati|turned off/);
    expect(posts.map((p) => p.u)).toEqual(["/api/restore/check"]);
    fireEvent.click(btn(/^(Pulihkan 3 item|Restore 3 items)$/));
    await waitFor(() => expect(posts).toHaveLength(2));
    expect(posts[1]).toEqual({ u: "/api/restore/run", b: expect.objectContaining({ loc: "/Volumes/SSD - Ext", key: KEY, sites: ["toko"], dbs: ["mariadb:toko"], tasks: ["com.lab.job.kirim"], pairs: {}, build: true }) });
    await waitFor(() => expect(key.value).toBe(""));
  });
  it("database yang tidak diketahui pasangannya: ditanya, tidak ditebak", async () => {
    plan = mk({ databases: [db({ how: "unknown", sites: [], hint: "toko" })] });
    await opened();
    expect(btn(/Lihat rencana|Show the plan/).disabled).toBe(true);
    const sel = document.querySelector("select")!;
    expect(sel.value).toBe("");
    fireEvent.change(sel, { target: { value: "=toko" } });
    expect(btn(/Lihat rencana|Show the plan/).disabled).toBe(false);
  });
  it("tanpa kunci dan backup lama: yang kurang dikatakan", async () => {
    plan = mk({ unlocked: false, missing: ["Worker dan cron tidak ada di backup ini."], tasks: [], sites: [site({ envs: [] })] });
    await opened();
    expect(text()).toMatch(/Worker dan cron tidak ada di backup ini\./);
    expect(text()).toMatch(/Kunci backup belum dimasukkan|No backup key entered/);
    expect(text()).toMatch(/masukkan kunci backup|enter the backup key/);
  });
  it("kunci yang cocok dikatakan, bukan hanya diam", async () => {
    plan = mk();
    await opened();
    expect(text()).toMatch(/Kunci cocok|The key works/);
    expect(text()).not.toMatch(/Kunci backup belum dimasukkan|No backup key entered/);
  });
  it("sebagian gagal: langkah, sebab, dan yang harus dilakukan tampil per situs", async () => {
    plan = mk({ run: { at: 1, ended: 2, sites: ["toko"], dbs: ["mariadb:toko"], tasks: [] }, databases: [db({ done: true, result: { status: "ok" } })], sites: [site({ result: { status: "fail", step: "build", error: "build gagal", fix: "Baca pesannya" } })] });
    await opened();
    expect(text()).toMatch(/1 berhasil, 1 gagal|1 succeeded, 1 failed/);
    expect(text()).toMatch(/Gagal di build|Failed at build/);
    expect(text()).toMatch(/Baca pesannya/);
  });

  it("pemulihan yang selesai selagi halaman ditinggal: hasilnya langsung tampil saat kembali, tetapi tidak selamanya", async () => {
    const now = Math.floor(Date.now() / 1000);
    const run = { at: now - 900, ended: now - 60, sites: ["toko"], dbs: [], tasks: [] };
    plan = mk({ run, sites: [site({ done: true, result: { status: "ok" } })] });
    list = mkList({ last: { id: "x", name: "20261223-023000", ...run } });
    render(<RestorePage />);
    expect(await screen.findByRole("heading", { name: /Hasil pemulihan|Restore result/ })).toBeTruthy();
    expect(posts).toHaveLength(0);
    cleanup();
    list = mkList({ last: { id: "x", name: "20261223-023000", ...run, at: now - 3 * 86400, ended: now - 2 * 86400 } });
    render(<RestorePage />);
    await waitFor(() => btn(/^(Periksa backup|Check backup)$/));
    expect(screen.queryByRole("heading", { name: /Hasil pemulihan|Restore result/ })).toBeNull();
  });

  it("pemeriksaan yang ditinggal tetap terlihat berjalan, lalu isinya tampil tanpa memeriksa ulang", async () => {
    list = mkList({ backups: [row({ name: "20261224-023000" }), row()] });
    jobs = [{ id: 9, status: "berjalan", output: "", action: "restore_check 20261223-023000" }];
    render(<RestorePage />);
    await waitFor(() => expect(btn(/^(Memeriksa…|Checking…)$/).disabled).toBe(true));
    await waitFor(() => expect((screen.getAllByRole("radio") as HTMLInputElement[]).map((r) => r.checked)).toEqual([false, true]));
    setJobs([{ ...jobs[0], status: "ok" }]);
    expect(await screen.findByRole("button", { name: /Lihat rencana|Show the plan/ })).toBeTruthy();
    expect(posts).toHaveLength(0);
  });

  it("pemeriksaan yang ditinggal lalu gagal: sebabnya tampil", async () => {
    jobs = [{ id: 9, status: "berjalan", output: "", action: "restore_check 20261223-023000" }];
    render(<RestorePage />);
    await waitFor(() => btn(/^(Memeriksa…|Checking…)$/));
    setJobs([{ ...jobs[0], status: "gagal", output: "lab: checksum tidak cocok: developer.tar.gz" }]);
    await waitFor(() => expect(text()).toMatch(/checksum/i));
    expect(btn(/^(Periksa backup|Check backup)$/).disabled).toBe(false);
  });
});
