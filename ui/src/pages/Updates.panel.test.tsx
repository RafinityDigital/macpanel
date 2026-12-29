// @vitest-environment jsdom
/// <reference types="node" />
import { readFileSync } from "node:fs";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLang } from "../i18n";

const base = { pinned: false, major: false, upgradable: false, note: "" };
const updates = [
  { ...base, upgradable: true, kind: "panel", source: "git", name: "macpanel", from: "v1.0.0", to: "v2.0.0", target: "panel", note: "deploy", behind: 3, homepage: "https://github.com/o/r/releases/tag/v2.0.0" },
  { ...base, kind: "runtime", source: "homebrew", name: "php", from: "8.5.1", to: "9.0.0", target: "php", note: "major", major: true, action_page: "runtime" },
];
const all = { updates, pins: [], errors: [], checked: 0 };
let resp: object;
const never = { run: { state: "", step: "", from: "", to: "", error: "", started: 0, ended: 0 }, version: "v1.0.0", now: 1000, log: "" };
let self: object | null = never;
const note = (version: string, text: string) => ({ version, date: "2026-12-29", label: "", lang: "id", intro: [], sections: [{ kind: "new", title: "Baru", items: [text] }], state: "", installs: [], attempts: [] });
const versions = { version: "v1.0.0", since: 900, status: "new", latest: "v2.0.0", url: "", checked: 950, first: 900, news: [note("2.0.0", "dua"), note("1.5.0", "satu setengah")], history: [note("1.0.0", "satu")] };
const posts: unknown[] = [];
const AUTO = { enabled: false, mode: "notify", every: "weekly", day: "sun", time: "04:00", now: 1, state: "off", next: 0, missed: 0, retry: 0, waiting: [], waiting_why: "", hold: null, last: null, backup_ok: true, log: "" };
vi.mock("../api", () => ({
  get: async (u: string) => {
    if (u === "/api/updates/auto") return AUTO;
    if (u === "/api/updates/self") {
      if (!self) throw new Error("502");
      return self;
    }
    if (u.startsWith("/api/updates/versions?lang=")) return versions;
    return resp;
  },
  post: async (_: string, b: unknown) => {
    posts.push(b);
    return { job: 7 };
  },
  errText: (e: unknown) => String(e),
  fmtTime: String,
}));

vi.mock("../jobs", async (orig) => ({ ...(await orig<object>()), trackJob: (_: number, __: string, done?: () => void) => done?.() }));

import { PANEL_UPDATE } from "../features/updates/SelfUpdate";
import { visible } from "../features/updates/self";
import { TAB } from "../features/updates/versions";
import Updates from "./Updates";

beforeEach(() => { resp = all; self = never; posts.length = 0; });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); setLang("id"); localStorage.clear(); });

it("one button updates MacPanel, after saying what will happen", async () => {
  render(<Updates />);
  fireEvent.click(await screen.findByRole("button", { name: "Perbarui MacPanel" }));
  expect(screen.getByRole("heading", { name: "MacPanel v2.0.0 tersedia" })).toBeTruthy();
  expect([...document.querySelectorAll(".modal dd")].map((d) => d.textContent)).toEqual(["v1.0.0", "v2.0.0"]);
  expect(screen.queryByText("macpanel")).toBeNull();
  expect(document.querySelector(".modal input")).toBeNull();
  expect(posts).toEqual([]);
  // Everything that the update brings is in the dialog, in a part that scrolls by itself; the page on GitHub is an extra.
  const box = await screen.findByRole("region", { name: "Yang baru" });
  expect([...box.querySelectorAll("h3, li")].map((x) => x.textContent!.trim())).toEqual([expect.stringMatching(/^2\.0\.0 /), "dua", expect.stringMatching(/^1\.5\.0 /), "satu setengah"]);
  expect(box.tabIndex).toBe(0);
  expect(document.querySelector('.modal a[href="https://github.com/o/r/releases/tag/v2.0.0"]')).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Perbarui sekarang" }));
  await waitFor(() => expect(document.querySelector(".modal")).toBeNull());
  expect(posts).toEqual([{ target: "panel", confirm: "panel" }]);
  expect(screen.getByRole("link", { name: "Lihat yang baru" }).getAttribute("href")).toBe("#/pembaruan/macpanel");
  expect(document.body.textContent).not.toContain("git pull");
});

const run = (state: string, step = "check", error = "") => ({ run: { state, step, from: "v1.0.0", to: "v2.0.0", error, started: 900, ended: 990 }, version: "v1.0.0", now: 1000, log: "the log" });

it("shows the step, stays through the restart, and loads the new interface at the end", async () => {
  vi.useFakeTimers();
  const reload = vi.fn();
  vi.stubGlobal("location", { ...window.location, reload });
  self = run("running", "install");
  render(<Updates />);
  await act(() => vi.advanceTimersByTimeAsync(50));
  expect(document.querySelector('[aria-current="step"]')!.textContent).toBe("Memasang dan memulai ulang panel");
  expect(document.querySelectorAll(".self-steps .done")).toHaveLength(3);
  expect(screen.queryByRole("button", { name: "Perbarui MacPanel" })).toBeNull();
  self = null;
  await act(() => vi.advanceTimersByTimeAsync(2100));
  expect(document.querySelector('[aria-current="step"]')).toBeTruthy();
  expect(document.body.textContent).toContain("Panel sedang dimulai ulang");
  self = { ...run("ok"), version: "v2.0.0" };
  await act(() => vi.advanceTimersByTimeAsync(2100));
  expect(reload).toHaveBeenCalledTimes(1);
  expect(document.body.textContent).toContain("MacPanel sekarang v2.0.0.");
});

it.each([
  ["failed", "build", "Panel yang sekarang tidak diubah", false],
  ["undone", "start", "Versi v1.0.0 sudah dikembalikan", false],
  ["cut", "", "terputus", false],
  ["broken", "start", "tidak pulih sepenuhnya", true],
])("a result %s says what is running now, in both languages", async (state, error, text, command) => {
  self = run(state, "check", error);
  render(<Updates />);
  await waitFor(() => expect(document.body.textContent).toContain(text));
  expect(!!screen.queryByText(PANEL_UPDATE)).toBe(command);
  expect(document.querySelector(".logbox")!.textContent).toBe("the log");
  cleanup();
  setLang("en");
  render(<Updates />);
  await waitFor(() => expect(document.querySelector(".logbox")).toBeTruthy());
  expect(document.body.textContent).not.toMatch(/ops\.self|\bVersi\b|gagal/);
});

it("a result goes away by itself, and once another version is running", () => {
  const s = (state: "ok" | "failed" | "broken", version: string, ago: number) => visible({ ...run(state), run: { ...run(state).run, state, ended: 1000 }, version, now: 1000 + ago });
  expect([s("ok", "v2.0.0", 60), s("ok", "v2.0.0", 6 * 86400), s("ok", "v2.0.0", 7 * 86400), s("ok", "v3.0.0", 60)]).toEqual([true, true, false, false]);
  expect([s("failed", "v1.0.0", 3600), s("failed", "v1.0.0", 90000), s("failed", "v2.0.0", 60)]).toEqual([true, false, false]);
  expect([s("broken", "v1.0.0", 90000), s("broken", "v2.0.0", 60)]).toEqual([true, false]);
});

it.each(["", "checks"])("after an update (%s) the way to what is new stays until it is closed, once per update", async (error) => {
  resp = { ...all, updates: [updates[1]] };
  self = { ...run("ok", "check", error), version: "v2.0.0" };
  render(<Updates />);
  expect((await screen.findByRole("link", { name: "Lihat yang baru" })).getAttribute("href")).toBe("#/pembaruan/macpanel");
  expect(document.body.textContent).toContain("MacPanel sekarang v2.0.0");
  expect(!!document.querySelector(".logbox")).toBe(error !== "");
  fireEvent.click(screen.getByRole("button", { name: "Tutup" }));
  expect(document.body.textContent).not.toContain("MacPanel sekarang v2.0.0");
  expect(document.activeElement?.getAttribute("role")).toBe("tab");
  cleanup();
  render(<Updates />);
  await screen.findByText("php", { selector: ".up-name" });
  expect(document.body.textContent).not.toContain("MacPanel sekarang v2.0.0");
  cleanup();
  const next = { ...run("ok", "check", error), version: "v2.0.0", now: 3000 };
  self = { ...next, run: { ...next.run, ended: 2990 } };
  render(<Updates />);
  expect(await screen.findByRole("button", { name: "Tutup" })).toBeTruthy();
});

it("the command is the same as the one `macpanel update check` prints", () => {
  const cli = /PANEL_UPDATE = f"cd \{OPS\}\/panel && ([^"]+)"/.exec(readFileSync("../cli/labcli/update.py", "utf8"))?.[1];
  expect(cli).toBeTruthy();
  expect(PANEL_UPDATE).toBe(`cd ~/MacPanel/server/panel && ${cli}`);
});

it("a major version that is handled on another page ends in a link to that page, not a disabled button", async () => {
  render(<Updates />);
  const li = (await screen.findByText("php", { selector: ".up-name" })).closest("li") as HTMLElement;
  const act = li.querySelector(".up-act") as HTMLElement;
  expect(act.querySelector("a.btn")?.getAttribute("href")).toBe("#/runtime");
  expect(li.querySelectorAll('a[href="#/runtime"]')).toHaveLength(1);
  expect([...act.querySelectorAll("button")].some((b) => b.disabled)).toBe(false);
});

it("says that MacPanel is up to date only when the server compared the versions", async () => {
  const rest = { ...all, updates: [updates[1]], panel: "v0.2.0" };
  resp = rest;
  render(<Updates />);
  expect(await screen.findByText("MacPanel v0.2.0 sudah versi terbaru.")).toBeTruthy();
  cleanup();
  for (const r of [{ ...rest, panel: "", errors: ["panel"] }, { ...rest, panel: undefined }, { ...all, panel: "v0.1.0" }]) {
    resp = r;
    render(<Updates />);
    await screen.findByText("php", { selector: ".up-name" });
    expect(document.body.textContent).not.toContain("sudah versi terbaru");
    cleanup();
  }
});

it("the links on the About card open the list and the versions, and no package takes the name of that tab", async () => {
  const about = readFileSync("src/features/about/AboutCard.tsx", "utf8");
  expect([...about.matchAll(/href="(#\/pembaruan[^"]*)"/g)].map((m) => m[1])).toEqual([TAB, "#/pembaruan"]);
  render(<Updates sub="macpanel" />);
  expect((await screen.findByRole("tab", { name: "Versi MacPanel" })).getAttribute("aria-selected")).toBe("true");
  expect(await screen.findByRole("heading", { name: "Riwayat versi" })).toBeTruthy();
});

it("a locked package has one button for the update; unlocking is a link next to its state and says when it is not needed", async () => {
  resp = { ...all, updates: [{ ...base, kind: "service", source: "homebrew", name: "mysql@8.4", from: "8.4.1", to: "8.4.2", target: "mysql@8.4", pinned: true, upgradable: true }] };
  render(<Updates />);
  const li = (await screen.findByText("mysql@8.4", { selector: ".up-name" })).closest("li") as HTMLElement;
  expect(li.querySelectorAll(".up-act button")).toHaveLength(1);
  expect(li.textContent).toContain("Versi dikunci");
  fireEvent.click(li.querySelector(".linklike") as HTMLElement);
  expect(document.querySelector(".modal")!.textContent).toContain("kuncinya tidak perlu dibuka: tekan Upgrade");
});
