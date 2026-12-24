// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { setLang, t } from "./index";

// Halaman yang menampilkan atau mengenali teks server: dalam bahasa Inggris tidak boleh tersisa teks Indonesia, dan keadaan halamannya harus sama.
const body = (error: string, status = 404) => ({ status, json: { error } });
const REPLY: Record<string, { status?: number; json: unknown }> = {};
vi.stubGlobal("fetch", async (url: string) => {
  const hit = Object.entries(REPLY).find(([k]) => String(url).split("?")[0] === k)?.[1] ?? { json: {} };
  return new Response(JSON.stringify(hit.json), { status: hit.status ?? 200, headers: { "Content-Type": "application/json" } });
});

import { SiteDetail } from "../features/sites/SiteDetail";
import Deploy from "../pages/Deploy";
import Activity from "../pages/Activity";
import ExtScanCard from "../features/volumes/ExtScanCard";
import { freshness, type HwData } from "../features/hardware/model";
import { netFreshness, type NetData } from "../features/netmon/model";
import { ramLabel } from "../features/docker/appModel";

beforeEach(() => { for (const k of Object.keys(REPLY)) delete REPLY[k]; });
afterEach(() => { cleanup(); setLang("id"); });

for (const lang of ["id", "en"] as const) {
  it(`${lang}: situs yang dijeda atau tidak ada dikenali, tab dan tombol hapus tidak tampil`, async () => {
    setLang(lang);
    REPLY["/api/sites/hantu/settings"] = body("situs tidak ada");
    render(<SiteDetail name="hantu" />);
    expect(await screen.findByText(t("dev.sd.missingDesc"))).toBeTruthy();
    expect(screen.queryByRole("tab")).toBeNull();
    expect(screen.queryByText(t("dev.sd.rmSite"))).toBeNull();
  });

  it(`${lang}: situs proxy tanpa folder proyek menampilkan penjelasan, bukan galat`, async () => {
    setLang(lang);
    REPLY["/api/sites/router/deploy"] = body("situs ini tidak punya root (bukan situs PHP/statis)", 502);
    render(<Deploy name="router" />);
    expect(await screen.findByText(t("ops.dp.unavailable"))).toBeTruthy();
  });
}

it("en: log audit menerjemahkan pelaku dan keadaan, nama situs apa adanya", async () => {
  setLang("en");
  REPLY["/api/audit"] = { json: { rows: [{ id: 2, at: 1, user: "otomatis", action: "auto_update", detail: "lokal -> mulai", ip: "" }, { id: 1, at: 1, user: "admin", action: "vhost_add", detail: "toko -> gagal", ip: "192.0.2.1" }], next: 0, total: 2 } };
  render(<Activity />);
  expect(await screen.findByText("local -> started")).toBeTruthy();
  expect(screen.getByText("toko -> failed")).toBeTruthy();
  expect(screen.getByText(t("audit.user.otomatis"))).toBeTruthy();
  expect(screen.queryByText("otomatis")).toBeNull();
});

it("en: alasan data suhu dan jaringan dari lab diterjemahkan", () => {
  setLang("en");
  const now = { at: 100, source: "none", temps: {}, errors: ["macmon tidak terpasang", "tidak ada sumber suhu (pasang macmon: brew install macmon)"] };
  expect(freshness({ now, stale: false } as unknown as HwData, 100).text).toBe("no temperature source (install macmon: brew install macmon)");
  const net = { at: 100, errors: ["tailscale status gagal atau keluarannya tidak dikenal"] };
  expect(netFreshness({ now: net, stale: false } as unknown as NetData, 100).text).toBe("tailscale status failed or returned unknown output");
});

it("en: baris berkas di luar folder pada pemakaian disk", async () => {
  setLang("en");
  const scan = { mount: "/Volumes/SSD", at: 1, dirs: [{ name: "(file di akar)", bytes: 2e9 }, { name: "Foto", bytes: 1e9 }], large: [], unreadable: [], complete: true, truncated: false };
  const vol = { mount: "/Volumes/SSD", name: "SSD", total: 1e12, free: 5e11, used: 5e11, kind: "external", fs: "apfs" };
  render(<ExtScanCard vol={vol as never} scan={scan as never} onDone={() => {}} />);
  expect(await screen.findByText("(files outside any folder)")).toBeTruthy();
  expect(screen.queryByText("(file di akar)")).toBeNull();
});

it("perkiraan memori memakai pemisah desimal bahasa UI", () => {
  setLang("id");
  expect(ramLabel(1536)).toBe("~1,5 GB");
  setLang("en");
  expect(ramLabel(1536)).toBe("~1.5 GB");
});
