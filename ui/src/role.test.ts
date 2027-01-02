import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { can, homePage, mayOpen, mayOpenTab, setRole, type Right } from "./role";

const RIGHTS: Right[] = ["view", "deploy", "config", "env", "copies", "hook", "queue", "dbBackup", "dbUsers", "logins"];
const TABS = ["umum", "domain", "akses", "env", "deploy", "cabang", "rewrite", "ssl", "halaman", "trafik", "publik", "antrean", "config", "log"];
const PAGES = ["ringkasan", "website", "database", "analitik", "pantau", "aplikasi", "runtime", "docker", "tugas", "sistem", "waf", "backup", "pembaruan", "aktivitas", "keamanan", "pengguna", "pengaturan", "dokumen", "profil"];
const has = () => RIGHTS.filter((r) => can(r));
const tabs = () => TABS.filter((x) => mayOpenTab(x));
const pages = () => PAGES.filter((x) => mayOpen(x));
beforeEach(() => setRole("admin"));
afterEach(() => setRole("admin"));

describe("what an account may open", () => {
  it("an admin opens everything; Read-only keeps what it saw before there were roles", () => {
    expect([has(), tabs(), pages(), homePage()]).toEqual([RIGHTS, TABS, PAGES, "ringkasan"]);
    setRole("viewer");
    expect([has(), homePage()]).toEqual([RIGHTS.filter((r) => r !== "queue" && r !== "logins"), "ringkasan"]);
    expect(tabs()).toEqual(TABS.filter((x) => x !== "antrean"));
    expect(pages()).toEqual(PAGES.filter((x) => x !== "pengguna"));
  });

  it.each([
    [["view"], ["umum", "trafik", "log"], ["website"], "website"],
    [["view", "deploy"], ["umum", "deploy", "trafik", "log"], ["website"], "website"],
    [["view", "config"], ["umum", "domain", "akses", "rewrite", "ssl", "halaman", "trafik", "config", "log"], ["website"], "website"],
    [["view", "env"], ["umum", "env", "trafik", "log"], ["website"], "website"],
    [["view", "copies"], ["umum", "cabang", "trafik", "log"], ["website"], "website"],
    [["view", "queue"], ["umum", "trafik", "antrean", "log"], ["website"], "website"],
    [["view", "dbUsers"], ["umum", "trafik", "log"], ["website", "database"], "website"],
    [["dbBackup"], null, ["database"], "database"],
    [["dbUsers"], null, ["database"], "database"],
    [["logins"], null, [], "keamanan"],
    [[], null, [], "keamanan"],
  ] as [Right[], string[] | null, string[], string][])("a role with %j", (rights, wantTabs, wantPages, home) => {
    setRole("operator", rights);
    expect(has().sort()).toEqual([...rights].sort());
    if (wantTabs) expect(tabs()).toEqual(wantTabs);
    expect(pages()).toEqual([...wantPages, "keamanan", "dokumen", "profil"]);
    expect(homePage()).toBe(home);
  });

  it("a right without what it needs counts as off, and a role whose rights did not arrive has none", () => {
    setRole("operator", ["deploy", "hook", "env", "dbBackup"]);
    expect(has()).toEqual(["dbBackup"]);
    setRole("operator", ["view", "hook"]);
    expect(has()).toEqual(["view"]);
    setRole("operator");
    expect([has(), homePage()]).toEqual([[], "keamanan"]);
  });

  it("the rights of the one before do not stay behind", () => {
    setRole("operator", RIGHTS);
    setRole("operator", ["logins"]);
    expect(has()).toEqual(["logins"]);
  });
});
