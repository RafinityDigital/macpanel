// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";

vi.hoisted(() => {
  Object.defineProperty(window, "matchMedia", { configurable: true, value: () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} }) });
  window.scrollTo = () => {};
  HTMLElement.prototype.scrollIntoView = () => {};
});
// This tests what is around the pages, not the pages.
vi.mock("./pages/Overview", () => ({ default: () => <h1>Ringkasan</h1> }));
vi.mock("./pages/Sites", () => ({ default: () => <h1>daftar situs</h1> }));
vi.mock("./pages/Databases", () => ({ default: () => <h1>daftar database</h1> }));
vi.mock("./pages/Security", () => ({ default: () => <h1>keamanan</h1> }));

import App from "./App";
import { setLang } from "./i18n";
import { setRole } from "./role";
import { setPublicSettings } from "./settings";

let me: Record<string, unknown> = {};
let asked: string[] = [];
const replies: Record<string, unknown> = {
  "/api/sites": { sites: [{ name: "toko", host: "toko.lab", mode: "php", system: false, enabled: true, http: 200, ms: 1, ssl_days: 90 }] },
  "/api/db": { databases: { mariadb: ["toko_db"], mysql: [], pgsql: [] }, system: [] },
  "/api/docs": { docs: [] }, // an index that is complete is kept for a while
};
beforeEach(() => {
  setLang("id");
  setPublicSettings({ name: "MacPanel" });
  asked = [];
  vi.stubGlobal("fetch", async (url: string) => {
    const path = url.split("?")[0];
    asked.push(path);
    return { status: 200, ok: true, text: async () => JSON.stringify(path === "/api/me" ? me : (replies[path] ?? {})) };
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); document.body.className = ""; setRole("admin"); });

const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 5)); });
const open = async (hash: string, role: string, o: Record<string, unknown> = {}) => {
  me = { user: "sari", role, csrf: "x", lang: "id", must_change: false, ...o };
  location.hash = hash;
  render(<App />);
  await settle();
};
const made = (name: string, rights: string[], seed = "") => ({ role_name: name, role_seed: seed, rights });
const menu = () => [...document.querySelectorAll(".side a .side-text")].map((x) => x.textContent!);
const note = () => document.querySelector(".main .alert")?.textContent ?? "";
const title = () => screen.getByRole("heading", { level: 1 }).textContent;

it.each([
  [["view", "deploy"], "daftar situs", ["Website"], /^Peran Frontend: Anda bisa membuka situs yang dipilihkan admin\./],
  [["dbBackup"], "daftar database", ["Database"], /^Peran Frontend: Anda bisa membuka database yang dipilihkan admin\./],
  [["view", "dbUsers"], "daftar situs", ["Website", "Database"], /^Peran Frontend: Anda bisa membuka situs dan database yang dipilihkan admin\./],
  [["logins"], "keamanan", [], /^Peran Frontend: Anda bisa membaca catatan login semua akun di menu Keamanan\./],
] as [string[], string, string[], RegExp][])("a role with %j: its first page, its menu, and its own name in the note and the profile menu", async (rights, first, pages, want) => {
  await open("", "operator", made("Frontend", rights));
  expect(title()).toBe(first);
  expect(menu()).toEqual([...pages, "Keamanan", "Dokumentasi"]);
  expect(note()).toMatch(want);
  fireEvent.click(document.querySelector(".pmenu-btn")!);
  expect(document.body.textContent).toContain("@sari · Frontend");
  expect(document.body.textContent).not.toContain("Operator");
});

it("the name of an example role is in the language of the reader, until somebody gave it another name", async () => {
  await open("", "operator", { ...made("", ["view", "deploy"], "manager"), lang: "en" });
  expect(note()).toMatch(/^Manager role: you can open the sites an admin picked for you\./);
  cleanup();
  setLang("id");
  await open("", "operator", made("", ["view", "deploy"], "manager"));
  expect(note()).toMatch(/^Peran Pengelola:/);
  cleanup();
  await open("", "operator", made("Tim web", ["view", "deploy"], "manager"));
  expect(note()).toMatch(/^Peran Tim web:/);
});

it("a page that is not part of the role says so with the name of the role, and leads to its first page; the address of the Overview simply opens that", async () => {
  await open("#/website", "operator", made("Arsip", ["dbBackup"]));
  expect(title()).toBe("Halaman ini tidak termasuk peran Anda");
  expect(document.querySelector(".main")!.textContent).toContain("Peran Arsip tidak membuka halaman ini.");
  expect(screen.getByRole("link", { name: "Buka Database" }).getAttribute("href")).toBe("#/database");
  cleanup();
  await open("#/ringkasan", "operator", made("Arsip", ["dbBackup"]));
  expect(title()).toBe("daftar database");
});

it("an admin and Read-only see what they always saw", async () => {
  await open("", "admin");
  expect([title(), note()]).toEqual(["Ringkasan", ""]);
  for (const p of ["Ringkasan", "Website", "Database", "Aplikasi", "Aktivitas", "Pengguna", "Pengaturan"]) expect(menu(), p).toContain(p);
  cleanup();
  await open("", "viewer");
  expect(title()).toBe("Ringkasan");
  expect(note()).toMatch(/hanya-baca/i);
  expect(menu()).not.toContain("Pengguna");
  expect(menu()).toContain("Aktivitas");
});

it("the search asks for and lists only what the role opens, and keeps nothing for the next account", async () => {
  const search = async (q: string) => {
    fireEvent.click(document.querySelector(".top-search")!);
    await settle();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: q } });
    return within(screen.getByRole("listbox")).queryAllByRole("option").map((x) => x.textContent!);
  };
  await open("", "operator", made("Arsip", ["dbBackup"]));
  asked = [];
  expect((await search("toko")).join()).toMatch(/toko_db/);
  expect(asked.filter((p) => p !== "/api/docs" && p !== "/api/jobs/active")).toEqual(["/api/db"]);
  expect((await search("website")).filter((x) => /^Website/.test(x))).toEqual([]);
  cleanup();
  await open("", "operator", { ...made("Frontend", ["view"]), user: "budi" });
  const hits = (await search("toko")).join();
  expect(hits).toMatch(/toko\.lab/);
  expect(hits).not.toMatch(/toko_db/);
});
