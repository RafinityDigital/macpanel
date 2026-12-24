// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";

vi.hoisted(() => {
  Object.defineProperty(window, "matchMedia", { configurable: true, value: () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} }) });
  window.scrollTo = () => {};
});
// Yang diuji lamanya sesi, bukan isi halaman.
vi.mock("./pages/Overview", () => ({ default: () => <h1>Ringkasan</h1> }));
vi.mock("./pages/Sites", () => ({ default: ({ sub }: { sub: string }) => <h1>situs [{sub}]</h1> }));

import App from "./App";
import { get } from "./api";
import { setLang } from "./i18n";

const MIN = 60_000;
const HOUR = 60 * MIN;

/** Server tiruan dengan aturan yang sama seperti store.GetSession: sentuhan terakhir = waktu permintaan dikurangi X-Idle. */
const srv = { limit: 30 * MIN, seen: 0, ends: 0, alive: true, hits: [] as string[], hold: null as null | Promise<void> };
const signIn = () => Object.assign(srv, { alive: true, seen: Date.now(), ends: Date.now() + 12 * HOUR });

function answer(path: string, idle: number): { status: number; body: unknown; headers?: Headers } {
  const now = Date.now();
  if (path === "/api/auth/login") {
    signIn();
    return { status: 200, body: { ok: true, no2fa: true, csrf: "baru" } };
  }
  if (path.startsWith("/api/settings/public")) return { status: 200, body: {} };
  if (!srv.alive || now >= srv.ends || now - srv.seen >= srv.limit) {
    srv.alive = false;
    return { status: 401, body: { error: "unauthenticated", code: "err.common.not_signed" } };
  }
  srv.seen = Math.max(srv.seen, now - idle * 1000);
  const headers = new Headers({ "X-Idle-Limit": String(srv.limit / 1000), "X-Session-Left": String(Math.floor((srv.ends - now) / 1000)) });
  const body = path === "/api/me" ? { user: "admin", role: "admin", csrf: "x", lang: "id", must_change: false } : path === "/api/jobs/active" ? { jobs: [] } : {};
  return { status: 200, body, headers };
}

let visible: DocumentVisibilityState = "visible";
beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-01-05T08:00:00Z"));
  localStorage.clear();
  visible = "visible";
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => visible });
  Object.assign(srv, { limit: 30 * MIN, hits: [], hold: null });
  signIn();
  location.hash = "#/ringkasan";
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    srv.hits.push(path);
    const r = answer(path, Number((init?.headers as Record<string, string>)?.["X-Idle"] ?? 0));
    if (srv.hold && path !== "/api/me" && !path.startsWith("/api/auth/")) await srv.hold;
    return { status: r.status, ok: r.status < 400, headers: r.headers ?? new Headers(), text: async () => JSON.stringify(r.body) };
  });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  document.body.className = "";
  setLang("id");
});

const pass = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const open = async (hash = "#/ringkasan") => {
  location.hash = hash;
  render(<App />);
  await pass(0);
  fireEvent.keyDown(document.body, { key: "a" });
};
const dialog = () => screen.queryByRole("dialog");
const loginForm = () => screen.queryByLabelText("Nama pengguna");
const move = () => act(() => void window.dispatchEvent(new Event("pointermove")));

describe("panel keluar sendiri setelah tidak disentuh", () => {
  it("satu menit sebelum batas, panel memberi tahu; Tetap masuk memperpanjang sesinya di server", async () => {
    await open();
    await pass(28 * MIN + 55_000);
    expect(dialog()).toBeNull();
    await pass(10_000);
    expect(dialog()!.textContent).toMatch(/keluar dalam 5\d detik/);
    expect(document.activeElement!.textContent).toBe("Tetap masuk");
    fireEvent.click(screen.getByRole("button", { name: "Tetap masuk" }));
    await pass(0);
    expect(dialog()).toBeNull();
    await pass(20 * MIN); // tanpa perpanjangan, sesi berakhir pada menit ke-30
    expect(loginForm()).toBeNull();
    expect(srv.alive).toBe(true);
  });

  it("didiamkan: keluar, formulir masuk menyebut sebabnya, lalu halaman yang tadi dibuka tampil lagi", async () => {
    await open("#/website/toko");
    expect(screen.getByRole("heading", { name: "situs [toko]" })).toBeTruthy();
    await pass(30 * MIN + 5000);
    expect(dialog()).toBeNull();
    expect(screen.getByText(/tidak disentuh selama 30 menit/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Nama pengguna"), { target: { value: "admin" } });
    fireEvent.change(screen.getByLabelText("Kata sandi"), { target: { value: "benar" } });
    fireEvent.submit(document.querySelector("form")!);
    await pass(0);
    expect(location.hash).toBe("#/website/toko");
    expect(screen.getByRole("heading", { name: "situs [toko]" })).toBeTruthy();
  });

  it("tetikus yang bergerak menuju tombol tidak menutup peringatannya dan tidak memperpanjang diam-diam", async () => {
    await open();
    await pass(29 * MIN + 10_000);
    move();
    await pass(6000);
    expect(dialog()).not.toBeNull();
    move();
    await pass(50_000);
    expect(loginForm()).not.toBeNull();
  });

  it("dipakai di tab lain: tidak ada peringatan, dan peringatan yang sudah tampil hilang", async () => {
    await open();
    await pass(29 * MIN + 10_000);
    expect(dialog()).not.toBeNull();
    localStorage.setItem("panel-touched", String(Date.now())); // tab lain diketik
    await pass(1000);
    expect(dialog()).toBeNull();
    for (let i = 0; i < 6; i++) {
      await pass(20 * MIN);
      localStorage.setItem("panel-touched", String(Date.now()));
      await pass(1000);
      expect(dialog()).toBeNull();
    }
    expect(srv.alive).toBe(true);
  });

  it("batas yang diubah admin berlaku tanpa memuat ulang halaman", async () => {
    await open();
    await pass(MIN);
    srv.limit = 15 * MIN;
    await pass(13 * MIN + 10_000);
    expect(dialog()).not.toBeNull();
    await pass(MIN);
    expect(screen.getByText(/tidak disentuh selama 15 menit/)).toBeTruthy();
  });

  it("tab yang tersembunyi tidak menunggu dibuka: ia menanyai server saat batasnya lewat", async () => {
    await open();
    visible = "hidden";
    await pass(6000);
    const n = srv.hits.length;
    await pass(20 * MIN);
    expect(srv.hits.length).toBe(n); // tidak ada penyegaran selama tersembunyi
    await pass(10 * MIN);
    expect(loginForm()).not.toBeNull();
  });

  it("batas mutlak 12 jam: diberi tahu, tetapi tidak ditawari sesuatu yang tidak bisa diperpanjang", async () => {
    srv.limit = 12 * HOUR;
    await open();
    vi.setSystemTime(Date.now() + 11 * HOUR + 58 * MIN); // melompat, bukan menjalankan 43.000 detak
    await pass(MIN + 5000);
    expect(dialog()!.textContent).toMatch(/12 jam/);
    expect(screen.queryByRole("button", { name: "Tetap masuk" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Nanti" }));
    await pass(5000);
    expect(dialog()).toBeNull(); // masih ada waktu untuk menyimpan isian
    await pass(MIN);
    expect(loginForm()).not.toBeNull();
  });

  it("server lama tanpa header batas: tidak ada peringatan palsu", async () => {
    vi.stubGlobal("fetch", async (url: string) => ({ status: 200, ok: true, text: async () => JSON.stringify(url === "/api/me" ? { user: "admin", role: "admin", csrf: "x", lang: "id" } : {}) }));
    await open();
    await pass(2 * HOUR);
    expect(dialog()).toBeNull();
    expect(loginForm()).toBeNull();
  });
});

describe("masuk lagi", () => {
  it("di satu tab: tab lain yang menunggu di formulir masuk ikut masuk ke halamannya sendiri", async () => {
    await open("#/website/toko");
    await pass(30 * MIN + 5000);
    expect(loginForm()).not.toBeNull();
    signIn(); // masuk lewat tab lain: cookie yang sama
    act(() => void window.dispatchEvent(new StorageEvent("storage", { key: "panel-signed", newValue: "1" })));
    await pass(0);
    expect(screen.getByRole("heading", { name: "situs [toko]" })).toBeTruthy();
  });

  it("jawaban 401 untuk permintaan dari sebelum masuk tidak mengeluarkan sesi yang baru", async () => {
    await open();
    await pass(30 * MIN + 5000);
    expect(loginForm()).not.toBeNull();
    let release = () => {};
    srv.hold = new Promise((r) => { release = r; });
    const old = get("/api/jobs/active").catch(() => {}); // pemantau pekerjaan yang masih berputar, dikirim dengan cookie lama
    fireEvent.change(screen.getByLabelText("Nama pengguna"), { target: { value: "admin" } });
    fireEvent.change(screen.getByLabelText("Kata sandi"), { target: { value: "benar" } });
    fireEvent.submit(document.querySelector("form")!);
    await pass(0);
    expect(screen.getByRole("heading", { name: "Ringkasan" })).toBeTruthy();
    release();
    srv.hold = null;
    await act(async () => { await old; });
    expect(loginForm()).toBeNull();
    expect(screen.getByRole("heading", { name: "Ringkasan" })).toBeTruthy();
  });
});
