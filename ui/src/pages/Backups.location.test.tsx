// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, waitFor } from "@testing-library/react";

type R = { name: string; at: number; size: number; files: string[]; loc: string; available: boolean };
const D = 86400;
const now = Math.floor(Date.now() / 1000);
const row = (name: string, ageDays: number, loc: string, available = true): R => ({ name, at: now - ageDays * D, size: 5e8, files: ["developer.tar.gz", "SHA256SUMS"], loc, available });
const EXT = "/Volumes/SSD - Ext";
const locs = (activeId: string, extMounted = true) => ({
  active: activeId,
  locations: [
    { id: "internal", name: "", kind: "internal", mounted: true, active: activeId === "internal", count: 2, fs: "apfs", total: 100e9, free: 50e9, writable: true, weak_perms: false, found: 0 },
    { id: EXT, name: "SSD - Ext", kind: "external", mounted: extMounted, active: activeId === EXT, count: 3, fs: extMounted ? "apfs" : "", total: extMounted ? 240e9 : 0, free: extMounted ? 200e9 : 0, writable: extMounted, weak_perms: false, found: 0 },
  ],
});
let list: { backups: R[]; active: string; offsite: boolean; offsite_info?: object };
let locsReply: ReturnType<typeof locs>;
const posts: { u: string; b: unknown }[] = [];
let jobCb: ((j: { status: string; output: string }) => void) | null = null;
vi.mock("../api", () => ({
  get: async (u: string) => {
    if (u === "/api/backups") return list;
    if (u === "/api/backups/locations") return locsReply;
    if (u === "/api/backups/config") return { time: "02:30", keep: 4, days: 0, extra_days: 0, enabled: true, every_days: 7 };
    if (u === "/api/backups/extras") return { db: { count: 0, kb: 0, oldest: 0 }, restore: { count: 0, kb: 0, oldest: 0 }, retired: { kb: 0, note: "" } };
    return {};
  },
  post: async (u: string, b: unknown) => {
    posts.push({ u, b });
    return { job: 7 };
  },
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => `t${n}`,
}));
vi.mock("../jobs", async (orig) => ({ ...(await orig<typeof import("../jobs")>()), trackJob: (_i: number, _l: string, cb: (j: { status: string; output: string }) => void) => { jobCb = cb; } }));

import Backups from "./Backups";

const table = () => document.querySelector("table.tbl") as HTMLTableElement;
const rowOf = (name: string) => [...table().querySelectorAll("tbody tr")].find((r) => r.querySelector(".cell-trunc") && r.textContent!.includes(name)) as HTMLTableRowElement | undefined;
const rows = () => [...table().querySelectorAll("tbody tr")] as HTMLTableRowElement[];
const box = (r: HTMLTableRowElement) => r.querySelector("input[type=checkbox]") as HTMLInputElement;
const load = async (l: typeof list, lr: ReturnType<typeof locs>) => {
  list = l;
  locsReply = lr;
  render(<Backups />);
  await waitFor(() => expect(document.querySelector("table.tbl tbody tr")).toBeTruthy());
  await waitFor(() => expect(document.querySelectorAll("input[type=radio]").length).toBe(2));
};
const alertsText = () => [...document.querySelectorAll(".alert")].map((a) => a.textContent).join(" | ");

describe("halaman Backup dengan lokasi tunggal", () => {
  beforeEach(() => { posts.length = 0; jobCb = null; });
  afterEach(cleanup);

  it("tiap baris menyebut disk DAN folder lengkap tempat backup itu berada", async () => {
    const withPath = (r: R, path: string): R & { path: string } => ({ ...r, path });
    await load(
      { active: "internal", offsite: false, backups: [withPath(row("20260105-020000", 1, EXT), "/Volumes/SSD - Ext/macmini-backup/20260105-020000"), withPath(row("20260101-020000", 5, "internal"), "~/MacPanel/backup/staging/20260101-020000")] },
      locs("internal"),
    );
    const paths = rows().map((r) => [r.querySelector(".loc-cell strong")!.textContent, r.querySelector(".row-path")!.textContent]);
    expect(paths).toEqual([
      ["SSD - Ext", "/Volumes/SSD - Ext/macmini-backup/20260105-020000"],
      [expect.stringMatching(/Internal disk|Disk internal/), "~/MacPanel/backup/staging/20260101-020000"],
    ]);
    expect(rows()[0].querySelector(".row-path")!.getAttribute("title")).toBe("/Volumes/SSD - Ext/macmini-backup/20260105-020000");
  });

  it("backup sebagian menyebut database yang tidak ikut; backup lengkap tidak diberi keterangan", async () => {
    const skipped = (r: R, engines: string[]): R & { skipped: string[] } => ({ ...r, skipped: engines });
    await load({ active: "internal", offsite: false, backups: [skipped(row("20260105-020000", 1, "internal"), ["pgsql", "mariadb"]), skipped(row("20260104-020000", 2, "internal"), []), row("20260103-020000", 3, "internal")] }, locs("internal"));
    const [part, ...whole] = rows();
    expect(part.textContent).toMatch(/PartialDoes not include PostgreSQL, MariaDB|SebagianTidak memuat PostgreSQL, MariaDB/);
    for (const r of whole) expect(r.textContent).not.toMatch(/Partial|Sebagian/);
  });

  it("jalankan sekarang yang berakhir sebagian: peringatan yang menyebut databasenya, bukan gagal atau selesai", async () => {
    await load({ active: "internal", offsite: false, backups: [row("20260105-020000", 1, "internal")] }, locs("internal"));
    fireEvent.click([...document.querySelectorAll("button")].find((b) => /Run now|Jalankan sekarang/.test(b.textContent ?? "")) as HTMLButtonElement);
    await waitFor(() => expect(jobCb).toBeTruthy());
    jobCb!({ status: "sebagian", output: "[7/7] checksum\nSEBAGIAN BERHASIL. Backup ini tidak memuat MariaDB. Nyalakan dari halaman Aplikasi, lalu jalankan backup lagi\n" });
    await waitFor(() => expect(alertsText()).toMatch(/does not include MariaDB|tidak memuat MariaDB/));
    expect(alertsText()).not.toMatch(/Backup finished|Backup selesai|failed|gagal/i);
  });

  it("tiap baris menunjukkan lokasinya; yang disknya dicabut tetap ada, tertanda, dan tidak bisa dipilih atau dijelajahi", async () => {
    await load({ active: "internal", offsite: false, backups: [row("20260105-020000", 1, EXT, false), row("20260103-020000", 3, "internal"), row("20260101-020000", 5, "internal")] }, locs("internal"));
    const gone = rowOf("developer")!;
    const rs = rows();
    expect(rs).toHaveLength(3);
    const off = rs.find((r) => r.className.includes("row-off"))!;
    expect(off.textContent).toMatch(/SSD - Ext/);
    expect(off.textContent).toMatch(/Not found|Tidak ditemukan/);
    expect(box(off).disabled).toBe(true);
    const browse = off.querySelector("button.btn-sm") as HTMLButtonElement;
    expect(browse.disabled).toBe(true);
    expect(browse.title).toMatch(/unplugged|dicabut/);
    const live = rs.filter((r) => !r.className.includes("row-off"));
    expect(live.every((r) => !(r.querySelector("button.btn-sm") as HTMLButtonElement).disabled)).toBe(true);
    expect(live[0].textContent).toMatch(/Internal disk|Disk internal/);
    expect(gone).toBeTruthy();
  });

  it("backup terbaru yang dilindungi dihitung di antara yang terbaca, bukan yang disknya dicabut", async () => {
    await load({ active: "internal", offsite: false, backups: [row("20260105-020000", 1, EXT, false), row("20260103-020000", 3, "internal"), row("20260101-020000", 5, "internal")] }, locs("internal"));
    const live = rows().filter((r) => !r.className.includes("row-off"));
    expect(box(live[0]).disabled).toBe(true);
    expect(box(live[1]).disabled).toBe(false);
  });

  it("Pindahkan hanya untuk baris terpilih yang belum di lokasi aktif; konfirmasi ketik kata lalu POST nama dan lacak job", async () => {
    await load({ active: EXT, offsite: false, backups: [row("20260105-020000", 1, EXT), row("20260103-020000", 3, "internal"), row("20260101-020000", 5, "internal")] }, locs(EXT));
    const [a, b] = rows().filter((r) => !box(r).disabled);
    expect(document.body.textContent).not.toMatch(/Move to the location|Pindahkan ke lokasi/);
    fireEvent.click(box(a));
    const mv = () => [...document.querySelectorAll("button")].find((x) => /Move to the location in use|Pindahkan ke lokasi yang dipakai/.test(x.textContent ?? "")) as HTMLButtonElement | undefined;
    expect(mv()).toBeTruthy();
    expect(mv()!.textContent).toMatch(/\(1\)/);
    fireEvent.click(box(b));
    expect(mv()!.textContent).toMatch(/\(2\)/);
    fireEvent.click(mv()!);
    const dlg = document.querySelector("[role=dialog]")!;
    const input = dlg.querySelector("input") as HTMLInputElement;
    const go = [...dlg.querySelectorAll("button")].find((x) => x.className.includes("btn-danger")) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(input, { target: { value: input.placeholder } });
    fireEvent.click(go);
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0].u).toBe("/api/backups/move");
    expect((posts[0].b as { names: string[] }).names.sort()).toEqual(["20260101-020000", "20260103-020000"]);
    await waitFor(() => expect(jobCb).toBeTruthy());
    jobCb!({ status: "ok", output: "" });
    await waitFor(() => expect(alertsText()).toMatch(/Backups moved|Backup dipindahkan/));
  });

  it("campuran terpilih: yang sudah di lokasi aktif tidak ikut dipindahkan", async () => {
    await load({ active: EXT, offsite: false, backups: [row("20260105-020000", 1, EXT), row("20260104-020000", 2, EXT), row("20260103-020000", 3, "internal")] }, locs(EXT));
    for (const r of rows().filter((x) => !box(x).disabled)) fireEvent.click(box(r));
    const mv = [...document.querySelectorAll("button")].find((x) => /Move to the location in use|Pindahkan ke lokasi yang dipakai/.test(x.textContent ?? "")) as HTMLButtonElement;
    expect(mv.textContent).toMatch(/\(1\)/);
    fireEvent.click(mv);
    const dlg = document.querySelector("[role=dialog]")!;
    const input = dlg.querySelector("input") as HTMLInputElement;
    fireEvent.change(input, { target: { value: input.placeholder } });
    fireEvent.click([...dlg.querySelectorAll("button")].find((x) => x.className.includes("btn-danger")) as HTMLButtonElement);
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0].b).toEqual({ names: ["20260103-020000"] });
  });

  it("baris yang sudah di lokasi aktif tidak memunculkan tombol Pindahkan, hanya Hapus", async () => {
    await load({ active: "internal", offsite: false, backups: [row("20260105-020000", 1, "internal"), row("20260103-020000", 3, "internal")] }, locs("internal"));
    fireEvent.click(box(rows()[1]));
    expect(document.body.textContent).not.toMatch(/Move to the location|Pindahkan ke lokasi/);
    expect([...document.querySelectorAll("button")].some((b) => b.className.includes("btn-danger-ghost"))).toBe(true);
  });

  it("peringatan lokasi tidak ditemukan bila disk aktif dicabut; peringatan offsite lama tidak muncul untuk lokasi eksternal", async () => {
    await load({ active: EXT, offsite: false, backups: [row("20260105-020000", 1, EXT, false)] }, locs(EXT, false));
    expect(alertsText()).toMatch(/SSD - Ext was not found|SSD - Ext tidak ditemukan/);
    expect(alertsText()).not.toMatch(/same disk as the data itself|disk yang sama dengan datanya/);
  });

  it("lokasi eksternal terpasang: tanpa peringatan apa pun", async () => {
    await load({ active: EXT, offsite: false, backups: [row("20260105-020000", 1, EXT)] }, locs(EXT));
    expect(alertsText()).not.toMatch(/not found|tidak ditemukan|same disk|disk yang sama/);
  });

  it("lokasi internal tanpa offsite: peringatan lama tetap, menunjuk ke kartu lokasi", async () => {
    await load({ active: "internal", offsite: false, backups: [row("20260105-020000", 1, "internal")] }, locs("internal"));
    expect(alertsText()).toMatch(/same disk as the data itself|disk yang sama dengan datanya/);
    expect(alertsText()).toMatch(/Backup location|Lokasi backup/);
  });
});
