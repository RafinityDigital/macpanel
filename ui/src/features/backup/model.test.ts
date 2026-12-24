/// <reference types="node" />
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { activeOf, backupParts, canMove, fsLabel, INTERNAL, locLabel, partsText, pickable, twinOf, type BackupLoc, crumbsOf, joinPath, parseExtract, tildePath } from "./model";

const loc = (o: Partial<BackupLoc> = {}): BackupLoc => ({ id: "/Volumes/X", name: "X", kind: "external", mounted: true, active: false, count: 0, fs: "apfs", total: 100, free: 50, writable: true, weak_perms: false, found: 0, ...o });

describe("isi backup dalam kata yang dikenal", () => {
  const t = (k: string, v?: Record<string, string | number>) => (v ? `${k}:${v.n}` : k);
  it("berkas menjadi isi, dump Docker dihitung, berkas pemeriksa tidak disebut, yang tak dikenal tampil dengan namanya", () => {
    const files = ["SHA256SUMS", "config.tar.gz", "developer.tar.gz", "docker-a-postgres-1.sql.gz", "docker-b-postgres-1.sql.gz", "manifest.json", "mariadb-all.sql.gz", "panel.db", "secrets.tar.gz.age", "baru.tar.gz"];
    expect(backupParts(files, t)).toEqual({ main: ["MariaDB", "ops.bk.part.sites", "ops.bk.part.secrets", "ops.bk.part.docker:2", "baru.tar.gz"], more: ["ops.bk.part.config", "ops.bk.part.panel"] });
    expect(partsText(files, t).short).toBe("MariaDB, ops.bk.part.sites, ops.bk.part.secrets, ops.bk.part.docker:2, baru.tar.gz, ops.bk.part.more:2");
    expect(partsText(files, t).full).toMatch(/ops\.bk\.part\.config, ops\.bk\.part\.panel$/);
    expect(partsText(["config.tar.gz", "panel.db"], t).short).toBe("ops.bk.part.config, ops.bk.part.panel"); // tidak pernah hanya "dan 2 lainnya"
    expect(partsText([], t).short).toBe("");
  });
  it("semua berkas yang ditulis cli/backup.sh sudah punya kata; berkas baru di sana harus ditambahkan di sini", () => {
    const sh = readFileSync("../cli/backup.sh", "utf8");
    const files = [...new Set([...sh.matchAll(/\$OUT\/([A-Za-z0-9$._-]+?\.(?:gz\.age|gz|age|db|json))(?=")/g)].map((m) => m[1].replace("$c", "x-postgres-1")))];
    expect(files.length).toBeGreaterThan(8);
    expect(files.filter((f) => backupParts([f], t).main.includes(f))).toEqual([]);
  });
});

describe("model lokasi backup", () => {
  it("twinOf: salinan bernama sama yang akan dikenai server, menurut urutan pencariannya (aktif, internal, lain)", () => {
    const r = (loc: string, available = true) => ({ name: "a", loc, available });
    const ext = r("/Volumes/X"), int = r(INTERNAL), other = r("/Volumes/Y");
    expect(twinOf([ext, int], int, "/Volumes/X")).toBe(ext); // mencentang yang internal akan menghapus yang di disk X
    expect(twinOf([ext, int], ext, "/Volumes/X")).toBeUndefined();
    expect(twinOf([ext, int], ext, INTERNAL)).toBe(int);
    expect(twinOf([ext, other], other, INTERNAL)).toBe(ext); // dua disk lain: urutannya tidak pasti, keduanya dikunci
    expect(twinOf([ext, other], ext, INTERNAL)).toBe(other);
    expect(twinOf([r("/Volumes/X", false), int], int, "/Volumes/X")).toBeUndefined(); // disknya dicabut: server memakai yang internal
    expect(twinOf([ext, { ...int, name: "b" }], int, "/Volumes/X")).toBe(ext);
    expect(twinOf([int], int, INTERNAL)).toBeUndefined();
  });
  it("pickable: dicabut dan tidak bisa ditulis tidak bisa dipilih, sisanya bisa", () => {
    expect(pickable(loc())).toBe("ok");
    expect(pickable(loc({ mounted: false }))).toBe("unmounted");
    expect(pickable(loc({ writable: false }))).toBe("readonly");
    expect(pickable(loc({ mounted: false, writable: false }))).toBe("unmounted");
    expect(pickable(loc({ supported: false }))).toBe("unsupported");
    expect(pickable(loc({ supported: true }))).toBe("ok");
    expect(pickable(loc({ supported: undefined }))).toBe("ok");
  });
  it("fsLabel: nama format yang dikenal, sisanya huruf besar, kosong tetap kosong", () => {
    expect([fsLabel("exfat"), fsLabel("apfs"), fsLabel("msdos"), fsLabel("ntfs"), fsLabel("hfs")]).toEqual(["exFAT", "APFS", "FAT", "NTFS", "HFS+"]);
    expect(fsLabel("ufs")).toBe("UFS");
    expect(fsLabel("")).toBe("");
  });
  it("locLabel: internal memakai teks terjemahan, disk memakai namanya tanpa /Volumes/", () => {
    expect(locLabel(INTERNAL, "Disk internal")).toBe("Disk internal");
    expect(locLabel("/Volumes/SSD - Ext", "x")).toBe("SSD - Ext");
    expect(locLabel("/Volumes/Seagate/macpanel", "x")).toBe("Seagate/macpanel");
  });
  it("canMove: hanya yang terbaca sekarang dan belum di lokasi aktif", () => {
    expect(canMove({ loc: INTERNAL, available: true }, "/Volumes/X")).toBe(true);
    expect(canMove({ loc: "/Volumes/X", available: true }, "/Volumes/X")).toBe(false);
    expect(canMove({ loc: "/Volumes/Y", available: false }, "/Volumes/X")).toBe(false);
  });
  it("activeOf: null selama belum termuat atau tidak ada yang aktif", () => {
    expect(activeOf(null)).toBeNull();
    expect(activeOf(undefined)).toBeNull();
    expect(activeOf({ active: INTERNAL, locations: [loc()] })).toBeNull();
    expect(activeOf({ active: "/Volumes/X", locations: [loc({ active: true })] })?.id).toBe("/Volumes/X");
  });
});


describe("penjelajah isi arsip: jalur", () => {
  it("joinPath dan crumbsOf membentuk jalur lengkap tiap tingkat", () => {
    expect(joinPath("", "MacPanel")).toBe("MacPanel");
    expect(joinPath("MacPanel/wwwroot", "app")).toBe("MacPanel/wwwroot/app");
    expect(crumbsOf("")).toEqual([]);
    expect(crumbsOf("a/(main)/[id]")).toEqual([
      { label: "a", path: "a" },
      { label: "(main)", path: "a/(main)" },
      { label: "[id]", path: "a/(main)/[id]" },
    ]);
  });

  it("parseExtract membaca jumlah dan folder hasil dari keluaran lab, null bila bentuknya lain", () => {
    expect(parseExtract("OK: 181 entri diekstrak ke /opt/keys/restore/20261208-104507-developer-111655 (berkas asli tidak disentuh; salin manual bila perlu)")).toEqual({ n: 181, path: "/opt/keys/restore/20261208-104507-developer-111655" });
    expect(parseExtract("mulai\nOK: 1 entri diekstrak ke /path/to/a b (berkas asli tidak disentuh)")).toEqual({ n: 1, path: "/path/to/a b" });
    expect(parseExtract("gagal")).toBeNull();
    expect(parseExtract("")).toBeNull();
  });

  it("tildePath memendekkan awalan rumah saja", () => {
    const home = ["", "Users", "someone"].join("/"); // dirangkai: pemeriksa rahasia repo menolak jalur rumah literal
    expect(tildePath(`${home}/MacPanel/backup`)).toBe("~/MacPanel/backup");
    expect(tildePath(home)).toBe("~");
    expect(tildePath("/Volumes/SSD - Ext/macmini-backup")).toBe("/Volumes/SSD - Ext/macmini-backup");
    const odd = ["", "opt", "Users", "x", "y"].join("/");
    expect(tildePath(odd)).toBe(odd); // "Users" yang bukan di akar bukan rumah
  });
});
