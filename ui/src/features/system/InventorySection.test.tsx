// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import type { InvRow } from "./inventory";

const R = (name: string, over: Partial<InvRow> = {}): InvRow => ({ name, version: "1.0", kind: "tool", service: false, cask: false, pinned: false, on_request: true, used_by: [], used_by_count: 0, outdated: false, latest: "", desc: "", homepage: "https://example.org/x", removable: false, block: "protected", ...over });
const ROWS = [
  ...Array.from({ length: 10 }, (_, i) => R(`alat-${i}`)),
  R("bat", { removable: true, block: "" }),
  R("gh", { outdated: true, latest: "2.108.0" }),
  R("iterm2", { kind: "app", cask: true, outdated: true, latest: "3.7.10", removable: true, block: "" }),
  R("mysql@8.4", { kind: "app", service: true, pinned: true, app_id: "mysql", protected_reason: "catalog" }),
  R("openssl@4", { kind: "lib", on_request: false, block: "lib", used_by: ["curl", "nginx", "php", "wget"], used_by_count: 25 }),
];
const gets: string[] = [];
let fail = false;
const PLAN = { name: "bat", cask: false, kind: "tool", version: "1.0", eligible: true, block: "", protected_reason: "", used_by: [], size_kb: 10, orphans: [], brewfile: [], keeps_data: false, command: "brew uninstall --formula bat", other_kind: false };
let jobDone: ((j: { status: string }) => void) | null = null as ((j: { status: string }) => void) | null;
vi.mock("../../api", () => ({
  get: async (u: string) => {
    gets.push(u);
    if (fail) throw new Error("gagal contoh");
    return { items: ROWS, checked: 1797950000, autoremove: [] };
  },
  post: async (u: string) => (u.endsWith("/preview") ? PLAN : { job: 4 }),
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
  fmtTime: () => "22 Des 2026, 22.39",
}));
vi.mock("../../jobs", () => ({ trackJob: (_id: number, _l: string, cb: (j: { status: string }) => void) => { jobDone = cb; } }));

import InventorySection from "./InventorySection";

const names = () => [...document.querySelectorAll(".inv-pkg")].map((x) => x.textContent);
const row = (name: string) => within([...document.querySelectorAll("tbody tr")].find((r) => r.querySelector(".inv-pkg")?.textContent === name) as HTMLElement);
const filter = (re: RegExp) => fireEvent.click(within(screen.getByRole("group", { name: "Saring paket" })).getByRole("button", { name: re }));
const search = (value: string) => fireEvent.change(screen.getByRole("searchbox"), { target: { value } });
const show = async () => {
  render(<InventorySection />);
  await waitFor(() => expect(names().length).toBeGreaterThan(0));
};

describe("tab Paket", () => {
  beforeEach(() => {
    setLang("id");
    gets.length = 0;
    fail = false;
    jobDone = null;
  });
  afterEach(cleanup);

  it.each([
    ["ok", "bat sudah dihapus."],
    ["gagal", "bat tidak terhapus. Alasannya ada di Pekerjaan, di bilah atas."],
  ])("the result of removing a package (%s) is written in its card and the list is read again", async (status, text) => {
    await show();
    search("bat");
    fireEvent.click(row("bat").getByRole("button", { name: /^Hapus/ }));
    fireEvent.change(await screen.findByPlaceholderText("bat"), { target: { value: "bat" } });
    fireEvent.click(screen.getByRole("button", { name: "Hapus paket" }));
    await waitFor(() => expect(jobDone).toBeTruthy());
    act(() => jobDone!({ status }));
    expect(screen.getByText(text)).toBeTruthy();
    await waitFor(() => expect(gets.filter((u) => u === "/api/updates/inventory")).toHaveLength(2)); // the server has taken it out, nobody waits for a new check
  });

  it("opens on directly installed packages, 10 per page; libraries are under All", async () => {
    await show();
    expect(names().length).toBe(10);
    expect(screen.getByRole("button", { name: /^Dipasang langsung/ }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("status").textContent).toContain("14");
    filter(/^Pustaka/);
    expect(names()).toEqual(["openssl@4"]);
    expect(row("openssl@4").getByText(/Pustaka · ikut terpasang/)).toBeTruthy();
  });

  it("the Has update and Can be removed filters", async () => {
    await show();
    filter(/^Ada pembaruan/);
    expect(names()).toEqual(["gh", "iterm2"]);
    filter(/^Bisa dihapus/);
    expect(names()).toEqual(["bat", "iterm2"]);
    expect(row("bat").getByRole("button", { name: /^Hapus/ })).toBeTruthy();
  });

  it("a search that only matches outside the filter offers a search in all packages", async () => {
    await show();
    search("openssl");
    expect(names()).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Cari di semua paket (1)" }));
    expect(names()).toEqual(["openssl@4"]);
    search("tidakada");
    expect(screen.queryByRole("button", { name: /Cari di semua paket/ })).toBeNull();
  });

  it("a chip only for held ones; the normal state is not marked", async () => {
    await show();
    filter(/^Semua/);
    search("a");
    expect(document.querySelectorAll("tbody .chip").length).toBe(0);
    search("mysql");
    expect([...document.querySelectorAll("tbody .chip")].map((c) => c.textContent)).toEqual(["Ditahan"]);
  });

  it("links carry the package name or the app id; Mac apps are not linked to Updates", async () => {
    await show();
    filter(/^Ada pembaruan/);
    expect(row("gh").getByRole("link", { name: /Perbarui ke 2\.108\.0/ }).getAttribute("href")).toBe("#/pembaruan/gh");
    expect(row("iterm2").queryByRole("link")).toBeNull();
    expect(row("iterm2").getByText("3.7.10 tersedia")).toBeTruthy();
    fireEvent.click(row("iterm2").getByRole("button", { name: "Rincian iterm2" }));
    expect(row("iterm2").getByText("brew upgrade --cask iterm2")).toBeTruthy();
    filter(/^Ditahan/);
    expect(row("mysql@8.4").getByRole("link", { name: /Kelola di Aplikasi/ }).getAttribute("href")).toBe("#/aplikasi/mysql");
  });

  it("Rincian holds the official website and everything that uses the package, one row open at a time", async () => {
    await show();
    expect(screen.queryByRole("link", { name: /example\.org/ })).toBeNull();
    filter(/^Pustaka/);
    const b = row("openssl@4").getByRole("button", { name: "Rincian openssl@4" });
    expect(b.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(b);
    expect(b.getAttribute("aria-expanded")).toBe("true");
    const box = document.getElementById(b.getAttribute("aria-controls")!)!;
    expect(box.textContent).toContain("curl, nginx, php, wget +21 lagi");
    expect(within(box).getByRole("link", { name: /example\.org/ }).getAttribute("href")).toBe("https://example.org/x");
    filter(/^Dipasang langsung/);
    fireEvent.click(row("alat-0").getByRole("button", { name: "Rincian alat-0" }));
    fireEvent.click(row("alat-1").getByRole("button", { name: "Rincian alat-1" }));
    expect(document.querySelectorAll(".inv-more").length).toBe(1);
  });

  it("the Check again button reads Homebrew again; when that fails, the old data stays visible", async () => {
    await show();
    expect(gets).toEqual(["/api/updates/inventory"]);
    fail = true;
    const again = screen.getByRole<HTMLButtonElement>("button", { name: "Periksa lagi" });
    fireEvent.click(again);
    expect(again.disabled).toBe(false); // the focus must not be lost while processing
    expect(again.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(again);
    await screen.findByText(/gagal contoh/i);
    expect(gets).toEqual(["/api/updates/inventory", "/api/updates/inventory?fresh=1"]);
    expect(names().length).toBe(10);
  });

  it("the Bersihkan pustaka button stays visible when there is nothing to clean up", async () => {
    await show();
    const b = screen.getByRole<HTMLButtonElement>("button", { name: /Bersihkan pustaka tak terpakai/ });
    expect(b.disabled).toBe(true);
    expect(document.getElementById(b.getAttribute("aria-describedby")!)!.textContent).toBe("Saat ini tidak ada.");
  });
});
