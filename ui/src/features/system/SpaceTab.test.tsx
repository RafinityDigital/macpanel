// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

let fail = false;
let scans: Record<string, unknown> = {};
vi.mock("../../api", () => ({
  get: async (u: string) => {
    if (u === "/api/sys/vol") return { scans };
    if (u === "/api/sys/volumes" && fail) throw new Error("putus");
    if (u === "/api/sys/volumes")
      return { volumes: [{ name: "Macintosh HD", mount: "/System/Volumes/Data", device: "/dev/disk3", fs: "apfs", kind: "internal", bus: "", ssd: true, removable: false, readonly: false, total: 245e9, free: 107e9, used: 138e9 }] };
    if (u === "/api/sys/drives") return { disks: [] };
    if (u === "/api/sys/disk") return { rows: [{ name: "backup", kb: 1000 }], total: 245e9, free: 107e9 };
    return {};
  },
  post: async () => ({ job: 1 }),
  getRole: () => "admin",
  errText: (e: unknown) => String(e),
}));
vi.mock("../../jobs", () => ({ trackJob: () => {} }));
vi.mock("../clean/CleanSection", () => ({ default: () => "BERSIHKAN" }));
vi.mock("../clean/useAnalysis", () => ({ useAnalysis: () => ({ tick: 0, busy: false, error: "", all: () => {} }) }));

import SpaceTab from "./SpaceTab";

afterEach(cleanup);

describe("tab Ruang disk", () => {
  it("the disk picker still shows and the external disk that cannot be read is named, even when there is only an internal disk", async () => {
    render(<SpaceTab />);
    expect(await screen.findByRole("radio", { name: /Semua disk/ })).toBeTruthy();
    expect(screen.getByRole("radio", { name: /Internal/ })).toBeTruthy();
    expect(await screen.findByText("Tidak ada disk eksternal yang terbaca")).toBeTruthy();
  });

  it("the capacity could not be read: the picker and the cleanup of the internal disk can still be opened", async () => {
    fail = true;
    try {
      render(<SpaceTab />);
      const internal = await screen.findByRole("radio", { name: /Internal/ });
      expect(internal.textContent).toContain("tidak terbaca");
      fireEvent.click(internal);
      expect(await screen.findByText(/BERSIHKAN/)).toBeTruthy();
    } finally {
      fail = false;
    }
  });

  it("a disk that was analyzed before but is not mounted is named", async () => {
    const m = "/Volumes/SSD - Ext";
    scans = { [m]: { at: 1, mount: m, name: "SSD - Ext", dirs: [], large: [], large_total: 0, complete: true, unreadable: [], truncated: false } };
    render(<SpaceTab />);
    expect(await screen.findByText("Pernah dianalisis, sekarang tidak terpasang: SSD - Ext.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Lihat isi dan bersihkan Macintosh HD" })).toBeTruthy();
  });
});
