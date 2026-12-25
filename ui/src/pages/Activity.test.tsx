// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { refreshAll } from "../refresh";

const job = (id: number, status = "ok") => ({ id, at: id, started: id, ended: id, action: `tes ${id}`, status, user: "admin", code: 0, size: 1 });
let all: ReturnType<typeof job>[];
let down = false;
let auditGets = 0;
let role = "viewer";
const asked: string[] = [];
vi.mock("../api", () => ({
  get: async (u: string) => {
    if (down) throw new Error("putus");
    const p = new URL(u, "http://x");
    if (p.pathname === "/api/audit") { auditGets++; return { rows: [], next: 0, total: 0 }; }
    if (p.pathname !== "/api/jobs") return {};
    asked.push(p.searchParams.get("q") ?? "");
    const limit = Number(p.searchParams.get("limit"));
    const cur = Number(p.searchParams.get("cursor") ?? 0);
    const rows = all.filter((j) => !cur || j.id < cur).slice(0, limit);
    const last = rows[rows.length - 1]?.id ?? 0;
    return { rows, next: all.some((j) => j.id < last) ? last : 0, total: all.length };
  },
  post: async () => ({}),
  getRole: () => role,
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => `t${n}`,
}));

import Activity from "./Activity";
import { setLang } from "../i18n";

const rows = () => document.querySelectorAll(".job-table tbody tr").length;

beforeEach(() => { down = false; auditGets = 0; role = "viewer"; asked.length = 0; setLang("id"); });
afterEach(() => { vi.useRealTimers(); cleanup(); setLang("id"); });

it("a shortcut sends the server code without showing it in the search field; typing releases the shortcut", async () => {
  all = [job(2, "gagal"), job(1)];
  setLang("en");
  render(<Activity />);
  await waitFor(() => expect(rows()).toBe(2));
  const box = screen.getByLabelText("Search jobs") as HTMLInputElement;
  const group = screen.getByRole("group", { name: "Job status shortcuts" });
  const tab = (name: string) => within(group).getByRole("button", { name });
  fireEvent.click(tab("Failed"));
  await waitFor(() => expect(asked).toContain("gagal"));
  expect(tab("Failed").getAttribute("aria-pressed")).toBe("true");
  expect(box.value).toBe("");
  fireEvent.change(box, { target: { value: "backup" } });
  expect(box.value).toBe("backup");
  expect(tab("Failed").getAttribute("aria-pressed")).toBe("false");
  await waitFor(() => expect(asked).toContain("backup"));
  expect(asked).not.toContain("gagalbackup");
});

it("the result of a deletion is shown in the Jobs card, not at the top of the page, which can be several screens above it", async () => {
  role = "admin";
  all = [job(2, "gagal"), job(1)];
  render(<Activity />);
  await waitFor(() => expect(rows()).toBe(2));
  fireEvent.click(screen.getByRole("button", { name: /Hapus riwayat.*tes 2/ }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Hapus" }));
  const said = await screen.findByText("1 riwayat pekerjaan dihapus.");
  expect(said.closest(".act-note")?.closest(".card")).toBe(document.querySelector(".job-table")?.closest(".card"));
});

it("while a process is running, a list that has loaded more rows does not shrink again", async () => {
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

it("Reload in the top bar also loads Activity, and a failure does not clear the list", async () => {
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

it("while loading or after a failure the count is not known yet: does not say Empty", async () => {
  all = [];
  down = true;
  render(<Activity />);
  const said = () => [...document.querySelectorAll(".list-tools [role=status]")].map((e) => e.textContent).join("|");
  expect(said()).not.toMatch(/Kosong/);
  await waitFor(() => expect(document.querySelector(".state-bad")).toBeTruthy());
  expect(said()).not.toMatch(/Kosong/);
});
