// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import type { MemSwap, SwapHolder } from "./model";
import { restartEffectKey, swapLeftover, validSwap } from "./model";

const posts: { u: string; b: unknown }[] = [];
vi.mock("../../api", () => ({
  post: async (u: string, b: unknown) => {
    posts.push({ u, b });
    return {};
  },
  errText: (e: unknown) => String(e),
}));

import SwapCard from "./SwapCard";

const H = (over: Partial<SwapHolder>): SwapHolder => ({ pid: 1, name: "x", kind: "app", cmprs_mb: 100, mem_mb: 200, ...over });
const ROWS: SwapHolder[] = [
  H({ pid: 1310, name: "mysqld", kind: "service", service: "mysql", label: "MySQL 8.4", restart: true, cmprs_mb: 401, mem_mb: 478 }),
  H({ pid: 57697, name: "Music", kind: "app", cmprs_mb: 147 }),
  H({ pid: 442, name: "WindowServer", kind: "system", cmprs_mb: 120 }),
  H({ pid: 586, name: "Cloudflare WARP", kind: "daemon", cmprs_mb: 57 }),
  H({ pid: 58994, name: "panel", kind: "service", service: "panel", label: "Panel", restart: false, cmprs_mb: 40 }),
  H({ pid: 2001, pids: [2001, 2002], procs: 2, name: "php-fpm", kind: "service", service: "php-8.4", label: "PHP-FPM 8.4", restart: true, cmprs_mb: 90 }),
];
const swap = (over: Partial<MemSwap> = {}): MemSwap => ({ used_mb: 1420, total_mb: 2048, level: "normal", free_pct: 81, holders: ROWS, holders_ok: true, min_mb: 20, ...over });

const rowOf = (name: string) => [...document.querySelectorAll("tbody tr")].find((r) => r.querySelector(".swap-proc")?.textContent === name) as HTMLElement;

describe("SwapCard", () => {
  beforeEach(() => { posts.length = 0; setLang("id"); location.hash = "#/sistem/memori"; });
  afterEach(() => { cleanup(); setLang("id"); });

  it("one sentence on the usage and an explanation of swap; memory pressure is not repeated in this card", () => {
    render(<SwapCard swap={swap()} onChanged={() => {}} />);
    expect(screen.getByText(/dari 2 GB|dari 2\.0 GB|dari 2048/)).toBeTruthy();
    expect(screen.queryByText("81%")).toBeNull();
    expect(screen.queryByText("Normal")).toBeNull();
    expect(screen.getByText(/tidak bisa dikosongkan paksa/)).toBeTruthy();
    expect(document.querySelector("details")).toBeNull();
    // swap > 1 GB and free RAM > 50%: the leftover swap note (it does not slow anything down)
    expect(screen.getByRole("status").textContent).toMatch(/tidak melambat/);
  });

  it("no swap or below the alert threshold: one line, the details are closed", () => {
    location.hash = "#/sistem/memori";
    render(<SwapCard swap={swap({ used_mb: 0 })} onChanged={() => {}} />);
    expect(screen.getByText("Swap tidak dipakai.")).toBeTruthy();
    expect(document.querySelector("details")!.open).toBe(false);
    cleanup();
    render(<SwapCard swap={swap({ used_mb: 300 })} onChanged={() => {}} />);
    expect(screen.getByText(/Jumlah sekecil ini normal/)).toBeTruthy();
    expect(document.querySelector("details")!.open).toBe(false);
  });

  it("row classification: a button only for panel services that can be restarted", () => {
    render(<SwapCard swap={swap()} onChanged={() => {}} />);
    expect(within(rowOf("MySQL 8.4")).getByRole("button", { name: /Mulai ulang.*MySQL 8.4/ })).toBeTruthy();
    expect(within(rowOf("PHP-FPM 8.4")).getByText(/2 proses/)).toBeTruthy();
    expect(within(rowOf("Music")).queryByRole("button")).toBeNull();
    expect(within(rowOf("Music")).getByText(/Tutup aplikasinya/)).toBeTruthy();
    expect(within(rowOf("WindowServer")).getByText("Milik macOS, biarkan")).toBeTruthy();
    expect(within(rowOf("Cloudflare WARP")).getByText(/Proses latar sistem/)).toBeTruthy();
    expect(within(rowOf("Panel")).queryByRole("button")).toBeNull();
    expect(screen.getAllByRole("button").length).toBe(2); // MySQL + PHP-FPM
    // tbl-stack: every data cell has a column label
    for (const td of document.querySelectorAll("tbody td:not(.cell-end)")) expect(td.getAttribute("data-label")).toBeTruthy();
  });

  it("restart (`Mulai ulang`): the dialog names the effect, type the service id, then POST /api/services/<id>/restart", async () => {
    const changed = vi.fn();
    render(<SwapCard swap={swap()} onChanged={changed} />);
    fireEvent.click(within(rowOf("MySQL 8.4")).getByRole("button"));
    const dlg = await screen.findByRole("dialog");
    expect(dlg.textContent).toMatch(/MySQL 8.4 berhenti sebentar/);
    expect(dlg.textContent).toMatch(/terputus sebentar/);
    expect(dlg.textContent).toMatch(/kata sandi|password/i);
    const go = within(dlg).getAllByRole("button").find((b) => /Mulai ulang/.test(b.textContent ?? "")) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(within(dlg).getByRole("textbox"), { target: { value: "mysql" } });
    expect(go.disabled).toBe(false);
    fireEvent.click(go);
    await waitFor(() => expect(posts).toEqual([{ u: "/api/services/mysql/restart", b: {} }]));
    await waitFor(() => expect(screen.getByText("MySQL 8.4 dimulai ulang.")).toBeTruthy());
  });

  it("an empty list and a failed top are told apart", () => {
    render(<SwapCard swap={swap({ holders: [] })} onChanged={() => {}} />);
    expect(screen.getByText(/Tidak ada proses yang memegang lebih dari 20 MB/)).toBeTruthy();
    cleanup();
    render(<SwapCard swap={swap({ holders: [], holders_ok: false })} onChanged={() => {}} />);
    expect(screen.getByText(/top gagal/)).toBeTruthy();
    expect(screen.queryByText(/Tidak ada proses/)).toBeNull();
  });

  it("little swap or RAM under pressure: no leftover swap note", () => {
    render(<SwapCard swap={swap({ used_mb: 300 })} onChanged={() => {}} />);
    expect(screen.queryByText(/sisa dari saat RAM/)).toBeNull();
    cleanup();
    render(<SwapCard swap={swap({ free_pct: 30, level: "warn" })} onChanged={() => {}} />);
    expect(screen.queryByText(/sisa dari saat RAM/)).toBeNull();
  });

  it("English", () => {
    setLang("en");
    render(<SwapCard swap={swap()} onChanged={() => {}} />);
    expect(screen.getByText(/^Swap \(/)).toBeTruthy();
    expect(screen.getByText(/can't be forced to empty swap/)).toBeTruthy();
    expect(within(rowOf("WindowServer")).getByText("Part of macOS, leave it")).toBeTruthy();
    expect(within(rowOf("Music")).getByText(/Close the app/)).toBeTruthy();
    expect(within(rowOf("MySQL 8.4")).getByRole("button", { name: /Restart.*MySQL 8.4/ })).toBeTruthy();
    expect(screen.getAllByText("Compressed/swap").length).toBeGreaterThan(0);
  });

  it("the alert link #/sistem/memori/swap scrolls to the card and opens its details", () => {
    const spy = vi.fn();
    Element.prototype.scrollIntoView = spy;
    location.hash = "#/sistem/memori/swap";
    render(<SwapCard swap={swap({ used_mb: 300 })} onChanged={() => {}} />);
    expect(spy).toHaveBeenCalledTimes(1);
    expect(document.querySelector("details")!.open).toBe(true);
    expect(document.getElementById("mem-swap")).toBeTruthy();
  });
});

describe("model swap", () => {
  it("validSwap drops rows with a foreign shape", () => {
    expect(validSwap(null)).toBeNull();
    expect(validSwap({ holders: "x" })).toBeNull();
    const v = validSwap({ ...swap(), holders: [ROWS[0], { name: "a", kind: "alien", cmprs_mb: 1 }, { kind: "app", cmprs_mb: "x" }] });
    expect(v?.holders.map((h) => h.name)).toEqual(["mysqld"]);
  });
  it("swapLeftover and the effect of a restart", () => {
    expect(swapLeftover(swap())).toBe(true);
    expect(swapLeftover(swap({ used_mb: 1024 }))).toBe(false);
    expect(swapLeftover(swap({ free_pct: 50 }))).toBe(false);
    expect(swapLeftover(swap({ used_mb: null }))).toBe(false);
    expect(restartEffectKey("docker")).toBe("system.swap.fx.docker");
    expect(restartEffectKey("php-8.4")).toBe("system.swap.fx.deps");
    expect(restartEffectKey("uptime-kuma")).toBe("system.swap.fx.brief");
  });
});
