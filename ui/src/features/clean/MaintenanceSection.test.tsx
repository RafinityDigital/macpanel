// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import en from "../../i18n/locales/parts/system.en";
import id from "../../i18n/locales/parts/system.id";

type Ag = { id: string; label: string; file: string; program: string; state: "orphan" | "unknown" | "protected" };
const ag = (n: number, state: Ag["state"] = "orphan"): Ag => ({ id: `la:${String(n).padStart(12, "0")}`, label: `com.old.thing${n}`, file: `x${n}.plist`, program: state === "unknown" ? "" : `/gone/prog${n}`, state });
const task = (idv: string, count: number, over: object = {}) => ({ id: idv, bytes: count * 100, count, skipped: 0, procs_ok: true, days: idv === "op:saved-state" ? 30 : 0, ...over });
const view = (rows: Ag[], tasks: object[], over: object = {}) => ({ agents: { at: 1, rows, total: 20, unreadable: false, ...over }, optimize: { at: 1, tasks } });
let reply: unknown;
const posts: { u: string; b: unknown }[] = [];
let jobDone: ((j: { output: string; status?: string }) => void) | null = null as ((j: { output: string; status?: string }) => void) | null;
vi.mock("../../api", () => ({
  get: async () => {
    if (reply instanceof Error) throw reply;
    return reply;
  },
  post: async (u: string, b: unknown) => {
    posts.push({ u, b });
    return { job: 9 };
  },
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => String(n),
}));
vi.mock("../../jobs", () => ({ trackJob: (_i: number, _l: string, cb: (j: { output: string; status?: string }) => void) => { jobDone = cb; } }));

import { MaintenanceSection } from "./MaintenanceSection";

const cards = () => [...document.querySelectorAll(".fold")] as HTMLElement[];
const card = (re: RegExp) => cards().find((c) => re.test(c.querySelector("summary")?.textContent ?? ""))!;
const boxes = (c: HTMLElement) => [...c.querySelectorAll<HTMLInputElement>(".crow input[type=checkbox]")];
const showAllBtn = () => [...card(A).querySelectorAll("button")].find((b) => /Show protected|Hide protected|Tampilkan jadwal|Sembunyikan jadwal/.test(b.textContent ?? "")) as HTMLButtonElement;
const T = /Maintenance|Pemeliharaan/;
const A = /Scheduled jobs|Jadwal otomatis/;

describe("MaintenanceSection", () => {
  beforeEach(() => { reply = null; posts.length = 0; jobDone = null; });
  afterEach(cleanup);

  it("a task with nothing to do cannot be selected; the run bar appears only when something can be", async () => {
    reply = view([], [task("op:saved-state", 0), task("op:ql-cache", 0)]);
    render(<MaintenanceSection onDone={() => {}} />);
    await waitFor(() => expect(card(T)).toBeTruthy());
    expect(boxes(card(T)).map((b) => b.disabled)).toEqual([true, true]);
    expect(card(T).querySelector(".sticky-bar")).toBeNull();
    expect(card(A).textContent).toMatch(/No job with a missing program|Tidak ada jadwal yang programnya hilang/);
  });

  it("unchecked processes disable saved-state even when there are candidates; ql-cache still works", async () => {
    reply = view([], [task("op:saved-state", 3, { procs_ok: false }), task("op:ql-cache", 1)]);
    render(<MaintenanceSection onDone={() => {}} />);
    await waitFor(() => expect(card(T)).toBeTruthy());
    expect(boxes(card(T)).map((b) => b.disabled)).toEqual([true, false]);
    expect(card(T).textContent).toMatch(/could not check running apps|tidak bisa memeriksa aplikasi/);
    expect(card(T).textContent).not.toMatch(/Nothing to do|Tidak ada yang perlu dikerjakan/); // not known yet, so it must not be called empty
  });

  it("read again after one round of analysis is done", async () => {
    reply = view([], [task("op:saved-state", 0), task("op:ql-cache", 0)]);
    const { rerender } = render(<MaintenanceSection tick={0} onDone={() => {}} />);
    await waitFor(() => expect(card(T)).toBeTruthy());
    reply = view([], [task("op:saved-state", 2), task("op:ql-cache", 0)]);
    rerender(<MaintenanceSection tick={1} onDone={() => {}} />);
    await waitFor(() => expect(boxes(card(T)).map((b) => b.disabled)).toEqual([false, true]));
  });

  it("run: confirm by typing the word, POST only the ids of the selected tasks, then reload", async () => {
    reply = view([], [task("op:saved-state", 3), task("op:ql-cache", 1)]);
    render(<MaintenanceSection onDone={() => {}} />);
    await waitFor(() => expect(boxes(card(T)).length).toBe(2));
    fireEvent.click(boxes(card(T))[1]);
    fireEvent.click(card(T).querySelector(".sticky-bar .btn-danger") as HTMLButtonElement);
    const dlg = await screen.findByRole("dialog");
    const input = dlg.querySelector("input") as HTMLInputElement;
    const go = dlg.querySelector(".btn-danger") as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(input, { target: { value: input.placeholder } });
    fireEvent.click(go);
    await waitFor(() => expect(posts).toEqual([{ u: "/api/clean/optimize/run", b: { ids: ["op:ql-cache"] } }]));
    await waitFor(() => expect(jobDone).toBeTruthy());
    reply = view([], [task("op:saved-state", 3), task("op:ql-cache", 0)]);
    jobDone!({ output: "" });
    await waitFor(() => expect(boxes(card(T))[1].disabled).toBe(true));
    expect(boxes(card(T))[0].checked).toBe(false);
  });

  it("schedules: only orphaned ones can be ticked; uncertain and protected ones are locked with a written reason", async () => {
    reply = view([ag(1), ag(2, "unknown"), ag(3, "protected")], [task("op:ql-cache", 0)]);
    render(<MaintenanceSection onDone={() => {}} />);
    await waitFor(() => expect(boxes(card(A)).length).toBe(1));
    expect(boxes(card(A))[0].disabled).toBe(false);
    fireEvent.click(showAllBtn());
    await waitFor(() => expect(boxes(card(A)).length).toBe(3));
    expect(boxes(card(A)).map((b) => b.disabled)).toEqual([false, true, true]);
    for (const b of boxes(card(A)).slice(1)) fireEvent.click(b);
    expect(boxes(card(A)).map((b) => b.checked)).toEqual([false, false, false]);
    expect(card(A).querySelector(".sticky-bar")!.textContent).toMatch(/Nothing selected|Belum ada/i);
    const txt = card(A).textContent ?? "";
    expect(txt).toMatch(/Program missing|Program hilang/);
    expect(txt).toMatch(/Cannot tell|Tidak bisa dipastikan/);
    expect(txt).toMatch(/Belongs to macOS or this panel|Milik macOS atau panel ini/);
    expect(txt).toMatch(/Program not stated|Program tidak tertulis/);
  });

  it("without orphaned schedules there is no action bar", async () => {
    reply = view([ag(2, "unknown"), ag(3, "protected")], [task("op:ql-cache", 0)]);
    render(<MaintenanceSection onDone={() => {}} />);
    await waitFor(() => expect(card(A)).toBeTruthy());
    fireEvent.click(showAllBtn());
    await waitFor(() => expect(boxes(card(A)).length).toBe(2));
    expect(card(A).querySelector(".sticky-bar")).toBeNull();
  });

  for (const [act, btnIdx] of [["disable", 0], ["trash", 1]] as const) {
    it(`schedule ${act}: the POST holds only the action and the orphaned ids`, async () => {
      reply = view([ag(1), ag(2, "unknown"), ag(4)], [task("op:ql-cache", 0)]);
      render(<MaintenanceSection onDone={() => {}} />);
      await waitFor(() => expect(boxes(card(A)).length).toBe(2)); // the ones that are not orphaned are folded
      for (const b of boxes(card(A))) fireEvent.click(b);
      fireEvent.click(card(A).querySelectorAll(".sticky-bar .btn")[btnIdx] as HTMLButtonElement);
      const dlg = await screen.findByRole("dialog");
      expect(dlg.textContent).toMatch(/com\.old\.thing1/);
      expect(dlg.textContent).not.toMatch(/thing2/);
      const input = dlg.querySelector("input") as HTMLInputElement;
      fireEvent.change(input, { target: { value: input.placeholder } });
      fireEvent.click(dlg.querySelector(".btn-danger") as HTMLButtonElement);
      await waitFor(() => expect(posts).toEqual([{ u: "/api/clean/agents/act", b: { action: act, ids: ["la:000000000001", "la:000000000004"] } }]));
    });
  }

  it("after the job is done the schedule selection is cleared even when the same list is still orphaned", async () => {
    reply = view([ag(1), ag(4)], [task("op:ql-cache", 0)]);
    const done = vi.fn();
    render(<MaintenanceSection onDone={done} />);
    await waitFor(() => expect(boxes(card(A)).length).toBe(2));
    for (const b of boxes(card(A))) fireEvent.click(b);
    expect(boxes(card(A)).map((b) => b.checked)).toEqual([true, true]);
    fireEvent.click(card(A).querySelectorAll(".sticky-bar .btn")[0] as HTMLButtonElement);
    const dlg = await screen.findByRole("dialog");
    const input = dlg.querySelector("input") as HTMLInputElement;
    fireEvent.change(input, { target: { value: input.placeholder } });
    fireEvent.click(dlg.querySelector(".btn-danger") as HTMLButtonElement);
    await waitFor(() => expect(jobDone).toBeTruthy());
    jobDone!({ output: "hasil", status: "gagal" });
    await waitFor(() => expect(done).toHaveBeenCalledWith("hasil", "gagal"));
    await waitFor(() => expect(boxes(card(A)).map((b) => b.checked)).toEqual([false, false]));
  });

  it("an unreadable folder is reported", async () => {
    reply = view([], [task("op:ql-cache", 0)], { unreadable: true });
    render(<MaintenanceSection onDone={() => {}} />);
    await waitFor(() => expect(card(A)).toBeTruthy());
    expect(card(A).textContent).toMatch(/could not be read|tidak terbaca/);
  });

  it("a wrong shape or a network error: unreadable, without undefined, without the schedule card", async () => {
    const good = view([ag(1)], [task("op:ql-cache", 1)]);
    const g = good as { agents: Record<string, unknown>; optimize: { tasks: Record<string, unknown>[] } };
    for (const badv of ["x", {}, { agents: g.agents }, { ...good, agents: { ...g.agents, unreadable: "ya" } }, { ...good, agents: { ...g.agents, rows: [{ ...ag(1), state: "boleh" }] } }, { ...good, optimize: { tasks: [{ ...g.optimize.tasks[0], id: "op:evil" }] } }, { ...good, optimize: { tasks: [{ ...g.optimize.tasks[0], procs_ok: 1 }] } }, new Error("putus")]) {
      reply = badv;
      const { unmount } = render(<MaintenanceSection onDone={() => {}} />);
      await waitFor(() => expect(screen.getByText(/could not be read|tidak terbaca/)).toBeTruthy());
      expect(document.body.textContent).not.toContain("undefined");
      expect(cards().length).toBe(1);
      expect(document.querySelector(".sticky-bar")).toBeNull();
      unmount();
    }
  });

  it("all translation keys used by the two cards exist in en and id", () => {
    const src = ["MaintenanceSection.tsx", "AgentsSection.tsx", "AppsSection.tsx"].map((f) => readFileSync(join(process.cwd(), "src/features/clean", f), "utf8")).join("\n");
    const keys = new Set([...src.matchAll(/"(system\.cl\.[A-Za-z0-9_.]+)"/g)].map((m) => m[1]));
    for (const s of ["orphan", "unknown", "protected"]) keys.add(`system.cl.ag.st.${s}`);
    for (const s of ["ok", "root", "protected", "unknown", "procs", "running"]) keys.add(`system.cl.ap.st.${s}`);
    for (const k of ["caches", "saved_state", "http_storage", "webkit", "app_support_id", "app_support_name", "preferences", "containers", "launch_agent"]) keys.add(`system.cl.ap.k.${k}`);
    for (const k of keys) {
      expect(Object.keys(en), `en ${k}`).toContain(k);
      expect(Object.keys(id), `id ${k}`).toContain(k);
    }
    expect(keys.size).toBeGreaterThan(30);
  });

  it("schedules are paged by 8 rows, with a search; those not orphaned are folded by default and a button can open/close them", async () => {
    const many = [...Array.from({ length: 3 }, (_, i) => ag(i + 1)), ...Array.from({ length: 14 }, (_, i) => ({ ...ag(i + 10, "protected"), label: `com.macminiops.p${i}` }))];
    reply = view(many, [task("op:ql-cache", 0)]);
    render(<MaintenanceSection onDone={() => {}} />);
    await waitFor(() => expect(boxes(card(A)).length).toBe(3));
    expect(card(A).textContent).toMatch(/\(14\)/);
    expect(card(A).querySelector(".pager, [aria-label*=Page], nav")).toBeNull();
    fireEvent.click(showAllBtn());
    await waitFor(() => expect(boxes(card(A)).length).toBe(8));
    expect(card(A).textContent).toMatch(/Page 1 of 3|Halaman 1 dari 3|1 of 3|1 dari 3/);
    fireEvent.click(showAllBtn());
    await waitFor(() => expect(boxes(card(A)).length).toBe(3));
  });
});

