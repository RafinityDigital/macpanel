// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

vi.mock("../../api", () => ({
  get: async (u: string) => {
    if (u === "/api/sys/volumes")
      return { volumes: [{ name: "Macintosh HD", mount: "/System/Volumes/Data", device: "/dev/disk3", fs: "apfs", kind: "internal", bus: "", ssd: true, removable: false, readonly: false, total: 245e9, free: 107e9, used: 138e9 }] };
    if (u === "/api/sys/drives") return { disks: [] };
    return {};
  },
  post: async () => ({ job: 1 }),
  errText: (e: unknown) => String(e),
}));
vi.mock("../../jobs", () => ({ trackJob: () => {} }));
vi.mock("../clean/CleanSection", () => ({ default: () => null }));
vi.mock("../clean/useAnalysis", () => ({ useAnalysis: () => ({ tick: 0, busy: false, error: "", all: () => {} }) }));

import SpaceTab from "./SpaceTab";

afterEach(cleanup);

describe("tab Ruang disk", () => {
  it("pemilih disk tetap tampil dan disk eksternal yang tidak terbaca disebut, walau hanya ada disk internal", async () => {
    render(<SpaceTab />);
    expect(await screen.findByRole("radio", { name: /Semua disk/ })).toBeTruthy();
    expect(screen.getByRole("radio", { name: /Internal/ })).toBeTruthy();
    expect(await screen.findByText("Tidak ada disk eksternal yang terbaca")).toBeTruthy();
  });
});
