import { describe, expect, it } from "vitest";
import { filterItems, countFacets, applyFacet } from "../list/paging";
import { APP_FACETS } from "./appFacets";
import { appSearchText, canConfirmInstall, defaultRef, installable, needsReview, ramLabel, removable, removeReady, runningRam, openUrl, siteUrl, stateTone, validSourceUrl, type AppInfo } from "./appModel";

const app = (o: Partial<AppInfo> = {}): AppInfo => ({ id: "scopeweaver", name: "ScopeWeaver", desc: "", state: "not_installed", ref: "", site: "", containers: 0, running: 0, data_kept: false, kind: "git", category: "other", ram_mb: 0, verified: true, source: "builtin", notes: "", ...o });

describe("katalog aplikasi Docker", () => {
  it("versi bawaan: tag pertama (terbaru), bukan cabang", () => {
    expect(defaultRef([{ ref: "v0.9.6", kind: "tag" }, { ref: "v0.9.2", kind: "tag" }, { ref: "main", kind: "branch" }])).toBe("v0.9.6");
    expect(defaultRef([{ ref: "main", kind: "branch" }])).toBe("main");
    expect(defaultRef([])).toBeNull();
  });
  it("pasang hanya saat Docker jalan dan belum terpasang", () => {
    expect(installable(app(), true)).toBe(true);
    expect(installable(app({ state: "removed" }), true)).toBe(true);
    expect(installable(app(), false)).toBe(false);
    expect(installable(app({ state: "running" }), true)).toBe(false);
    expect(installable(app({ state: "stopped" }), true)).toBe(false);
  });
  it("hapus selalu butuh Docker: server menolak pembersihan sisa data tanpa Docker", () => {
    expect(removable(app({ state: "running" }), true)).toBe(true);
    expect(removable(app({ state: "running" }), false)).toBe(false);
    expect(removable(app({ state: "stopped" }), true)).toBe(true);
    expect(removable(app({ state: "removed" }), true)).toBe(true);
    expect(removable(app({ state: "removed" }), false)).toBe(false);
    expect(removable(app({ state: "not_installed" }), true)).toBe(false);
  });
  it("hapus data wajib ketik ulang id, tepat sama", () => {
    expect(removeReady(false, "", "scopeweaver")).toBe(true);
    expect(removeReady(true, "", "scopeweaver")).toBe(false);
    expect(removeReady(true, "scopeweave", "scopeweaver")).toBe(false);
    expect(removeReady(true, "ScopeWeaver", "scopeweaver")).toBe(false);
    expect(removeReady(true, "scopeweaver", "scopeweaver")).toBe(true);
  });
  it("nada status tidak hanya warna: running ok, stopped warn, sisanya redup", () => {
    expect([stateTone("running"), stateTone("stopped"), stateTone("removed"), stateTone("not_installed")]).toEqual(["ok", "warn", "mute", "mute"]);
  });
  it("tautan situs hanya untuk nama host yang wajar", () => {
    expect(siteUrl("scopeweaver.lab")).toBe("https://scopeweaver.lab");
    for (const bad of ["", "x;id", "javascript:alert(1)", "a b", "-x", "http://evil"]) expect(siteUrl(bad)).toBeNull();
  });
});

describe("katalog toko", () => {
  const mk = (o: Partial<AppInfo>): AppInfo => ({ id: "x", name: "X", desc: "d", state: "not_installed", ref: "", site: "", containers: 0, running: 0, data_kept: false, kind: "image", category: "other", ram_mb: 0, verified: true, source: "builtin", notes: "", ...o });
  const apps = [
    mk({ id: "gitea", name: "Gitea", desc: "Layanan Git pribadi", category: "developer", state: "running", ram_mb: 200 }),
    mk({ id: "mailpit", name: "Mailpit", desc: "Penangkap email SMTP", category: "developer", ram_mb: 40 }),
    mk({ id: "pgadmin", name: "pgAdmin", desc: "Antarmuka PostgreSQL", category: "database", state: "stopped", ram_mb: 350 }),
  ];
  const find = (q: string) => filterItems(apps, q, appSearchText).map((a) => a.id);
  it("pencarian: semua kata harus cocok, huruf besar-kecil diabaikan, kategori ikut dicari", () => {
    expect(find("git")).toEqual(["gitea"]);
    expect(find("LAYANAN git")).toEqual(["gitea"]);
    expect(find("git email")).toEqual([]);
    expect(find("  ")).toHaveLength(3);
    expect(find("database")).toEqual(["pgadmin"]);
  });
  it("tab: Terpasang memotong lintas kategori, kategori kosong punya hitungan 0", () => {
    expect(applyFacet(apps, APP_FACETS, "installed").map((a) => a.id)).toEqual(["gitea", "pgadmin"]);
    expect(applyFacet(apps, APP_FACETS, "developer")).toHaveLength(2);
    const c = Object.fromEntries(countFacets(apps, APP_FACETS).map((f) => [f.id, f.count]));
    expect(c).toMatchObject({ all: 3, installed: 2, developer: 2, database: 1, media: 0 });
  });
  it("ramLabel hanya memperkirakan dan tidak mengarang angka", () => {
    expect(ramLabel(0)).toBe("");
    expect(ramLabel(-5)).toBe("");
    expect(ramLabel(Number.NaN)).toBe("");
    expect(ramLabel(150)).toBe("~150 MB");
    expect(ramLabel(1536)).toBe("~1,5 GB");
  });
  it("runningRam hanya menjumlah yang berjalan, bukan yang berhenti atau belum terpasang", () => {
    expect(runningRam(apps)).toBe(200);
  });
  it("aplikasi tak terverifikasi butuh persetujuan; terverifikasi tidak", () => {
    const ext = mk({ verified: false, source: "komunitas" });
    expect(needsReview(ext)).toBe(true);
    expect(canConfirmInstall(ext, false, "1")).toBe(false);
    expect(canConfirmInstall(ext, true, "1")).toBe(true);
    expect(canConfirmInstall(ext, true, null)).toBe(false);
    expect(canConfirmInstall(mk({}), false, "1")).toBe(true);
  });
  it("URL sumber: hanya https tanpa kredensial, IP mentah, atau localhost", () => {
    for (const u of ["https://github.com/user/katalog", "https://git.example.org/a/b.git"]) expect(validSourceUrl(u)).toBe(true);
    for (const u of ["http://github.com/a/b", "https://u:p@github.com/a/b", "https://user@github.com/a/b", "https://127.0.0.1/a", "https://10.0.0.1/a/b", "https://localhost/a", "https://github.com/a/../b", "https://github.com/", "git@github.com:a/b.git", "https://github.com/a b", "https://github.com/a?x=1", ""]) expect(validSourceUrl(u)).toBe(false);
  });
});

describe("openUrl", () => {
  it("menambahkan jalur masuk yang sah ke alamat situs", () => {
    expect(openUrl({ site: "s3.lab", open_path: "/rustfs/console/index.html" })).toBe("https://s3.lab/rustfs/console/index.html");
    expect(openUrl({ site: "git.lab", open_path: "" })).toBe("https://git.lab");
    expect(openUrl({ site: "git.lab" })).toBe("https://git.lab");
  });
  it("jalur berbahaya diabaikan dan tidak mengubah tujuan", () => {
    for (const p of ["//evil.example/x", "/a/../b", "http://evil.example", "/a b", "/x?y=1", "javascript:alert(1)"]) expect(openUrl({ site: "git.lab", open_path: p })).toBe("https://git.lab");
  });
  it("tanpa situs sah tidak ada tautan", () => {
    expect(openUrl({ site: "", open_path: "/x" })).toBeNull();
    expect(openUrl({ site: "x;id", open_path: "/x" })).toBeNull();
  });
});
