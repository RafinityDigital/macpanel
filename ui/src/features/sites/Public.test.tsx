// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";
let state: Record<string, unknown>;
let posts: [string, unknown][];
vi.mock("../../api", () => ({ get: async (u: string) => (u.endsWith("/waf/body") ? BODY : u.endsWith("/attack") ? { public: false, on: false, free: [] } : u.endsWith("/check") ? { items: [] } : u.endsWith("/isolate") ? { state: "none", why: "static", allow: [] } : state), post: async (u: string, b: unknown) => { posts.push([u, b]); return {}; }, errText: (e: unknown) => (e as Error).message }));

import { BODY } from "../waf/body.mock";
import { PublicAccess } from "./Public";

const info = { installed: true, ttl_default: 120, ttl_min: 5, ttl_max: 1440, tunnel: null, active_total: 0 };
const open = { site: "toko", active: true, url: "https://a-b.trycloudflare.com", expires: 9, seconds_left: 27780, forever: false, adjustable: true };
afterEach(cleanup);
beforeEach(() => { setLang("id"); posts = []; state = info; });
const text = () => document.body.textContent ?? "";
const pick = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

it("opens with a time limit, or without one after saying what that means", async () => {
  render(<PublicAccess name="toko" />);
  const button = await screen.findByRole<HTMLButtonElement>("button", { name: "Buka ke publik" });
  expect(text()).not.toContain("dengan alamat baru, dan panel memberi tahu Anda");
  pick("Batas waktu", "0");
  expect(text()).toContain("dengan alamat baru, dan panel memberi tahu Anda");
  expect(button.disabled).toBe(true);
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(button);
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/public/on", { forever: true, ack: true }]]));
});

it("changes the time of an open tunnel without closing it", async () => {
  state = { ...info, tunnel: open };
  render(<PublicAccess name="toko" />);
  const button = await screen.findByRole<HTMLButtonElement>("button", { name: "Ubah" });
  expect(text()).toContain("7 jam 43 menit");
  expect(button.disabled).toBe(true);
  pick("Ubah batas waktu", "240");
  expect(text()).toContain("Alamatnya tidak berganti.");
  fireEvent.click(button);
  await screen.findByText("Batas waktu diubah.");
  pick("Ubah batas waktu", "0");
  fireEvent.click(button);
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/public/time", { ttl_min: 240 }], ["/api/sites/toko/public/time", { forever: true }]]));
});

it("shows no remaining time when there is no limit, and waits for the address after a restart", async () => {
  state = { ...info, tunnel: { ...open, forever: true, expires: 0, seconds_left: 0 } };
  render(<PublicAccess name="toko" />);
  await screen.findByText("Tanpa batas waktu", { selector: "span" });
  expect(document.querySelector("dl")?.textContent).not.toMatch(/\d+ (menit|jam)/);
  cleanup();
  state = { ...info, tunnel: { ...open, forever: true, expires: 0, seconds_left: 0, active: false, url: "", adjustable: false } };
  render(<PublicAccess name="toko" />);
  await screen.findByText(/Tunnel sedang disambungkan/);
  expect(text()).not.toContain("sebelum MacPanel diperbarui");
  expect(screen.getByRole("button", { name: "Matikan sekarang" })).toBeTruthy();
});

it("a tunnel of an older version says why its time cannot be changed", async () => {
  state = { ...info, tunnel: { ...open, forever: undefined, adjustable: undefined } };
  render(<PublicAccess name="toko" />);
  await screen.findByText(/dibuka sebelum MacPanel diperbarui/);
  expect(screen.queryByRole("button", { name: "Ubah" })).toBeNull();
});

it("starts with the time limit of the server, and counts one other site as one", async () => {
  state = { ...info, ttl_default: 60, active_total: 1 };
  render(<PublicAccess name="toko" />);
  expect((await screen.findByLabelText<HTMLSelectElement>("Batas waktu")).value).toBe("60");
  cleanup();
  setLang("en");
  render(<PublicAccess name="toko" />);
  await screen.findByText("1 other site is public.");
});

const httpsSwitch = () => screen.getByRole<HTMLButtonElement>("switch", { name: "Selalu pakai https" });

it("https: turning it off says first what it means, turning it on needs no question", async () => {
  state = { ...info, https: true };
  render(<PublicAccess name="toko" />);
  await screen.findByRole("switch");
  expect(httpsSwitch().getAttribute("aria-checked")).toBe("true");
  expect(text()).toContain("langsung dialihkan ke https://");
  fireEvent.click(httpsSwitch());
  const dialog = await screen.findByRole("dialog", { name: "Izinkan http di alamat publik toko?" });
  expect(dialog.textContent).toContain("termasuk kata sandi");
  expect(posts).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Batal" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(posts).toEqual([]);
  fireEvent.click(httpsSwitch());
  state = { ...info, https: false };
  fireEvent.click(await screen.findByRole("button", { name: "Izinkan http" }));
  await waitFor(() => expect(httpsSwitch().getAttribute("aria-checked")).toBe("false"));
  expect(posts).toEqual([["/api/sites/toko/public/https", { on: false }]]);
  expect(text()).toContain("sekarang juga bisa dibuka lewat http");
  expect(text()).toContain("Mati: alamat http:// ikut terbuka");
  fireEvent.click(httpsSwitch());
  await waitFor(() => expect(posts.slice(1)).toEqual([["/api/sites/toko/public/https", { on: true }]]));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("https: the switch is there while the site is open, and keeps what was filled in", async () => {
  for (const tunnel of [open, { ...open, kind: "fixed", host: "toko", url: "https://toko.contoh.com" }]) {
    state = { ...info, https: false, tunnel };
    render(<PublicAccess name="toko" />);
    expect((await screen.findByRole("switch")).getAttribute("aria-checked")).toBe("false");
    cleanup();
  }
  state = { ...info, https: false };
  render(<PublicAccess name="toko" />);
  fireEvent.click(await screen.findByRole("checkbox"));
  fireEvent.click(httpsSwitch());
  await screen.findByText("Alamat publik situs ini sekarang selalu memakai https.");
  expect(screen.getByRole<HTMLInputElement>("checkbox").checked).toBe(true);
});

it("https: a panel that does not know the setting, or a Mac without the tunnel program, shows no switch", async () => {
  render(<PublicAccess name="toko" />);
  await screen.findByRole("button", { name: "Buka ke publik" });
  expect(screen.queryByRole("switch")).toBeNull();
  cleanup();
  state = { ...info, https: true, installed: false };
  render(<PublicAccess name="toko" />);
  await screen.findByText("Cloudflare Tunnel belum terpasang");
  expect(screen.queryByRole("switch")).toBeNull();
});

it("https in English", async () => {
  setLang("en");
  state = { ...info, https: true };
  render(<PublicAccess name="shop" />);
  fireEvent.click(await screen.findByRole("switch", { name: "Always use https" }));
  const dialog = await screen.findByRole("dialog", { name: "Allow http at the public address of shop?" });
  expect(dialog.textContent).toContain("including passwords");
  expect(text()).not.toMatch(/\b(yang|dengan|untuk|alamat)\b/i);
});
