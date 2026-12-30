// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../i18n";
import { refreshAll } from "../refresh";

vi.hoisted(() => {
  globalThis.matchMedia ??= ((q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} })) as never;
});

const thr = { cpu_warn: 85 } as Record<string, number>;
const posts: { u: string; b: unknown }[] = [];
let tokens: object[] = [];
const replies: Record<string, () => unknown> = {
  "/api/settings": () => ({ name: "MacPanel", theme: "system", can_edit: true }),
  "/api/me/tokens": () => ({ tokens, max: 2 }),
  "/api/notify": () => ({ enabled: true, server: "https://ntfy.sh", default_server: "https://ntfy.sh", topic_set: true, min: "bad", last: { at: 0, ok: true } }),
  "/api/hw/thresholds": () => ({ thresholds: { ...thr }, defaults: { ...thr }, can_edit: true }),
};
vi.mock("../api", () => ({
  get: async (u: string) => {
    const f = replies[u];
    if (!f) throw new Error("tidak ada");
    return f();
  },
  post: async (u: string, b: Record<string, unknown>) => {
    posts.push({ u, b });
    if (u === "/api/me/tokens") return { token: "mp_baru", scope: b.scope };
    if (u === "/api/me/2fa/setup") return replies[u]();
    return u === "/api/settings" ? { name: "MacPanel", theme: b.theme ?? "system" } : {};
  },
  getRole: () => "admin",
  setRole: () => {},
  setCsrf: () => {},
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => `t${n}`,
}));

import Settings, { TwoFactor } from "./Settings";
import { THR_FIELDS } from "../features/hardware/thresholds";

const show = async () => {
  render(<Settings />);
  await screen.findByPlaceholderText("MacPanel");
};
const showNotify = async () => {
  render(<Settings sub="notifikasi" />);
  await waitFor(() => expect(document.querySelectorAll("input[inputmode=decimal]").length).toBe(THR_FIELDS.length));
  await waitFor(() => expect(document.querySelector("input.mono[aria-describedby]")).toBeTruthy());
};
const showTokens = async () => {
  render(<Settings sub="token" />);
  await screen.findByText("Sambungkan agen AI");
};
const newToken = async () => {
  await showTokens();
  fireEvent.click(screen.getByRole("button", { name: "Buat token" }));
  return within(screen.getByRole("dialog"));
};
const thrInput = () => document.querySelector("input[inputmode=decimal]") as HTMLInputElement;

describe("Settings: unsaved input is not lost", () => {
  beforeEach(() => {
    setLang("id");
    posts.length = 0;
    tokens = [];
    for (const f of THR_FIELDS) thr[f.key] = 80.5;
  });
  afterEach(() => { cleanup(); setLang("id"); });

  it("every address of Settings opens the tab with its card, also the older ones that links elsewhere still use", async () => {
    const seen: string[] = [];
    const was = Element.prototype.scrollIntoView;
    Element.prototype.scrollIntoView = function () { if (this.id) seen.push(this.id); };
    try {
      for (const [sub, tab, card, scrolls] of [
        ["", "Umum", "Panel", false], ["ngawur", "Umum", "Tampilan", false], ["umum", "Umum", "Kesehatan pemasangan", false],
        ["domain", "Domain", "Domain lokal", false], ["domain-publik", "Domain", "Domain publik", true],
        ["notifikasi", "Notifikasi", "Notifikasi ponsel", false], ["token", "Token API", "Token API (agen AI dan otomasi)", false],
        ["tentang", "Tentang", "Tentang MacPanel", false], ["uninstall", "Tentang", "Hapus MacPanel (uninstall)", true],
      ] as const) {
        seen.length = 0;
        render(<Settings sub={sub} />);
        expect(screen.getByRole("tab", { selected: true }).textContent, sub).toBe(tab);
        await waitFor(() => expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent!.trim()), sub).toContain(card));
        expect(seen.includes(sub), sub).toBe(scrolls); // a card further down is scrolled to, the first card of a tab must not push the tabs off the screen
        cleanup();
      }
    } finally {
      Element.prototype.scrollIntoView = was;
    }
  });

  it("changing the default theme does not discard the panel name being typed", async () => {
    await show();
    const name = screen.getByPlaceholderText("MacPanel") as HTMLInputElement;
    fireEvent.change(name, { target: { value: "Panel Rumah" } });
    fireEvent.change(document.querySelector("select")!, { target: { value: "dark" } });
    await waitFor(() => expect(posts).toEqual([{ u: "/api/settings", b: { theme: "dark" } }]));
    await waitFor(() => expect((document.querySelector("select") as HTMLSelectElement).disabled).toBe(false));
    expect(name.value).toBe("Panel Rumah");
  });

  it("turning off notifications does not discard the server being typed", async () => {
    await showNotify();
    const srv = document.querySelector("input[value='https://ntfy.sh']") as HTMLInputElement;
    fireEvent.change(srv, { target: { value: "https://ntfy.contoh.id" } });
    fireEvent.click(screen.getByRole("button", { name: /^(Matikan|Nonaktifkan)/ }));
    await waitFor(() => expect(posts).toEqual([{ u: "/api/notify", b: { enabled: false } }]));
    await waitFor(() => expect((screen.getByRole("button", { name: /^(Matikan|Nonaktifkan)/ }) as HTMLButtonElement).disabled).toBe(false));
    expect(srv.value).toBe("https://ntfy.contoh.id");
  });

  it("Reload does not overwrite a threshold that is being changed", async () => {
    await showNotify();
    expect(thrInput().value).toBe("80,5");
    fireEvent.change(thrInput(), { target: { value: "91" } });
    await refreshAll();
    await new Promise((r) => setTimeout(r, 20));
    expect(thrInput().value).toBe("91");
  });

  it("thresholds use the decimal mark of the language in use", async () => {
    setLang("en");
    await showNotify();
    expect(thrInput().value).toBe("80.5");
  });

  it("the API token card explains how to connect an AI agent", async () => {
    await showTokens();
    expect(screen.getByText("Sambungkan agen AI")).toBeTruthy();
  });

  it("token limit reached: the button is disabled and the reason is shown", async () => {
    const tk = (id: number) => ({ id, name: `t${id}`, prefix: "mp_x", scope: "read", created: 1, expires: 2, last_used: 0, last_ip: "" });
    tokens = [tk(1), tk(2)];
    await showTokens();
    await screen.findByText(/Batas 2 token/);
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Buat token" }).disabled).toBe(true);
  });

  it("revoking a token reports the result, and the focus moves there because the row is gone", async () => {
    tokens = [{ id: 7, name: "agen-ci", prefix: "mp_x", scope: "read", created: 1, expires: 2, last_used: 0, last_ip: "" }];
    await showTokens();
    const btn = await waitFor(() => { const b = document.querySelector<HTMLButtonElement>("tbody button"); expect(b?.textContent).toBe("Cabut agen-ci"); return b!; });
    expect([...btn.closest("tr")!.children].map((c) => c.textContent).slice(0, 4)).toEqual(["agen-cimp_x…", "Hanya-baca", "Belum pernah", "t2"]);
    fireEvent.click(btn);
    const box = document.querySelector("[role=dialog]")!;
    fireEvent.change(box.querySelector("input")!, { target: { value: "agen-ci" } });
    tokens = [];
    fireEvent.click([...box.querySelectorAll("button")].at(-1)!);
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Token agen-ci dicabut."));
    expect(posts).toEqual([{ u: "/api/me/tokens/revoke", b: { id: 7 } }]);
  });

  describe("a newly created token is shown only once", () => {
    const make = async () => {
      const box = await newToken();
      fireEvent.change(box.getByPlaceholderText("mis. agen-ci"), { target: { value: "uji" } });
      fireEvent.click(box.getByRole("button", { name: "Buat token" }));
      await screen.findByText("mp_baru");
      expect(screen.getAllByRole("dialog")).toHaveLength(1); // the form is gone, only the token is left
      await waitFor(() => expect(document.activeElement?.textContent).toBe("Salin token")); // the dialog listens to keys from here on
    };
    const esc = () => fireEvent.keyDown(document, { key: "Escape" });

    it("not copied yet: Escape or a touch outside the dialog warns first, the second attempt closes", async () => {
      await make();
      esc();
      expect(screen.getByText("mp_baru")).toBeTruthy();
      expect(screen.getByText(/Belum disalin/)).toBeTruthy();
      fireEvent.mouseDown(document.querySelector(".scrim")!);
      expect(screen.queryByText("mp_baru")).toBeNull();
    });

    it("already copied: closes right away", async () => {
      Object.defineProperty(navigator, "clipboard", { value: { writeText: async () => {} }, configurable: true });
      await make();
      fireEvent.click(screen.getByRole("button", { name: "Salin token" }));
      await screen.findByText(/disalin/);
      esc();
      expect(screen.queryByText("mp_baru")).toBeNull();
    });
  });

  it("the meaning of each token scope is shown below the choice", async () => {
    const level = (await newToken()).getByLabelText("Tingkat") as HTMLSelectElement;
    const hint = () => document.getElementById(level.getAttribute("aria-describedby")!)!.textContent;
    const seen = ["read", "operate", "full"].map((v) => { fireEvent.change(level, { target: { value: v } }); return hint(); });
    expect(new Set(seen).size).toBe(3);
    expect(seen.join()).not.toMatch(/settings\./);
    // The server refuses a deploy for "operate" (RequireStepUp in internal/deploy); only "full" may do it.
    expect(seen[1]).toMatch(/Deploy dan aksi lain .* ditolak/);
    expect(seen[2]).toMatch(/^Juga deploy/);
  });

  describe("2FA in Profile", () => {
    const show2fa = (enabled: boolean, recovery_left: number) => {
      replies["/api/me/2fa"] = () => ({ enabled, recovery_left });
      render(<TwoFactor />);
    };

    it("recovery codes are almost used up: says how to get new ones; no warning while there are enough", async () => {
      show2fa(true, 2);
      await screen.findByText(/tinggal 2\. .*matikan lalu nyalakan lagi 2FA/);
      cleanup();
      show2fa(true, 3);
      await screen.findByText(/tersisa: 3/);
      expect(screen.queryByText(/tinggal 3/)).toBeNull();
    });

    it("after turning it off the focus moves to the result message, because the button is gone too", async () => {
      show2fa(true, 9);
      fireEvent.click(await screen.findByRole("button", { name: "Matikan 2FA" }));
      const box = screen.getByRole("dialog");
      fireEvent.change(box.querySelector("input[type=password]")!, { target: { value: "contoh" } });
      fireEvent.change(box.querySelector("input.code-input")!, { target: { value: "123456" } });
      replies["/api/me/2fa"] = () => ({ enabled: false, recovery_left: 0 });
      fireEvent.submit(box.querySelector("form")!);
      await waitFor(() => expect(document.activeElement?.textContent).toMatch(/^2FA dimatikan/));
      expect(posts.at(-1)?.u).toBe("/api/me/2fa/disable");
    });

    const secret = "CONTOH22CONTOH22CONTOH22CONTOH22";
    const enable = async (setup: object) => {
      replies["/api/me/2fa/setup"] = () => setup;
      show2fa(false, 0);
      fireEvent.click(await screen.findByRole("button", { name: "Nyalakan 2FA" }));
      return screen.findByRole("dialog");
    };

    it("turning on: a QR code to scan, and the key as text with a copy button for people who open the panel on that same phone", async () => {
      const seen: string[] = [];
      Object.defineProperty(navigator, "clipboard", { value: { writeText: async (s: string) => { seen.push(s); } }, configurable: true });
      const box = await enable({ secret, uri: "otpauth://x", qr: ["101", "010", "111"] });
      expect(screen.getByRole("img", { name: "Kode QR berisi kunci 2FA" }).getAttribute("viewBox")).toBe("0 0 11 11");
      expect(box.textContent).toMatch(/pindai kode ini.*Tidak bisa memindai.*CONTOH22/);
      await waitFor(() => expect(document.activeElement).toBe(box.querySelector(".code-input"))); // the focus follows a moment after the dialog
      fireEvent.click(screen.getByRole("button", { name: /^Salin ?Kunci$/ }));
      await waitFor(() => expect(seen).toEqual([secret]));
      expect(JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage }) + location.href).not.toContain(secret);
    });

    it("a running panel that does not send a QR code yet (new UI, old program): the key as text is enough", async () => {
      const box = await enable({ secret, uri: "otpauth://x" });
      expect(screen.queryByRole("img")).toBeNull();
      expect(box.textContent).toMatch(/masukkan kunci ini:CONTOH22/);
      expect(box.textContent).not.toMatch(/pindai/);
    });
  });
});
