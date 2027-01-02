// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";

let state: Record<string, unknown>;
let posts: [string, unknown][];
let answer: (url: string) => unknown;
let gets = 0;
vi.mock("../../api", () => ({
  get: async () => { gets++; return state; },
  post: async (u: string, b: unknown) => { posts.push([u, b]); return answer(u); },
  errText: (e: unknown) => (e as Error).message,
  ApiError: class extends Error {},
}));

import PublicDomainCard from "./PublicDomainCard";
import { cleanDomain, linkState, otherNameservers, validDomain, validHost, type PublicDomain } from "./model";

const none = { installed: true, domain: "", state: "none", message: "", nameservers: [], login: { url: "", expires: 0 }, tunnel: { running: false, connected: null }, hook: { on: false, host: "hook", url: "" }, hosts: [], leftover: [] };
const LINK = "https://dash.cloudflare.com/argotunnel?aud=&callback=contoh";
const soon = () => Math.floor(Date.now() / 1000) + 600;
const login = { ...none, domain: "contoh.com", state: "login" };
const ready = { ...login, state: "ready", tunnel: { running: true, connected: true }, hook: { on: false, host: "hook", url: "https://hook.contoh.com/hook/" }, hosts: [{ site: "toko", host: "toko", url: "https://toko.contoh.com", since: 1, ready: true }] };
const text = () => document.body.textContent ?? "";
const button = (name: string | RegExp) => screen.findByRole<HTMLButtonElement>("button", { name });
const fail = (output: string) => Object.assign(new Error("galat dari lab"), { data: { output } });

beforeEach(() => { setLang("id"); posts = []; gets = 0; state = none; answer = () => ({}); });
afterEach(() => { cleanup(); vi.useRealTimers(); });

it("without cloudflared the only step is to install it", async () => {
  state = { ...none, installed: false };
  render(<PublicDomainCard />);
  const a = await screen.findByRole("link", { name: /Pasang dari halaman Aplikasi/ });
  expect(a.getAttribute("href")).toBe("#/aplikasi/cloudflared");
  expect(screen.queryByRole("textbox")).toBeNull();
});

it("without a domain it asks for one, also when a whole address is pasted", async () => {
  render(<PublicDomainCard />);
  const save = await button("Simpan domain");
  const field = screen.getByLabelText("Domain Anda");
  expect(save.disabled).toBe(true);
  fireEvent.change(field, { target: { value: "contoh" } });
  expect(text()).not.toContain("Tulis seperti contoh.com"); // not finished, so not wrong yet
  fireEvent.blur(field);
  expect(text()).toContain("Tulis seperti contoh.com");
  expect(save.disabled).toBe(true);
  fireEvent.change(field, { target: { value: " https://Contoh.com/halaman " } });
  answer = () => { state = login; return {}; };
  fireEvent.click(save);
  await button("Mulai login Cloudflare");
  expect(posts).toEqual([["/api/public/domain", { domain: "contoh.com" }]]);
  expect(text()).toContain("contoh.com disimpan");
});

it("a domain that is elsewhere: its nameservers now, how to move it, and checking again", async () => {
  answer = () => { throw fail("lab: contoh.com belum memakai Cloudflare. Nameserver sekarang: ns1.lama.example, ns2.lama.example. Tambahkan domainnya di Cloudflare, lalu ganti nameserver di tempat membelinya\n"); };
  render(<PublicDomainCard />);
  fireEvent.change(await screen.findByLabelText("Domain Anda"), { target: { value: "contoh.com" } });
  fireEvent.click(await button("Simpan domain"));
  const again = await button("Periksa lagi");
  expect(text()).toContain("Nameserver sekarang: ns1.lama.example, ns2.lama.example.");
  expect(screen.getAllByRole("listitem")).toHaveLength(4);
  expect(text()).toMatch(/MX dan TXT/);
  expect(screen.getByRole("link", { name: "dash.cloudflare.com" }).getAttribute("href")).toBe("https://dash.cloudflare.com");
  expect(text()).not.toContain("galat dari lab");
  fireEvent.click(again);
  await screen.findByText(/Nameservernya belum berganti/);
  expect(posts).toHaveLength(2);
  fireEvent.change(screen.getByLabelText("Domain Anda"), { target: { value: "lain.com" } });
  expect(text()).not.toContain("ns1.lama.example");
  await button("Simpan domain");
});

it("another refusal is shown as it is", async () => {
  answer = () => { throw fail("lab: contoh.com belum terdaftar. Beli atau daftarkan dulu domainnya"); };
  render(<PublicDomainCard />);
  fireEvent.change(await screen.findByLabelText("Domain Anda"), { target: { value: "contoh.com" } });
  fireEvent.click(await button("Simpan domain"));
  await screen.findByText("galat dari lab");
  expect(screen.queryByRole("button", { name: "Periksa lagi" })).toBeNull();
});

it("a domain without a link starts the sign-in; the link opens in a new tab and the page moves on by itself", async () => {
  state = login;
  render(<PublicDomainCard />);
  const start = await button("Mulai login Cloudflare");
  expect(screen.queryByRole("link", { name: /Buka Cloudflare/ })).toBeNull();
  answer = () => { state = { ...login, login: { url: LINK, expires: soon() } }; return {}; };
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  fireEvent.click(start);
  const a = await screen.findByRole("link", { name: /Buka Cloudflare/ });
  expect([a.getAttribute("href"), a.getAttribute("target"), a.getAttribute("rel")]).toEqual([LINK, "_blank", "noopener noreferrer"]);
  expect(text()).toContain("Pilih domain contoh.com, bukan yang lain.");
  expect(text()).toContain("Tekan Authorize");
  expect(text()).toMatch(/berlaku sampai \d\d:\d\d/);
  state = ready;
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(text()).toContain("contoh.com siap dipakai");
  expect(posts).toEqual([["/api/public/domain/login", {}]]);
  const seen = gets;
  await act(async () => { await vi.advanceTimersByTimeAsync(30000); });
  expect(gets).toBe(seen); // nothing left to wait for
});

it("the time to sign in is over: says so and offers a new link, also when lab has dropped the old one", async () => {
  state = { ...login, login: { url: LINK, expires: 5 } };
  render(<PublicDomainCard />);
  await screen.findByText(/Waktu login habis/);
  expect(screen.queryByRole("link", { name: /Buka Cloudflare/ })).toBeNull();
  await button("Mulai login Cloudflare");
  cleanup();
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  state = { ...login, login: { url: LINK, expires: soon() } };
  render(<PublicDomainCard />);
  await screen.findByRole("link", { name: /Buka Cloudflare/ });
  state = login;
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(text()).toContain("Waktu login habis");
});

it("ready: the connection, the open sites with a link to their Public tab, and nothing that nags", async () => {
  state = ready;
  render(<PublicDomainCard />);
  await screen.findByText("Tersambung");
  expect(screen.getByRole("link", { name: /^Atur\s*toko$/ }).getAttribute("href")).toBe("#/website/toko/publik");
  expect(text()).not.toContain("Selama terputus");
  expect(text()).not.toContain("tidak bisa dihapus otomatis");
  cleanup();
  for (const [connected, running, label] of [[false, true, "Terputus"], [null, true, "Tidak terbaca"], [null, false, "Mati"]] as const) {
    state = { ...ready, tunnel: { running, connected }, hosts: [] };
    render(<PublicDomainCard />);
    await screen.findByText(label);
    await screen.findByText("Belum ada situs yang dibuka");
    cleanup();
  }
});

it("the webhook asks before it opens, and closes at once", async () => {
  state = ready;
  render(<PublicDomainCard />);
  const sw = await screen.findByRole("switch", { name: "Webhook GitHub" });
  fireEvent.click(sw);
  expect(posts).toEqual([]);
  expect(text()).toContain("https://hook.contoh.com/hook/ akan terjangkau dari internet");
  answer = () => { state = { ...ready, hook: { ...ready.hook, on: true } }; return {}; };
  fireEvent.click(await button("Nyalakan"));
  await waitFor(() => expect(screen.getByRole("switch").getAttribute("aria-checked")).toBe("true"));
  answer = () => { state = ready; return {}; };
  fireEvent.click(screen.getByRole("switch"));
  await waitFor(() => expect(screen.getByRole("switch").getAttribute("aria-checked")).toBe("false"));
  expect(posts).toEqual([["/api/public/hook", { on: true, ack: true }], ["/api/public/hook", { on: false }]]);
});

it("disconnecting needs the name of the domain and says what closes", async () => {
  state = { ...ready, hook: { ...ready.hook, on: true } };
  render(<PublicDomainCard />);
  fireEvent.click(await button("Putuskan contoh.com"));
  expect(text()).toContain("1 alamat tetap ditutup.");
  expect(text()).toContain("Webhook GitHub dimatikan.");
  const go = await button("Putuskan");
  expect(go.disabled).toBe(true);
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "contoh.com" } });
  answer = () => { state = { ...none }; return { output: "OK: domain diputus dan kredensialnya dihapus\nPERINGATAN: toko.contoh.com masih ada di Cloudflare. Hapus di dasbor Cloudflare\nPERINGATAN: tunnel macpanel-contoh masih ada di Cloudflare. Hapus di dasbor Cloudflare\n" }; };
  fireEvent.click(go);
  await screen.findByText("contoh.com sudah diputuskan.");
  expect(posts).toEqual([["/api/public/domain/remove", { confirm: "contoh.com" }]]);
  expect(text()).toContain("tidak bisa dihapus otomatis: toko.contoh.com, tunnel macpanel-contoh.");
  await button("Simpan domain");
});

it("broken: the reason, what it means, and signing in again; damaged settings can only be disconnected", async () => {
  state = { ...ready, state: "broken", message: "Cloudflare menolak login yang tersimpan" };
  render(<PublicDomainCard />);
  await screen.findByText("Cloudflare menolak login yang tersimpan");
  fireEvent.click(await button("Login lagi"));
  await waitFor(() => expect(posts).toEqual([["/api/public/domain/login", {}]]));
  await button("Putuskan");
  expect(screen.getByRole("link", { name: /^Atur\s*toko$/ })).toBeTruthy();
  cleanup();
  state = { ...none, state: "broken" };
  render(<PublicDomainCard />);
  await screen.findByText("Pengaturan domain publik tidak terbaca.");
  expect(screen.queryByRole("button", { name: "Login lagi" })).toBeNull();
  posts = [];
  answer = () => { state = none; return {}; };
  fireEvent.click(await button("Putuskan"));
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "Putuskan" } });
  fireEvent.click(screen.getAllByRole("button", { name: "Putuskan" }).at(-1)!);
  await screen.findByText("Domain publik sudah diputuskan.");
  expect(posts).toEqual([["/api/public/domain/remove", { confirm: "" }]]);
});

it("speaks English too, without words left in Indonesian", async () => {
  setLang("en");
  for (const [s, words] of [[none, "Save domain"], [login, "Start Cloudflare sign-in"], [ready, "Disconnect contoh.com"], [{ ...ready, state: "broken" }, "Sign in again"]] as const) {
    state = s;
    render(<PublicDomainCard />);
    await button(words);
    expect(text()).not.toMatch(/\b(yang|dengan|untuk|situs|alamat)\b/i);
    cleanup();
  }
});

it("the rules of the names", () => {
  expect(cleanDomain(" HTTPS://Contoh.com./x?y ")).toBe("contoh.com");
  expect(cleanDomain("contoh.com.")).toBe("contoh.com");
  for (const d of ["contoh.com", "contoh.co.id", "a-b.example"]) expect(validDomain(d), d).toBe(true);
  for (const d of ["", "contoh", "-a.com", "a..com", "203.0.113.7", "a b.com", "*.contoh.com"]) expect(validDomain(d), d).toBe(false);
  for (const h of ["toko", "a", "a-1"]) expect(validHost(h), h).toBe(true);
  for (const h of ["", "a.b", "-a", "a-", "A", "a_b", "x".repeat(64)]) expect(validHost(h), h).toBe(false);
  const d = (url: string, expires: number) => linkState({ ...none, login: { url, expires } } as unknown as PublicDomain, 10_000);
  expect([d("", 0), d(LINK, 0), d(LINK, 11), d(LINK, 10), d("", 5)]).toEqual(["", "open", "open", "over", "over"]);
  expect(otherNameservers(new Error("x"))).toBeNull();
  expect(otherNameservers(fail("lab: hal lain"))).toBeNull();
});
