// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useSyncExternalStore } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const row = (name: string, extra: Record<string, unknown> = {}) => ({ kind: "tool", source: "homebrew", name, from: "1.0", to: "1.1", pinned: false, major: false, upgradable: true, target: name, note: "", auto: false, auto_reason: "unknown", ...extra });
const PLAN = { target: "gh", requested: [{ name: "gh", from: "1.0", to: "1.1" }], dependents: [{ name: "krb5", from: "1.22.3", to: "1.22.5" }], pinned: [], restart: ["php"], skipped: [], notes: [], databases: [], backup: { ok: true, loc: "", last: 1 } };
const AUTO = { enabled: true, mode: "install", every: "weekly", day: "sun", time: "04:00", now: 100, state: "on", next: 200, missed: 0, retry: 0, waiting: [], waiting_why: "", hold: null, last: null, backup_ok: true, log: "~/x.log" };

let updates: unknown[] = [];
let plan: Record<string, unknown> = PLAN;
let auto: Record<string, unknown> = AUTO;
let jobs: { id: number; status: string; action: string }[] = [];
const subs = new Set<() => void>();
const setJobs = (j: typeof jobs) => act(() => { jobs = j; subs.forEach((f) => f()); });
const gets: string[] = [];
const posts: { url: string; body: any }[] = [];

vi.mock("../api", () => ({
  get: async (u: string) => {
    gets.push(u);
    if (u.startsWith("/api/updates/plan")) return plan;
    if (u === "/api/updates/auto") return auto;
    return { updates, pins: [], errors: [], checked: 0 };
  },
  post: async (url: string, body?: unknown) => {
    posts.push({ url, body });
    return { job: 7 };
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
  fmtTime: (n: number) => `T${n}`,
}));
vi.mock("../jobs", () => ({
  isActive: (s: string) => s === "antre" || s === "berjalan",
  trackJob: () => {},
  useTrackedJobs: () => useSyncExternalStore((cb) => { subs.add(cb); return () => subs.delete(cb); }, () => jobs),
}));

import Updates from "./Updates";

const btn = (re: RegExp) => screen.getAllByRole("button").find((b) => re.test((b.textContent ?? "").trim())) as HTMLButtonElement;

beforeEach(() => {
  updates = [row("gh", { auto: true, auto_reason: "" })];
  plan = PLAN;
  auto = AUTO;
  jobs = [];
  gets.length = posts.length = 0;
});
afterEach(cleanup);

describe("dialog pembaruan", () => {
  const open = async () => {
    render(<Updates />);
    await waitFor(() => expect(btn(/^Upgrade gh$/)).toBeTruthy());
    fireEvent.click(btn(/^Upgrade gh$/));
    const d = await screen.findByRole("dialog");
    fireEvent.change(within(d).getByPlaceholderText("gh"), { target: { value: "gh" } });
    return d;
  };
  const go = (d: HTMLElement) => within(d).getAllByRole("button").find((b) => /^Upgrade$/.test((b.textContent ?? "").trim())) as HTMLButtonElement;

  it("what else changes and the services that are restarted are shown before it can be confirmed", async () => {
    const d = await open();
    await waitFor(() => expect(go(d).disabled).toBe(false));
    expect(d.textContent).toContain("krb5 1.22.3 → 1.22.5");
    expect(d.textContent).toContain("Layanan yang dimulai ulang (1)");
    expect(d.textContent).toContain("Backup dibuat dulu");
  });

  it("without a backup disk: a box must be ticked, and that consent is sent along", async () => {
    plan = { ...PLAN, backup: { ok: false, loc: "Disk", last: 0 } };
    const d = await open();
    const box = (await within(d).findByRole("checkbox")) as HTMLInputElement;
    expect(go(d).disabled).toBe(true);
    expect(d.textContent).not.toContain("Backup dibuat dulu");
    fireEvent.click(box);
    fireEvent.click(go(d));
    await waitFor(() => expect(posts[0]?.body).toMatchObject({ target: "gh", no_backup: true }));
  });

  it("touches a database without a backup disk: cannot be approved", async () => {
    plan = { ...PLAN, databases: ["mysql@8.4"], backup: { ok: false, loc: "Disk", last: 0 } };
    const d = await open();
    await waitFor(() => expect(d.textContent).toContain("mysql@8.4"));
    expect(within(d).queryByRole("checkbox")).toBeNull();
    expect(go(d).disabled).toBe(true);
  });
});

describe("list", () => {
  it("a row held by a pin gives the reason, without an Upgrade button", async () => {
    updates = [row("php", { kind: "runtime", upgradable: false, note: "blocked", blocked_libs: ["krb5"], blocked_by: ["postgresql@17"] })];
    render(<Updates />);
    await screen.findByText(/krb5, yang dipakai postgresql@17/);
    expect(btn(/^Upgrade/)).toBeUndefined();
  });

  it("a target that is running cannot be clicked again; the list is reloaded when it finishes", async () => {
    render(<Updates />);
    await waitFor(() => expect(btn(/^Upgrade gh$/)).toBeTruthy());
    setJobs([{ id: 1, status: "antre", action: "update_apply gh" }]);
    expect(btn(/^Antre gh$/).disabled).toBe(true);
    setJobs([{ id: 1, status: "berjalan", action: "update_apply gh" }]);
    expect(gets.filter((u) => u === "/api/updates")).toHaveLength(1);
    setJobs([{ id: 1, status: "ok", action: "update_apply gh" }]);
    await waitFor(() => expect(gets.filter((u) => u === "/api/updates")).toHaveLength(2));
    expect(gets).not.toContain("/api/updates?fresh=1"); // the server has taken it out of the list, so nobody waits for a new check
  });

  it("the automatic-install reason is only shown while automatic install is on", async () => {
    updates = [row("gh", { auto: true, auto_reason: "" }), row("git", { auto_reason: "shared", auto_names: ["php"] })];
    render(<Updates />);
    await screen.findByText("Dipasang otomatis pada jadwal berikutnya.");
    expect(screen.getByText("Tidak otomatis: dipakai juga oleh php.")).toBeTruthy();
    cleanup();
    auto = { ...AUTO, backup_ok: false };
    render(<Updates />);
    await screen.findByText("Tidak otomatis: aman, tetapi belum ada backup baru.");
    cleanup();
    auto = { ...AUTO, enabled: false, state: "off" };
    render(<Updates />);
    await waitFor(() => expect(btn(/^Upgrade gh$/)).toBeTruthy());
    expect(screen.queryByText(/otomatis pada jadwal/)).toBeNull();
  });
});

describe("automatic updates card", () => {
  it("off by default, and its switch sends the complete settings", async () => {
    auto = { ...AUTO, enabled: false, state: "off" };
    render(<Updates />);
    const sw = await screen.findByRole("switch");
    expect(sw.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(sw);
    await waitFor(() => expect(posts[0]).toEqual({ url: "/api/updates/auto", body: { enabled: true, mode: "install", every: "weekly", day: "sun", time: "04:00" } }));
  });

  it.each([
    [{ state: "waiting_network", missed: 5, retry: 6 }, /tidak ada internet.*T6/],
    [{ state: "postponed", missed: 5, retry: 6, waiting_why: "busy" }, /pekerjaan paket atau backup lain/],
    [{ state: "postponed", missed: 5, retry: 6, waiting_why: "services", waiting: ["nginx"] }, /layanan nginx sedang bermasalah/],
    [{ state: "catching_up", missed: 5 }, /T5 terlewat/],
    [{ state: "broken" }, /Penjadwalnya tidak berjalan/],
    [{ state: "running" }, /Sedang berjalan/],
    [{ backup_ok: false }, /Belum ada backup baru/],
    [{}, /Belum pernah berjalan/],
  ])("the state %o is explained", async (change, re) => {
    auto = { ...AUTO, ...change };
    render(<Updates />);
    expect((await screen.findAllByText(re)).length).toBeGreaterThan(0);
  });

  it("a failure holds installs until they are resumed by hand", async () => {
    auto = { ...AUTO, hold: { at: 1, name: "gh" }, last: { id: 3, at: 1, ended: 2, late: true, mode: "install", result: "failed", why: "", installed: [], failed: { name: "gh", from: "1.0", to: "1.1", why: "partial" }, skipped: [{ name: "php", from: "1", to: "2", reason: "runtime" }, { name: "go", from: "1", to: "2", reason: "runtime" }], errors: [] } };
    render(<Updates />);
    await screen.findByText(/gh gagal diperbarui/);
    expect(screen.getByText(/dikejar setelah terlewat/)).toBeTruthy();
    expect(screen.getByText("php 1 → 2, go 1 → 2")).toBeTruthy();
    fireEvent.click(btn(/lanjutkan/));
    await waitFor(() => expect(posts[0]?.url).toBe("/api/updates/auto/ack"));
  });

  it("the schedule can be changed; the day field disappears when it runs every day", async () => {
    render(<Updates />);
    await waitFor(() => expect(btn(/^Ubah$/)).toBeTruthy());
    fireEvent.click(btn(/^Ubah$/));
    expect(screen.getByLabelText("Hari")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Jadwal"), { target: { value: "daily" } });
    expect(screen.queryByLabelText("Hari")).toBeNull();
    fireEvent.change(screen.getByLabelText("Yang dilakukan"), { target: { value: "notify" } });
    fireEvent.change(screen.getByLabelText("Jam"), { target: { value: "05:30" } });
    fireEvent.click(btn(/^Simpan$/));
    await waitFor(() => expect(posts[0]?.body).toEqual({ enabled: true, mode: "notify", every: "daily", day: "sun", time: "05:30" }));
  });
});
