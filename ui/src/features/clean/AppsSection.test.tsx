// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

type St = "ok" | "root" | "protected" | "unknown" | "procs" | "running" | "cask";
type Lf = { kind: string; path: string; bytes: number; readable: boolean; action: "trash" | "keep" };
const row = (i: number, state: St = "ok", over: object = {}) => ({
  id: `ap:${String(i).padStart(12, "0")}`,
  name: `App${i}`,
  version: "1.2",
  bundle_id: `com.example.app${i}`,
  path: `/Applications/App${i}.app`,
  bytes: 1000 * (60 - i),
  complete: true,
  state,
  leftovers: [
    { kind: "caches", path: `~/Library/Caches/com.example.app${i}`, bytes: 100, readable: true, action: "trash" },
    { kind: "preferences", path: `~/Library/Preferences/com.example.app${i}.plist`, bytes: 5, readable: true, action: "keep" },
  ] as Lf[],
  trash_bytes: 100,
  ...over,
});
const scanOf = (rows: ReturnType<typeof row>[], over: object = {}) => ({ at: Math.floor(Date.now() / 1000) - 60, rows, total: rows.length, procs_ok: true, ...over });
let reply: unknown;
const posts: { u: string; b: unknown }[] = [];
let postErr: Error | null = null;
let jobDone: ((j: { output: string; status?: string }) => void) | null = null as ((j: { output: string; status?: string }) => void) | null;
vi.mock("../../api", () => ({
  get: async () => {
    if (reply instanceof Error) throw reply;
    return { apps: reply };
  },
  post: async (u: string, b: unknown) => {
    posts.push({ u, b });
    if (postErr) throw postErr;
    return { job: 7 };
  },
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => String(n),
}));
vi.mock("../../jobs", () => ({ trackJob: (_i: number, _l: string, cb: (j: { output: string; status?: string }) => void) => { jobDone = cb; } }));

import { APPS_PAGE, AppsSection } from "./AppsSection";

const names = () => [...document.querySelectorAll(".crow .clean-name")].map((e) => e.textContent);
const boxes = () => [...document.querySelectorAll<HTMLInputElement>(".crow input[type=checkbox]")];
const primary = () => document.querySelector(".btn-primary") as HTMLButtonElement;
const ui = (en: string, id: string) => new RegExp(`${en}|${id}`);

describe("AppsSection", () => {
  beforeEach(() => { reply = null; posts.length = 0; postErr = null; jobDone = null; });
  afterEach(cleanup);

  it("never searched yet: a prompt to search, without a list and without a remove bar", async () => {
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(screen.getByText(ui("has been run yet", "belum pernah dijalankan"))).toBeTruthy());
    expect(document.querySelector(".crow")).toBeNull();
    expect(document.querySelector(".sticky-bar")).toBeNull();
    expect(primary().textContent).toMatch(ui("Find apps", "Cari aplikasi"));
  });

  it("the status is written out and only those with ok can be selected, by any route", async () => {
    reply = scanOf([row(0, "ok"), row(1, "root"), row(2, "protected"), row(3, "unknown"), row(4, "procs"), row(5, "running")]);
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(6));
    expect(boxes().map((b) => b.disabled)).toEqual([false, true, true, true, true, true]);
    for (const b of boxes().slice(1)) fireEvent.click(b);
    expect(boxes().map((b) => b.checked)).toEqual([false, false, false, false, false, false]);
    const txt = document.querySelector(".fold")!.textContent ?? "";
    for (const w of ["Can be removed|Bisa dihapus", "Needs admin|Butuh admin", "Protected|Dilindungi", "Cannot read app|Aplikasi tidak terbaca", "Processes unchecked|Proses belum diperiksa", "Running now|Sedang berjalan"]) expect(txt).toMatch(new RegExp(w));
    // Locked ones have a padlock with the reason; a chip is only for what can be removed.
    expect(document.querySelectorAll(".crow .chip").length).toBe(1);
    expect(document.querySelectorAll(".crow .is-locked svg.lucide-lock").length).toBe(5);
  });

  it("an app installed with Homebrew is locked, with the reason and a link to the Packages page", async () => {
    reply = scanOf([row(0, "cask"), row(1)]);
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    expect(boxes().map((b) => b.disabled)).toEqual([true, false]);
    const why = document.querySelectorAll(".crow-why");
    expect(why.length).toBe(1);
    expect(why[0].textContent).toMatch(ui("Installed with Homebrew; remove it in System › Packages", "Dipasang lewat Homebrew; hapus di Sistem › Paket"));
    expect(why[0].querySelector("a")!.getAttribute("href")).toBe("#/sistem/terpasang");
    expect(why[0].closest("label")).toBeNull(); // a link inside the label would tick the box as well
    expect(why[0].closest(".crow")!.textContent).toContain("App0");
  });

  it("without an eligible app there is no remove bar", async () => {
    reply = scanOf([row(0, "root"), row(1, "protected")]);
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    expect(document.querySelector(".sticky-bar")).toBeNull();
  });

  it("limit of 10 selections: the other boxes are locked, selected ones can still be cleared", async () => {
    reply = scanOf(Array.from({ length: 12 }, (_, i) => row(i)));
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(APPS_PAGE));
    for (const b of boxes()) fireEvent.click(b);
    fireEvent.click(screen.getByRole("button", { name: /Next|Berikut/ }));
    await waitFor(() => expect(names()[0]).toBe("App8"));
    for (const b of boxes()) fireEvent.click(b);
    expect(boxes().filter((b) => b.checked).length).toBe(2);
    expect(boxes().filter((b) => !b.checked).every((b) => b.disabled)).toBe(true);
    expect(document.querySelector(".sticky-bar")!.textContent).toMatch(/10/);
    fireEvent.click(boxes()[0]);
    expect(boxes().filter((b) => b.checked).length).toBe(1);
  });

  it("the dialog says what is moved and what is kept; POSTs only the selected ids, then reloads", async () => {
    reply = scanOf([row(0), row(1, "root"), row(2)]);
    const done = vi.fn();
    render(<AppsSection onDone={done} />);
    await waitFor(() => expect(names().length).toBe(3));
    fireEvent.click(boxes()[0]);
    fireEvent.click(boxes()[2]);
    fireEvent.click(document.querySelector(".sticky-bar .btn-danger") as HTMLButtonElement);
    const dlg = await screen.findByRole("dialog");
    const txt = dlg.textContent ?? "";
    expect(txt).toMatch(/App0/);
    expect(txt).toMatch(/App2/);
    expect(txt).not.toMatch(/App1/);
    expect(txt).toMatch(ui("Moved to the Trash", "Dipindah ke Tempat Sampah"));
    expect(txt).toMatch(ui("Kept \\(your data", "Dipertahankan \\(data"));
    expect(txt).toMatch(ui("settings \\(Preferences\\)", "pengaturan \\(Preferences\\)"));
    expect(txt).toMatch(ui("put them back", "mengembalikannya"));
    expect(txt).toMatch(ui("Kept items are not removed", "Yang dipertahankan tidak dihapus"));
    const input = dlg.querySelector("input") as HTMLInputElement;
    const go = dlg.querySelector(".btn-danger") as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(input, { target: { value: input.placeholder } });
    fireEvent.click(go);
    await waitFor(() => expect(posts).toEqual([{ u: "/api/clean/apps/remove", b: { ids: ["ap:000000000000", "ap:000000000002"] } }]));
    await waitFor(() => expect(jobDone).toBeTruthy());
    reply = scanOf([row(1, "root")]);
    jobDone!({ output: "ok", status: "ok" });
    await waitFor(() => expect(done).toHaveBeenCalledWith("ok", "ok"));
    await waitFor(() => expect(names().length).toBe(1));
    expect(document.querySelector(".sticky-bar")).toBeNull();
  });

  it("after a removal the selection is cleared even when the same list still contains the apps", async () => {
    reply = scanOf([row(0), row(2)]);
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    for (const b of boxes()) fireEvent.click(b);
    expect(boxes().map((b) => b.checked)).toEqual([true, true]);
    fireEvent.click(document.querySelector(".sticky-bar .btn-danger") as HTMLButtonElement);
    const dlg = await screen.findByRole("dialog");
    const input = dlg.querySelector("input") as HTMLInputElement;
    fireEvent.change(input, { target: { value: input.placeholder } });
    fireEvent.click(dlg.querySelector(".btn-danger") as HTMLButtonElement);
    await waitFor(() => expect(jobDone).toBeTruthy());
    jobDone!({ output: "" });
    await waitFor(() => expect(boxes().map((b) => b.checked)).toEqual([false, false]));
  });

  it("the summary counts the app plus the leftovers that are moved with it", async () => {
    reply = scanOf([row(0, "ok", { bytes: 5_000_000, trash_bytes: 3_000_000 })]);
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(1));
    fireEvent.click(boxes()[0]);
    expect(document.querySelector(".sticky-bar")!.textContent).toMatch(/8(\.0)? MB/);
  });

  it("first search: POST scan, busy button, then the list appears", async () => {
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(primary()).toBeTruthy());
    fireEvent.click(primary());
    await waitFor(() => expect(posts).toEqual([{ u: "/api/clean/apps/scan", b: {} }]));
    await waitFor(() => expect(jobDone).toBeTruthy());
    expect(primary().disabled).toBe(true);
    expect(primary().textContent).toMatch(/Bekerja|Working/);
    reply = scanOf([row(0), row(2)]);
    jobDone!({ output: "" });
    await waitFor(() => expect(names().length).toBe(2));
  });

  it("Analyze again on the page (tick): the list is loaded again and the old selection is cleared", async () => {
    reply = scanOf([row(0)]);
    const { rerender } = render(<AppsSection tick={0} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(1));
    fireEvent.click(boxes()[0]);
    reply = scanOf([row(0), row(2)], { at: Math.floor(Date.now() / 1000) });
    rerender(<AppsSection tick={1} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    expect(boxes().every((b) => !b.checked)).toBe(true);
  });

  it("an error when starting the search is shown and the button is enabled again", async () => {
    postErr = new Error("hanya admin");
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(primary()).toBeTruthy());
    fireEvent.click(primary());
    await waitFor(() => expect(document.body.textContent).toMatch(/hanya admin/));
    expect(primary().disabled).toBe(false);
  });

  it("unchecked processes are reported; an empty list shows a message", async () => {
    reply = scanOf([row(0, "procs")], { procs_ok: false });
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(1));
    expect(document.body.textContent).toMatch(/check which apps|memeriksa aplikasi/);
    cleanup();
    reply = scanOf([]);
    render(<AppsSection onDone={() => {}} />);
    await waitFor(() => expect(screen.getByText(ui("No application was found", "Tidak ditemukan aplikasi"))).toBeTruthy());
    expect(document.querySelector(".alert")).toBeNull();
  });

  it("a wrong shape or a network error: unreadable, without undefined", async () => {
    const ok = scanOf([row(0)]);
    for (const b of ["x", { rows: [] }, { ...ok, procs_ok: "ya" }, { ...ok, rows: [{ ...row(0), state: "boleh" }] }, { ...ok, rows: [{ ...row(0), leftovers: {} }] }, { ...ok, rows: [{ ...row(0), leftovers: [{ kind: "caches", path: "x", bytes: 1, action: "hapus" }] }] }, { ...ok, rows: [{ ...row(0), bytes: "1" }] }, { ...ok, rows: [{ ...row(0), trash_bytes: "1" }] }, new Error("putus")]) {
      reply = b;
      const { unmount } = render(<AppsSection onDone={() => {}} />);
      await waitFor(() => expect(screen.getByText(ui("could not be read", "tidak terbaca"))).toBeTruthy());
      expect(document.body.textContent).not.toContain("undefined");
      expect(document.querySelector(".crow")).toBeNull();
      expect(document.querySelector(".sticky-bar")).toBeNull();
      unmount();
    }
  });

  it("ticks stay when another scan finishes, and are cleared only when the app scan itself has a new result", async () => {
    reply = scanOf([row(0), row(1)], { at: 1000 });
    const { rerender } = render(<AppsSection tick={0} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(2));
    fireEvent.click(boxes()[0]);
    rerender(<AppsSection tick={1} onDone={() => {}} />); // a cleanup or a scan of another section finished
    await new Promise((r) => setTimeout(r, 20));
    expect(boxes().map((b) => b.checked)).toEqual([true, false]);
    reply = scanOf([row(0), row(1), row(2)], { at: 2000 });
    rerender(<AppsSection tick={2} onDone={() => {}} />);
    await waitFor(() => expect(names().length).toBe(3));
    expect(boxes().map((b) => b.checked)).toEqual([false, false, false]);
  });
});
