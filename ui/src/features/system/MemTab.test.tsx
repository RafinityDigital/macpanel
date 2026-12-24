// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { setLang } from "../../i18n";

let mem: Record<string, unknown>;
vi.mock("../../api", () => ({ get: async () => mem, post: async () => ({}), errText: String }));

import MemTab from "./MemTab";

const swap = (o: object = {}) => ({ used_mb: 9000, total_mb: 10240, level: "normal", free_pct: 70, holders: [], holders_ok: true, min_mb: 20, ...o });
const LEFT = /^Swap ini sisa dari saat RAM sempat penuh/;

describe("tab Memori", () => {
  beforeEach(() => {
    setLang("id");
    mem = { mem: { wired_mb: 2000, active_mb: 4000, inactive_mb: 4000, compressed_mb: 2000, free_mb: 2000, pressure_free_pct: 70, swap_used_mb: 0, total_mb: 16384 }, groups: [], suggestions: [], swap: swap() };
  });
  afterEach(cleanup);

  it("tidak ada kartu yang hilang saat isinya kosong atau tidak terbaca", async () => {
    mem.swap = null;
    render(<MemTab />);
    for (const name of ["Pemakai memori terbesar", "Layanan yang bisa dihentikan", "Swap (cadangan memori di SSD)"]) expect(await screen.findByRole("heading", { level: 2, name })).toBeTruthy();
    expect(screen.getByText("Daftar pemakai memori tidak terbaca")).toBeTruthy();
    expect(screen.getByText("Tidak ada layanan yang perlu dihentikan")).toBeTruthy();
  });

  it("dialog Hentikan mengatakan layanannya tetap mati setelah Mac dimulai ulang", async () => {
    mem.suggestions = [{ id: "mysql", label: "MySQL", mb: 400, reason: "" }];
    render(<MemTab />);
    fireEvent.click(await screen.findByRole("button", { name: /^Hentikan\s*MySQL$/ }));
    expect(screen.getByRole("dialog").textContent).toContain("MySQL tetap mati, juga setelah Mac dimulai ulang, sampai Anda menekan Mulai.");
  });

  it("RAM tidak disebut longgar saat macOS melaporkan memori tertekan", async () => {
    render(<MemTab />);
    expect(await screen.findByText(LEFT)).toBeTruthy();
    cleanup();
    mem.swap = swap({ level: "critical" });
    render(<MemTab />);
    expect(await screen.findByText("Memori hampir habis.")).toBeTruthy();
    expect(screen.queryByText(LEFT)).toBeNull();
  });
});
