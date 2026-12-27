// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../i18n";
import type { Waf } from "../features/waf/model";

const base: Waf = {
  days: 7, on: true, rates: [2, 5], ips: [{ ip: "203.0.113.9", act: "allow", note: "kantor", at: 1798131600 }],
  sites: [{ name: "toko", mode: "log", rate: 0, login: false }],
  by_rule: [{ name: "secret", stopped: 2, seen: 3 }, { name: "aturan-baru", stopped: 0, seen: 1 }], by_site: [], by_ip: [{ name: "198.51.100.7", stopped: 2, seen: 4 }],
  recent: [
    { site: "toko", ip: "198.51.100.7", rule: "secret", verdict: "log", n: 3, last: 1798131600, path: "GET /.env", ua: "x" },
    { site: "toko", ip: "203.0.113.9", rule: "secret", verdict: "block", n: 2, last: 1798131500, path: "GET /.git/config", ua: "x" },
  ],
};
let data: Waf;
const posts: [string, unknown][] = [];
vi.mock("../api", async (orig) => ({
  ...(await orig<typeof import("../api")>()),
  get: async () => data,
  post: async (path: string, body: unknown) => { posts.push([path, body]); return {}; },
}));
import WafPage from "./Waf";

beforeEach(() => { setLang("id"); data = structuredClone(base); posts.length = 0; });
afterEach(() => { cleanup(); setLang("id"); });

it("a hit can be blocked after confirming, but not when its address is already on the list", async () => {
  render(<WafPage />);
  const b = await screen.findAllByRole("button", { name: /^Blokir ?\d/ });
  expect(b.map((x) => x.textContent)).toEqual(["Blokir 198.51.100.7"]);
  fireEvent.click(b[0]);
  const dialog = await screen.findByRole("dialog");
  expect(posts).toEqual([]);
  fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "198.51.100.7" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Blokir" }));
  await waitFor(() => expect(posts).toEqual([["/api/waf/ip", { action: "block", ip: "198.51.100.7" }]]));
});

it("changing one setting sends only that setting", async () => {
  render(<WafPage />);
  fireEvent.change(await screen.findByLabelText("Aturan"), { target: { value: "block" } });
  await screen.findByText("Pengaturan toko disimpan.");
  fireEvent.change(screen.getByLabelText("Batas per pengunjung"), { target: { value: "5" } });
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/waf", { mode: "block" }], ["/api/sites/toko/waf", { rate: 5 }]]));
});

it("an address is checked before it is sent", async () => {
  render(<WafPage />);
  const f = await screen.findByLabelText("Alamat IP atau rentang");
  fireEvent.change(f, { target: { value: "toko.lab" } });
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Tambahkan" }).disabled).toBe(true);
  fireEvent.change(f, { target: { value: "2001:db8::/32" } });
  fireEvent.click(screen.getByRole("button", { name: "Tambahkan" }));
  await waitFor(() => expect(posts).toEqual([["/api/waf/ip", { action: "block", ip: "2001:db8::/32", note: "" }]]));
});

it("not set up yet: one button, in English too", async () => {
  setLang("en");
  data.on = false;
  render(<WafPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Set up the WAF" }));
  await waitFor(() => expect(posts).toEqual([["/api/waf/install", {}]]));
  expect(screen.queryByText("Settings per site")).toBeNull();
  expect(document.body.textContent).not.toMatch(/waf\.|Pasang|situs/);
});
