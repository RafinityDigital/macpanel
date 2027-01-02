// @vitest-environment jsdom
// What somebody with a role that an admin made meets on the pages about sites and databases. The server here refuses what the rights do not include, as the real
// one does, and no page may come across that.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";

const REFUSED = "tidak termasuk akses akun ini";
let api: Record<string, unknown> = {};
let refused: string[] = [];
vi.mock("../../api", async (orig) => {
  const real = await orig<typeof import("../../api")>();
  return {
    ...real,
    get: async (u: string) => {
      const path = u.split("?")[0];
      if (path in api) return api[path];
      refused.push(path);
      throw new real.ApiError(403, REFUSED, { error: REFUSED });
    },
    post: async () => ({}),
  };
});
import { setLang } from "../../i18n";
import { setRole, type Right } from "../../role";
import Databases from "../../pages/Databases";
import Deploy from "../../pages/Deploy";
import LoginHistoryCard from "../security/LoginHistoryCard";
import { CopyPage } from "./CopyPage";
import { SiteDetail } from "./SiteDetail";
import { SiteList } from "./SiteList";
import { healthHelp, type Site } from "./types";

const site = { name: "toko", host: "toko.lab", mode: "php", target: "", php: "8.4", system: false, enabled: true, http: 200, ms: 1, ssl_days: 90 };
const settings = { kind: "php", model: null, system: false, laravel: true, folder: true };
const git = { branch: "main", commit: "a1b2c3d x", dirty: false, remote: true, host: "github.com", path: "org/toko.git", ssh: true, deploy_key: false };
const run = (id: string, db: object | null) => ({ id, at: 1, seconds: 3, by: "sari", how: "panel", ok: true, now: false, can: false, from: { commit: "a", subject: "a" }, to: { commit: "b", subject: "b" }, steps: [], db });
const copy = { name: "toko-a", parent: "toko", branch: "feature/a", kind: "laravel", state: "ok", commit: "a1b2c3d", subject: "x", created: 1, updated: 1, data: "copy", uploads: false, size: 1, net_until: 0, public: false, gone: false, old: false, blank: [], error: "", job: 0 };
const check = { ok: true, why: "", kind: "laravel", db: { engine: "mariadb", bytes: 5 }, uploads: 0, warn: ["real_data"] };

const as = (...rights: Right[]) => setRole("operator", rights, "Frontend");
const show = async (x: React.ReactNode) => {
  cleanup();
  refused = [];
  render(<>{x}</>);
  await act(async () => { await new Promise((r) => setTimeout(r, 30)); });
};
const text = () => document.body.textContent!;
const buttons = () => screen.queryAllByRole("button").map((b) => b.textContent!.trim());
beforeEach(() => {
  setLang("id");
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} }));
  api = {
    "/api/sites": { sites: [site, { ...site, name: "blog", host: "blog.lab", enabled: false }] },
    "/api/sites/toko/settings": settings,
    "/api/sites/toko/uptime": {},
    "/api/sites/toko/logs": { lines: [] },
    "/api/sites/toko/traffic": {},
  };
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setRole("admin"); });

it("who only looks at sites gets the address and the traffic, without a form, a button or an error", async () => {
  as("view");
  await show(<SiteDetail name="toko" />);
  expect(screen.getAllByRole("tab").map((x) => x.textContent)).toEqual(["Umum", "Trafik", "Log"]);
  expect(text()).toContain("Keadaan, trafik, dan log situs ini.");
  expect([refused, text().includes(REFUSED), buttons().filter((b) => /^(Simpan|Hapus|Kloning|Jeda)/.test(b))]).toEqual([[], false, []]);
});

it("an address of a tab that is not part of the role opens the first tab", async () => {
  as("view");
  for (const tab of ["env", "deploy", "config", "cabang", "antrean", "publik"]) {
    await show(<SiteDetail name="toko" start={tab} />);
    expect([tab, screen.getByRole("tab", { selected: true }).textContent, refused]).toEqual([tab, "Umum", []]);
  }
});

it.each([["id", "Situs ini belum dipilihkan untuk akun Anda"], ["en", "This site was not picked for your account"]])("a site that was not picked for the account is explained, not shown as an error (%s)", async (lang, want) => {
  setLang(lang);
  as("view");
  delete api["/api/sites/toko/settings"];
  await show(<SiteDetail name="toko" />);
  expect(text()).toContain(want);
  expect(text()).not.toMatch(/akses akun ini|what this account may/);
  expect(screen.queryAllByRole("tab")).toEqual([]);
});

it("pausing and resuming are there with the right to change settings only, in the list and on the page of a paused site", async () => {
  const acts = () => buttons().filter((b) => /^(Jeda|Aktifkan)/.test(b)).length;
  as("view");
  await show(<SiteList />);
  expect([acts(), screen.getAllByRole("link", { name: /^Lihat/ }).length]).toEqual([0, 2]);
  as("view", "config");
  await show(<SiteList />);
  expect([acts(), screen.queryAllByRole("link", { name: /^Lihat/ }).length]).toEqual([2, 0]);
  api["/api/sites/toko/settings"] = { ...settings, paused: true };
  await show(<SiteDetail name="toko" />);
  expect(acts()).toBe(1);
  as("view");
  await show(<SiteDetail name="toko" />);
  expect(acts()).toBe(0);
  expect(text()).toContain("Minta admin bila perlu diaktifkan.");
});

it("the next step for a site that fails never leads to a page that the role cannot open", () => {
  const all = [{ http: 0 }, { http: 502 }, { http: 502, mode: "apache" }, { http: 502, mode: "proxy", target: "3000" }, { http: 500 }, { http: 403 }, { http: 404 }].map((x) => ({ ...site, ...x }) as unknown as Site);
  as("view", "config");
  for (const s of all) expect([healthHelp(s)!.href, /admin/.test(healthHelp(s)!.text)], `${s.http} ${s.mode}`).toEqual([undefined, true]);
  setRole("admin");
  expect(all.map((s) => healthHelp(s)!.href)).toEqual(["#/aplikasi/nginx", "#/aplikasi/php-8.4", "#/aplikasi/httpd", "#/tugas/worker", undefined, undefined, undefined]);
  for (const s of all) expect(healthHelp(s)!.text).not.toMatch(/Minta admin/i);
});

it("Deploy without the right to webhooks has no card for them and does not ask for it", async () => {
  api["/api/sites/toko/deploy"] = { dir: "/srv/www/toko", php: "8.4", laravel: false, steps: [{ id: "git_pull", label: "git pull", on: true }], git };
  api["/api/sites/toko/deploy/history"] = { runs: [] };
  as("view", "deploy");
  await show(<Deploy name="toko" />);
  expect([refused, text().includes("git pull"), /webhook/i.test(text())]).toEqual([[], true, false]);
  api["/api/sites/toko/hook"] = { configured: false };
  as("view", "deploy", "hook");
  await show(<Deploy name="toko" />);
  expect(/webhook/i.test(text())).toBe(true);
});

it("the database of a deploy can be put back only when it was picked for the account; an SQLite file comes with its site", async () => {
  const dumps = (o: object) => ({ name: "toko_db", engine: "mariadb", can: true, ...o });
  api["/api/sites/toko/deploy"] = { dir: "/srv/www/toko", php: "8.4", laravel: false, steps: [], git };
  api["/api/sites/toko/deploy/history"] = { runs: [run("1", dumps({})), run("2", dumps({ name: "lain_db" })), run("3", dumps({ name: "db.sqlite", engine: "sqlite" }))] };
  const count = async () => { await show(<Deploy name="toko" />); return buttons().filter((b) => /^Kembalikan database/.test(b)).length; };
  as("view", "deploy");
  expect([await count(), refused]).toEqual([1, []]);
  api["/api/db"] = { databases: { mariadb: ["toko_db"], mysql: [], pgsql: [] } };
  as("view", "deploy", "dbBackup");
  expect([await count(), refused]).toEqual([2, []]);
});

it("the data of a copy is copied again only by who gets the database of the site, also when no more copies fit", async () => {
  const again = async (c: object) => { api["/api/sites/toko/previews/check"] = c; await show(<CopyPage name="toko-a" parent="toko" />); return buttons().includes("Salin ulang isi"); };
  api["/api/sites/toko/previews"] = { limits: { site: 3, mac: 9, remind_days: 14 }, auto: false, steps: [], copies: [copy], mac: 1, hook: false, other_repo: "" };
  as("view", "copies");
  expect(await again(check)).toBe(true);
  expect(await again({ ...check, db: { engine: "mariadb", bytes: 0 }, warn: ["no_access"] })).toBe(false);
  expect(await again({ ...check, ok: false, why: "limit_site", warn: [] })).toBe(true);
  expect(await again({ ...check, ok: false, why: "limit_site", db: { engine: "mariadb", bytes: 0 }, warn: [] })).toBe(false);
  expect(await again({ ...check, db: { engine: "sqlite", bytes: 0 }, warn: [] })).toBe(true);
});

it("the buttons of a database follow the two rights for databases", async () => {
  api["/api/db"] = { databases: { mariadb: ["toko_db"], mysql: [], pgsql: [] }, system: [] };
  api["/api/db/sizes"] = { sizes: {} };
  const acts = async (...r: Right[]) => { as(...r); await show(<Databases />); return buttons().filter((b) => b.endsWith("toko_db")).map((b) => b.replace(/\s*toko_db$/, "")); };
  expect(await acts("dbBackup")).toEqual(["Dump", "Pulihkan"]);
  expect(text()).not.toMatch(/DBeaver|kata sandi/i);
  expect(await acts("dbUsers")).toEqual(["Akses"]);
  expect(await acts("dbBackup", "dbUsers")).toEqual(["Dump", "Akses", "Pulihkan"]);
  expect(text()).toContain("DBeaver");
  expect(refused).toEqual([]);
  api["/api/db"] = { databases: { mariadb: [], mysql: [], pgsql: [] }, system: [] };
  expect(await acts("dbBackup")).toEqual([]);
  expect(text()).toContain("Minta admin memilihkannya di menu Pengguna.");
});

it("the sign-in history says whose it is from the first moment", async () => {
  const head = () => text().match(/untuk (akun Anda|semua akun)/)?.[1];
  api["/api/security/logins"] = new Promise(() => {}); // still on its way
  as("view");
  await show(<LoginHistoryCard />);
  expect(head()).toBe("akun Anda");
  as("logins");
  await show(<LoginHistoryCard />);
  expect(head()).toBe("semua akun");
});
