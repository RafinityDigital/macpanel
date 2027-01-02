// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang, t } from "../i18n";

const posts: { u: string; b: unknown }[] = [];
let php: { version: string; installed: boolean; full?: string; fpm: boolean }[];
let def: { default: string; installed: string[]; shims_ready: boolean; shell_ready: boolean; brew_linked: string; sites: { site: string; version: string | null }[] };
let runtimes: { tool: string; version: string; default: boolean; pruned: boolean }[];
vi.mock("../api", () => ({
  get: async (u: string) => (u === "/api/php" ? { php } : u === "/api/php/default" ? def : u === "/api/runtime" ? { runtimes } : { installed: true, version: "2.9", php: "", outdated: false, latest: "" }),
  post: async (u: string, b: unknown) => { posts.push({ u, b }); return { job: 1 }; },
  errText: (e: unknown) => String(e),
  fmtTime: String,
}));
vi.mock("../jobs", () => ({ trackJob: () => {}, useTrackedJobs: () => [], isActive: () => false }));

import Runtimes from "./Runtimes";

beforeEach(() => {
  setLang("id");
  posts.length = 0;
  php = [{ version: "8.4", installed: true, full: "8.4.29", fpm: true }, { version: "8.2", installed: true, full: "8.2.31", fpm: false }];
  def = { default: "8.4", installed: ["8.4", "8.2"], shims_ready: true, shell_ready: true, brew_linked: "8.4", sites: [{ site: "toko", version: "8.4" }, { site: "dasbor", version: "8.4" }, { site: "statis", version: null }] };
  runtimes = [];
});
afterEach(() => { cleanup(); setLang("id"); });

describe("Runtimes page", () => {
  it("removing a PHP that is still in use: its sites are named first, not after the name and the password have been typed again", async () => {
    render(<Runtimes />);
    await screen.findByText("8.4.29");
    await screen.findByText(/Situs PHP 8\.4 \(2\)/);
    fireEvent.click(screen.getByRole("button", { name: /^Hapus ?PHP 8\.4$/ }));
    const d = screen.getByRole("dialog");
    expect(d.textContent).toContain("masih dipakai: toko, dasbor");
    expect(within(d).queryByRole("textbox")).toBeNull();
    expect(within(d).getByRole("link", { name: "Buka Website" }).getAttribute("href")).toBe("#/website");
    fireEvent.click(within(d).getAllByRole("button", { name: "Tutup" }).at(-1)!);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(posts).toHaveLength(0);
  });

  it("removing a PHP that no site uses: confirmed with its version, and the condition is the same as the server rule", async () => {
    render(<Runtimes />);
    await screen.findByText("8.2.31");
    fireEvent.click(screen.getByRole("button", { name: /^Hapus ?PHP 8\.2$/ }));
    const d = screen.getByRole("dialog");
    expect(d.textContent).toContain("situs, worker, atau cron yang memakainya, penghapusan ditolak");
    expect(d.textContent).not.toContain("berhenti bekerja");
    fireEvent.change(within(d).getByRole("textbox"), { target: { value: "8.2" } });
    fireEvent.click(within(d).getByRole("button", { name: "Hapus PHP" }));
    await waitFor(() => expect(posts).toEqual([{ u: "/api/php/8.2/remove", b: { confirm: "8.2" } }]));
  });

  it("FPM off: the consequence is named and it can be started from its row", async () => {
    render(<Runtimes />);
    expect(await screen.findByText("Situs PHP 8.2 tidak bisa dibuka sampai FPM menyala")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^Nyalakan FPM ?8\.2$/ }));
    await waitFor(() => expect(posts).toEqual([{ u: "/api/services/php-8.2/start", b: {} }]));
    expect(await screen.findByText("FPM PHP 8.2 dinyalakan.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Nyalakan FPM ?8\.4$/ })).toBeNull();
  });

  it("no PHP yet: the default card explains the steps instead of an empty selection and a terminal command", async () => {
    php = [{ version: "8.4", installed: false, fpm: false }];
    def = { default: "", installed: [], shims_ready: false, shell_ready: false, brew_linked: "", sites: [] };
    render(<Runtimes />);
    expect(await screen.findByText("Belum ada PHP yang terpasang")).toBeTruthy();
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(document.body.textContent).not.toContain("macpanel php shims");
  });

  it("default PHP: a disabled button names the reason, and choosing another version really sends it", async () => {
    render(<Runtimes />);
    const save = (await screen.findByRole("button", { name: "Jadikan default CLI" })) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    expect(document.getElementById(save.getAttribute("aria-describedby")!)!.textContent).toContain("PHP 8.4 sudah menjadi default");
    fireEvent.change(screen.getByLabelText(t("phpv.pick")), { target: { value: "8.2" } });
    expect(save.disabled).toBe(false);
    expect(document.getElementById(save.getAttribute("aria-describedby")!)!.textContent).not.toContain("sudah menjadi default");
    fireEvent.click(save);
    await waitFor(() => expect(posts).toEqual([{ u: "/api/php/default", b: { version: "8.2" } }]));
  });

  it("every Install version button names its runtime: four of them used to sound the same to a screen reader", async () => {
    render(<Runtimes />);
    const names = (await screen.findAllByRole("button", { name: /^Pasang versi/ })).map((b) => b.textContent!.trim());
    expect(names.length).toBeGreaterThan(1);
    expect(new Set(names).size).toBe(names.length);
  });

  it("a mise version that will be cleaned up on its own: the reason and how to keep it", async () => {
    runtimes = [{ tool: "node", version: "22.21.1", default: false, pruned: true }, { tool: "node", version: "24.12.0", default: true, pruned: false }];
    render(<Runtimes />);
    const li = (await screen.findByText("22.21.1", { selector: "li > div > .mono" })).closest("li") as HTMLElement;
    expect(li.textContent).toMatch(/Tidak dipakai konfigurasi mana pun.*Jadikan default untuk menyimpannya/);
    fireEvent.click(within(li).getByRole("button", { name: /Jadikan default/ }));
    await waitFor(() => expect(posts.map((p) => p.u)).toEqual(["/api/runtime/node/22.21.1/use"]));
  });
});
