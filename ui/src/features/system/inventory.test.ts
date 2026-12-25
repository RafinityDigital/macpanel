import { describe, expect, it } from "vitest";
import { BLOCK_REASONS, INV_DEFAULT, INV_FACETS, INV_KINDS, PROTECT_REASONS, invSummary, invText, kbBytes, kindKey, lockKey, rowAction, updateHash, usedByText, type InvRow } from "./inventory";
import id from "../../i18n/locales/parts/system.id";

const r = (name: string, kind: InvRow["kind"], extra: Partial<InvRow> = {}): InvRow => ({ name, version: "1", kind, service: false, cask: false, pinned: false, on_request: true, used_by: [], used_by_count: 0, outdated: false, latest: "", desc: "", ...extra });

const ROWS = [
  r("mailpit", "app", { service: true, outdated: true, latest: "2" }),
  r("iterm2", "app", { cask: true }),
  r("php@8.3", "runtime"),
  r("gh", "tool"),
  r("protobuf", "lib", { on_request: false, used_by: ["mysql@8.4", "netdata"], used_by_count: 2 }),
  r("mysql@8.4", "app", { service: true, pinned: true }),
];

describe("inventaris paket terpasang", () => {
  it("the kinds match the classification of updatecheck (app = service or cask)", () => {
    expect(INV_KINDS).toEqual(["app", "runtime", "tool", "lib"]);
  });
  it("the summary separates directly installed packages from those that came along", () => {
    expect(invSummary(ROWS)).toEqual({ direct: 5, auto: 1 });
  });
  it("filters: the default is in the list, and Can be removed equals the condition of the Remove button", () => {
    const ids = (id: string, rows = ROWS) => rows.filter(INV_FACETS.find((f) => f.id === id)!.test).map((x) => x.name);
    expect(ids(INV_DEFAULT)).not.toContain("protobuf");
    expect(ids("outdated")).toEqual(["mailpit"]);
    expect(ids("pinned")).toEqual(["mysql@8.4"]);
    const rem = [r("bat", "tool", { removable: true }), r("git", "tool", { removable: true, protected_reason: "deploy" }), r("zlib", "lib", { removable: true })];
    expect(ids("removable", rem)).toEqual(["bat"]);
  });
  it("the singular kinds and the filter names have texts; the package name in a link is escaped", () => {
    for (const x of [...ROWS, r("a", "app")]) expect(id[kindKey(x) as keyof typeof id], x.name).toBeTruthy();
    for (const f of INV_FACETS) expect(id[f.key as keyof typeof id], f.id).toBeTruthy();
    expect(updateHash(r("tap/alat/x@1", "tool"))).toBe("#/pembaruan/tap%2Falat%2Fx%401");
  });
  it("the search also finds a library through the packages that use it", () => {
    expect(invText(ROWS[4]!)).toContain("mysql@8.4");
  });
  it("the used-by list is shortened", () => {
    const many = r("openssl@3", "lib", { used_by: ["a", "b", "c", "d"], used_by_count: 25 });
    expect(usedByText(many)).toEqual({ names: ["a", "b", "c"], more: 22 });
    expect(usedByText(ROWS[4]!)).toEqual({ names: ["mysql@8.4", "netdata"], more: 0 });
  });
});

describe("action column of the Packages tab", () => {
  it("Remove only for eligible tools and Mac apps", () => {
    expect(rowAction(r("bat", "tool", { removable: true }))).toEqual({ type: "remove" });
    expect(rowAction(r("bruno", "app", { cask: true, removable: true }))).toEqual({ type: "remove" });
    // Libraries, runtimes, services: never a Remove button, even when the data says removable.
    expect(rowAction(r("zlib", "lib", { removable: true })).type).toBe("lock");
    expect(rowAction(r("php", "runtime", { removable: true })).type).toBe("lock");
    expect(rowAction(r("gost", "app", { service: true, removable: true })).type).toBe("lock");
  });
  it("protected always gets a padlock with a reason, even when removable", () => {
    expect(rowAction(r("git", "tool", { removable: true, protected_reason: "deploy" }))).toEqual({ type: "lock", key: "system.inv.lock.p.deploy" });
    expect(rowAction(r("x", "tool", { removable: true, block: "pinned" }))).toEqual({ type: "lock", key: "system.inv.lock.b.pinned" });
  });
  it("a service in the catalog gets a link to the Apps page", () => {
    expect(rowAction(r("nginx", "app", { service: true, protected_reason: "catalog", app_id: "nginx" }))).toEqual({ type: "manage", id: "nginx" });
  });
  it("an unknown code becomes a general padlock", () => {
    expect(lockKey("hacker", "")).toBe("system.inv.lock.p.code");
    expect(lockKey("", "weird")).toBe("system.inv.lock.b.protected");
  });
  it("every reason has a text", () => {
    for (const p of PROTECT_REASONS) expect(id[`system.inv.lock.p.${p}`], p).toBeTruthy();
    for (const b of BLOCK_REASONS) expect(id[`system.inv.lock.b.${b}`], b).toBeTruthy();
  });
  it("size from KB to bytes", () => {
    expect(kbBytes(2)).toBe(2048);
    expect(kbBytes(-1)).toBe(0);
    expect(kbBytes(undefined)).toBe(0);
  });
});
