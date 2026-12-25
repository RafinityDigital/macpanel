// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

type State = "ok" | "served" | "running" | "procs" | "nolock" | "recent";
type Row = { id: string; project: string; kind: "node" | "php"; bytes: number; idle_days: number; state: State };
const row = (i: number, state: State = "ok", bytes = 1000 * (50 - i)): Row => ({ id: `pg:${String(i).padStart(12, "0")}`, project: `~/work/proj-${i}`, kind: i % 2 ? "php" : "node", bytes, idle_days: 60 + i, state });
const scanOf = (rows: Row[], over: object = {}) => ({
  at: Math.floor(Date.now() / 1000) - 120,
  rows,
  total: rows.reduce((a, r) => a + r.bytes, 0),
  ok_total: rows.filter((r) => r.state === "ok").reduce((a, r) => a + r.bytes, 0),
  dirs: 100,
  unreadable: [],
  complete: true,
  truncated: false,
  procs_ok: true,
  nginx_ok: true,
  days: 30,
  ...over,
});
let reply: unknown;
const posts: { u: string; b: unknown }[] = [];
let postErr: Error | null = null;
let jobDone: ((j: { output: string; status?: string }) => void) | null = null as ((j: { output: string; status?: string }) => void) | null;
vi.mock("../../api", () => ({
  get: async () => {
    if (reply instanceof Error) throw reply;
    return { purge: reply };
  },
  post: async (u: string, b: unknown) => {
    posts.push({ u, b });
    if (postErr) throw postErr;
    return { job: 5 };
  },
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => String(n),
}));
vi.mock("../../jobs", () => ({ trackJob: (_id: number, _l: string, cb: (j: { output: string; status?: string }) => void) => { jobDone = cb; } }));

import { PURGE_PAGE, PurgeSection } from "./PurgeSection";

const names = () => [...document.querySelectorAll(".crow .clean-name")].map((e) => e.textContent);
const boxes = () => [...document.querySelectorAll<HTMLInputElement>(".crow input[type=checkbox]")];
const primary = () => document.querySelector(".card > header .btn-primary, .btn-primary") as HTMLButtonElement;
const btn = (re: RegExp) => screen.getAllByRole("button").find((b) => re.test(b.textContent ?? "")) as HTMLButtonElement;
const ui = (en: string, id: string) => new RegExp(`${en}|${id}`);

describe("PurgeSection", () => {
  beforeEach(() => { reply = null; posts.length = 0; postErr = null; jobDone = null; });
  afterEach(cleanup);

  it("never searched yet: a prompt to search, without a list and without a remove bar", async () => {
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(screen.getByText(ui("has been run yet", "belum pernah dijalankan"))).toBeTruthy());
    expect(document.querySelector(".crow")).toBeNull();
    expect(document.querySelector(".sticky-bar")).toBeNull();
    expect(primary().textContent).toMatch(ui("Find folders", "Cari folder"));
  });

  it("rows that are not eligible are shown with a written reason and cannot be selected by any route", async () => {
    reply = scanOf([row(0, "ok"), row(1, "served"), row(2, "running"), row(3, "procs"), row(4, "nolock"), row(5, "recent")]);
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(6));
    const b = boxes();
    expect(b.map((x) => x.disabled)).toEqual([false, true, true, true, true, true]);
    for (const w of ["Can be removed|Bisa dihapus", "served by nginx|dilayani nginx", "In use by a process|dipakai sebuah proses", "could not check running processes|tidak bisa memeriksa proses", "No lockfile|Tidak ada lockfile", "within the last 30 days|Belum 30 hari tanpa perubahan"]) {
      expect(document.querySelector(".fold")!.textContent).toMatch(new RegExp(w));
    }
    for (const x of b.slice(1)) fireEvent.click(x);
    fireEvent.click(btn(ui("Select all removable", "Pilih semua yang bisa dihapus")));
    expect(boxes().map((x) => x.checked)).toEqual([true, false, false, false, false, false]);
    expect(document.querySelector(".sticky-bar")!.textContent).toMatch(/1/);
  });

  it("without an eligible row there is no remove bar at all", async () => {
    reply = scanOf([row(0, "served"), row(1, "recent")]);
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    expect(document.querySelector(".sticky-bar")).toBeNull();
  });

  it("select, summary, confirm by typing the word, POST with eligible ids only, then reload", async () => {
    reply = scanOf([row(0), row(1, "served"), row(2)]);
    const done = vi.fn();
    const { rerender } = render(<PurgeSection onDone={done} />);
    await waitFor(() => expect(names().length).toBe(3));
    fireEvent.click(btn(ui("Select all removable", "Pilih semua yang bisa dihapus")));
    expect((document.querySelector(".sticky-bar .btn-danger") as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(document.querySelector(".btn-danger") as HTMLButtonElement);
    const dlg = await screen.findByRole("dialog");
    expect(dlg.textContent).toMatch(/permanently|permanen/);
    expect(dlg.textContent).toMatch(/npm install/);
    expect(dlg.textContent).toMatch(/proj-0/);
    expect(dlg.textContent).not.toMatch(/proj-1/);
    const input = dlg.querySelector("input") as HTMLInputElement;
    const go = dlg.querySelector(".btn-danger") as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(input, { target: { value: input.placeholder } }); // the confirmation word follows the UI language
    expect(go.disabled).toBe(false);
    fireEvent.click(go);
    await waitFor(() => expect(posts.map((p) => p.u)).toEqual(["/api/clean/purge/run"]));
    expect(posts[0].b).toEqual({ ids: ["pg:000000000000", "pg:000000000002"] });
    await waitFor(() => expect(jobDone).toBeTruthy());
    reply = scanOf([row(1, "served")]);
    jobDone!({ output: "selesai", status: "ok" });
    await waitFor(() => expect(done).toHaveBeenCalledWith("selesai", "ok"));
    await waitFor(() => expect(names().length).toBe(1));
    expect(document.querySelector(".sticky-bar")).toBeNull();
    // the same project shows up again (installed again): the old selection must not tick it by itself
    reply = scanOf([row(0), row(1, "served"), row(2)]);
    rerender(<PurgeSection tick={1} onDone={done} />);
    await waitFor(() => expect(names().length).toBe(3));
    expect(boxes().every((x) => !x.checked)).toBe(true);
  });

  it("first search: POST scan, busy button, then the list appears", async () => {
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(primary()).toBeTruthy());
    fireEvent.click(primary());
    await waitFor(() => expect(posts).toEqual([{ u: "/api/clean/purge/scan", b: {} }]));
    await waitFor(() => expect(jobDone).toBeTruthy());
    expect(primary().disabled).toBe(true);
    expect(primary().textContent).toMatch(/Bekerja|Working/);
    reply = scanOf([row(0), row(2)]);
    jobDone!({ output: "" });
    await waitFor(() => expect(names().length).toBe(2));
  });

  it("Analyze again on the page (tick): the list is loaded again and the old selection is cleared", async () => {
    reply = scanOf([row(0)]);
    const { rerender } = render(<PurgeSection tick={0} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(1));
    fireEvent.click(boxes()[0]);
    expect(boxes()[0].checked).toBe(true);
    reply = scanOf([row(0), row(2)], { at: Math.floor(Date.now() / 1000) });
    rerender(<PurgeSection tick={1} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    expect(boxes().every((x) => !x.checked)).toBe(true);
  });

  it("an error when starting the search is shown and the button is enabled again", async () => {
    postErr = new Error("hanya admin");
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(primary()).toBeTruthy());
    fireEvent.click(primary());
    await waitFor(() => expect(document.body.textContent).toMatch(/hanya admin/));
    expect(primary().disabled).toBe(false);
  });

  it("warnings: incomplete, unreadable folder, unchecked processes, unreadable nginx, truncated", async () => {
    reply = scanOf([row(0, "procs")], { complete: false, unreadable: ["Desktop"], procs_ok: false, nginx_ok: false, truncated: true });
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(1));
    const txt = document.body.textContent ?? "";
    expect(txt).toMatch(/time limit|batas waktunya/);
    expect(txt).toMatch(/Desktop/);
    expect(txt).toMatch(/check which processes|memeriksa proses/);
    expect(txt).toMatch(/nginx configuration|konfigurasi nginx/);
    expect(txt).toMatch(/Only the largest 1|Hanya 1 terbesar/);
  });

  it("a clean result has no warning; an empty one shows the message that there are no folders", async () => {
    reply = scanOf([]);
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(screen.getByText(ui("No node_modules or vendor", "Tidak ditemukan folder"))).toBeTruthy());
    expect(document.querySelector(".alert")).toBeNull();
  });

  it("paged by PURGE_PAGE rows", async () => {
    reply = scanOf(Array.from({ length: 20 }, (_, i) => row(i)));
    render(<PurgeSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(PURGE_PAGE));
    expect(PURGE_PAGE).toBe(8);
  });

  it("a wrong shape or a network error: unreadable, without undefined", async () => {
    const ok = scanOf([row(0)]);
    for (const badv of ["x", { rows: [] }, { ...ok, procs_ok: undefined }, { ...ok, nginx_ok: "ya" }, { ...ok, rows: [{ ...row(0), state: "boleh" }] }, { ...ok, rows: [{ ...row(0), kind: "ruby" }] }, new Error("putus")]) {
      reply = badv;
      const { unmount } = render(<PurgeSection onDone={() => {}} />);
      await waitFor(() => expect(screen.getByText(ui("could not be read", "tidak terbaca"))).toBeTruthy());
      expect(document.body.textContent).not.toContain("undefined");
      expect(document.querySelector(".crow")).toBeNull();
      expect(document.querySelector(".sticky-bar")).toBeNull();
      unmount();
    }
  });

  it("ticks stay when another scan finishes, and are cleared only when its own search has a new result", async () => {
    reply = scanOf([row(0), row(2)], { at: 1000 });
    const { rerender } = render(<PurgeSection tick={0} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    fireEvent.click(boxes()[0]);
    rerender(<PurgeSection tick={1} onDone={() => {}} />); // a cleanup or a scan of another section finished
    await new Promise((r) => setTimeout(r, 20));
    expect(boxes().map((b) => b.checked)).toEqual([true, false]);
    reply = scanOf([row(0), row(2), row(4)], { at: 2000 });
    rerender(<PurgeSection tick={2} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(3));
    expect(boxes().map((b) => b.checked)).toEqual([false, false, false]);
  });
});
