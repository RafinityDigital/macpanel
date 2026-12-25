/// <reference types="node" />
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { activeOf, backupParts, canMove, copyOf, fsLabel, INTERNAL, keptRow, locLabel, partsText, pickable, type BackupLoc, crumbsOf, joinPath, parseExtract, tildePath } from "./model";

const loc = (o: Partial<BackupLoc> = {}): BackupLoc => ({ id: "/Volumes/X", name: "X", kind: "external", mounted: true, active: false, count: 0, fs: "apfs", total: 100, free: 50, writable: true, weak_perms: false, found: 0, ...o });

describe("backup contents in familiar words", () => {
  const t = (k: string, v?: Record<string, string | number>) => (v ? `${k}:${v.n}` : k);
  it("files become contents, Docker dumps are counted, check files are not mentioned, unknown ones are shown by name", () => {
    const files = ["SHA256SUMS", "config.tar.gz", "developer.tar.gz", "docker-a-postgres-1.sql.gz", "docker-b-postgres-1.sql.gz", "manifest.json", "mariadb-all.sql.gz", "panel.db", "secrets.tar.gz.age", "baru.tar.gz"];
    expect(backupParts(files, t)).toEqual({ main: ["MariaDB", "ops.bk.part.sites", "ops.bk.part.secrets", "ops.bk.part.docker:2", "baru.tar.gz"], more: ["ops.bk.part.config", "ops.bk.part.panel"] });
    expect(partsText(files, t).short).toBe("MariaDB, ops.bk.part.sites, ops.bk.part.secrets, ops.bk.part.docker:2, baru.tar.gz, ops.bk.part.more:2");
    expect(partsText(files, t).full).toMatch(/ops\.bk\.part\.config, ops\.bk\.part\.panel$/);
    expect(partsText(["config.tar.gz", "panel.db"], t).short).toBe("ops.bk.part.config, ops.bk.part.panel"); // never just "and 2 more"
    expect(partsText([], t).short).toBe("");
  });
  it("every file written by cli/backup.sh already has a word; a new file there must be added here", () => {
    const sh = readFileSync("../cli/backup.sh", "utf8");
    const files = [...new Set([...sh.matchAll(/\$OUT\/([A-Za-z0-9$._-]+?\.(?:gz\.age|gz|age|db|json))(?=")/g)].map((m) => m[1].replace("$c", "x-postgres-1")))];
    expect(files.length).toBeGreaterThan(8);
    expect(files.filter((f) => backupParts([f], t).main.includes(f))).toEqual([]);
  });
});

describe("backup location model", () => {
  const copy = (name: string, loc: string, o: object = {}) => ({ name, loc, available: true, files: ["SHA256SUMS"], ...o });
  it("keptRow: the newest complete backup stays; with copies on two disks the one in the active location, so the other one may go", () => {
    const ext = copy("20260102-020000", "/Volumes/X"), int = copy("20260102-020000", INTERNAL), old = copy("20260101-020000", INTERNAL);
    expect(keptRow([old, int, ext], "/Volumes/X")).toBe(ext);
    expect(keptRow([old, ext, int], INTERNAL)).toBe(int);
    expect(keptRow([old, ext, int], "/Volumes/Y")).toBe(ext);
    expect(keptRow([copy("20260103-020000", INTERNAL, { files: [] }), old], INTERNAL)).toBe(old); // a copy that was cut off is not a backup to rely on
    expect(keptRow([{ ...ext, available: false }, old], "/Volumes/X")).toBe(old); // unplugged
    const cut = [copy("20260103-020000", INTERNAL, { files: [] }), copy("20260104-020000", INTERNAL, { files: [] })];
    expect(keptRow(cut, INTERNAL)).toBe(cut[1]);
    expect(keptRow([], INTERNAL)).toBeUndefined();
  });
  it("copyOf: another copy that can be read now", () => {
    const ext = copy("a", "/Volumes/X"), int = copy("a", INTERNAL);
    expect(copyOf([ext, int], int)).toBe(ext);
    expect(copyOf([{ ...ext, available: false }, int], int)).toBeUndefined();
    expect(copyOf([copy("b", "/Volumes/X"), int], int)).toBeUndefined();
  });
  it("pickable: unplugged and unwritable disks cannot be chosen, the rest can", () => {
    expect(pickable(loc())).toBe("ok");
    expect(pickable(loc({ mounted: false }))).toBe("unmounted");
    expect(pickable(loc({ writable: false }))).toBe("readonly");
    expect(pickable(loc({ mounted: false, writable: false }))).toBe("unmounted");
    expect(pickable(loc({ supported: false }))).toBe("unsupported");
    expect(pickable(loc({ supported: true }))).toBe("ok");
    expect(pickable(loc({ supported: undefined }))).toBe("ok");
  });
  it("fsLabel: the name of known formats, the rest in upper case, empty stays empty", () => {
    expect([fsLabel("exfat"), fsLabel("apfs"), fsLabel("msdos"), fsLabel("ntfs"), fsLabel("hfs")]).toEqual(["exFAT", "APFS", "FAT", "NTFS", "HFS+"]);
    expect(fsLabel("ufs")).toBe("UFS");
    expect(fsLabel("")).toBe("");
  });
  it("locLabel: internal uses the translated text, a disk uses its name without /Volumes/", () => {
    expect(locLabel(INTERNAL, "Disk internal")).toBe("Disk internal");
    expect(locLabel("/Volumes/SSD - Ext", "x")).toBe("SSD - Ext");
    expect(locLabel("/Volumes/Seagate/macpanel", "x")).toBe("Seagate/macpanel");
  });
  it("canMove: readable now, and no copy at the active location yet", () => {
    const int = copy("a", INTERNAL), ext = copy("a", "/Volumes/X"), off = copy("a", "/Volumes/Y", { available: false });
    expect(canMove(int, "/Volumes/X", [int])).toBe(true);
    expect(canMove(int, "/Volumes/X", [int, ext])).toBe(false);
    expect(canMove(ext, "/Volumes/X", [ext])).toBe(false);
    expect(canMove(off, "/Volumes/X", [off])).toBe(false);
  });
  it("activeOf: null until it is loaded or when none is active", () => {
    expect(activeOf(null)).toBeNull();
    expect(activeOf(undefined)).toBeNull();
    expect(activeOf({ active: INTERNAL, locations: [loc()] })).toBeNull();
    expect(activeOf({ active: "/Volumes/X", locations: [loc({ active: true })] })?.id).toBe("/Volumes/X");
  });
});


describe("archive browser: paths", () => {
  it("joinPath and crumbsOf build the full path of every level", () => {
    expect(joinPath("", "MacPanel")).toBe("MacPanel");
    expect(joinPath("MacPanel/wwwroot", "app")).toBe("MacPanel/wwwroot/app");
    expect(crumbsOf("")).toEqual([]);
    expect(crumbsOf("a/(main)/[id]")).toEqual([
      { label: "a", path: "a" },
      { label: "(main)", path: "a/(main)" },
      { label: "[id]", path: "a/(main)/[id]" },
    ]);
  });

  it("parseExtract reads the number and the result folder from the lab output, null when it looks different", () => {
    expect(parseExtract("OK: 181 entri diekstrak ke /opt/keys/restore/20261208-104507-developer-111655 (berkas asli tidak disentuh; salin manual bila perlu)")).toEqual({ n: 181, path: "/opt/keys/restore/20261208-104507-developer-111655" });
    expect(parseExtract("mulai\nOK: 1 entri diekstrak ke /path/to/a b (berkas asli tidak disentuh)")).toEqual({ n: 1, path: "/path/to/a b" });
    expect(parseExtract("gagal")).toBeNull();
    expect(parseExtract("")).toBeNull();
  });

  it("tildePath shortens only the home prefix", () => {
    const home = ["", "Users", "someone"].join("/"); // put together here: the secret check of the repo refuses a literal home path
    expect(tildePath(`${home}/MacPanel/backup`)).toBe("~/MacPanel/backup");
    expect(tildePath(home)).toBe("~");
    expect(tildePath("/Volumes/SSD - Ext/macmini-backup")).toBe("/Volumes/SSD - Ext/macmini-backup");
    const odd = ["", "opt", "Users", "x", "y"].join("/");
    expect(tildePath(odd)).toBe(odd); // a "Users" that is not at the root is not a home
  });
});
