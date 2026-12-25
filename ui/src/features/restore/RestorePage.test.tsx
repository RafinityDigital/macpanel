// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useSyncExternalStore } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { backupTime, extractKey, initialChoice, missingTools, outcomes, prune, unpaired, verdict, type BackupRow, type Kept, type Plan, type PlanDb, type PlanSite, type PlanTask, type RestoreList } from "./model";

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
import { setLang } from "../../i18n";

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

describe("selection rules", () => {
  it("the key is searched for in the pasted text, also when its lines are joined", () => {
    expect(extractKey(`# created: x# public key: age1abc${KEY}`)).toBe(KEY);
    expect(extractKey(` ${KEY}\n`)).toBe(KEY);
    expect(extractKey("salah")).toBe("salah"); // the server refuses it with the reason
    expect(extractKey("  ")).toBe("");
  });
  it("time from the folder name", () => {
    expect(backupTime("20261223-023000")).toBe(new Date(2026, 11, 23, 2, 30, 0).getTime() / 1000);
    expect(backupTime("lain")).toBe(0);
  });
  it("blocked or finished items are not selected, also after a reload", () => {
    const p = mk({ sites: [site(), site({ id: "a", blocked: "sudah ada" }), site({ id: "b", done: true })] });
    expect(initialChoice(p).sites).toEqual(["toko"]);
    expect(prune({ ...initialChoice(p), sites: ["toko", "a", "b"] }, p).sites).toEqual(["toko"]);
  });
  it("a database without a pair must be answered; 'without a site' is an answer", () => {
    const p = mk({ databases: [db({ how: "unknown", sites: [], hint: "toko" })] });
    const c = initialChoice(p);
    expect(unpaired(p, c)).toHaveLength(1);
    expect(unpaired(p, { ...c, pairs: { "mariadb:toko": "" } })).toHaveLength(0);
  });
  it("a missing tool only blocks when packages and build are selected", () => {
    const p = mk({ sites: [site({ needs: [{ what: "Composer", ok: false, must: false, fix: "", page: "php" }] })] });
    expect(missingTools(p, initialChoice(p))).toHaveLength(1);
    expect(missingTools(p, { ...initialChoice(p), build: false })).toHaveLength(0);
  });
  it("result: failures on top, and the verdict is honest", () => {
    const p = mk({ run: { at: 1, ended: 2, sites: ["toko"], dbs: ["mariadb:toko"], tasks: [] }, sites: [site({ result: { status: "ok" } })], databases: [db({ result: { status: "fail" } })] });
    expect(outcomes(p).map((o) => o.kind)).toEqual(["db", "site"]);
    expect(verdict(outcomes(p))).toBe("partial");
    const one = (status: "ok" | "todo" | "fail") => [{ kind: "site" as const, id: "a", name: "a", result: { status } }];
    expect([verdict(one("ok")), verdict(one("todo")), verdict(one("fail"))]).toEqual(["ok", "todo", "fail"]);
  });
});

describe("page", () => {
  it("backup disk not connected: names the disk and the steps, and what is not included still shows", async () => {
    list = mkList({ backups: [], active: { loc: "/Volumes/SSD - Ext", disk: "SSD - Ext", mounted: false } });
    render(<RestorePage />);
    await waitFor(() => expect(text()).toMatch(/SSD - Ext (belum terhubung|is not connected)/));
    btn(/Periksa lagi|Check again/);
    for (const w of [/Tailscale/, /DNS/, /2FA/, /sertifikat|certificate/, /Docker/]) expect(text()).toMatch(w);
  });
  it("a backup on a disconnected disk or an incomplete one shows with its reason and cannot be selected", async () => {
    list = mkList({ backups: [row({ available: false }), row({ name: "20261222-023000", complete: false })] });
    render(<RestorePage />);
    await waitFor(() => expect(document.querySelectorAll("input[type=radio]")).toHaveLength(2));
    expect([...document.querySelectorAll<HTMLInputElement>("input[type=radio]")].every((r) => r.disabled)).toBe(true);
    expect(text()).toMatch(/Disk tidak terhubung|Disk not connected/);
    expect(text()).toMatch(/terhenti sebelum selesai|stopped before it finished/);
    expect(screen.queryByRole("button", { name: /^(Periksa backup|Check backup)$/ })).toBeNull();
  });
  it("a partial backup can be selected and names the databases that are not in it", async () => {
    list = mkList({ backups: [row({ skipped: ["mariadb"] }), row({ name: "20261222-023000", skipped: [] })] });
    render(<RestorePage />);
    await waitFor(() => expect(document.querySelectorAll("input[type=radio]")).toHaveLength(2));
    const [part, whole] = [...document.querySelectorAll<HTMLInputElement>("input[type=radio]")];
    expect(part.disabled).toBe(false);
    expect(part.closest("label")!.textContent).toMatch(/Tidak memuat MariaDB|Does not include MariaDB/);
    expect(whole.closest("label")!.textContent).not.toMatch(/Tidak memuat|Does not include/);
  });
  it("damaged backup: the reason shows, the content does not", async () => {
    jobEnd = { status: "gagal", output: "Memeriksa 20261223-023000\nlab: backup rusak atau tidak lengkap: developer.tar.gz" };
    render(<RestorePage />);
    await waitFor(() => btn(/^(Periksa backup|Check backup)$/));
    fireEvent.click(btn(/^(Periksa backup|Check backup)$/));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/^backup rusak atau tidak lengkap: developer.tar.gz$/));
    expect(screen.queryByRole("button", { name: /Lihat rencana|Show the plan/ })).toBeNull();
  });
  it("the plan shows before agreeing; the key is sent once and then its field is empty", async () => {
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
  it("a database whose pair is unknown: asked, not guessed", async () => {
    plan = mk({ databases: [db({ how: "unknown", sites: [], hint: "toko" })] });
    await opened();
    expect(btn(/Lihat rencana|Show the plan/).disabled).toBe(true);
    const sel = document.querySelector("select")!;
    expect(sel.value).toBe("");
    fireEvent.change(sel, { target: { value: "=toko" } });
    expect(btn(/Lihat rencana|Show the plan/).disabled).toBe(false);
  });
  it("no key and an old backup: what is missing is stated", async () => {
    plan = mk({ unlocked: false, missing: ["Worker dan cron tidak ada di backup ini."], tasks: [], sites: [site({ envs: [] })] });
    await opened();
    expect(text()).toMatch(/Worker dan cron tidak ada di backup ini\./);
    expect(text()).toMatch(/Kunci backup belum dimasukkan|No backup key entered/);
    expect(text()).toMatch(/masukkan kunci backup|enter the backup key/);
  });
  it("a matching key is confirmed, not passed over in silence", async () => {
    plan = mk();
    await opened();
    expect(text()).toMatch(/Kunci cocok|The key works/);
    expect(text()).not.toMatch(/Kunci backup belum dimasukkan|No backup key entered/);
  });
  it("partly failed: the step, the reason and what to do show per site", async () => {
    plan = mk({ run: { at: 1, ended: 2, sites: ["toko"], dbs: ["mariadb:toko"], tasks: [] }, databases: [db({ done: true, result: { status: "ok" } })], sites: [site({ result: { status: "fail", step: "build", error: "build gagal", fix: "Baca pesannya" } })] });
    await opened();
    expect(text()).toMatch(/1 berhasil, 1 gagal|1 succeeded, 1 failed/);
    expect(text()).toMatch(/Gagal di build|Failed at build/);
    expect(text()).toMatch(/Baca pesannya/);
  });

  it("a restore that finished while the page was left: its result shows right away on return, but not forever", async () => {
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

  it("a check that was left still shows as running, then its content shows without checking again", async () => {
    list = mkList({ backups: [row({ name: "20261224-023000" }), row()] });
    jobs = [{ id: 9, status: "berjalan", output: "", action: "restore_check 20261223-023000" }];
    render(<RestorePage />);
    await waitFor(() => expect(btn(/^(Memeriksa…|Checking…)$/).disabled).toBe(true));
    await waitFor(() => expect((screen.getAllByRole("radio") as HTMLInputElement[]).map((r) => r.checked)).toEqual([false, true]));
    setJobs([{ ...jobs[0], status: "ok" }]);
    expect(await screen.findByRole("button", { name: /Lihat rencana|Show the plan/ })).toBeTruthy();
    expect(posts).toHaveLength(0);
  });

  it("a check that was left and then failed: the reason shows", async () => {
    jobs = [{ id: 9, status: "berjalan", output: "", action: "restore_check 20261223-023000" }];
    render(<RestorePage />);
    await waitFor(() => btn(/^(Memeriksa…|Checking…)$/));
    setJobs([{ ...jobs[0], status: "gagal", output: "lab: checksum tidak cocok: developer.tar.gz" }]);
    await waitFor(() => expect(text()).toMatch(/checksum/i));
    expect(btn(/^(Periksa backup|Check backup)$/).disabled).toBe(false);
  });
});

describe("replacing what is already on this Mac", () => {
  const here = () => mk({ secrets: true, unlocked: false, sites: [site({ exists: true, envs: [] }), site({ id: "blog", name: "blog", folder: "blog", dbs: [] })], databases: [db({ exists: true })], tasks: [] });
  const box = (name: RegExp) => screen.getByRole("checkbox", { name }) as HTMLInputElement;
  beforeEach(() => {
    setLang("id");
    plan = here();
  });

  it("is never ticked by itself, says what ticking it does, and is sent as a replacement", async () => {
    await opened();
    expect(box(/^toko\.lab/).checked).toBe(false);
    expect(box(/^toko\.lab/).disabled).toBe(false);
    expect(box(/^toko Sudah|^tokoSudah/).checked).toBe(false);
    expect(box(/^blog/).checked).toBe(true);
    expect(screen.getAllByText(/^Yang sudah ada di Mac ini tidak tercentang/)).toHaveLength(2); // once per card, not on every row
    fireEvent.click(box(/^blog/));
    fireEvent.click(box(/^toko\.lab/));
    expect(text()).toContain("Berkas yang sekarang disimpan dulu");
    expect(text()).toContain("Hanya berkasnya yang diganti."); // files and data of two different moments: say so before, not after
    fireEvent.click(box(/^toko Sudah|^tokoSudah/));
    expect(text()).not.toContain("Hanya berkasnya yang diganti.");
    fireEvent.click(btn(/Lihat rencana/));
    const d = screen.getByRole("dialog").textContent ?? "";
    expect(d).toContain("Simpan versi yang sekarang");
    expect(d).toContain("Ganti berkas situs yang sudah ada: toko");
    expect(d).toContain("Ganti isi database yang sudah ada: toko");
    expect(d).toContain("versi yang sekarang dipasang lagi");
    expect(d).not.toContain("Kunci backup belum dimasukkan"); // the current .env stays, so no key is needed
    expect(d).not.toContain("Daftarkan alamat");
    fireEvent.click(btn(/Pulihkan 2 item/));
    await waitFor(() => expect(posts.at(-1)).toEqual({ u: "/api/restore/run", b: expect.objectContaining({ sites: ["toko"], dbs: ["mariadb:toko"], replace: ["toko", "mariadb:toko"] }) }));
  });

  it("a site that was restored before can be chosen again", async () => {
    plan = mk({ sites: [site({ exists: true, done: true })], databases: [], tasks: [] });
    await opened();
    expect(box(/^toko\.lab/).disabled).toBe(false);
    expect(box(/^toko\.lab/).checked).toBe(false);
  });

  const kept = (o: Partial<Kept> = {}): Kept => ({ id: "toko.20261225-140000", name: "toko", at: 5, what: "before", backup: "20261223-023000", stopped: false, kb: 2048, folder: true, dbs: [{ name: "toko", label: "MariaDB 11.8", ok: true }], ...o });

  it("a kept version can be put back after a question, and the list follows", async () => {
    list = mkList({ kept: [kept()] });
    render(<RestorePage />);
    await screen.findByText("Versi yang disimpan");
    expect(text()).toMatch(/waktu-5 · berkas 2[.,]?\d* MB · database toko \(MariaDB 11\.8\)/);
    fireEvent.click(btn(/^Kembalikan/));
    expect(posts).toEqual([]);
    expect(screen.getByRole("dialog").textContent).toContain("bisa ditukar lagi");
    list = mkList({ kept: [kept({ what: "backup" })] });
    fireEvent.click(screen.getByRole("dialog").querySelector(".btn-primary")!);
    await waitFor(() => expect(posts).toEqual([{ u: "/api/restore/kept", b: { id: "toko.20261225-140000", action: "undo", lang: "id" } }]));
    expect(await screen.findByText("toko sudah dikembalikan.")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(text()).toContain("Dari backup");
  });

  it("deleting one asks for its name; an interrupted one warns that it may be the only complete copy", async () => {
    list = mkList({ kept: [kept({ stopped: true })] });
    render(<RestorePage />);
    expect(await screen.findByText("Terputus")).toBeTruthy();
    fireEvent.click(btn(/^Hapus/));
    const d = screen.getByRole("dialog");
    expect(d.textContent).toContain("satu-satunya salinan yang lengkap");
    const go = d.querySelector(".btn-danger") as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(d.querySelector("input")!, { target: { value: "toko" } });
    list = mkList({ kept: [] });
    fireEvent.click(go);
    await waitFor(() => expect(posts.at(-1)?.b).toEqual({ id: "toko.20261225-140000", action: "forget", lang: "id" }));
    expect(await screen.findByText("Versi toko yang disimpan sudah dihapus.")).toBeTruthy();
  });

  it("a failure shows the reason of the job, and a version without its dump cannot be put back", async () => {
    list = mkList({ kept: [kept(), kept({ id: "blog.20261225-140001", name: "blog", dbs: [{ name: "blog", label: "MySQL", ok: false }] })] });
    jobEnd = { status: "gagal", output: "lab: disk penuh" };
    render(<RestorePage />);
    await screen.findByText("Versi yang disimpan");
    const [a, b] = screen.getAllByRole("button", { name: /^Kembalikan/ }) as HTMLButtonElement[];
    expect([a.disabled, b.disabled]).toEqual([false, true]);
    expect(text()).toContain("Dump database blog sudah dihapus");
    fireEvent.click(a);
    fireEvent.click(screen.getByRole("dialog").querySelector(".btn-primary")!);
    expect(await screen.findByText(/disk penuh/)).toBeTruthy();
  });
});
