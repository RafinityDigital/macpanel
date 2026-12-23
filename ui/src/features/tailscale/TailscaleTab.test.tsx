// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { setLang } from "../../i18n";
import type { TsInfo } from "./model";

let info: TsInfo;
vi.mock("../../api", () => ({ get: async () => info, post: async () => ({}), errText: String }));

import TailscaleTab from "./TailscaleTab";

const net = (state: string) => ({ state, self_online: false, peers: 0, peers_online: 0, health: [], ip: "100.64.0.1", name: "mac.ts.net", version: "1.0" });

describe("tab Tailscale", () => {
  beforeEach(() => {
    setLang("id");
    info = { formula: true, daemon_plist: false, tailnet: net("Stopped"), error: null, devices: [], devices_failed: false };
  });
  afterEach(cleanup);

  it("terputus: kartu perangkat tetap ada dan mengatakan kapan kembali", async () => {
    render(<TailscaleTab />);
    expect(await screen.findByRole("heading", { level: 2, name: "Perangkat di jaringan Tailscale" })).toBeTruthy();
    expect(screen.getByText("Daftar perangkat belum tersedia")).toBeTruthy();
    expect(screen.getByText("Menyala sendiri saat Mac hidup").closest("li")!.textContent).toContain("Tidak");
  });

  it("status tidak terbaca: sebabnya ditampilkan", async () => {
    info = { ...info, tailnet: null, error: "tailscale status timeout" };
    render(<TailscaleTab />);
    expect(await screen.findByText(/tailscale status timeout/i)).toBeTruthy();
  });
});
