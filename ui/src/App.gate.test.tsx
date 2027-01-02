// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";

vi.hoisted(() => {
  Object.defineProperty(window, "matchMedia", { configurable: true, value: () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} }) });
  window.scrollTo = () => {};
});
// The pages are not tested here: only the sign-in gate of App is.
vi.mock("./pages/Overview", () => ({ default: () => <p>isi ringkasan</p> }));

import App from "./App";
import { post } from "./api";
import { setLang } from "./i18n";
import { loadPublicSettings } from "./settings";

type Reply = [number, unknown] | "putus";
let routes: Record<string, Reply | (() => Reply)> = {};
let hits: string[] = [];
const ME = { user: "admin", role: "admin", csrf: "x", lang: "id", must_change: false };

beforeEach(() => {
  vi.useFakeTimers();
  hits = [];
  routes = { "/api/me": [200, ME] };
  location.hash = "#/ringkasan";
  vi.stubGlobal("fetch", async (url: string) => {
    hits.push(url);
    const r = routes[url.split("?")[0]] ?? [200, {}];
    const v = typeof r === "function" ? r() : r;
    if (v === "putus") throw new TypeError("Failed to fetch");
    const body = typeof v[1] === "string" ? v[1] : JSON.stringify(v[1]);
    return { status: v[0], ok: v[0] < 400, text: async () => body, json: async () => JSON.parse(body) };
  });
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); setLang("id"); });

const flush = (ms = 0) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const meHits = () => hits.filter((u) => u === "/api/me").length;
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const OUT: Reply = [401, { error: "unauthenticated", code: "err.common.not_signed" }];

describe("App: when the sign-in form appears", () => {
  it("the version at the bottom of the menu is not on the login page and is requested again after signing in", async () => {
    let signedIn = false;
    routes["/api/me"] = () => (signedIn ? [200, ME] : OUT);
    routes["/api/settings/public"] = () => [200, { name: "MacPanel", theme: "system", ...(signedIn && { version: "v9.8.7" }) }];
    routes["/api/auth/login"] = () => { signedIn = true; return [200, { csrf: "x", no2fa: true }]; };
    await loadPublicSettings(); // as at page load: before the login form
    render(<App />);
    await flush();
    type("Nama pengguna", "admin");
    type("Kata sandi", "contoh");
    expect(document.querySelector(".side-ver")).toBeNull();
    fireEvent.submit(document.querySelector("form")!);
    await flush();
    const link = document.querySelector<HTMLAnchorElement>(".side .side-ver")!;
    expect([link.textContent, link.getAttribute("href"), link.getAttribute("aria-label")]).toEqual(["v9.8.7", "#/pengaturan/tentang", "Tentang MacPanel v9.8.7"]);
  });

  it("401 from /api/me shows the sign-in form, without a note that the session has ended", async () => {
    routes["/api/me"] = OUT;
    render(<App />);
    await flush();
    expect(screen.getByLabelText("Nama pengguna")).toBeTruthy();
    expect(screen.queryByText(/Sesi Anda sudah berakhir/)).toBeNull();
  });

  for (const [name, bad, want] of [
    ["network down", "putus", /Server tidak terjangkau/],
    ["500 from the server", [500, { error: "galat" }], /Galat/],
    ["502 HTML from nginx", [502, "<html><body>502 Bad Gateway</body></html>"], /HTTP 502/],
  ] as [string, Reply, RegExp][]) {
    it(`${name}: no sign-in form, but a retry that recovers by itself`, async () => {
      routes["/api/me"] = bad;
      render(<App />);
      await flush();
      expect(screen.queryByLabelText("Kata sandi")).toBeNull();
      expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Panel belum menjawab");
      expect(document.body.textContent).toMatch(want);
      expect(document.body.textContent).not.toMatch(/<html>|Failed to fetch/);
      const n = meHits();
      await flush(5000); // the same error again is still retried
      await flush(5000);
      expect(meHits()).toBe(n + 2);
      routes["/api/me"] = [200, ME];
      await flush(5000);
      expect(screen.getByText("isi ringkasan")).toBeTruthy();
    });
  }

  it("the retry button (`Coba lagi`) and the network coming back both try again at once", async () => {
    routes["/api/me"] = "putus";
    render(<App />);
    await flush();
    const n = meHits();
    fireEvent.click(screen.getByRole("button", { name: "Coba lagi" }));
    await flush();
    expect(meHits()).toBe(n + 1);
    routes["/api/me"] = [200, ME];
    act(() => void dispatchEvent(new Event("online")));
    await flush();
    expect(screen.getByText("isi ringkasan")).toBeTruthy();
  });
});

describe("App: the session ends in the middle of work", () => {
  it("the sign-in form explains why", async () => {
    render(<App />);
    await flush();
    routes["/api/sites"] = OUT;
    await act(async () => { await post("/api/sites", {}).catch(() => {}); });
    expect(screen.getByText(/Sesi Anda sudah berakhir/)).toBeTruthy();
  });

  it("the session ends while the step-up verification dialog is open: the dialog closes and the sign-in form appears", async () => {
    render(<App />);
    await flush();
    routes["/api/sites"] = [403, { error: "x", code: "err.core.password_reverification_required" }];
    let ended = false;
    await act(async () => { void post("/api/sites", {}).catch(() => { ended = true; }); await vi.advanceTimersByTimeAsync(0); });
    routes["/api/auth/stepup"] = OUT;
    type("Kata sandi", "benar");
    fireEvent.click(screen.getByRole("button", { name: "Verifikasi" }));
    await flush();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByText(/Sesi Anda sudah berakhir/)).toBeTruthy();
    expect(ended).toBe(true); // the action that waits for the dialog ends with an error, it does not hang
  });

  it("signing out without an answer from the server says that the session may still be active", async () => {
    render(<App />);
    await flush();
    routes["/api/auth/logout"] = "putus";
    fireEvent.click(screen.getByRole("button", { name: /Menu profil|profil/i }));
    fireEvent.click(screen.getByRole("menuitem", { name: /Keluar/ }));
    await flush();
    expect(screen.getByText(/mungkin masih aktif/)).toBeTruthy();
  });
});

describe("Job tray", () => {
  it("a running job stays visible even when the queued ones are newer and more than fit", async () => {
    const row = (id: number, status: string) => ({ id, at: 1, started: 1, ended: 0, action: `backup_run ${id}`, status, user: "admin", code: 0, size: 0 });
    routes["/api/jobs/active"] = [200, { jobs: [row(1, "berjalan"), ...[2, 3, 4, 5, 6].map((i) => row(i, "antre"))] }];
    for (let i = 1; i <= 6; i++) routes[`/api/jobs/${i}`] = [200, { status: i === 1 ? "berjalan" : "antre", output: "" }];
    render(<App />);
    await flush();
    await flush(700);
    expect(document.querySelectorAll(".tray-item").length).toBe(4);
    expect(document.querySelector(".tray-item .chip")!.textContent).toBe("Berjalan");
  });
});

describe("Sign-in", () => {
  const toCode = async () => {
    routes["/api/me"] = OUT;
    routes["/api/auth/login"] = [200, { need_totp: true, csrf: "x" }];
    render(<App />);
    await flush();
    type("Nama pengguna", "tamu");
    type("Kata sandi", "benar");
    fireEvent.submit(document.querySelector("form")!);
    await flush();
    type("Kode 6 digit atau recovery code", "123456");
  };

  it("the password step has expired: back to the password, not stuck in the code field", async () => {
    await toCode();
    routes["/api/auth/totp"] = OUT;
    fireEvent.submit(document.querySelector("form")!);
    await flush();
    expect(screen.getByLabelText("Kata sandi")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toMatch(/Waktu untuk memasukkan kode sudah habis/);
  });

  it("the cursor is in the code field after pressing Next, also with the mouse: the pressed button is gone by then", async () => {
    routes["/api/me"] = OUT;
    routes["/api/auth/login"] = [200, { need_totp: true, csrf: "x" }];
    render(<App />);
    await flush();
    type("Nama pengguna", "tamu");
    type("Kata sandi", "benar");
    const next = screen.getByRole("button", { name: "Lanjut ke kode" });
    next.focus();
    fireEvent.click(next);
    await flush();
    expect(document.activeElement).toBe(screen.getByLabelText("Kode 6 digit atau recovery code"));
    fireEvent.click(screen.getByRole("button", { name: "Kembali" }));
    expect(document.activeElement).toBe(screen.getByLabelText("Nama pengguna"));
  });

  it("a wrong code stays in the code field", async () => {
    await toCode();
    routes["/api/auth/totp"] = [401, { error: "kode salah", code: "err.auth.wrong_code" }];
    fireEvent.submit(document.querySelector("form")!);
    await flush();
    const code = screen.getByLabelText("Kode 6 digit atau recovery code");
    expect([code.getAttribute("aria-invalid"), document.getElementById(code.getAttribute("aria-describedby")!)!.textContent]).toEqual(["true", "Kode salah."]);
  });

  it("the panel opens only after the role has been read: a failing /api/me does not open the admin view for a viewer", async () => {
    await toCode();
    routes["/api/auth/totp"] = [200, { ok: true, csrf: "y" }];
    routes["/api/me"] = [500, { error: "galat" }];
    fireEvent.submit(document.querySelector("form")!);
    await flush();
    expect(screen.queryByText("isi ringkasan")).toBeNull();
    routes["/api/me"] = [200, { ...ME, user: "tamu", role: "viewer" }];
    await flush(5000);
    expect(screen.getByText("isi ringkasan")).toBeTruthy();
    expect(screen.getByText(/Akun hanya-baca/)).toBeTruthy();
  });
});
