// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useSyncExternalStore } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLang } from "../i18n";

const row = (name: string, extra: Record<string, unknown> = {}) => ({ kind: "tool", source: "homebrew", name, from: "1.0", to: "1.1", pinned: false, major: false, upgradable: true, target: name, note: "", ...extra });
const lib = (name: string) => row(name, { kind: "lib", note: "bulk" });
const PANEL = row("macpanel", { kind: "panel", source: "git", target: "panel", from: "v1.0.0", to: "v2.0.0" });
const TOOLS = ["bat", "eza", "fzf", "gh", "git", "jq", "ripgrep", "tmux", "yq"].map((n) => row(n));
const kept = (updates: unknown[], more: object = {}) => ({ updates, pins: [], errors: [], checked: 100, checking: false, failed: false, ...more });
const AUTO = { enabled: true, mode: "install", every: "weekly", day: "sun", time: "04:00", now: 100, state: "on", next: 200, missed: 0, retry: 0, waiting: [], waiting_why: "", hold: null, last: { id: 1, at: 1, ended: 2, late: false, mode: "install", result: "ok", why: "", installed: [], failed: null, skipped: [], errors: [] }, backup_ok: true, log: "" };

let answer: object = kept([]);
let fresh: (() => Promise<object>) | null = null;
let auto: object = AUTO;
let jobs: { id: number; status: string; action: string }[] = [];
const subs = new Set<() => void>();
const gets: string[] = [];
vi.mock("../api", () => ({
  get: async (u: string) => {
    gets.push(u);
    if (u.startsWith("/api/updates/plan")) return { target: "x", requested: [{ name: "x", from: "1.0", to: "1.1" }], dependents: [], pinned: [], restart: [], skipped: [], notes: [], databases: [], backup: { ok: true, loc: "", last: 1 } };
    if (u === "/api/updates/auto") return auto;
    if (u === "/api/updates/self") return {};
    return u.endsWith("fresh=1") && fresh ? fresh() : answer;
  },
  post: async () => ({ job: 7 }),
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
  fmtTime: (n: number) => `T${n}`,
}));
vi.mock("../jobs", () => ({
  isActive: (s: string) => s === "antre" || s === "berjalan",
  trackJob: () => {},
  useTrackedJobs: () => useSyncExternalStore((cb) => { subs.add(cb); return () => subs.delete(cb); }, () => jobs),
}));

import Updates from "./Updates";

const later = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const list = () => [...document.querySelectorAll(".up-name")].map((x) => x.textContent);
const lists = () => gets.filter((u) => u === "/api/updates").length;
const button = (name: RegExp | string) => screen.getByRole<HTMLButtonElement>("button", { name });
const show = async (sub = "") => {
  render(<Updates sub={sub} />);
  await later(10);
};

beforeEach(() => {
  vi.useFakeTimers();
  setLang("id");
  answer = kept([]);
  fresh = null;
  auto = AUTO;
  jobs = [];
  gets.length = 0;
});
afterEach(() => { cleanup(); vi.useRealTimers(); });

it.each([
  ["id", "Diperiksa T100. Memeriksa lagi…", "Diperiksa T200.", "Memeriksa…", "Periksa lagi"],
  ["en", "Checked T100. Checking again…", "Checked T200.", "Checking…", "Check again"],
] as const)("the last list shows at once, says that a check is busy, and is replaced when that is done (%s)", async (lang, busy, done, wait, again) => {
  setLang(lang);
  answer = kept([row("gh")], { checking: true });
  await show();
  expect(list()).toEqual(["gh"]);
  expect(screen.getByText(busy)).toBeTruthy();
  expect(button(wait).disabled).toBe(true);
  await later(3000);
  expect(list()).toEqual(["gh"]);
  expect(button(wait).disabled).toBe(true);
  answer = kept([row("jq")], { checked: 200 });
  await later(3000);
  expect(list()).toEqual(["jq"]);
  expect(screen.getByText(done)).toBeTruthy();
  expect(button(again).disabled).toBe(false);
  const n = lists();
  await later(60_000);
  expect(lists()).toBe(n); // nothing is on its way, so nothing is asked
});

it("the package, the search and the filter stay as they are when a newer list arrives", async () => {
  answer = kept([...TOOLS, lib("nss")], { checking: true });
  await show();
  fireEvent.click(button(/^Alat/));
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "g" } });
  fireEvent.click(button(/^Upgrade\s*gh$/));
  await later(10);
  const dialog = screen.getByRole("dialog");
  fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "gh" } });
  answer = kept([row("ripgrep"), row("mise-x", { kind: "runtime" }), lib("nss")], { checked: 200 });
  await later(3000);
  expect(screen.getByText("Diperiksa T200.")).toBeTruthy();
  expect(screen.getByRole("dialog")).toBe(dialog);
  expect(within(dialog).getByRole<HTMLInputElement>("textbox").value).toBe("gh");
  expect(within(dialog).getByRole<HTMLButtonElement>("button", { name: "Upgrade" }).disabled).toBe(false);
  expect(screen.getByRole<HTMLInputElement>("searchbox").value).toBe("g");
  expect(button(/^Alat/).getAttribute("aria-pressed")).toBe("true");
  expect(list()).toEqual(["ripgrep"]);
  expect(gets.filter((u) => u.startsWith("/api/updates/plan"))).toHaveLength(1);
});

it("a filter that has nothing left stays selected", async () => {
  answer = kept([row("gh"), row("node", { kind: "runtime" }), lib("nss")], { checking: true });
  await show();
  fireEvent.click(button(/^Alat/));
  answer = kept([row("node", { kind: "runtime" }), lib("nss")]);
  await later(3000);
  expect(button(/^Alat/).getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByText("Semua Alat sudah terbaru")).toBeTruthy();
});

it("the dialogs for all libraries and for MacPanel keep what they were opened with", async () => {
  answer = kept([PANEL, lib("nss"), lib("icu4c")], { checking: true });
  await show();
  fireEvent.click(button("Lihat pustaka"));
  fireEvent.click(button("Perbarui 2 pustaka"));
  answer = kept([lib("nss")], { checking: true });
  await later(3000);
  expect(within(screen.getByRole("dialog")).getByRole("heading").textContent).toBe("Perbarui 2 pustaka");
  cleanup();
  answer = kept([PANEL], { checking: true });
  await show();
  fireEvent.click(button("Perbarui MacPanel"));
  answer = kept([], { errors: ["panel"] });
  await later(3000);
  expect(within(screen.getByRole("dialog")).getByText("v2.0.0")).toBeTruthy();
});

it("a link to a package that only the newer list has does not move the user to another filter", async () => {
  answer = kept([row("gh"), row("jq")], { checking: true });
  await show("nss");
  expect(list()).toEqual(["gh", "jq"]);
  answer = kept([row("gh"), row("jq"), lib("nss")]);
  await later(3000);
  expect(button(/^Semua/).getAttribute("aria-pressed")).toBe("true");
  expect(list()).toContain("gh");
});

it("after an update the list comes without that package, and a package that has to be looked at again cannot be pressed", async () => {
  answer = kept([row("gh"), row("jq", { changed: true }), row("yq")]);
  await show();
  const act1 = (name: string) => within(screen.getByText(name, { selector: ".up-name" }).closest("li")!).getAllByRole<HTMLButtonElement>("button");
  expect(act1("jq").map((b) => [b.textContent, b.disabled])).toEqual([["Periksa lagi dulu jq", true]]);
  act(() => { jobs = [{ id: 1, status: "berjalan", action: "update_apply gh" }]; subs.forEach((f) => f()); });
  answer = kept([row("jq", { changed: true }), row("yq")], { checking: true });
  act(() => { jobs = []; subs.forEach((f) => f()); });
  await later(10);
  expect(list()).toEqual(["jq", "yq"]);
  expect(act1("jq").map((b) => [b.textContent, b.disabled])).toEqual([["Memeriksa… jq", true]]);
  expect(act1("yq").some((b) => b.textContent === "Upgrade yq" && !b.disabled)).toBe(true);
  expect(gets).not.toContain("/api/updates?fresh=1");
});

it("an automatic update that ended is taken out first, then a new check is asked for", async () => {
  answer = kept([row("gh"), row("jq")]);
  await show();
  answer = kept([row("jq")]);
  let done = (_: object) => {};
  fresh = () => new Promise((r) => { done = r; });
  auto = { ...AUTO, last: { ...AUTO.last, id: 2 } };
  await later(30_000);
  expect(list()).toEqual(["jq"]);
  expect(gets.filter((u) => u === "/api/updates?fresh=1")).toHaveLength(1);
  done(kept([row("yq")], { checked: 300 }));
  await later(10);
  expect(list()).toEqual(["yq"]);
});

it.each([["id", /Pemeriksaan terakhir gagal\. Daftar ini dari pemeriksaan sebelumnya/], ["en", /The last check failed\. This list is from the one before/]] as const)("a check that failed says so and leaves the list (%s)", async (lang, text) => {
  setLang(lang);
  answer = kept([row("gh")], { checking: true });
  await show();
  expect(screen.queryByText(text)).toBeNull();
  answer = kept([row("gh")], { failed: true });
  await later(3000);
  expect(screen.getByText(text)).toBeTruthy();
  expect(list()).toEqual(["gh"]);
});

it("a hidden tab does not ask, and Check again waits for the new list", async () => {
  answer = kept([row("gh")], { checking: true });
  await show();
  const hidden = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  const n = lists();
  await later(30_000);
  expect(lists()).toBe(n);
  hidden.mockRestore();
  answer = kept([row("gh")]);
  await later(3000);
  let done = (_: object) => {};
  fresh = () => new Promise((r) => { done = r; });
  fireEvent.click(button("Periksa lagi"));
  await later(10_000);
  expect(button("Memeriksa…").disabled).toBe(true);
  expect(list()).toEqual(["gh"]);
  done(kept([row("jq")], { checked: 200 }));
  await later(10);
  expect(list()).toEqual(["jq"]);
});
