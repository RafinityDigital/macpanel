// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";

let urls: string[];
let reply: (kind: string) => unknown;
vi.mock("../../api", () => ({
  get: async (u: string) => { urls.push(u); return reply(/kind=(\w+)/.exec(u)![1]); },
  errText: (e: unknown) => (e as Error).message,
}));

import { Logs } from "./Logs";

const FULL = [{ id: "access" }, { id: "error" }, { id: "app" }, { id: "php", php: "8.4" }];
const kindBox = () => screen.getByLabelText("Jenis log") as HTMLSelectElement;
const options = () => [...kindBox().options].map((o) => o.textContent);
const pick = (v: string) => fireEvent.change(kindBox(), { target: { value: v } });

beforeEach(() => { setLang("id"); urls = []; reply = (kind) => ({ kind, lines: [`BARIS-${kind}`], kinds: FULL }); });
afterEach(cleanup);

describe("Log tab on the site page", () => {
  it("offers the kinds the server lists: what this site does not have is absent", async () => {
    reply = () => ({ lines: [], kinds: FULL.slice(0, 2) });
    render(<Logs name="toko" />);
    await waitFor(() => expect(urls).toEqual(["/api/sites/toko/logs?kind=access&n=100"]));
    expect(options()).toEqual(["Akses nginx", "Error nginx"]);
    cleanup();
    reply = () => ({ lines: [], kinds: FULL });
    render(<Logs name="toko" />);
    await waitFor(() => expect(options()).toEqual(["Akses nginx", "Error nginx", "Aplikasi", "PHP 8.4"]));
  });

  it("app log: names its file; switching kinds clears the filter instead of silently filtering another log", async () => {
    reply = (kind) => ({ lines: [`BARIS-${kind}`], kinds: FULL, file: kind === "app" ? "storage/logs/laravel-2026-12-25.log" : "" });
    render(<Logs name="toko" />);
    await screen.findByText("BARIS-access");
    fireEvent.change(screen.getByLabelText("Saring"), { target: { value: "access" } });
    pick("app");
    expect((await screen.findByRole("log", { name: "Aplikasi" })).textContent).toBe("BARIS-app");
    expect((screen.getByLabelText("Saring") as HTMLInputElement).value).toBe("");
    expect(screen.getByText("storage/logs/laravel-2026-12-25.log")).toBeTruthy();
    pick("php");
    await screen.findByText("BARIS-php");
    expect(screen.queryByText("storage/logs/laravel-2026-12-25.log")).toBeNull();
    expect(screen.getByText(/dipakai bersama semua situs/)).toBeTruthy();
  });

  it("present but empty is explained per kind; a symlink out of the project says why", async () => {
    reply = () => ({ lines: [], kinds: FULL });
    render(<Logs name="toko" />);
    expect(await screen.findByText("Belum ada kunjungan di log ini")).toBeTruthy();
    expect(screen.getByText(/^Setiap kunjungan ke situs ini/)).toBeTruthy();
    pick("error");
    expect(await screen.findByText("Tidak ada error nginx untuk situs ini")).toBeTruthy();
    expect(screen.getByText(/jenis log Aplikasi atau PHP/)).toBeTruthy();
    pick("app");
    expect(await screen.findByText("Log aplikasi masih kosong")).toBeTruthy();
    pick("php");
    expect(await screen.findByText("Tidak ada error PHP untuk situs ini")).toBeTruthy();
    cleanup();
    reply = () => ({ lines: [], kinds: [{ id: "access" }, { id: "error" }, { id: "app", outside: true }] });
    render(<Logs name="toko" />);
    await waitFor(() => expect(options()).toContain("Aplikasi"));
    pick("app");
    expect(await screen.findByText("Log aplikasi ada di luar folder proyek")).toBeTruthy();
  });

  it("the panel does not promise visits to itself", async () => {
    reply = () => ({ lines: [], kinds: [{ id: "access" }, { id: "error" }] });
    render(<Logs name="panel" />);
    expect(await screen.findByText(/ada di Aktivitas/)).toBeTruthy();
    expect(screen.queryByText(/^Setiap kunjungan ke situs ini/)).toBeNull();
  });

  it("a late answer does not overwrite the kind that is open now", async () => {
    let late!: (v: unknown) => void;
    reply = (kind) => (kind === "access" ? new Promise((r) => { late = r; }) : { lines: ["BARIS-error"], kinds: FULL });
    render(<Logs name="toko" />);
    pick("error");
    await screen.findByText("BARIS-error");
    late({ lines: ["BARIS-access"], kinds: FULL });
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.getByRole("log").textContent).toBe("BARIS-error");
  });
});
