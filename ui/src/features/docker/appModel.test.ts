import { describe, expect, it } from "vitest";
import { filterItems, countFacets, applyFacet } from "../list/paging";
import { APP_FACETS } from "./appFacets";
import { appSearchText, canConfirmInstall, defaultRef, installable, needsReview, ramLabel, removable, removeReady, runningRam, openUrl, siteUrl, stateTone, validSourceUrl, type AppInfo } from "./appModel";

const app = (o: Partial<AppInfo> = {}): AppInfo => ({ id: "scopeweaver", name: "ScopeWeaver", desc: "", state: "not_installed", ref: "", site: "", containers: 0, running: 0, data_kept: false, kind: "git", category: "other", ram_mb: 0, verified: true, source: "builtin", notes: "", ...o });

describe("Docker app catalog", () => {
  it("default version: the first tag (the newest), not a branch", () => {
    expect(defaultRef([{ ref: "v0.9.6", kind: "tag" }, { ref: "v0.9.2", kind: "tag" }, { ref: "main", kind: "branch" }])).toBe("v0.9.6");
    expect(defaultRef([{ ref: "main", kind: "branch" }])).toBe("main");
    expect(defaultRef([])).toBeNull();
  });
  it("install only while Docker runs and the app is not installed yet", () => {
    expect(installable(app(), true)).toBe(true);
    expect(installable(app({ state: "removed" }), true)).toBe(true);
    expect(installable(app(), false)).toBe(false);
    expect(installable(app({ state: "running" }), true)).toBe(false);
    expect(installable(app({ state: "stopped" }), true)).toBe(false);
  });
  it("removing always needs Docker: the server refuses to clean leftover data without Docker", () => {
    expect(removable(app({ state: "running" }), true)).toBe(true);
    expect(removable(app({ state: "running" }), false)).toBe(false);
    expect(removable(app({ state: "stopped" }), true)).toBe(true);
    expect(removable(app({ state: "removed" }), true)).toBe(true);
    expect(removable(app({ state: "removed" }), false)).toBe(false);
    expect(removable(app({ state: "not_installed" }), true)).toBe(false);
  });
  it("deleting data requires retyping the id, exactly the same", () => {
    expect(removeReady(false, "", "scopeweaver")).toBe(true);
    expect(removeReady(true, "", "scopeweaver")).toBe(false);
    expect(removeReady(true, "scopeweave", "scopeweaver")).toBe(false);
    expect(removeReady(true, "ScopeWeaver", "scopeweaver")).toBe(false);
    expect(removeReady(true, "scopeweaver", "scopeweaver")).toBe(true);
  });
  it("status tone is not only a color: running ok, stopped warn, the rest muted", () => {
    expect([stateTone("running"), stateTone("stopped"), stateTone("removed"), stateTone("not_installed")]).toEqual(["ok", "warn", "mute", "mute"]);
  });
  it("a site link only for a plausible host name", () => {
    expect(siteUrl("scopeweaver.lab")).toBe("https://scopeweaver.lab");
    for (const bad of ["", "x;id", "javascript:alert(1)", "a b", "-x", "http://evil"]) expect(siteUrl(bad)).toBeNull();
  });
});

describe("store catalog", () => {
  const mk = (o: Partial<AppInfo>): AppInfo => ({ id: "x", name: "X", desc: "d", state: "not_installed", ref: "", site: "", containers: 0, running: 0, data_kept: false, kind: "image", category: "other", ram_mb: 0, verified: true, source: "builtin", notes: "", ...o });
  const apps = [
    mk({ id: "gitea", name: "Gitea", desc: "Layanan Git pribadi", category: "developer", state: "running", ram_mb: 200 }),
    mk({ id: "mailpit", name: "Mailpit", desc: "Penangkap email SMTP", category: "developer", ram_mb: 40 }),
    mk({ id: "pgadmin", name: "pgAdmin", desc: "Antarmuka PostgreSQL", category: "database", state: "stopped", ram_mb: 350 }),
  ];
  const find = (q: string) => filterItems(apps, q, appSearchText).map((a) => a.id);
  it("search: all words must match, case is ignored, the category is searched too", () => {
    expect(find("git")).toEqual(["gitea"]);
    expect(find("LAYANAN git")).toEqual(["gitea"]);
    expect(find("git email")).toEqual([]);
    expect(find("  ")).toHaveLength(3);
    expect(find("database")).toEqual(["pgadmin"]);
  });
  it("tabs: Installed cuts across the categories, an empty category has a count of 0", () => {
    expect(applyFacet(apps, APP_FACETS, "installed").map((a) => a.id)).toEqual(["gitea", "pgadmin"]);
    expect(applyFacet(apps, APP_FACETS, "developer")).toHaveLength(2);
    const c = Object.fromEntries(countFacets(apps, APP_FACETS).map((f) => [f.id, f.count]));
    expect(c).toMatchObject({ all: 3, installed: 2, developer: 2, database: 1, media: 0 });
  });
  it("ramLabel only estimates and does not make up numbers", () => {
    expect(ramLabel(0)).toBe("");
    expect(ramLabel(-5)).toBe("");
    expect(ramLabel(Number.NaN)).toBe("");
    expect(ramLabel(150)).toBe("~150 MB");
    expect(ramLabel(1536)).toBe("~1,5 GB");
  });
  it("runningRam adds up only what is running, not what is stopped or not installed", () => {
    expect(runningRam(apps)).toBe(200);
  });
  it("an unverified app needs approval; a verified one does not", () => {
    const ext = mk({ verified: false, source: "komunitas" });
    expect(needsReview(ext)).toBe(true);
    expect(canConfirmInstall(ext, false, "1")).toBe(false);
    expect(canConfirmInstall(ext, true, "1")).toBe(true);
    expect(canConfirmInstall(ext, true, null)).toBe(false);
    expect(canConfirmInstall(mk({}), false, "1")).toBe(true);
  });
  it("source URL: only https, without credentials, a raw IP, or localhost", () => {
    for (const u of ["https://github.com/user/katalog", "https://git.example.org/a/b.git"]) expect(validSourceUrl(u)).toBe(true);
    for (const u of ["http://github.com/a/b", "https://u:p@github.com/a/b", "https://user@github.com/a/b", "https://127.0.0.1/a", "https://10.0.0.1/a/b", "https://localhost/a", "https://github.com/a/../b", "https://github.com/", "git@github.com:a/b.git", "https://github.com/a b", "https://github.com/a?x=1", ""]) expect(validSourceUrl(u)).toBe(false);
  });
});

describe("openUrl", () => {
  it("adds a valid entry path to the site address", () => {
    expect(openUrl({ site: "s3.lab", open_path: "/rustfs/console/index.html" })).toBe("https://s3.lab/rustfs/console/index.html");
    expect(openUrl({ site: "git.lab", open_path: "" })).toBe("https://git.lab");
    expect(openUrl({ site: "git.lab" })).toBe("https://git.lab");
  });
  it("a dangerous path is ignored and does not change the target", () => {
    for (const p of ["//evil.example/x", "/a/../b", "http://evil.example", "/a b", "/x?y=1", "javascript:alert(1)"]) expect(openUrl({ site: "git.lab", open_path: p })).toBe("https://git.lab");
  });
  it("without a valid site there is no link", () => {
    expect(openUrl({ site: "", open_path: "/x" })).toBeNull();
    expect(openUrl({ site: "x;id", open_path: "/x" })).toBeNull();
  });
});
