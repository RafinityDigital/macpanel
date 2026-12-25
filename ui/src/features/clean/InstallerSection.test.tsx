// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

type Row = { id: string; name: string; where: string; bytes: number; age_days: number };
const row = (i: number, age: number, bytes = 1000 * (i + 1)): Row => ({ id: `in:${String(i).padStart(12, "0")}`, name: `app${i}.dmg`, where: "Downloads", bytes, age_days: age });
let reply: unknown;
const posts: [string, unknown][] = [];
let jobDone: ((j: { output: string; status?: string }) => void) | null = null as ((j: { output: string; status?: string }) => void) | null;
vi.mock("../../api", () => ({
  get: async () => {
    if (reply instanceof Error) throw reply;
    return reply;
  },
  post: async (u: string, b: unknown) => {
    posts.push([u, b]);
    return { job: 7 };
  },
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => String(n),
}));
vi.mock("../../jobs", () => ({ trackJob: (_id: number, _label: string, cb: (j: { output: string; status?: string }) => void) => { jobDone = cb; } }));

import { INST_PAGE, InstallerSection } from "./InstallerSection";

const boxes = () => screen.getAllByRole("checkbox") as HTMLInputElement[];
const btn = (re: RegExp) => screen.getAllByRole("button", { name: re })[0] as HTMLButtonElement;
const ok = (rows: Row[], extra: object = {}) => ({ rows, total: rows.reduce((a, r) => a + r.bytes, 0), unreadable: [], truncated: false, ...extra });

describe("InstallerSection", () => {
  beforeEach(() => { posts.length = 0; jobDone = null; reply = ok([row(0, 90), row(1, 5), row(2, 45), row(3, 30), row(4, 29)]); });
  afterEach(cleanup);

  it("empty: the message that there are no installers, and no action bar", async () => {
    reply = ok([]);
    render(<InstallerSection onDone={() => {}} />);
    await waitFor(() => expect(screen.getByText(/Tidak ada installer|No installers found/)).toBeTruthy());
    expect(document.querySelector(".sticky-bar")).toBeNull();
  });

  it("shows name, folder, age and size; a selection updates the count; the move button is disabled without a selection", async () => {
    render(<InstallerSection onDone={() => {}} />);
    await waitFor(() => expect(boxes().length).toBe(5));
    expect(document.body.textContent).toContain("app0.dmg");
    expect(document.body.textContent).toContain("Downloads");
    expect(btn(/Move to Trash|Pindahkan ke Tempat Sampah/).disabled).toBe(true);
    fireEvent.click(boxes()[0]);
    expect(document.querySelector(".sticky-bar")?.textContent).toMatch(/\b1\b/);
    expect(btn(/Move to Trash|Pindahkan ke Tempat Sampah/).disabled).toBe(false);
  });

  it("'Select older than' selects only those aged >= 30 days", async () => {
    render(<InstallerSection onDone={() => {}} />);
    await waitFor(() => expect(boxes().length).toBe(5));
    fireEvent.click(btn(/older than 30|lebih dari 30/));
    expect(boxes().map((b) => b.checked)).toEqual([true, false, true, true, false]); // exactly 30 days is included, 29 is not
    fireEvent.click(btn(/Clear selection|Kosongkan pilihan/));
    expect(boxes().every((b) => !b.checked)).toBe(true);
  });

  it("confirmation: the button is disabled until the word is typed, then it sends only ids, reloads, and reports the job result", async () => {
    const done = vi.fn();
    render(<InstallerSection onDone={done} />);
    await waitFor(() => expect(boxes().length).toBe(5));
    fireEvent.click(boxes()[2]);
    fireEvent.click(btn(/Move to Trash|Pindahkan ke Tempat Sampah/));
    await waitFor(() => expect(screen.getByRole("dialog")).toBeTruthy());
    const dlg = document.querySelector("[role=dialog]") as HTMLElement;
    expect(dlg.textContent).toContain("app2.dmg");
    expect(dlg.textContent).not.toMatch(/cache|Only cache/i); // not the text of a cache cleanup
    expect(dlg.textContent).toMatch(/Tempat Sampah|Trash/);
    expect(dlg.textContent).not.toMatch(/\+\d+ (more|lainnya)/); // one selection: no "+N" marker
    const go = () => dlg.querySelector(".btn-danger") as HTMLButtonElement;
    expect(go().disabled).toBe(true);
    const input = dlg.querySelector("input") as HTMLInputElement;
    fireEvent.change(input, { target: { value: input.placeholder } });
    expect(go().disabled).toBe(false);
    fireEvent.click(go());
    await waitFor(() => expect(posts.length).toBe(1));
    expect(posts[0]).toEqual(["/api/clean/installers/trash", { ids: [row(2, 45).id] }]);
    expect(JSON.stringify(posts[0][1])).not.toMatch(/Downloads|\.dmg|\//);
    await waitFor(() => expect(jobDone).toBeTruthy());
    reply = ok([row(0, 90), row(1, 5), row(3, 30), row(4, 29)]);
    jobDone!({ output: "HASIL", status: "ok" });
    expect(done).toHaveBeenCalledWith("HASIL", "ok");
    await waitFor(() => expect(boxes().length).toBe(4));
    expect(boxes().every((b) => !b.checked)).toBe(true);
    expect(document.querySelector(".sticky-bar")?.textContent).not.toMatch(/\b1\b/); // no stale selection is left
    expect(btn(/Move to Trash|Pindahkan ke Tempat Sampah/).disabled).toBe(true);
  });

  it("paged, INST_PAGE rows per page", async () => {
    reply = ok(Array.from({ length: 20 }, (_, i) => row(i, 40)));
    render(<InstallerSection onDone={() => {}} />);
    await waitFor(() => expect(boxes().length).toBe(INST_PAGE));
    expect(INST_PAGE).toBe(8);
    fireEvent.click(screen.getByRole("button", { name: /Next|Berikut/ }));
    await waitFor(() => expect(document.body.textContent).toContain("app8.dmg"));
  });

  it("an unreadable folder is named, not taken as empty; a truncated list is reported", async () => {
    reply = ok([row(0, 40)], { unreadable: ["Downloads"], truncated: true });
    render(<InstallerSection onDone={() => {}} />);
    await waitFor(() => expect(boxes().length).toBe(1));
    expect(document.body.textContent).toMatch(/Downloads/);
    expect(document.body.textContent).toMatch(/did not let the panel read|tidak mengizinkan panel membaca/);
    expect(document.body.textContent).toMatch(/Only the largest 1|Hanya 1 terbesar/);
  });

  it("a wrong shape or a network error: the unreadable message, without undefined", async () => {
    for (const bad of ["x", { rows: [{ id: 1 }], unreadable: [] }, { rows: [] }, { rows: [{ id: "in:a", name: "a", bytes: "5", age_days: 1 }], unreadable: [] }, { rows: [{ id: "in:a", name: "a", bytes: 5 }], unreadable: [] }, { rows: [{ id: "in:a", name: 3, bytes: 5, age_days: 1 }], unreadable: [] }, new Error("putus")]) {
      reply = bad;
      const { unmount } = render(<InstallerSection onDone={() => {}} />);
      await waitFor(() => expect(screen.getByText(/could not be read|tidak terbaca/)).toBeTruthy());
      expect(document.body.textContent).not.toContain("undefined");
      expect(document.querySelector(".sticky-bar")).toBeNull();
      unmount();
    }
  });

  it("a dialog with more than 8 selections shows 8 names and a marker for the rest", async () => {
    reply = ok(Array.from({ length: 12 }, (_, i) => row(i, 60)));
    render(<InstallerSection onDone={() => {}} />);
    await waitFor(() => expect(boxes().length).toBe(8));
    fireEvent.click(btn(/older than 30|lebih dari 30/));
    fireEvent.click(btn(/Move to Trash|Pindahkan ke Tempat Sampah/));
    await waitFor(() => expect(screen.getByRole("dialog")).toBeTruthy());
    const dlg = document.querySelector("[role=dialog]") as HTMLElement;
    expect(dlg.querySelectorAll(".bullets li").length).toBe(8);
    expect(dlg.textContent).toMatch(/\+4 (more|lainnya)/);
  });

  it("exactly 9 selections: 8 names and the marker +1; exactly 8: no marker", async () => {
    for (const [n, marker] of [[9, true], [8, false]] as const) {
      reply = ok(Array.from({ length: n }, (_, i) => row(i, 60)));
      const { unmount } = render(<InstallerSection onDone={() => {}} />);
      await waitFor(() => expect(boxes().length).toBe(8));
      fireEvent.click(btn(/older than 30|lebih dari 30/));
      fireEvent.click(btn(/Move to Trash|Pindahkan ke Tempat Sampah/));
      await waitFor(() => expect(screen.getByRole("dialog")).toBeTruthy());
      const dlg = document.querySelector("[role=dialog]") as HTMLElement;
      expect(dlg.querySelectorAll(".bullets li").length).toBe(8);
      expect(/\+1 (more|lainnya)/.test(dlg.textContent ?? "")).toBe(marker);
      expect(/\+\d+ (more|lainnya)/.test(dlg.textContent ?? "")).toBe(marker); // exactly 8: no "+0"
      unmount();
    }
  });
});
