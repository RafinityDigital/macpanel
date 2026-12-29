// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLang } from "../../i18n";
import type { SelfStatus } from "./self";
import type { Entry, Versions } from "./versions";

let page: Versions | Error;
let self: SelfStatus;
const asked: string[] = [];
const posts: unknown[] = [];
vi.mock("../../api", () => ({
  get: async (u: string) => {
    if (u === "/api/updates/self") return self;
    asked.push(u);
    if (page instanceof Error) throw page;
    return page;
  },
  post: async (...a: unknown[]) => { posts.push(a); return { job: 7 }; },
  errText: (e: unknown) => (e as Error).message,
  fmtTime: (n: number) => `t${n}`,
}));
vi.mock("../../jobs", async (orig) => ({ ...(await orig<object>()), trackJob: (_: number, __: string, done?: () => void) => done?.() }));

import { wasSeen } from "./self";
import { pieces, releaseDay } from "./versions";
import VersionsTab from "./VersionsTab";

const entry = (version: string, state: Entry["state"], more: Partial<Entry> = {}): Entry => ({ version, date: "2026-12-29", label: "", lang: "id", intro: [], sections: [{ kind: "new", title: "Baru", items: [`isi ${version}`] }], state, installs: [], attempts: [], ...more });
const latest: Versions = { version: "v1.7.0", since: 700, status: "latest", latest: "", url: "", checked: 900, first: 500, news: [], history: [
  entry("1.7.0", "now", { installs: [{ at: 700, version: "v1.7.0" }] }),
  entry("1.6.0", "skipped"),
  entry("1.5.0", "installed", { installs: [{ at: 500, version: "v1.5.0" }] }),
  entry("0.1.0", "", { date: "", label: "rilis pertama" }),
] };
const idle: SelfStatus = { run: { state: "", step: "", from: "", to: "", error: "", started: 0, ended: 0 }, version: "v1.7.0", now: 1000, log: "" };

beforeEach(() => { page = latest; self = idle; asked.length = posts.length = 0; });
afterEach(() => { cleanup(); setLang("id"); localStorage.clear(); });

const text = () => document.body.textContent!;
const folds = () => [...document.querySelectorAll<HTMLDetailsElement>("details.rel-fold")].map((d) => `${d.open ? "v " : "> "}${d.querySelector(".fold-title")!.textContent} | ${d.querySelector(".fold-meta")!.textContent}`);
const open = async () => { render(<VersionsTab />); await screen.findByRole("heading", { name: /^(Riwayat versi|Version history)$/ }); };

it("the latest version: since when, when it was checked, and the history with the newest version open", async () => {
  await open();
  expect([...document.querySelectorAll(".kv > div")].map((d) => d.textContent)).toEqual(["Versi sekarangv1.7.0Terbaru", "Dipasang di Mac init700", "Terakhir diperiksat900"]);
  expect(folds()).toEqual(["v 1.7.0 | 29 Des 2026 · Versi sekarang · Dipasang t700", "> 1.6.0 | 29 Des 2026 · Tidak dipasang di Mac ini", "> 1.5.0 | 29 Des 2026 · Dipasang t500", "> 0.1.0 | rilis pertama"]);
  expect(text()).toContain("tercatat sejak t500. Yang lebih lama mungkin tidak tercatat");
  expect(screen.queryByRole("heading", { name: "Yang baru" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Perbarui MacPanel" })).toBeNull();
  expect(asked).toEqual(["/api/updates/versions?lang=id"]);
});

it("a new version, with every version that was skipped, can be read and then installed", async () => {
  page = { ...latest, status: "new", latest: "v1.9.0", url: "https://github.com/o/r/releases/tag/v1.9.0", news: [entry("1.9.0", "skipped"), entry("1.8.0", "skipped", { lang: "en" })] };
  await open();
  const news = screen.getByRole("heading", { name: "Yang baru" }).closest("section") as HTMLElement;
  expect(within(news).getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["1.9.0 29 Des 2026", "1.8.0 29 Des 2026"]);
  expect([...news.querySelectorAll(".rel")].map((r) => r.textContent!.includes("baru ada dalam bahasa Inggris"))).toEqual([false, true]);
  expect(within(news).getByRole("link").getAttribute("href")).toBe("https://github.com/o/r/releases/tag/v1.9.0");
  fireEvent.click(screen.getByRole("button", { name: "Perbarui MacPanel" }));
  expect([...document.querySelectorAll(".modal dd")].map((d) => d.textContent)).toEqual(["v1.7.0", "v1.9.0"]);
  await waitFor(() => expect(document.querySelectorAll(".modal .rel")).toHaveLength(2));
  fireEvent.click(screen.getByRole("button", { name: "Perbarui sekarang" }));
  await waitFor(() => expect(posts).toEqual([["/api/updates/apply", { target: "panel", confirm: "panel" }]]));
});

it("a new version whose notes cannot be read can still be installed, and a strange address is no link", async () => {
  page = { ...latest, status: "new", latest: "v1.9.0", url: "javascript:alert(1)" };
  await open();
  expect(text()).toContain("Catatan untuk v1.9.0 tidak bisa dibaca di sini.");
  expect(document.querySelector('a[href^="javascript"]')).toBeNull();
  expect(screen.getByRole("button", { name: "Perbarui MacPanel" })).toBeTruthy();
});

it("updates that failed stand above the version that stayed", async () => {
  const attempts = [{ at: 660, to: "v1.7.0", result: "undone", error: "start" }, { at: 650, to: "v1.7.0", result: "cut", error: "" }, { at: 0, to: "v1.7.0", result: "failed", error: "unknown" }, { at: 630, to: "v1.7.0", result: "broken", error: "build" }];
  page = { ...latest, history: [latest.history[0], entry("1.6.0", "installed", { installs: [{ at: 600, version: "v1.6.0" }], attempts })] };
  await open();
  const order = [...document.querySelectorAll(".rel-failed, .rel-fold .fold-title")].map((x) => x.textContent!.trim());
  expect(order).toEqual(["1.7.0", "Pembaruan ke v1.7.0 gagal, lalu versi lama dikembalikan. Versi baru tidak mau menyala. t660", "Pembaruan ke v1.7.0 terputus sebelum selesai. t650", "Pembaruan ke v1.7.0 gagal.",
    "Pembaruan ke v1.7.0 gagal dan versi lama tidak pulih sepenuhnya. Versi baru tidak bisa dibangun, sering karena internet terputus. t630", "1.6.0"]);
});

it("without a history, without git, without notes, and before the first check", async () => {
  page = { ...latest, version: "dev", since: 0, status: "nogit", checked: 0, first: 0, history: [entry("dev", "now", { date: "", lang: "", sections: [] })] };
  await open();
  expect([...document.querySelectorAll(".kv > div")].map((d) => d.textContent)).toEqual(["Versi sekarangdev", "Dipasang di Mac iniWaktunya tidak tercatat"]);
  expect(text()).toContain("dipasang tanpa git");
  expect(text()).toContain("belum tercatat");
  expect(text()).toContain("Tidak ada catatan untuk versi ini.");
  expect(folds()).toEqual(["v dev | Versi sekarang"]);
  cleanup();
  page = { ...latest, status: "unknown", checked: 0 };
  await open();
  expect(text()).toContain("Belum diketahui");
  expect(text()).not.toContain("Terbaru");
  expect(screen.getByRole("link", { name: "Periksa sekarang" }).getAttribute("href")).toBe("#/pembaruan");
});

it("a build between two releases, and one that was installed more than once, are listed in full", async () => {
  page = { ...latest, version: "v1.7.0-2-gabc1234-dirty", history: [entry("1.7.0", "now", { installs: [{ at: 800, version: "v1.7.0-2-gabc1234-dirty" }, { at: 0, version: "v1.7.0" }] })] };
  await open();
  expect([...document.querySelectorAll(".rel-runs li")].map((l) => l.textContent)).toEqual(["v1.7.0-2-gabc1234-dirty Dipasang t800", "v1.7.0 Pernah dipasang"]);
});

it("text from the notes stays text: only bold and code are marks", async () => {
  const items = ["**Tebal `a<b>`** lalu `x **y**` <img src=x onerror=alert(1)> [z](https://example.com) 2 ** 3"];
  page = { ...latest, history: [entry("1.7.0", "now", { intro: ["<script>1</script>"], sections: [{ kind: "other", title: "<i>Lain</i>", items }] })] };
  await open();
  const rel = document.querySelector(".rel") as HTMLElement;
  expect(rel.querySelectorAll("img, script, i, a")).toHaveLength(0);
  expect(rel.querySelector("li")!.textContent).toBe("Tebal a<b> lalu x **y** <img src=x onerror=alert(1)> [z](https://example.com) 2 ** 3");
  expect([...rel.querySelectorAll("strong, code")].map((x) => `${x.tagName} ${x.textContent}`)).toEqual(["STRONG Tebal a<b>", "CODE a<b>", "CODE x **y**"]);
  expect(rel.querySelector(".h3")!.textContent).toBe("<i>Lain</i>");
  expect(pieces("`").concat(pieces("****"), pieces("** a **"))).toEqual([{ as: "text", text: "`" }, { as: "text", text: "****" }, { as: "text", text: "** a **" }]);
});

it("a long history has pages and a search in what the notes say", async () => {
  page = { ...latest, history: Array.from({ length: 23 }, (_, i) => entry(`1.${23 - i}.0`, i ? "" : "now", { sections: [{ kind: "fixed", title: "Diperbaiki", items: [i === 20 ? "Kucing `macpanel waf`" : "lain"] }] })) };
  await open();
  expect(folds()).toHaveLength(10);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "kucing macpanel waf" } });
  expect(folds()).toEqual(["> 1.3.0 | 29 Des 2026"]);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "zzz" } });
  expect(folds()).toEqual([]);
  expect(text()).toContain("zzz");
});

it("opening the tab counts as having seen what is new; an update that runs or failed shows its state here too", async () => {
  self = { ...idle, run: { ...idle.run, state: "ok", from: "v1.6.0", to: "v1.7.0", ended: 990 }, log: "x" };
  await open();
  await waitFor(() => expect(wasSeen(self.run)).toBe(true));
  expect(text()).not.toContain("MacPanel sekarang");
  cleanup();
  localStorage.clear();
  self = { ...self, run: { ...self.run, error: "checks" } }; // its log is on the first tab
  await open();
  expect(wasSeen(self.run)).toBe(false);
  cleanup();
  page = { ...latest, status: "new", latest: "v1.8.0" };
  self = { ...idle, run: { ...idle.run, state: "running", step: "build", from: "v1.7.0", to: "v1.8.0", started: 990 } };
  await open();
  await waitFor(() => expect(document.querySelector('[aria-current="step"]')).toBeTruthy());
  expect(screen.queryByRole("button", { name: "Perbarui MacPanel" })).toBeNull();
});

it("an error can be tried again, and the language is asked for", async () => {
  page = new Error("putus");
  render(<VersionsTab />);
  fireEvent.click(await screen.findByRole("button", { name: "Coba lagi" }));
  await waitFor(() => expect(asked).toHaveLength(2));
  cleanup();
  page = latest;
  setLang("en");
  await open();
  expect(asked.at(-1)).toBe("/api/updates/versions?lang=en");
  expect(folds()[0]).toBe("v 1.7.0 | Dec 29, 2026 · Current version · Installed t700");
  expect(text()).toContain("The notes of this version are only in Indonesian.");
  expect(text()).not.toMatch(/ops\.|\b(Versi|Dipasang|Riwayat)\b/);
  expect(releaseDay(entry("1.0.0", "", { date: "2026-01-01" }))).toBe("Jan 1, 2026");
});
