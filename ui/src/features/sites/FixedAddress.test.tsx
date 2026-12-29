// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";

let state: Record<string, unknown>;
let posts: [string, unknown][];
let answer: () => unknown;
vi.mock("../../api", () => ({
  get: async () => state,
  post: async (u: string, b: unknown) => { posts.push([u, b]); return answer(); },
  errText: (e: unknown) => (e as Error).message,
}));

import { PublicAccess } from "./Public";

const info = { installed: true, ttl_default: 120, ttl_min: 5, ttl_max: 1440, tunnel: null, active_total: 0, waf: "block", domain: { domain: "contoh.com", state: "ready", leftover: [] as string[] } };
const fixed = { site: "toko", active: true, url: "https://belanja.contoh.com", expires: 0, seconds_left: 0, forever: true, adjustable: false, kind: "fixed", host: "belanja" };
const text = () => document.body.textContent ?? "";
const choose = async (name: RegExp) => fireEvent.click(await screen.findByRole("radio", { name }));
const settings = () => screen.getByRole("link", { name: "Buka Pengaturan" }).getAttribute("href");

beforeEach(() => { setLang("id"); posts = []; state = info; answer = () => ({}); });
afterEach(cleanup);

it("starts at the temporary address; the permanent one shows its full address and opens after the confirmation", async () => {
  render(<PublicAccess name="toko" />);
  expect((await screen.findByRole<HTMLInputElement>("radio", { name: /Alamat sementara/ })).checked).toBe(true);
  expect(screen.getByRole("button", { name: "Buka ke publik" })).toBeTruthy();
  await choose(/Alamat tetap/);
  expect(screen.queryByRole("button", { name: "Buka ke publik" })).toBeNull();
  const name = screen.getByLabelText<HTMLInputElement>("Nama depan");
  expect(name.value).toBe("toko");
  expect(text()).toContain("Alamat lengkap: https://toko.contoh.com");
  fireEvent.change(name, { target: { value: "Belanja" } });
  expect(text()).toContain("https://belanja.contoh.com");
  const open = screen.getByRole<HTMLButtonElement>("button", { name: "Buka alamat tetap" });
  expect(open.disabled).toBe(true);
  fireEvent.click(screen.getByRole("checkbox"));
  answer = () => { state = { ...info, tunnel: fixed }; return {}; };
  fireEvent.click(open);
  await screen.findByRole("link", { name: "https://belanja.contoh.com" });
  expect(posts).toEqual([["/api/sites/toko/public/fixed", { host: "belanja", ack: true }]]);
  expect(text()).toContain("Alamat tetap menyala.");
});

it("a name that cannot be used keeps the button off and shows no address", async () => {
  render(<PublicAccess name="toko" />);
  await choose(/Alamat tetap/);
  fireEvent.click(screen.getByRole("checkbox"));
  for (const bad of ["", "a.b", "-a", "a_b"]) {
    fireEvent.change(screen.getByLabelText("Nama depan"), { target: { value: bad } });
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Buka alamat tetap" }).disabled, bad).toBe(true);
    expect(text()).toContain("Alamat lengkap: -");
  }
});

it("a refusal of lab stays readable and the form keeps what was typed", async () => {
  answer = () => { throw new Error("belanja.contoh.com sudah dipakai catatan DNS lain"); };
  render(<PublicAccess name="toko" />);
  await choose(/Alamat tetap/);
  fireEvent.change(screen.getByLabelText("Nama depan"), { target: { value: "belanja" } });
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Buka alamat tetap" }));
  await screen.findByText(/sudah dipakai catatan DNS lain/);
  expect(screen.getByLabelText<HTMLInputElement>("Nama depan").value).toBe("belanja");
});

it("while the domain is not ready the choice stays, with the reason and the way to Settings", async () => {
  for (const [domain, why] of [
    [undefined, "Alamat tetap butuh domain sendiri."],
    [{ domain: "", state: "none", leftover: [] }, "Alamat tetap butuh domain sendiri."],
    [{ domain: "contoh.com", state: "login", leftover: [] }, "contoh.com belum selesai disambungkan"],
    [{ domain: "contoh.com", state: "broken", leftover: [] }, "Sambungan domain publik ke Cloudflare rusak."],
  ] as const) {
    state = { ...info, domain };
    render(<PublicAccess name="toko" />);
    await choose(/Alamat tetap/);
    expect(text()).toContain(why);
    expect(settings()).toBe("#/pengaturan/domain-publik");
    expect(screen.queryByRole("button", { name: "Buka alamat tetap" })).toBeNull();
    cleanup();
  }
});

it("warns about the WAF only when it is known not to block", async () => {
  for (const [waf, says] of [["log", "hanya mencatat serangan"], ["off", "WAF situs ini mati"], ["block", ""], ["", ""], [undefined, ""]] as const) {
    state = { ...info, waf };
    render(<PublicAccess name="toko" />);
    await choose(/Alamat tetap/);
    if (says) {
      expect(text()).toContain(says);
      expect(screen.getByRole("link", { name: "Atur WAF" }).getAttribute("href")).toBe("#/waf/situs");
    } else expect(text()).not.toContain("WAF situs ini");
    cleanup();
  }
});

it("open: the address, its kind, no time limit and no way to change one; closing needs one click", async () => {
  state = { ...info, tunnel: fixed };
  render(<PublicAccess name="toko" />);
  await screen.findByText("Alamat tetap");
  expect(text()).toContain("Tanpa batas waktu");
  expect(text()).not.toContain("sebelum MacPanel diperbarui");
  expect(screen.queryByRole("radio")).toBeNull();
  expect(screen.queryByRole("combobox")).toBeNull();
  expect(screen.getByRole("button", { name: "Salin alamat" }).hasAttribute("data-read")).toBe(true);
  answer = () => { state = { ...info, domain: { ...info.domain, leftover: ["belanja.contoh.com"] } }; return {}; };
  fireEvent.click(screen.getByRole("button", { name: "Matikan sekarang" }));
  await screen.findByText(/tidak bisa dihapus otomatis: belanja\.contoh\.com/);
  expect(posts).toEqual([["/api/sites/toko/public/off", {}]]);
  expect(settings()).toBe("#/pengaturan/domain-publik");
});

it("open but not reachable yet, or without a readable address, says so", async () => {
  state = { ...info, tunnel: { ...fixed, active: false } };
  render(<PublicAccess name="toko" />);
  await screen.findByText(/Alamat ini sedang disambungkan/);
  cleanup();
  state = { ...info, tunnel: { ...fixed, url: "" } };
  render(<PublicAccess name="toko" />);
  await screen.findByText(/Alamatnya tidak terbaca/);
  expect(screen.queryByRole("button", { name: "Salin alamat" })).toBeNull();
  expect(screen.getByRole("button", { name: "Matikan sekarang" })).toBeTruthy();
});

it("English has the same words everywhere", async () => {
  setLang("en");
  render(<PublicAccess name="toko" />);
  await choose(/Permanent address/);
  expect(screen.getByRole("radio", { name: /Temporary address/ })).toBeTruthy();
  expect(screen.getByLabelText("Name")).toBeTruthy();
  await waitFor(() => expect(text()).toContain("Full address: https://toko.contoh.com"));
  expect(text()).not.toMatch(/\b(yang|dengan|untuk|alamat)\b/i);
});
