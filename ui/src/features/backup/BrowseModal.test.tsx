// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { LsArchive, LsEntry, LsResponse } from "./model";

type Pending = { url: string; resolve: (v: unknown) => void; reject: (e: Error) => void };
let pending: Pending[] = [];
let auto: ((url: string) => unknown) | null = null;
const posts: { u: string; b: unknown }[] = [];
let jobCb: ((j: { status: string; output: string }) => void) | null = null;
const jobLabels: string[] = [];
vi.mock("../../api", () => ({
  get: (url: string) => {
    if (auto) {
      const r = auto(url);
      return r instanceof Error ? Promise.reject(r) : Promise.resolve(r);
    }
    return new Promise((resolve, reject) => pending.push({ url, resolve, reject }));
  },
  post: async (u: string, b: unknown) => {
    posts.push({ u, b });
    return { job: 7 };
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
  fmtTime: (n: number) => (n ? `T${n}` : "-"),
}));
vi.mock("../../jobs", () => ({
  trackJob: (_id: number, label: string, cb: (j: { status: string; output: string }) => void) => {
    jobLabels.push(label);
    jobCb = cb;
  },
}));

import BrowseModal from "./BrowseModal";

const ARCH = (o: Partial<LsArchive> = {}): LsArchive => ({
  name: "20261208-104507",
  part: "developer",
  file: "developer.tar.gz",
  path: "~/MacPanel/backup/staging/20261208-104507/developer.tar.gz",
  loc: "internal",
  disk: "",
  size: 1.37e9,
  at: 1000,
  files: 144564,
  bytes: 2.4e9,
  ...o,
});
const E = (name: string, dir: boolean, size = 10, ok = true): LsEntry => ({ name, dir, size, mtime: 5, ok });
const ls = (prefix: string, entries: LsEntry[], o: Partial<LsResponse> = {}, arch: Partial<LsArchive> = {}): LsResponse => ({ prefix, entries, truncated: false, missing: false, archive: ARCH(arch), ...o });
const tree: Record<string, LsResponse> = {
  "": ls("", [E("MacPanel", true, 2.4e9)]),
  MacPanel: ls("MacPanel", [E("docs", true, 230e3), E("wwwroot", true, 2.3e9), E("CHANGELOG.md", false, 107e3)]),
};
const urlPrefix = (u: string) => decodeURIComponent(new URL(u, "http://x").searchParams.get("prefix") ?? "");
const urlPart = (u: string) => new URL(u, "http://x").searchParams.get("part");
const rows = () => [...document.querySelectorAll(".bk-tbl tbody tr")];
const names = () => rows().map((r) => r.querySelector(".mono")!.textContent);
const crumbs = () => [...document.querySelectorAll(".bk-crumbs li")].map((l, i) => (i === 0 ? "ROOT" : l.textContent!.trim()));
const openBtn = (n: string) => [...document.querySelectorAll<HTMLButtonElement>(".bk-open")].find((b) => b.textContent!.startsWith(n))!;
const extractBtn = (full: string) => screen.getAllByRole("button").find((b) => b.textContent!.replace(/\s+/g, " ").trim() === `Extract ${full}` || b.textContent!.replace(/\s+/g, " ").trim() === `Ekstrak ${full}`) as HTMLButtonElement;
const show = async () => {
  auto = (u) => tree[urlPrefix(u)] ?? ls(urlPrefix(u), [], { missing: true });
  render(<BrowseModal name="20261208-104507" onClose={() => {}} />);
  await waitFor(() => expect(rows().length).toBeGreaterThan(0));
  await waitFor(() => expect(document.querySelector(".bk-where")).toBeTruthy());
};

describe("browser for the contents of a backup", () => {
  beforeEach(() => { pending = []; auto = null; posts.length = 0; jobCb = null; jobLabels.length = 0; });
  afterEach(cleanup);

  it("shows on which disk the archive is, its path, its size and its number of files", async () => {
    await show();
    const where = document.querySelector(".bk-where")!.textContent!;
    expect(where).toMatch(/Internal disk|Disk internal/);
    expect(where).toContain("~/MacPanel/backup/staging/20261208-104507/developer.tar.gz");
    expect(where).toContain("144.564");
    expect(where).toMatch(/1[.,]37 GB/);
    expect(crumbs()).toEqual(["ROOT"]);
    expect(names()).toEqual(["MacPanel"]);
  });

  it("an archive on an external disk names the disk", async () => {
    auto = () => ls("", [E("a.txt", false)], {}, { loc: "/Volumes/SSD - Ext", disk: "SSD - Ext", path: "/Volumes/SSD - Ext/macmini-backup/20261208-104507/developer.tar.gz" });
    render(<BrowseModal name="20261208-104507" onClose={() => {}} />);
    await waitFor(() => expect(document.querySelector(".bk-where")).toBeTruthy());
    expect(document.querySelector(".bk-where")!.textContent).toContain("SSD - Ext");
    expect(document.querySelector(".bk-where")!.textContent).toContain("/Volumes/SSD - Ext/macmini-backup/");
  });

  it("REGRESSION: while a new folder loads, the rows of the old folder are NOT shown and cannot be extracted with the new address", async () => {
    auto = null;
    render(<BrowseModal name="20261208-104507" onClose={() => {}} />);
    await waitFor(() => expect(pending).toHaveLength(1));
    await act(async () => pending[0].resolve(tree[""]));
    await waitFor(() => expect(names()).toEqual(["MacPanel"]));
    fireEvent.click(openBtn("MacPanel"));
    await waitFor(() => expect(pending).toHaveLength(2));
    expect(crumbs()).toEqual(["ROOT", "MacPanel"]);
    expect(rows()).toHaveLength(0); // before: the old "MacPanel/" row stayed visible with the address MacPanel/MacPanel
    expect(screen.queryAllByRole("button").filter((b) => /Extract|Ekstrak/.test(b.textContent ?? "") && /MacPanel\/MacPanel/.test(b.textContent ?? ""))).toHaveLength(0);
    expect(document.querySelector('[aria-busy="true"]')).toBeTruthy();
    expect(urlPrefix(pending[1].url)).toBe("MacPanel");
    await act(async () => pending[1].resolve(tree.MacPanel));
    await waitFor(() => expect(names()).toEqual(["docs", "wwwroot", "CHANGELOG.md"]));
    expect(document.querySelector('[aria-busy="true"]')).toBeNull();
  });

  it("an answer that arrives late from another folder is dropped", async () => {
    auto = null;
    render(<BrowseModal name="20261208-104507" onClose={() => {}} />);
    await waitFor(() => expect(pending).toHaveLength(1));
    await act(async () => pending[0].resolve(tree[""]));
    await waitFor(() => expect(names()).toEqual(["MacPanel"]));
    fireEvent.click(openBtn("MacPanel")); // request A (MacPanel) is left hanging
    await waitFor(() => expect(pending).toHaveLength(2));
    fireEvent.click(screen.getByRole("button", { name: /Archive root|Akar arsip/ })); // back to the root before A is done
    await waitFor(() => expect(pending).toHaveLength(3));
    await act(async () => pending[2].resolve(tree[""]));
    await waitFor(() => expect(names()).toEqual(["MacPanel"]));
    await act(async () => pending[1].resolve(tree.MacPanel)); // A arrives late
    expect(names()).toEqual(["MacPanel"]);
    expect(crumbs()).toEqual(["ROOT"]);
  });

  it("Extract sends the backup, the part, and the FULL path of the folder being viewed", async () => {
    await show();
    fireEvent.click(openBtn("MacPanel"));
    await waitFor(() => expect(names()).toContain("docs"));
    fireEvent.click(extractBtn("MacPanel/docs"));
    await waitFor(() => expect(posts).toEqual([{ u: "/api/backups/extract", b: { name: "20261208-104507", part: "developer", path: "MacPanel/docs" } }]));
  });

  it("while an extract runs all Extract buttons are disabled; when done: the result, the folder path, and a clear note that it is on the Mac mini", async () => {
    await show();
    fireEvent.click(openBtn("MacPanel"));
    await waitFor(() => expect(names()).toContain("docs"));
    fireEvent.click(extractBtn("MacPanel/docs"));
    await waitFor(() => expect(jobCb).toBeTruthy());
    const all = () => screen.getAllByRole("button").filter((b) => /^(Extract|Ekstrak)/.test(b.textContent!.trim()) || /Extracting|Mengekstrak/.test(b.textContent!)) as HTMLButtonElement[];
    expect(all().length).toBeGreaterThan(1);
    expect(all().every((b) => b.disabled)).toBe(true);
    expect(jobLabels[0]).toMatch(/MacPanel\/docs/);
    await act(async () => jobCb!({ status: "ok", output: "OK: 12 entri diekstrak ke /opt/keys/restore/20261208-104507-developer-111655 (berkas asli tidak disentuh; salin manual bila perlu)" }));
    const res = document.querySelector(".bk-result")!.textContent!;
    expect(res).toMatch(/12 items extracted|12 entri diekstrak/);
    expect(res).toContain("/opt/keys/restore/20261208-104507-developer-111655");
    expect(res).toMatch(/Mac that runs the panel|Mac yang menjalankan panel/);
    expect(all().some((b) => b.disabled)).toBe(false);
  });

  it("a failed extract: the last error message is shown, the button is enabled again", async () => {
    await show();
    fireEvent.click(openBtn("MacPanel"));
    await waitFor(() => expect(names()).toContain("docs"));
    fireEvent.click(extractBtn("MacPanel/docs"));
    await waitFor(() => expect(jobCb).toBeTruthy());
    await act(async () => jobCb!({ status: "gagal", output: "mulai\nlab: path tidak ada di arsip" }));
    expect(document.querySelector(".alert-bad, [role=alert]")!.textContent).toContain("path tidak ada di arsip");
    expect((extractBtn("MacPanel/docs") as HTMLButtonElement).disabled).toBe(false);
  });

  it("a name that cannot be extracted: shown, cannot be opened, Extract is disabled, and explained", async () => {
    auto = () => ls("", [E("a?b", true, 10, false), E("ok", true), E("x*y.txt", false, 5, false)]);
    render(<BrowseModal name="20261208-104507" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect([...document.querySelectorAll(".bk-open")].map((b) => b.textContent!.trim().split(" ")[0])).toEqual(["ok"]);
    expect(rows().map((r) => r.querySelector<HTMLButtonElement>("button.btn")!.disabled)).toEqual([true, false, true]);
    expect(rows()[0].textContent).toMatch(/cannot be extracted|tidak bisa diekstrak/);
  });

  it("search and pages: 25 entries are shown 10 per page; opening a folder clears the search", async () => {
    const many = Array.from({ length: 25 }, (_, i) => E(`f${String(i).padStart(2, "0")}`, i < 3));
    auto = (u) => (urlPrefix(u) === "" ? ls("", many) : ls(urlPrefix(u), [E("inner.txt", false)]));
    render(<BrowseModal name="20261208-104507" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(10));
    expect(document.querySelector(".pager")).toBeTruthy();
    const input = document.querySelector<HTMLInputElement>("input[type=search]")!;
    fireEvent.change(input, { target: { value: "f2" } });
    await waitFor(() => expect(names()).toEqual(["f20", "f21", "f22", "f23", "f24"]));
    fireEvent.change(input, { target: { value: "f0" } });
    await waitFor(() => expect(names()[0]).toBe("f00"));
    fireEvent.click(openBtn("f00"));
    await waitFor(() => expect(names()).toEqual(["inner.txt"]));
    expect(document.querySelector<HTMLInputElement>("input[type=search]")?.value ?? "").toBe("");
  });

  it("switching to Dotfiles: requests the dotfiles part from the root and resets the breadcrumbs", async () => {
    const seen: string[] = [];
    auto = (u) => {
      seen.push(`${urlPart(u)}|${urlPrefix(u)}`);
      return urlPrefix(u) === "" ? tree[""] : tree.MacPanel;
    };
    render(<BrowseModal name="20261208-104507" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(openBtn("MacPanel"));
    await waitFor(() => expect(crumbs()).toEqual(["ROOT", "MacPanel"]));
    fireEvent.click(screen.getByRole("button", { name: /Dotfile/ }));
    await waitFor(() => expect(seen).toContain("dotfiles|"));
    expect(crumbs()).toEqual(["ROOT"]);
  });

  it("opening nested folders requests the FULL path, and the breadcrumbs mark only the active folder", async () => {
    const seen: string[] = [];
    auto = (u) => {
      seen.push(urlPrefix(u));
      const p = urlPrefix(u);
      if (p === "") return tree[""];
      if (p === "MacPanel") return tree.MacPanel;
      if (p === "MacPanel/wwwroot") return ls(p, [E("app", true)]);
      return ls(p, [E("inner.txt", false)]);
    };
    render(<BrowseModal name="20261208-104507" onClose={() => {}} />);
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(openBtn("MacPanel"));
    await waitFor(() => expect(names()).toContain("wwwroot"));
    fireEvent.click(openBtn("wwwroot"));
    await waitFor(() => expect(names()).toEqual(["app"]));
    fireEvent.click(openBtn("app"));
    await waitFor(() => expect(names()).toEqual(["inner.txt"]));
    expect(seen).toEqual(["", "MacPanel", "MacPanel/wwwroot", "MacPanel/wwwroot/app"]);
    const cur = document.querySelectorAll(".bk-crumbs [aria-current=page]");
    expect(cur).toHaveLength(1);
    expect(cur[0].textContent).toBe("app");
    expect(document.querySelectorAll(".bk-crumbs button")).toHaveLength(3); // root, MacPanel, wwwroot can be clicked
    fireEvent.click(screen.getByRole("button", { name: "wwwroot" }));
    await waitFor(() => expect(names()).toEqual(["app"]));
    expect(seen[seen.length - 1]).toBe("MacPanel/wwwroot"); // the full path, not just the breadcrumb label
  });

  it("an empty folder, a missing folder, and a truncated folder are explained, not shown as an empty table", async () => {
    for (const [resp, re] of [
      [ls("", []), /This folder is empty|Folder ini kosong/],
      [ls("", [], { missing: true }), /not in the archive|tidak ada di arsip/],
      [ls("", [E("a", false)], { truncated: true }), /more items than can be shown|lebih banyak dari yang bisa ditampilkan/],
    ] as [LsResponse, RegExp][]) {
      cleanup();
      auto = () => resp;
      render(<BrowseModal name="20261208-104507" onClose={() => {}} />);
      await waitFor(() => expect(document.body.textContent).toMatch(re));
    }
  });

  it("a loading error: the server message is translated and the retry button loads again", async () => {
    auto = () => new Error("arsip tidak ada (disk lokasinya mungkin sedang tidak terpasang)");
    render(<BrowseModal name="20261208-104507" onClose={() => {}} />);
    await waitFor(() => expect(document.querySelector(".state-bad")).toBeTruthy());
    expect(document.querySelector(".state-bad")!.textContent).toMatch(/not available.*unplugged|arsip tidak ada.*tidak terpasang/i);
    auto = () => tree[""];
    fireEvent.click(screen.getByRole("button", { name: /Retry|Coba lagi/ }));
    await waitFor(() => expect(names()).toEqual(["MacPanel"]));
  });

  it("the copy button copies the exact path of the archive", async () => {
    const writeText = vi.fn(async () => {});
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    await show();
    fireEvent.click(document.querySelector(".bk-where .copy-path button")!);
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("~/MacPanel/backup/staging/20261208-104507/developer.tar.gz"));
  });
});
