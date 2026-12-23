// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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
    return u === "/api/settings" ? { name: "MacPanel", theme: b.theme ?? "system" } : {};
  },
  getRole: () => "admin",
  setRole: () => {},
  setCsrf: () => {},
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => `t${n}`,
}));

import Settings from "./Settings";
import { THR_FIELDS } from "../features/hardware/thresholds";

const show = async () => {
  render(<Settings />);
  await screen.findByPlaceholderText("MacPanel");
  await waitFor(() => expect(document.querySelectorAll("input[inputmode=decimal]").length).toBe(THR_FIELDS.length));
  await waitFor(() => expect(document.querySelector("input.mono[aria-describedby]")).toBeTruthy());
};
const thrInput = () => document.querySelector("input[inputmode=decimal]") as HTMLInputElement;

describe("Pengaturan: isian yang belum disimpan tidak hilang", () => {
  beforeEach(() => {
    setLang("id");
    posts.length = 0;
    tokens = [];
    for (const f of THR_FIELDS) thr[f.key] = 80.5;
  });
  afterEach(() => { cleanup(); setLang("id"); });

  it("mengganti tema bawaan tidak membuang nama panel yang sedang diketik", async () => {
    await show();
    const name = screen.getByPlaceholderText("MacPanel") as HTMLInputElement;
    fireEvent.change(name, { target: { value: "Panel Rumah" } });
    fireEvent.change(document.querySelector("select")!, { target: { value: "dark" } });
    await waitFor(() => expect(posts).toEqual([{ u: "/api/settings", b: { theme: "dark" } }]));
    await waitFor(() => expect((document.querySelector("select") as HTMLSelectElement).disabled).toBe(false));
    expect(name.value).toBe("Panel Rumah");
  });

  it("mematikan notifikasi tidak membuang server yang sedang diketik", async () => {
    await show();
    const srv = document.querySelector("input[value='https://ntfy.sh']") as HTMLInputElement;
    fireEvent.change(srv, { target: { value: "https://ntfy.contoh.id" } });
    fireEvent.click(screen.getByRole("button", { name: /^(Matikan|Nonaktifkan)/ }));
    await waitFor(() => expect(posts).toEqual([{ u: "/api/notify", b: { enabled: false } }]));
    await waitFor(() => expect((screen.getByRole("button", { name: /^(Matikan|Nonaktifkan)/ }) as HTMLButtonElement).disabled).toBe(false));
    expect(srv.value).toBe("https://ntfy.contoh.id");
  });

  it("Muat ulang tidak menimpa ambang yang sedang diubah", async () => {
    await show();
    expect(thrInput().value).toBe("80,5");
    fireEvent.change(thrInput(), { target: { value: "91" } });
    await refreshAll();
    await new Promise((r) => setTimeout(r, 20));
    expect(thrInput().value).toBe("91");
  });

  it("ambang memakai tanda desimal bahasa yang dipakai", async () => {
    setLang("en");
    await show();
    expect(thrInput().value).toBe("80.5");
  });

  it("batas token tercapai: tombolnya mati dan sebabnya tertulis", async () => {
    const tk = (id: number) => ({ id, name: `t${id}`, prefix: "mp_x", scope: "read", created: 1, expires: 2, last_used: 0, last_ip: "" });
    tokens = [tk(1), tk(2)];
    await show();
    await screen.findByText(/Batas 2 token/);
  });
});
