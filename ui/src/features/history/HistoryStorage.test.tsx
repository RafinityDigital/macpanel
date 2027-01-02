// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const tbl = (id: string, rows: number, oldest: number, keep: number, min: number, kmin: number, editable: boolean) => ({ id, rows, oldest, keep_days: keep, min_days: min, keep_min: kmin, editable });
const info = (a = 365, j = 90) => ({
  db_bytes: 7000000, wal_bytes: 1000000, max_days: 3650, audit_days: a, jobs_days: j,
  tables: [tbl("audit", 355, 1700000000, a, 90, 1000, true), tbl("jobs", 120, 1700000000, j, 7, 200, true), tbl("metrics", 17000, 1700000100, 7, 0, 0, false), tbl("netm", 0, 0, 7, 0, 0, false), tbl("netq", 8, 1700000200, 7, 0, 0, false), tbl("hw", 5, 1700000300, 7, 0, 0, false)],
});
let reply: unknown;
let role = "admin";
const posts: [string, unknown][] = [];
let postErr: Error | null = null;
vi.mock("../../api", () => ({
  get: async () => {
    if (reply instanceof Error) throw reply;
    return reply;
  },
  post: async (u: string, b: unknown) => {
    posts.push([u, b]);
    if (postErr) throw postErr;
    const x = b as { audit_days: number; jobs_days: number };
    reply = info(x.audit_days, x.jobs_days);
    return { pruned: { audit: 4, jobs: 9 } };
  },
  getRole: () => role,
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => `T${n}`,
}));

import { HistoryStorage } from "./HistoryStorage";

const inputs = () => [...document.querySelectorAll("form input[type=text]")] as HTMLInputElement[];
const save = () => screen.getByRole("button", { name: /^(Save|Simpan)$/ }) as HTMLButtonElement;
const type = (el: HTMLInputElement, v: string) => fireEvent.change(el, { target: { value: v } });
const ready = async () => { await waitFor(() => expect(inputs().length).toBe(2)); await waitFor(() => expect(inputs()[0].value).not.toBe("")); };

describe("HistoryStorage", () => {
  beforeEach(() => { reply = info(); role = "admin"; posts.length = 0; postErr = null; });
  afterEach(cleanup);

  it("shows the size, count, oldest entry and retention of each table; the fixed ones cannot be changed", async () => {
    render(<HistoryStorage />);
    await ready();
    const rows = [...document.querySelectorAll("tbody tr")];
    expect(rows.length).toBe(6);
    expect(rows[0].textContent).toMatch(/355/);
    expect(rows[0].textContent).toMatch(/365/);
    expect(rows[0].textContent).toMatch(/1[.,]000/);
    expect(rows[2].textContent).toMatch(/17[.,]000/);
    expect(rows[3].textContent).toMatch(/belum ada|none yet/);
    expect(rows[0].textContent).toMatch(/(sejak|since) T1700000000/);
    expect(rows[3].textContent).not.toMatch(/T0\b/);
    expect(document.querySelectorAll("thead th").length).toBe(3);
    expect(document.querySelector("table")?.classList.contains("hist-tbl")).toBe(true);
    expect(readFileSync(join(process.cwd(), "src/styles.css"), "utf8")).toMatch(/\.tbl\.hist-tbl \{ min-width: 0; \}/);
    expect(rows[2].textContent).not.toMatch(/minimal|at least/);
    expect(document.body.textContent).toMatch(/7\.6|7,6|7\.63|8 MB|7\.7/);
    expect(inputs().map((i) => i.value)).toEqual(["365", "90"]);
    expect(save().disabled).toBe(true);
  });

  it("validation: below the limit or not a number disables Save and shows the range", async () => {
    render(<HistoryStorage />);
    await ready();
    for (const bad of ["89", "abc", "9e2", "3651", "90.5", ""]) {
      type(inputs()[0], bad);
      expect(save().disabled).toBe(true);
    }
    type(inputs()[0], "89");
    fireEvent.blur(inputs()[0]);
    expect(inputs()[0].getAttribute("aria-invalid")).toBe("true");
    expect(document.body.textContent).toMatch(/90.*3650/);
    type(inputs()[0], "90");
    type(inputs()[1], "6");
    fireEvent.blur(inputs()[1]);
    expect(save().disabled).toBe(true);
    expect(inputs()[1].getAttribute("aria-invalid")).toBe("true");
    type(inputs()[1], "7");
    expect(save().disabled).toBe(false);
  });

  it("saving sends numbers (not strings), without apply_now, then reloads and reports", async () => {
    render(<HistoryStorage />);
    await ready();
    type(inputs()[0], "200");
    type(inputs()[1], "30");
    fireEvent.click(save());
    await waitFor(() => expect(posts.length).toBe(1));
    expect(posts[0]).toEqual(["/api/history/retention", { audit_days: 200, jobs_days: 30, apply_now: false }]);
    await waitFor(() => expect(document.body.textContent).toMatch(/Tersimpan|Saved/));
    await waitFor(() => expect(save().disabled).toBe(true));
    expect(inputs().map((i) => i.value)).toEqual(["200", "30"]);
  });

  it("apply_now asks for confirmation first; only after the word is typed does it send and report how many were removed", async () => {
    render(<HistoryStorage />);
    await ready();
    type(inputs()[0], "100");
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(save());
    await waitFor(() => expect(screen.getByRole("dialog")).toBeTruthy());
    expect(posts).toEqual([]);
    const dlg = document.querySelector("[role=dialog]") as HTMLElement;
    const go = dlg.querySelector(".btn-danger") as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    const input = dlg.querySelector("input") as HTMLInputElement;
    fireEvent.change(input, { target: { value: input.placeholder } });
    fireEvent.click(go);
    await waitFor(() => expect(posts.length).toBe(1));
    expect(posts[0][1]).toEqual({ audit_days: 100, jobs_days: 90, apply_now: true });
    await waitFor(() => expect(document.body.textContent).toMatch(/4.*9|9.*4/));
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(false)); // does not prune again by accident
    expect(save().disabled).toBe(true);
  });

  it("apply_now can be saved without changing a number (prune now)", async () => {
    render(<HistoryStorage />);
    await ready();
    expect(save().disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(save().disabled).toBe(false);
  });

  it("a server error is shown and nothing claims that it was saved", async () => {
    postErr = new Error("masa simpan audit harus 90 sampai 3650 hari");
    render(<HistoryStorage />);
    await ready();
    type(inputs()[0], "200");
    fireEvent.click(save());
    await waitFor(() => expect(document.body.textContent).toMatch(/harus 90 sampai 3650/));
    expect(document.body.textContent).not.toMatch(/Tersimpan\.|Saved\./);
  });

  it("read-only account: the fields and the button are locked, with an explanation", async () => {
    role = "viewer";
    render(<HistoryStorage />);
    await ready();
    expect(inputs().every((i) => i.disabled)).toBe(true);
    expect((screen.getByRole("checkbox") as HTMLInputElement).disabled).toBe(true);
    expect(document.body.textContent).toMatch(/hanya-baca|read-only/);
    expect(save().disabled).toBe(true);
  });

  it("wrong response shape or network error: a message that it cannot be read, without a form and without undefined", async () => {
    for (const bad of ["x", { tables: [] }, { ...info(), tables: [{ id: "audit" }] }, new Error("putus")]) {
      reply = bad;
      const { unmount } = render(<HistoryStorage />);
      await waitFor(() => expect(screen.getByText(/tidak terbaca|could not be read/)).toBeTruthy());
      expect(within(screen.getByRole("alert")).getByRole("button")).toBeTruthy(); // can be retried from the card itself
      expect(document.querySelector("form")).toBeNull();
      expect(document.body.textContent).not.toContain("undefined");
      unmount();
    }
  });
});
