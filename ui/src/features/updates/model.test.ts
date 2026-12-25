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
  it("services and npm apps share one Apps tab (in line with the sidebar)", () => {
    expect(tabOf(ITEMS[1]!)).toBe("app");
    expect(rowsFor(ITEMS, "app").map((x) => x.name)).toEqual(["nginx", "9router"]);
    expect(TAB_KINDS).not.toContain("service");
  });
  it("All contains no library rows (they are summed up in one row), the Libraries tab contains all of them", () => {
    expect(rowsFor(ITEMS, "all").map((x) => x.name)).toEqual(["php@8.3", "nginx", "9router", "gh", "macpanel"]);
    expect(rowsFor(ITEMS, "lib").map((x) => x.name)).toEqual(["nss", "zstd", "libpq"]);
  });
  it("the count of All = the number of all items, including libraries, and = the sum of the other tabs", () => {
    const c = tabCounts(ITEMS);
    expect(c).toEqual({ all: 8, newver: 0, runtime: 1, app: 2, tool: 1, lib: 3, panel: 1 });
    expect(TAB_KINDS.reduce((a, k) => a + c[k], 0)).toBe(c.all);
    expect(tabCounts([])).toEqual({ all: 0, newver: 0, runtime: 0, app: 0, tool: 0, lib: 0, panel: 0 });
  });
  it("the target is sent exactly as the server gave it (not rebuilt in the UI)", () => {
    expect(upTarget(ITEMS[2]!)).toBe("npm:9router");
  });
});

describe("libraries: the button states the number that is really updated", () => {
  it("skipped ones (major, pinned, used by a pinned formula) are not counted in the button", () => {
    const items = [...ITEMS, u("lib", "pinned-lib", { pinned: true }), u("lib", "protobuf", { skip: "blocked", blocked_by: ["mysql@8.4"], used_by: ["mysql@8.4", "netdata"] })];
    const b = bulkLibs(items);
    expect(b.ok.map((x) => x.name)).toEqual(["nss", "zstd"]);
    expect(b.skipped.map((x) => x.name)).toEqual(["libpq", "pinned-lib", "protobuf"]);
    expect(b.skipped.map(skipReason)).toEqual(["major", "pinned", "blocked"]);
    expect(b.ok.length + b.skipped.length).toBe(tabCounts(items).lib);
  });
  it("a pinned formula that is updated along is named once", () => {
    const b = bulkLibs([u("lib", "protobuf", { with_pinned: ["mysql@8.4"] }), u("lib", "abseil", { with_pinned: ["mysql@8.4"] })]);
    expect(b.withPinned).toEqual(["mysql@8.4"]);
    expect(bulkLibs([u("tool", "gh")])).toEqual({ ok: [], skipped: [], withPinned: [] });
  });
});

describe("major versions are not a dead end", () => {
  it("major versions of CLI tools and npm apps may be upgraded after a confirmation", () => {
    expect(majorApp(u("app", "9router", { source: "npm", major: true }))).toBe(true);
    expect(majorApp(u("tool", "ripgrep", { major: true }))).toBe(true);
    expect(majorApp(u("tool", "ripgrep"))).toBe(false);
    expect(majorApp(u("app", "lain", { source: "npm", major: true, upgradable: false }))).toBe(false);
    expect(majorApp(u("service", "postgresql@17", { major: true, upgradable: false }))).toBe(false);
  });
  it("a library skipped ONLY because it is major may be updated on its own; a pinned/blocked one may not", () => {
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
  it("a major runtime/database/service opens its page", () => {
    expect(actionPage(u("service", "postgresql@17", { major: true, upgradable: false, action_page: "database" }))).toBe("database");
    expect(actionPage(u("tool", "ripgrep", { major: true }))).toBe(null);
  });
  it("release notes links are only http/https", () => {
    expect(safeHref("https://github.com/BurntSushi/ripgrep")).toBe("https://github.com/BurntSushi/ripgrep");
    expect(safeHref("javascript:alert(1)")).toBe(null);
    expect(safeHref(undefined)).toBe(null);
  });
});

describe("origin and pin", () => {
  it("every row points to the page it comes from", () => {
    expect(originPage(u("service", "postgresql@17"))).toBe("database");
    expect(originPage(u("service", "mysql@8.4"))).toBe("database");
    expect(originPage(u("service", "nginx"))).toBe("aplikasi");
    expect(originPage(u("app", "9router", { source: "npm" }))).toBe("aplikasi");
    expect(originPage(u("runtime", "php@8.3"))).toBe("runtime");
    expect(originPage(u("lib", "nss"))).toBe("sistem/terpasang");
    expect(originPage(u("panel", "macpanel"))).toBe(null);
  });
  it("pin only for single-version Homebrew packages, not for a new series, npm, the panel or a library", () => {
    expect(canPin(u("tool", "composer"))).toBe(true);
    expect(canPin(u("service", "nginx"))).toBe(true);
    expect(canPin(u("lib", "nss"))).toBe(false);
    expect(canPin(u("newver", "python 3.15", { source: "mise" }))).toBe(false);
    expect(canPin(u("app", "9router", { source: "npm" }))).toBe(false);
  });
});
