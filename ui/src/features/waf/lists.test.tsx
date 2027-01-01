// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const NOW = 1798600000;
let gets: Record<string, unknown>;
let posts: [string, unknown][];
let refuse: string; // what the server says when it refuses
let jobDone: ((j: { status: string; output: string }) => void) | undefined;
let jobName: string;
vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    const v = gets[u.split("?")[0]];
    if (v === undefined) throw new Error(`mock: ${u}`);
    return structuredClone(v);
  },
  post: async (u: string, b: unknown) => { posts.push([u, b]); if (refuse) throw new Error(refuse); return { job: 1 }; },
}));
vi.mock("../../jobs", async (orig) => ({
  ...(await orig<typeof import("../../jobs")>()),
  trackJob: (_id: number, label: string, done?: typeof jobDone) => { jobName = label; jobDone = done; },
  serverNow: () => NOW,
}));

import { setLang } from "../../i18n";
import WafPage from "../../pages/Waf";
import { eventTitle } from "./guard";
import { ListsCard } from "./ListsCard";
import type { Lists, ListSource } from "./lists";

const source = (id: string, o: Partial<ListSource> = {}): ListSource => ({ id, used: false, count: 0, fetched: 0, issued: 0, stale: false, dropped: false, error: "", tried: 0, credit: "", ...o });
const used: Partial<ListSource> = { used: true, count: 1859, fetched: NOW - 7200, tried: NOW - 7200, credit: "(c) contoh" };
const lists = (on: boolean, spamhaus: Partial<ListSource> = used, cins: Partial<ListSource> = {}): Lists => ({ on, sources: [source("spamhaus", spamhaus), source("cins", cins)], next: on ? NOW + 79200 : 0 });
const PATH = "/api/waf/lists";

beforeEach(() => { setLang("id"); gets = { [PATH]: lists(true) }; posts = []; refuse = ""; jobDone = undefined; jobName = ""; });
afterEach(() => { cleanup(); setLang("id"); });
const text = () => document.body.textContent ?? "";
const flip = async (name: string) => fireEvent.click(await screen.findByRole("switch", { name }));
const dialog = async () => within(await screen.findByRole("dialog"));
const finish = async (status = "ok", output = "") => {
  await waitFor(() => expect(jobDone).toBeTruthy());
  await act(async () => jobDone!({ status, output }));
};

it("switching it on asks which sources, says what each can get wrong, and links the terms that are agreed to", async () => {
  gets[PATH] = lists(false, { used: true });
  render(<ListsCard />);
  await flip("Daftar alamat jahat");
  const d = await dialog();
  expect(posts).toEqual([]);
  expect(d.getAllByRole<HTMLInputElement>("checkbox").map((x) => x.checked)).toEqual([true, false]);
  expect(d.getByText(/Jarang salah blokir/)).toBeTruthy();
  expect(d.getByText(/Lebih mungkin salah blokir/)).toBeTruthy();
  expect(d.getByText(/berarti Anda menyetujui syaratnya/)).toBeTruthy();
  const terms = d.getAllByRole("link");
  expect(terms.map((x) => [x.textContent, x.getAttribute("href"), x.getAttribute("rel")])).toEqual([["Spamhaus DROP", "https://www.spamhaus.org/drop/terms/", "noopener noreferrer"], ["CINS Army", "https://cinsscore.com/", "noopener noreferrer"]]);
  const go = d.getByRole<HTMLButtonElement>("button", { name: "Nyalakan" });
  fireEvent.click(d.getByRole("checkbox", { name: /^Spamhaus/ }));
  expect(go.disabled).toBe(true); // nothing is chosen
  fireEvent.click(d.getByRole("checkbox", { name: /^CINS/ }));
  fireEvent.click(d.getByRole("checkbox", { name: /^Spamhaus/ }));
  fireEvent.click(go);
  await waitFor(() => expect(posts).toEqual([[PATH, { on: true, sources: ["spamhaus", "cins"] }]]));
  await screen.findByText("Sedang mengunduh dan memasang daftarnya.");
  expect(text()).not.toContain("Daftar alamat jahat menyala.");
  gets[PATH] = lists(true, used, { ...used, count: 15000 });
  await finish();
  await screen.findByText("Daftar alamat jahat menyala.");
  expect(jobName).toBe("Nyalakan Daftar alamat jahat: spamhaus,cins");
});

it("without an earlier choice Spamhaus DROP is chosen", async () => {
  gets[PATH] = lists(false, {});
  render(<ListsCard />);
  await flip("Daftar alamat jahat");
  expect((await dialog()).getAllByRole<HTMLInputElement>("checkbox").map((x) => x.checked)).toEqual([true, false]);
});

it("a first download that fails leaves it off and says why", async () => {
  gets[PATH] = lists(false, { used: true });
  render(<ListsCard />);
  await flip("Daftar alamat jahat");
  fireEvent.click((await dialog()).getByRole("button", { name: "Nyalakan" }));
  await finish("gagal", "GAGAL: Spamhaus tidak bisa dihubungi, jadi daftarnya tetap mati\n");
  await screen.findByText(/tetap mati/);
  expect(screen.getByRole("switch", { name: "Daftar alamat jahat" }).getAttribute("aria-checked")).toBe("false");
});

it("switching it off asks first, and says what becomes of the addresses", async () => {
  render(<ListsCard />);
  await flip("Daftar alamat jahat");
  const d = await dialog();
  expect(posts).toEqual([]);
  expect(d.getByText(/langsung bisa membuka situs Anda lagi/)).toBeTruthy();
  fireEvent.click(d.getByRole("button", { name: "Matikan" }));
  await waitFor(() => expect(posts).toEqual([[PATH, { on: false }]]));
});

it("the last source cannot be switched off alone, another one can be added and taken away", async () => {
  render(<ListsCard />);
  const spamhaus = await screen.findByRole<HTMLButtonElement>("switch", { name: "Spamhaus DROP" });
  expect(spamhaus.disabled).toBe(true);
  expect(text()).toContain("Untuk berhenti memakainya, matikan Daftar alamat jahat di atas.");
  expect(text()).toContain("1.859 alamat atau rentang, diperbarui 2 jam lalu.(c) contoh");
  expect(text()).toContain("Lebih mungkin salah blokir"); // about the one that is not used yet
  gets[PATH] = lists(true, used, used);
  await flip("CINS Army");
  await waitFor(() => expect(posts).toEqual([[PATH, { sources: ["spamhaus", "cins"] }]]));
  await finish();
  await screen.findByText("CINS Army dipakai.");
  expect(screen.getByRole<HTMLButtonElement>("switch", { name: "Spamhaus DROP" }).disabled).toBe(false);
  expect(text()).not.toContain("Satu-satunya sumber");
  await flip("Spamhaus DROP");
  await waitFor(() => expect(posts.at(-1)).toEqual([PATH, { sources: ["cins"] }]));
});

it("a list that is too old says whether it still holds, and why it is not renewed", async () => {
  const error = "sumbernya tidak bisa dihubungi";
  gets[PATH] = lists(true, { ...used, stale: true, error, fetched: NOW - 3 * 86400 });
  render(<ListsCard />);
  await screen.findByText("Perlu diperbarui");
  expect(text()).toContain("Isinya yang lama masih dipakai.");
  expect(text()).toMatch(/Unduhan terakhir gagal, .+: sumbernya tidak bisa dihubungi/i);
  cleanup();
  gets[PATH] = lists(true, { ...used, stale: true, dropped: true, error, fetched: NOW - 8 * 86400 });
  render(<ListsCard />);
  await screen.findByText("Berhenti dipakai");
  expect(text()).toContain("alamat di dalamnya tidak ditolak lagi");
  expect(text()).not.toContain("masih dipakai");
  expect(screen.queryByText("Perlu diperbarui")).toBeNull();
});

it("it is renewed on demand, and the refusal of a second time within the hour is shown", async () => {
  render(<ListsCard />);
  fireEvent.click(await screen.findByRole("button", { name: "Perbarui sekarang" }));
  await finish("gagal", "GAGAL: baru saja diperbarui; coba lagi sesudah pukul 15.20\n");
  await screen.findByText(/coba lagi sesudah pukul 15\.20/);
  expect(posts).toEqual([[`${PATH}/update`, {}]]);
});

it("off shows nothing but the switch and what it does", async () => {
  gets[PATH] = lists(false, { used: true });
  render(<ListsCard />);
  await screen.findByText(/^Mati\. Bila dinyalakan/);
  expect(screen.getAllByRole("switch")).toHaveLength(1);
  expect(screen.queryByRole("button", { name: "Perbarui sekarang" })).toBeNull();
});

// ---------- what was refused because of a list ----------

const waf = { days: 7, on: true, rates: [2], ips: [], sites: [{ name: "toko", mode: "log", rate: 0, login: false }], by_rule: [{ name: "list", stopped: 40, seen: 0 }], by_site: [], by_ip: [], auto: { on: true, limit: 20, error: "", bans: [] }, urgent: { level: "", at: 0 },
  recent: [{ site: "toko", ip: "203.0.113.7", rule: "list", verdict: "list", n: 40, last: NOW, path: "GET /", ua: "x" }],
  visitors: [{ ip: "203.0.113.7", sites: ["toko"], n: 40, last: NOW, ua: "x", act: "", list: true }, { ip: "2001:db8:1:2:3::4", sites: ["toko"], n: 3, last: NOW, ua: "x", act: "", list: true }, { ip: "198.51.100.9", sites: ["toko"], n: 5, last: NOW, ua: "x", act: "" }] };

it("an address on a list can always be allowed, from the visitors and from the history, and is not offered to be blocked", async () => {
  gets = { "/api/waf": { ...waf, held: 2000 }, "/api/public/emergency": { level: "", at: 0, open: [], lost: [] }, [PATH]: lists(true) };
  render(<WafPage sub="blokir" />);
  const buttons = await screen.findAllByRole("button", { name: /^(Selalu izinkan|Blokir) ?[\d]/ });
  expect(buttons.map((x) => x.textContent)).toEqual(["Selalu izinkan 203.0.113.7", "Selalu izinkan 2001:db8:1:2:3::4", "Blokir 198.51.100.9"]);
  fireEvent.click(buttons[1]);
  const d = await dialog();
  expect(posts).toEqual([]);
  expect(d.getByText(/tidak diperiksa aturan dan tidak dibatasi/)).toBeTruthy();
  fireEvent.click(d.getByRole("button", { name: "Selalu izinkan" }));
  await waitFor(() => expect(posts).toEqual([["/api/waf/ip", { action: "allow", ip: "2001:db8:1:2::/64", sites: [] }]])); // a device changes its address inside it
  cleanup();
  posts = [];
  render(<WafPage />);
  fireEvent.click(await screen.findByRole("button", { name: /^Selalu izinkan ?203/ }));
  fireEvent.click((await dialog()).getByRole("button", { name: "Selalu izinkan" }));
  await waitFor(() => expect(posts).toEqual([["/api/waf/ip", { action: "allow", ip: "203.0.113.7", sites: [] }]]));
  expect(screen.queryByRole("button", { name: /^Blokir ?203/ })).toBeNull();
  expect(text()).toContain("Ditahan halaman pemeriksaSekitar 2.000");
});

it("the history names the sources", () => {
  expect(eventTitle({ id: "x", t: NOW, kind: "lists", why: "on", what: "spamhaus,cins" })).toBe("Daftar alamat jahat dinyalakan");
  expect(eventTitle({ id: "x", t: NOW, kind: "attack", why: "manual" })).toBe("Sedang diserang dinyalakan sampai dimatikan");
});
