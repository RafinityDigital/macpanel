// @vitest-environment jsdom
/// <reference types="node" />
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { setLang } from "../i18n";

const DAY = 86400;
const now = Math.floor(Date.now() / 1000);
const row = (name: string, days: number, purpose?: string) => ({ name, at: now - days * DAY, size: 5e8, files: ["developer.tar.gz", "SHA256SUMS"], loc: "/Volumes/Arsip", available: true, purpose });
let backups: ReturnType<typeof row>[];
let cfg = { time: "03:00", keep: 4, days: 0, extra_days: 0, enabled: true, every_days: 1 };
vi.mock("../api", () => ({
  get: async (u: string) => {
    if (u === "/api/backups") return { backups, active: "/Volumes/Arsip", offsite: true };
    if (u === "/api/backups/locations") return { active: "/Volumes/Arsip", locations: [] };
    if (u === "/api/backups/config") return cfg;
    if (u === "/api/backups/folders") return { folders: [], max: 20 };
    if (u === "/api/restore/drill") return { every: 7, last: null, running: false };
    if (u === "/api/backups/secrets") return { key: "", ok: false, installed: true };
    if (u === "/api/backups/extras") return { db: { count: 0, kb: 0, oldest: 0 }, restore: { count: 0, kb: 0, oldest: 0 }, retired: { kb: 0, note: "" } };
    if (u.startsWith("/api/backups/prune-preview")) return { keep: 4, days: 0, kept: 6, remove: [{ name: "x", reason: "melebihi 2 backup sebelum pembaruan", kb: 10 }] };
    return {};
  },
  post: async () => ({}),
  errText: String,
  getRole: () => "admin",
  fmtTime: (n: number) => `t${n}`,
}));

import { KEEP_UPDATES } from "../features/backup/model";
import { renderBackups } from "./backups.testkit";

const text = () => document.body.textContent ?? "";
const status = async (title: string) => {
  const card = () => screen.getByRole("heading", { name: title }).closest("section") as HTMLElement;
  await waitFor(() => expect(card().querySelector("dl")).not.toBeNull());
  return card();
};
beforeEach(() => { cfg = { ...cfg, enabled: true, every_days: 1 }; });
afterEach(() => { cleanup(); setLang("id"); });

it.each([["id", "Backup terakhir", "Sebelum pembaruan"], ["en", "Latest backup", "Before an update"]] as const)("list (%s): only a backup that was made for an update has the label", async (lang, title, label) => {
  setLang(lang);
  backups = [row("20260103-100000", 0, "update"), row("20260103-020000", 0.3), row("20260102-020000", 1.3)];
  renderBackups();
  await status(title);
  const rows = [...document.querySelectorAll(".bk-table tbody tr")];
  expect(rows.map((r) => r.textContent!.includes(label))).toEqual([true, false, false]);
});

it("latest backup: one for an update does not hide that the schedule is late, and is not called late itself", async () => {
  backups = [row("20260109-100000", 0, "update"), row("20260101-020000", 8)];
  renderBackups();
  const c = await status("Backup terakhir");
  expect(c.textContent).toContain("Terlambat");
  expect(c.textContent).toContain("Backup terakhir dibuat untuk pembaruan, tetapi yang terjadwal terlambat");
  expect(c.textContent).not.toContain("lebih tua dari jadwalnya");
  cleanup();
  for (const quiet of [() => { backups = [backups[0], row("20260108-020000", 1)]; }, () => { backups = [backups[0]]; }, () => { backups = [backups[0], row("20260101-020000", 8)]; cfg = { ...cfg, enabled: false }; }]) {
    quiet();
    renderBackups();
    expect((await status("Backup terakhir")).textContent).toContain("Bisa dibaca");
    cleanup();
  }
});

it("settings and clean-up say how many backups for an update are kept, and why one goes", async () => {
  backups = [row("20260103-020000", 0)];
  renderBackups("isi");
  await screen.findByLabelText(/^Simpan backup terakhir/);
  await waitFor(() => expect(text()).toContain("Backup sebelum pembaruan dihitung sendiri: 2 yang terbaru disimpan."));
  cleanup();
  setLang("en");
  renderBackups("bersihkan");
  fireEvent.click(await screen.findByRole("button", { name: "Preview what will be deleted" }));
  await screen.findByText("beyond the 2 most recent made before an update");
  expect(text()).toContain("Backups made before an update are counted separately: the latest 2 are kept.");
});

it("the number in these texts is the one that lab uses", () => {
  expect(readFileSync("../cli/labcli/backuploc.py", "utf8")).toContain(`\nKEEP_UPDATES = ${KEEP_UPDATES} `);
});
