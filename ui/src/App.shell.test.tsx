// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";

vi.hoisted(() => {
  Object.defineProperty(window, "matchMedia", { configurable: true, value: () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} }) });
  window.scrollTo = () => {};
});
// This tests the shell, not the contents of the pages.
vi.mock("./pages/Overview", () => ({ default: () => <><h1>Ringkasan</h1><button>Jalankan backup</button><button data-read>Salin</button></> }));
vi.mock("./pages/Sites", () => ({
  default: ({ sub, tab }: { sub: string; tab?: string }) => {
    if (tab === "rusak") throw new Error("tab ini gagal digambar");
    return <h1>situs [{sub}]</h1>;
  },
}));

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

describe("Menu drawer on a phone", () => {
  it("open: the focus moves into the drawer and the content behind it cannot be reached; Esc closes it and returns the focus", async () => {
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
  it("choosing the page that is already open still closes the drawer (the address does not change, so there is no hashchange)", async () => {
    await open("#/ringkasan");
    fireEvent.click(menu());
    fireEvent.click(screen.getByRole("link", { name: "Ringkasan" }));
    expect(isOpen()).toBe(false);
    await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); // jsdom changes the address after the click is done
  });
});

describe("Address", () => {
  it("an address with a broken % reaches the page as it is and does not crash the panel", async () => {
    await open("#/website/%E0%A4%A");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("situs [%E0%A4%A]");
    expect(document.querySelector(".side")).toBeTruthy();
  });
  it("an unknown page says so and offers a way back, instead of silently showing the Overview (`Ringkasan`)", async () => {
    await open("#/tidak-ada");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Halaman tidak ditemukan");
    expect(document.querySelector(".main")!.textContent).toContain("#/tidak-ada");
    expect(screen.getByRole("link", { name: "Buka Ringkasan" }).getAttribute("href")).toBe("#/ringkasan");
    expect(document.querySelector(".side [aria-current]")).toBeNull();
  });
  it("a tab that failed to draw does not keep the other tabs of the same site closed", async () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    await open("#/website/toko/rusak");
    expect(document.querySelector(".main [role=alert]")!.textContent).toContain("tab ini gagal digambar");
    await goto("#/website/toko/log");
    expect(document.querySelector(".main [role=alert]")).toBeNull();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("situs [toko]");
    log.mockRestore();
  });
  it("the document title follows the page", async () => {
    await open("");
    expect(document.title).toBe("Ringkasan · MacPanel");
    await goto("#/website");
    expect(document.title).toBe("Website · MacPanel");
    act(() => setPublicSettings({ name: "Rumah" }));
    expect(document.title).toBe("Website · Rumah");
  });
});

it("the lang attribute follows the stored language from the first screen on", async () => {
  localStorage.setItem("panel-lang", "en");
  document.documentElement.lang = "id"; // the default in index.html
  routes["/api/me"] = undefined;
  vi.stubGlobal("fetch", async () => ({ status: 401, ok: false, text: async () => JSON.stringify({ error: "x", code: "err.common.not_signed" }) }));
  await open("#/ringkasan");
  expect(document.querySelector(".login")).toBeTruthy();
  expect(document.documentElement.lang).toBe("en");
});

describe("Groups of the menu", () => {
  const groups = () => [...document.querySelectorAll(".side-group")].map((g) => [g.querySelector(".side-label")!.textContent, ...[...g.querySelectorAll("li a")].map((a) => a.getAttribute("href")!.slice(2))].join(" "));
  it("what decides who gets in is one group, and the upkeep of the Mac another", async () => {
    await open("#/ringkasan");
    expect(groups().slice(2)).toEqual(["Akses dan keamanan keamanan waf pengguna aktivitas", "Sistem sistem backup pembaruan pengaturan dokumen"]);
  });
  it("a read-only account keeps the group without the accounts", async () => {
    routes["/api/me"] = { user: "dewi", role: "viewer", csrf: "x", lang: "id", must_change: false };
    await open("#/ringkasan");
    expect(groups()[2]).toBe("Akses dan keamanan keamanan waf aktivitas");
  });
});

describe("Sidebar ciut", () => {
  const tip = () => document.querySelector(".side-tip")?.textContent ?? null;
  const link = (name: string) => screen.getByRole("link", { name });
  afterEach(() => localStorage.removeItem("panel-collapsed"));
  it("shows icons only, and the name of the one that is pointed at; the name stays in the link for a screen reader", async () => {
    localStorage.setItem("panel-collapsed", "1");
    await open("#/ringkasan");
    expect(tip()).toBeNull();
    fireEvent.mouseOver(link("Worker dan cron").querySelector("svg")!);
    expect(tip()).toBe("Worker dan cron");
    expect(document.querySelector(".side-tip")!.getAttribute("aria-hidden")).toBe("true"); // not read twice
    expect(document.querySelector(".side")!.contains(document.querySelector(".side-tip"))).toBe(false); // the list would cut it off
    fireEvent.keyDown(link("Worker dan cron"), { key: "Escape" });
    expect(tip()).toBeNull();
    fireEvent.mouseOver(link("WAF"));
    fireEvent.scroll(document.querySelector(".side-scroll")!); // the icon has moved away from below the name
    expect(tip()).toBeNull();
    fireEvent.mouseOver(document.querySelector(".side-collapse")!);
    expect(tip()).toBe("Perlebar menu");
    fireEvent.click(document.querySelector(".side-collapse")!);
    fireEvent.mouseOver(link("WAF"));
    expect(tip()).toBeNull(); // the wide menu shows the names itself
  });
  it("the page that is open is brought into view in the menu", async () => {
    const box = vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      const [top, bottom] = this.matches(".side-scroll") ? [60, 500] : this.matches("[aria-current]") ? [700, 736] : [0, 0];
      return { top, bottom, height: bottom - top } as DOMRect;
    });
    await open("#/dokumen");
    expect(document.querySelector(".side-scroll")!.scrollTop).toBe(736 - 500 + 8);
    box.mockRestore();
  });
  it("the name of the panel and the button to collapse stay in view: they are not in the part that scrolls", async () => {
    await open("#/ringkasan");
    const scroll = document.querySelector(".side-scroll")!;
    expect(scroll.querySelectorAll("li a").length).toBe(document.querySelectorAll(".side li a").length);
    expect(scroll.querySelector(".brand, .side-collapse, .side-ver")).toBeNull();
  });
  it("the accessible name of the button contains the visible text", async () => {
    await open("#/ringkasan");
    const btn = () => document.querySelector(".side-collapse") as HTMLElement;
    for (let i = 0; i < 2; i++) {
      expect(btn().getAttribute("aria-label")).toContain(btn().textContent!.trim());
      fireEvent.click(btn());
    }
  });
});

describe("Job tray", () => {
  it("a failed job: its message is shown once, and only the status is announced (not the ticking clock)", async () => {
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

describe("Read-only account", () => {
  const locked = () => [...document.querySelectorAll<HTMLButtonElement>("button:disabled")].map((b) => b.textContent);
  it("a button of a page is locked with a reason, the shell itself keeps working", async () => {
    routes["/api/me"] = { user: "tamu", role: "viewer", csrf: "x", lang: "id" };
    await open("#/ringkasan");
    expect(locked()).toEqual(["Jalankan backup"]);
    const b = screen.getByRole("button", { name: "Jalankan backup" });
    expect(b.title).toBe("Akun hanya-baca: minta admin untuk mengubah ini");
    expect(document.getElementById(b.getAttribute("aria-describedby")!)!.textContent).toContain("Tombol yang mengubah server tidak bisa ditekan");
  });
  it("an admin and an operator are not touched", async () => {
    await open("#/ringkasan");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Jalankan backup" }).disabled).toBe(false);
    expect(document.querySelector("[data-locked]")).toBeNull();
    cleanup();
    routes["/api/me"] = { user: "op", role: "operator", csrf: "x", lang: "id" };
    await open("#/dokumen");
    expect(document.querySelector("[data-locked]")).toBeNull();
  });
});
