// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { refreshAll } from "../refresh";

const job = (id: number, status = "ok") => ({ id, at: id, started: id, ended: id, action: `tes ${id}`, status, user: "admin", code: 0, size: 1 });
let all: ReturnType<typeof job>[];
let down = false;
let auditGets = 0;
vi.mock("../api", () => ({
  get: async (u: string) => {
    if (down) throw new Error("putus");
    const p = new URL(u, "http://x");
    if (p.pathname === "/api/audit") { auditGets++; return { rows: [], next: 0, total: 0 }; }
    if (p.pathname !== "/api/jobs") return {};
    const limit = Number(p.searchParams.get("limit"));
    const cur = Number(p.searchParams.get("cursor") ?? 0);
    const rows = all.filter((j) => !cur || j.id < cur).slice(0, limit);
    const last = rows[rows.length - 1]?.id ?? 0;
    return { rows, next: all.some((j) => j.id < last) ? last : 0, total: all.length };
  },
  post: async () => ({}),
  getRole: () => "viewer",
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => `t${n}`,
}));

import Activity from "./Activity";

const rows = () => document.querySelectorAll(".job-table tbody tr").length;

beforeEach(() => { down = false; auditGets = 0; });
afterEach(() => { vi.useRealTimers(); cleanup(); });

it("selama ada proses berjalan, daftar yang sudah dimuat lebih banyak tidak menyusut lagi", async () => {
  all = Array.from({ length: 70 }, (_, i) => job(70 - i));
  all[0].status = "berjalan";
  vi.useFakeTimers({ shouldAdvanceTime: true });
  render(<Activity />);
  await waitFor(() => expect(rows()).toBeGreaterThan(0));
  const first = rows();
  fireEvent.click(document.querySelector(".pager button")!);
  await waitFor(() => expect(rows()).toBeGreaterThan(first));
  const loaded = rows();
  all = [job(71, "berjalan"), { ...all[0], status: "ok" }, ...all.slice(1)];
  await act(() => vi.advanceTimersByTimeAsync(3100));
  expect(rows()).toBe(loaded + 1);
  expect(document.querySelectorAll(".job-table .job-name")[0].textContent).toContain("71");
});

it("Muat ulang di bilah atas ikut memuat Aktivitas, dan yang gagal tidak menghapus daftar", async () => {
  all = [job(2), job(1)];
  render(<Activity />);
  await waitFor(() => expect(rows()).toBe(2));
  const before = auditGets;
  all = [job(3), ...all];
  await act(async () => { await refreshAll(); });
  expect(auditGets).toBe(before + 1);
  await waitFor(() => expect(rows()).toBe(3));
  down = true;
  await act(async () => { await refreshAll(); });
  expect((await screen.findAllByRole("alert")).length).toBeGreaterThan(0);
  expect(rows()).toBe(3);
});

it("selama memuat atau saat gagal, jumlahnya belum diketahui: jangan menulis Kosong", async () => {
  all = [];
  down = true;
  render(<Activity />);
  const said = () => [...document.querySelectorAll(".list-tools [role=status]")].map((e) => e.textContent).join("|");
  expect(said()).not.toMatch(/Kosong/);
  await waitFor(() => expect(document.querySelector(".state-bad")).toBeTruthy());
  expect(said()).not.toMatch(/Kosong/);
});
