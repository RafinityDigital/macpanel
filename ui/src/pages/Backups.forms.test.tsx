// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../i18n";

const now = Math.floor(Date.now() / 1000);
const row = (name: string, d: number) => ({ name, at: now - d * 86400, size: 5e8, files: ["SHA256SUMS"], loc: "internal", available: true });
let backups: ReturnType<typeof row>[];
let cfg = { time: "02:30", keep: 7, days: 0, extra_days: 0, enabled: true, every_days: 1 };
let tracked: { id: number; status: string; action: string }[] = [];
const posts: { u: string; b: unknown }[] = [];
let jobCb: ((j: { status: string; output: string }) => void) | null = null;
vi.mock("../api", () => ({
  get: async (u: string) => {
    if (u === "/api/backups") return { backups, active: "internal", offsite: true };
    if (u === "/api/backups/locations") return { active: "internal", locations: [] };
    if (u === "/api/backups/config") return cfg;
    if (u === "/api/backups/folders") return { folders: [], max: 20 };
    if (u === "/api/restore/drill") return { every: 7, last: null, running: false };
    if (u === "/api/repos") return { at: 1, repos: [], roots: [] };
    if (u === "/api/backups/secrets") return { key: "", ok: false, installed: true };
    if (u === "/api/backups/extras") return { db: { count: 0, kb: 0, oldest: 0 }, restore: { count: 0, kb: 0, oldest: 0 }, retired: { kb: 0, note: "" } };
    if (u.startsWith("/api/backups/prune-preview")) return { keep: 1, days: 0, kept: 1, remove: [{ name: "b2", reason: "melebihi 1 backup terakhir", kb: 10 }, { name: "b3", reason: "lebih tua dari 30 hari", kb: 10 }] };
    return {};
  },
  post: async (u: string, b: unknown) => {
    posts.push({ u, b });
    if (u === "/api/backups/config") cfg = { ...cfg, ...(b as object) };
    return { job: 7 };
  },
  errText: (e: unknown) => String(e),
  getRole: () => "admin",
  fmtTime: (n: number) => `t${n}`,
}));
vi.mock("../jobs", async (orig) => ({
  ...(await orig<typeof import("../jobs")>()),
  trackJob: (_i: number, _l: string, cb: (j: { status: string; output: string }) => void) => { jobCb = cb; },
  useTrackedJobs: () => tracked,
}));

import { openTab, renderBackups } from "./backups.testkit";

const card = (h: RegExp) => screen.getByRole("heading", { name: h }).closest("section") as HTMLElement;
const show = async () => {
  renderBackups();
  await waitFor(() => expect(document.querySelector("table.tbl tbody tr")).toBeTruthy());
};
const schedule = async () => {
  await openTab("isi");
  await within(card(/^Jadwal|^Schedule/)).findByRole("checkbox");
  return document.querySelector<HTMLInputElement>("input[type=number][max='60']")!;
};
const cleanup60 = async () => {
  await openTab("bersihkan");
  return waitFor(() => { const i = document.querySelector<HTMLInputElement>("input[type=number][max='60']"); expect(i).toBeTruthy(); return i!; });
};

describe("forms on the Backups page", () => {
  beforeEach(() => { setLang("id"); posts.length = 0; tracked = []; jobCb = null; backups = [row("b9", 1), row("b2", 2), row("b3", 40)]; cfg = { ...cfg, keep: 7 }; });
  afterEach(() => { cleanup(); setLang("id"); });

  it("a number can be cleared and filled in again; the old value does not come back while typing", async () => {
    await show();
    for (const open of [schedule, cleanup60]) {
      const k = await open();
      fireEvent.change(k, { target: { value: "" } });
      expect(k.value).toBe("");
      fireEvent.change(k, { target: { value: "12" } });
      expect(k.value).toBe("12");
    }
  });

  it("a saved schedule is used by the Clean up old backups card right away", async () => {
    await show();
    const sched = await schedule();
    fireEvent.change(sched, { target: { value: "3" } });
    fireEvent.submit(sched.closest("form")!);
    await waitFor(() => expect(posts.map((p) => p.u)).toEqual(["/api/backups/config"]));
    const clean = await cleanup60();
    await waitFor(() => expect(clean.value).toBe("3"));
  });

  it("a backup still running from an earlier visit cannot be started twice", async () => {
    tracked = [{ id: 7, status: "berjalan", action: "backup_run lokal" }];
    await show();
    expect((document.querySelector(".page-actions .btn-primary") as HTMLButtonElement).disabled).toBe(true);
  });

  it("a failed backup: only the reason, not the whole log", async () => {
    await show();
    fireEvent.click(document.querySelector(".page-actions .btn-primary")!);
    await waitFor(() => expect(jobCb).toBeTruthy());
    jobCb!({ status: "gagal", output: "menyalin situs a\nmenyalin situs b\nlab: disk penuh\n" });
    const a = await screen.findByText("disk penuh");
    expect(a.textContent).not.toContain("menyalin");
  });

  it("selected items that are no longer in the list are not deleted", async () => {
    await show();
    for (const n of ["b2", "b3"]) fireEvent.click(screen.getByRole("checkbox", { name: new RegExp(n) }));
    expect(screen.getByRole("button", { name: /terpilih.*2|2.*terpilih|Hapus.*2/ })).toBeTruthy();
    backups = backups.slice(0, 2);
    const { refreshAll } = await import("../refresh");
    await refreshAll();
    await waitFor(() => expect(document.querySelectorAll("table.tbl tbody tr")).toHaveLength(2));
    expect(screen.getByRole("button", { name: /terpilih.*1|1.*terpilih|Hapus.*1/ })).toBeTruthy();
  });

  it("English: the preview reasons and the confirmation word are translated too", async () => {
    setLang("en");
    await show();
    await openTab("bersihkan");
    fireEvent.click(await screen.findByRole("button", { name: /Preview/ }));
    await screen.findByText("beyond the 1 most recent");
    expect(screen.getByText("older than 30 days")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^Delete 2/ }));
    expect(within(screen.getByRole("dialog")).getByPlaceholderText("delete")).toBeTruthy();
  });
});
