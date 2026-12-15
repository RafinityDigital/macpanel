import { describe, expect, it } from "vitest";
import { TAB_KINDS, actionPage, bulkLibs, canPin, majorApp, majorLib, originPage, rowsFor, safeHref, skipReason, tabCounts, tabOf, upTarget, type U } from "./model";

const u = (kind: U["kind"], name: string, extra: Partial<U> = {}): U => ({ kind, source: "homebrew", name, from: "1", to: "2", pinned: false, major: false, upgradable: true, target: name, note: "", ...extra });

const ITEMS = [
  u("runtime", "php@8.3"),
  u("service", "nginx", { note: "restart" }),
  u("app", "9router", { source: "npm", target: "npm:9router" }),
  u("tool", "gh"),
  u("lib", "nss", { upgradable: false }),
  u("lib", "zstd", { upgradable: false }),
  u("lib", "libpq", { major: true, upgradable: false, skip: "major" }),
  u("panel", "macpanel", { source: "git", target: "panel", upgradable: false, behind: 2 }),
];

describe("tab pembaruan", () => {
  it("layanan dan aplikasi npm satu tab Aplikasi (selaras sidebar)", () => {
    expect(tabOf(ITEMS[1]!)).toBe("app");
    expect(rowsFor(ITEMS, "app").map((x) => x.name)).toEqual(["nginx", "9router"]);
    expect(TAB_KINDS).not.toContain("service");
  });
  it("Semua tidak memuat baris pustaka (diringkas jadi satu baris), tab Pustaka memuat semuanya", () => {
    expect(rowsFor(ITEMS, "all").map((x) => x.name)).toEqual(["php@8.3", "nginx", "9router", "gh", "macpanel"]);
    expect(rowsFor(ITEMS, "lib").map((x) => x.name)).toEqual(["nss", "zstd", "libpq"]);
  });
  it("hitungan Semua = jumlah semua item, termasuk pustaka, dan = jumlah tab lain", () => {
    const c = tabCounts(ITEMS);
    expect(c).toEqual({ all: 8, newver: 0, runtime: 1, app: 2, tool: 1, lib: 3, panel: 1 });
    expect(TAB_KINDS.reduce((a, k) => a + c[k], 0)).toBe(c.all);
    expect(tabCounts([])).toEqual({ all: 0, newver: 0, runtime: 0, app: 0, tool: 0, lib: 0, panel: 0 });
  });
  it("target dikirim apa adanya dari server (bukan dibentuk ulang di UI)", () => {
    expect(upTarget(ITEMS[2]!)).toBe("npm:9router");
  });
});

describe("pustaka: tombol menyebut jumlah yang benar-benar diperbarui", () => {
  it("yang dilewati (mayor, pin, dipakai formula ter-pin) tidak dihitung di tombol", () => {
    const items = [...ITEMS, u("lib", "pinned-lib", { pinned: true }), u("lib", "protobuf", { skip: "blocked", blocked_by: ["mysql@8.4"], used_by: ["mysql@8.4", "netdata"] })];
    const b = bulkLibs(items);
    expect(b.ok.map((x) => x.name)).toEqual(["nss", "zstd"]);
    expect(b.skipped.map((x) => x.name)).toEqual(["libpq", "pinned-lib", "protobuf"]);
    expect(b.skipped.map(skipReason)).toEqual(["major", "pinned", "blocked"]);
    expect(b.ok.length + b.skipped.length).toBe(tabCounts(items).lib);
  });
  it("pin yang ikut diperbarui bersama disebut sekali", () => {
    const b = bulkLibs([u("lib", "protobuf", { with_pinned: ["mysql@8.4"] }), u("lib", "abseil", { with_pinned: ["mysql@8.4"] })]);
    expect(b.withPinned).toEqual(["mysql@8.4"]);
    expect(bulkLibs([u("tool", "gh")])).toEqual({ ok: [], skipped: [], withPinned: [] });
  });
});

describe("versi mayor tidak buntu", () => {
  it("alat CLI dan aplikasi npm mayor boleh di-upgrade dengan konfirmasi", () => {
    expect(majorApp(u("app", "9router", { source: "npm", major: true }))).toBe(true);
    expect(majorApp(u("tool", "ripgrep", { major: true }))).toBe(true);
    expect(majorApp(u("tool", "ripgrep"))).toBe(false);
    expect(majorApp(u("app", "lain", { source: "npm", major: true, upgradable: false }))).toBe(false);
    expect(majorApp(u("service", "postgresql@17", { major: true, upgradable: false }))).toBe(false);
  });
  it("pustaka yang dilewati SEMATA karena mayor boleh diperbarui sendiri; yang di-pin/diblokir tidak", () => {
    const fzf = u("lib", "fzf", { from: "0.75.0", to: "0.76.0", major: true, upgradable: false, skip: "major", used_by: ["mycli"] });
    expect(majorLib(fzf)).toBe(true);
    expect(majorApp(fzf)).toBe(false);
    expect(majorLib({ ...fzf, pinned: true })).toBe(false);
    expect(majorLib({ ...fzf, blocked_by: ["mysql@8.4"] })).toBe(false);
    expect(majorLib({ ...fzf, skip: "pinned" })).toBe(false);
    expect(majorLib({ ...fzf, skip: "blocked" })).toBe(false);
    expect(majorLib(u("lib", "nss"))).toBe(false);
    expect(majorLib(u("tool", "ripgrep", { major: true, skip: "major" }))).toBe(false);
    expect(skipReason({ ...fzf, blocked_by: ["mysql@8.4"] })).toBe("blocked");
  });
  it("runtime/database/layanan mayor membuka halamannya", () => {
    expect(actionPage(u("service", "postgresql@17", { major: true, upgradable: false, action_page: "database" }))).toBe("database");
    expect(actionPage(u("tool", "ripgrep", { major: true }))).toBe(null);
  });
  it("tautan catatan rilis hanya http/https", () => {
    expect(safeHref("https://github.com/BurntSushi/ripgrep")).toBe("https://github.com/BurntSushi/ripgrep");
    expect(safeHref("javascript:alert(1)")).toBe(null);
    expect(safeHref(undefined)).toBe(null);
  });
});

describe("asal dan pin", () => {
  it("setiap baris menunjuk halaman asalnya", () => {
    expect(originPage(u("service", "postgresql@17"))).toBe("database");
    expect(originPage(u("service", "mysql@8.4"))).toBe("database");
    expect(originPage(u("service", "nginx"))).toBe("aplikasi");
    expect(originPage(u("app", "9router", { source: "npm" }))).toBe("aplikasi");
    expect(originPage(u("runtime", "php@8.3"))).toBe("runtime");
    expect(originPage(u("lib", "nss"))).toBe("sistem/terpasang");
    expect(originPage(u("panel", "macpanel"))).toBe(null);
  });
  it("pin hanya untuk paket Homebrew satu-versi, bukan seri baru, npm, panel, atau pustaka", () => {
    expect(canPin(u("tool", "composer"))).toBe(true);
    expect(canPin(u("service", "nginx"))).toBe(true);
    expect(canPin(u("lib", "nss"))).toBe(false);
    expect(canPin(u("newver", "python 3.15", { source: "mise" }))).toBe(false);
    expect(canPin(u("app", "9router", { source: "npm" }))).toBe(false);
  });
});
