// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../i18n";
import { setRole } from "../role";

type Row = { name: string; status: string; pid: string; exit: string; schedule: string; cmd: string; old_name?: number[] };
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

describe("Workers and cron page", () => {
  beforeEach(() => { setLang("id"); posts.length = 0; rows = { worker: [W, { ...W, name: "toko-sync", status: "jalan", pid: "9", exit: "-" }], job: [J, { ...J, name: "laporan", exit: "0" }, { ...J, name: "baru", exit: "-", schedule: "every 5m" }] }; });
  afterEach(() => { cleanup(); setLang("id"); setRole("admin"); });

  it("a dead worker is not called Scheduled: it says Stopped, with the exit code and where to look for the cause", async () => {
    render(<Tasks />);
    const r = await rowOf("toko-queue");
    expect(r.textContent).not.toContain("Terjadwal");
    expect(within(r).getByText("Berhenti").className).toContain("chip-bad");
    expect(r.textContent).toContain("Gagal (kode 1)");
    expect(r.textContent).toMatch(/Dinyalakan lagi otomatis.*Log/);
    expect(within(await rowOf("toko-sync")).getByText("Berjalan")).toBeTruthy();
  });

  it("cron: waiting for the schedule is normal, the result of the last run is written in words, and failed ones can be filtered", async () => {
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

  it("a task macOS did not load: the consequence and the way out are named, for workers and for cron", async () => {
    rows = { worker: [{ ...W, status: "tidak dimuat", exit: "-" }], job: [{ ...J, status: "tidak dimuat", exit: "-" }] };
    for (const [sub, name] of [["worker", "toko-queue"], ["job", "bersih"]] as const) {
      render(<Tasks sub={sub} />);
      const r = await rowOf(name);
      expect(within(r).getByText("Tidak dimuat").className).toContain("chip-bad");
      expect(r.textContent).toMatch(/tidak berjalan.*login lagi/);
      cleanup();
    }
  });

  it("changing tabs through the address or the Back button: a message about a worker does not follow to the cron tab", async () => {
    const { rerender } = render(<Tasks sub="worker" />);
    fireEvent.click(await screen.findByRole("button", { name: /^Mulai ulang toko-queue/ }));
    expect(await screen.findByText(/^toko-queue dimulai ulang/)).toBeTruthy();
    rerender(<Tasks sub="job" />);
    await rowOf("bersih");
    expect(screen.queryByText(/^toko-queue dimulai ulang/)).toBeNull();
  });

  it("a cron job is run now, a worker is restarted: one route, two words that fit the meaning", async () => {
    render(<Tasks sub="job" />);
    fireEvent.click(await screen.findByRole("button", { name: "Jalankan bersih sekarang" }));
    await waitFor(() => expect(posts).toEqual(["/api/tasks/job/bersih/restart"]));
    expect(await screen.findByText(/bersih dijalankan di luar jadwal/)).toBeTruthy();
    cleanup();
    render(<Tasks />);
    expect(await screen.findByRole("button", { name: "Mulai ulang toko-queue" })).toBeTruthy();
  });

  it("form: every installed PHP version can be chosen, including 8.2, which the server accepts; without a choice the version really used is named", async () => {
    render(<Tasks sub="job" />);
    fireEvent.click(screen.getAllByRole("button", { name: /Tambah cron job/ })[0]);
    const dlg = await screen.findByRole("dialog");
    await waitFor(() => expect(within(dlg).getByRole("option", { name: "8.2" })).toBeTruthy());
    expect(within(dlg).queryByRole("option", { name: "8.5" })).toBeNull();
    expect(within(dlg).getByRole("option", { name: "Otomatis (di luar folder situs: 8.4)" })).toBeTruthy();
  });

  it("form: a disabled Create says what is missing, and Enter goes to the first empty field without sending anything", async () => {
    render(<Tasks sub="job" />);
    fireEvent.click(screen.getAllByRole("button", { name: /Tambah cron job/ })[0]);
    const dlg = await screen.findByRole("dialog");
    const go = within(dlg).getByRole("button", { name: "Buat" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    expect(document.getElementById(go.getAttribute("aria-describedby")!)!.textContent).toBe("Belum lengkap: nama, folder kerja, skrip.");
    expect(dlg.querySelectorAll("[aria-invalid=true]").length).toBe(0); // empty is not wrong
    fireEvent.change(within(dlg).getByLabelText("Nama"), { target: { value: "malam" } });
    fireEvent.keyDown(within(dlg).getByLabelText("Nama"), { key: "Enter" });
    expect(document.activeElement).toBe(within(dlg).getByLabelText("Folder kerja"));
    expect(posts).toEqual([]);
  });

  it("schedule form: the crontab equivalent for those used to crontab, and an explanation that every N minutes is not wall-clock time", async () => {
    render(<Tasks sub="job" />);
    fireEvent.click(screen.getAllByRole("button", { name: /Tambah cron job/ })[0]);
    const dlg = await screen.findByRole("dialog");
    expect(dlg.textContent).toContain("bukan menurut jam dinding");
    fireEvent.change(within(dlg).getByLabelText("Pola"), { target: { value: "daily" } });
    expect(dlg.textContent).toContain("Setiap hari pukul 03:00");
    expect(dlg.textContent).toContain("Sama dengan crontab: 0 3 * * *");
    fireEvent.change(within(dlg).getByLabelText("Pola"), { target: { value: "custom" } });
    fireEvent.change(within(dlg).getByLabelText("Ekspresi cron"), { target: { value: "*/5 * * * * cd /srv/www && php artisan schedule:run" } });
    expect(dlg.textContent).not.toContain("satu baris crontab utuh"); // still typing
    fireEvent.blur(within(dlg).getByLabelText("Ekspresi cron"));
    expect(dlg.textContent).toContain("satu baris crontab utuh");
  });

  it("a task that still calls lab is named with its lines, in both languages; the others give no notice", async () => {
    rows.job = [{ ...J, old_name: [3, 7] }, { ...J, name: "cadang", cmd: "/opt/homebrew/bin/lab backup run", old_name: [0] }, { ...J, name: "laporan" }];
    render(<Tasks sub="job" />);
    const box = await screen.findByText(/nama lama perintah macpanel/);
    const note = box.textContent!;
    expect(note).toMatch(/^Gagal sejak versi 1\.13\.0/);
    expect(box.getAttribute("role")).toBe("alert");
    expect(note).toContain("bersih (baris 3, 7)");
    expect(note).toContain("macpanel job edit cadang --cmd");
    expect(note).not.toContain("laporan");
    cleanup();
    setLang("en");
    rows.job = [{ ...J, old_name: [3] }];
    render(<Tasks sub="job" />);
    expect((await screen.findByText(/the old name of the macpanel command/)).textContent).toContain("bersih (line 3)");
    cleanup();
    rows.job = [J];
    render(<Tasks sub="job" />);
    await rowOf("bersih");
    expect(screen.queryByText(/old name of the macpanel command/)).toBeNull();
  });

  it("a read-only account gets no Log button, because the server keeps these logs for admins", async () => {
    for (const [role, n] of [["admin", 1], ["viewer", 0]] as const) {
      setRole(role);
      render(<Tasks />);
      expect(within(await rowOf("toko-queue")).queryAllByRole("button", { name: /^Log/ })).toHaveLength(n);
      cleanup();
    }
  });
});
