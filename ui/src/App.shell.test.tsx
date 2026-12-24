// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";

vi.hoisted(() => {
  Object.defineProperty(window, "matchMedia", { configurable: true, value: () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} }) });
  window.scrollTo = () => {};
});
// Yang diuji kerangkanya, bukan isi halaman.
vi.mock("./pages/Overview", () => ({ default: () => <h1>Ringkasan</h1> }));
vi.mock("./pages/Sites", () => ({ default: ({ sub }: { sub: string }) => <h1>situs [{sub}]</h1> }));

import App from "./App";
import { setLang } from "./i18n";
import { setPublicSettings } from "./settings";

let routes: Record<string, unknown> = {};
beforeEach(() => {
  setLang("id");
  setPublicSettings({ name: "MacPanel" });
  routes = { "/api/me": { user: "admin", role: "admin", csrf: "x", lang: "id", must_change: false } };
  vi.stubGlobal("fetch", async (url: string) => ({ status: 200, ok: true, text: async () => JSON.stringify(routes[url.split("?")[0]] ?? {}) }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); document.body.className = ""; });

const open = async (hash: string) => {
  location.hash = hash;
  render(<App />);
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
};
const goto = (hash: string) => act(async () => { location.hash = hash; dispatchEvent(new HashChangeEvent("hashchange")); });
const menu = () => document.querySelector(".menu-btn") as HTMLElement;
const close = () => document.querySelector(".sheet-close") as HTMLElement;
const isOpen = () => !!document.querySelector(".sheet-open");

describe("Laci menu di ponsel", () => {
  it("terbuka: fokus masuk ke laci dan isi di belakangnya tidak bisa dijangkau; Esc menutup dan mengembalikan fokus", async () => {
    await open("#/ringkasan");
    menu().focus();
    fireEvent.click(menu());
    expect(isOpen()).toBe(true);
    expect(document.activeElement).toBe(close());
    expect(document.querySelector(".col")!.hasAttribute("inert")).toBe(true);
    expect(document.body.classList.contains("modal-open")).toBe(true);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(isOpen()).toBe(false);
    expect(document.querySelector(".col")!.hasAttribute("inert")).toBe(false);
    expect(document.body.classList.contains("modal-open")).toBe(false);
    expect(document.activeElement).toBe(menu());
  });
  it("memilih halaman yang sedang terbuka tetap menutup laci (alamatnya tidak berubah, jadi tidak ada hashchange)", async () => {
    await open("#/ringkasan");
    fireEvent.click(menu());
    fireEvent.click(screen.getByRole("link", { name: "Ringkasan" }));
    expect(isOpen()).toBe(false);
    await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); // jsdom berpindah alamat sesudah klik selesai
  });
});

describe("Alamat", () => {
  it("alamat dengan % rusak dibuka apa adanya, tidak menjatuhkan panel", async () => {
    await open("#/website/%E0%A4%A");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("situs [%E0%A4%A]");
    expect(document.querySelector(".side")).toBeTruthy();
  });
  it("halaman tak dikenal mengatakannya dan memberi jalan kembali, bukan diam-diam menampilkan Ringkasan", async () => {
    await open("#/tidak-ada");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Halaman tidak ditemukan");
    expect(document.querySelector(".main")!.textContent).toContain("#/tidak-ada");
    expect(screen.getByRole("link", { name: "Buka Ringkasan" }).getAttribute("href")).toBe("#/ringkasan");
    expect(document.querySelector(".side [aria-current]")).toBeNull();
  });
  it("judul dokumen mengikuti halaman", async () => {
    await open("");
    expect(document.title).toBe("Ringkasan · MacPanel");
    await goto("#/website");
    expect(document.title).toBe("Website · MacPanel");
    act(() => setPublicSettings({ name: "Rumah" }));
    expect(document.title).toBe("Website · Rumah");
  });
});

it("atribut lang mengikuti bahasa tersimpan sejak layar pertama", async () => {
  localStorage.setItem("panel-lang", "en");
  document.documentElement.lang = "id"; // bawaan index.html
  routes["/api/me"] = undefined;
  vi.stubGlobal("fetch", async () => ({ status: 401, ok: false, text: async () => JSON.stringify({ error: "x", code: "err.common.not_signed" }) }));
  await open("#/ringkasan");
  expect(document.querySelector(".login")).toBeTruthy();
  expect(document.documentElement.lang).toBe("en");
});

describe("Sidebar ciut", () => {
  it("nama aksesibel tombolnya memuat teks yang terlihat", async () => {
    await open("#/ringkasan");
    const btn = () => document.querySelector(".side-collapse") as HTMLElement;
    for (let i = 0; i < 2; i++) {
      expect(btn().getAttribute("aria-label")).toContain(btn().textContent!.trim());
      fireEvent.click(btn());
    }
  });
});

describe("Baki pekerjaan", () => {
  it("pekerjaan gagal: pesannya tampil sekali, dan yang diumumkan hanya status (bukan jam yang berdetak)", async () => {
    vi.useFakeTimers();
    const row = (status: string) => ({ id: 7, at: 1, started: 1, ended: 0, action: "db dump toko", status, user: "admin", code: 1, size: 0 });
    routes["/api/jobs/active"] = { jobs: [row("berjalan")] };
    routes["/api/jobs/7"] = { ...row("gagal"), output: "Galat: mysqldump berhenti\nGAGAL: dump database toko\nSARAN: periksa kata sandi database\n" };
    location.hash = "#/ringkasan";
    render(<App />);
    for (const ms of [0, 0, 700]) await act(async () => { await vi.advanceTimersByTimeAsync(ms); });
    vi.useRealTimers();
    const tray = document.querySelector(".tray")!;
    expect(tray.textContent!.match(/dump database toko/gi)!.length).toBe(1);
    expect(tray.hasAttribute("aria-live")).toBe(false);
    expect([...document.querySelectorAll('[role="status"]')].some((e) => /Gagal/.test(e.textContent!))).toBe(true);
  });
});
