// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const NOW = 1798700000;
let info: Record<string, unknown>;
let box: Record<string, unknown>;
let items: { id: string; level: string; detail?: string }[];
let posts: [string, unknown][];
let refuse: string; // what the server answers instead of a job
let finish: ((j: { status: string; output: string }) => void)[];
vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => structuredClone(u.endsWith("/waf/body") ? BODY : u.endsWith("/attack") ? { public: false, on: false, free: [] } : u.endsWith("/check") ? { items } : u.endsWith("/isolate") ? box : info),
  post: async (u: string, b: unknown) => {
    posts.push([u, b]);
    if (refuse) throw new Error(refuse);
    return { job: 7 };
  },
}));
vi.mock("../../jobs", async (orig) => ({ ...(await orig<typeof import("../../jobs")>()), serverNow: () => NOW, trackJob: (_: number, __: string, cb: (typeof finish)[number]) => { finish.push(cb); } }));

import { setLang } from "../../i18n";
import { BODY } from "../waf/body.mock";
import { PublicAccess } from "./Public";

const closed = { installed: true, ttl_default: 120, ttl_min: 5, ttl_max: 1440, tunnel: null, active_total: 0, domain: { domain: "contoh.com", state: "ready", leftover: [] } };
const tunnel = { site: "toko", active: true, url: "https://a-b.trycloudflare.com", expires: NOW + 7200, seconds_left: 7200, forever: false, adjustable: true, kind: "temp", reach: true, wait_since: 0 };
const base = { state: "off", why: "", since: 0, trial_until: 0, allow: [], error: "", denied: null, hidden: false };
const rows = [
  { program: "php-fpm", op: "file-read-data", what: "/srv/lain/a.txt", times: 3, trial: false, never: false, offer: ["read", "/srv/lain"], first: NOW - 900, last: NOW - 60 },
  { program: "php-fpm", op: "network-outbound", what: "remote:*:6379", times: 1, trial: false, never: false, offer: ["port", "6379"], first: NOW - 900, last: NOW - 90 },
  { program: "sh", op: "file-read-data", what: "/srv/kunci/id_x", times: 2, trial: false, never: true, offer: null, first: NOW - 900, last: NOW - 100 },
  { program: "node", op: "mach-lookup", what: "com.contoh.layanan", times: 1, trial: false, never: false, offer: null, first: NOW - 900, last: NOW - 120 },
];
const on = { ...base, state: "on", since: NOW - 86400, denied: { readable: true, rows } };

beforeEach(() => { setLang("id"); info = closed; box = base; items = []; posts = []; refuse = ""; finish = []; });
afterEach(cleanup);
const show = () => render(<PublicAccess name="toko" />);
const card = (title = "Isolasi") => [...document.querySelectorAll<HTMLElement>(".card")].find((x) => x.querySelector(".card-title")?.textContent === title)!;
const ready = async (text: string | RegExp) => { show(); await waitFor(() => expect(card()?.textContent).toMatch(text)); return within(card()); };
const main = (c = within(card())) => c.getByRole<HTMLButtonElement>("switch", { name: "Isolasi" });
const option = () => screen.queryByRole<HTMLButtonElement>("switch", { name: "Isolasi situs ini" });
const heads = () => [...card().querySelectorAll("h3")].map((x) => x.textContent);

// ---------- the states ----------

it("closed and not isolated: only the choice on the card that opens the site, not a second switch that says the opposite", async () => {
  show();
  await waitFor(() => expect(option()?.getAttribute("aria-checked")).toBe("true"));
  expect(card()).toBeUndefined();
});

it("turning it off while the site is closed is answered in the card, which stays for that", async () => {
  box = on;
  const c = await ready(/Terisolasi/);
  fireEvent.click(main(c));
  fireEvent.click(within(screen.getByRole("dialog", { name: "Matikan isolasi toko?" })).getByRole("button", { name: "Matikan isolasi" }));
  await waitFor(() => expect(finish.length).toBe(1));
  box = base;
  finish[0]({ status: "ok", output: "" });
  await waitFor(() => expect(card().textContent).toContain("Situs ini tidak lagi terisolasi."));
  expect(main().getAttribute("aria-checked")).toBe("false");
});

it("busy: a command from elsewhere is at work, so there is nothing to press and no failure, and the page follows it", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    box = { ...base, state: "busy" };
    const c = await ready(/sedang dimulai ulang/);
    expect(c.queryByRole("switch")).toBeNull();
    expect(c.queryByRole("button")).toBeNull();
    expect(c.queryByRole("alert")).toBeNull();
    box = on;
    await vi.advanceTimersByTimeAsync(3100);
    await waitFor(() => expect(main().getAttribute("aria-checked")).toBe("true"));
  } finally {
    vi.useRealTimers();
  }
});

it("off: one sentence and a switch that isolates the site as a job", async () => {
  info = { ...closed, tunnel };
  const c = await ready(/dimulai ulang sebentar/);
  expect(main(c).getAttribute("aria-checked")).toBe("false");
  expect(heads()).toEqual(["Coba dulu 7 hari"]); // for a site that is open already
  fireEvent.click(main(c));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/isolate/on", {}]]));
  await waitFor(() => expect(finish.length).toBe(1));
  expect(main(c).disabled).toBe(true);
  expect(card().textContent).toContain("sedang dimulai ulang");
  box = on;
  finish[0]({ status: "ok", output: "" });
  await waitFor(() => expect(main().getAttribute("aria-checked")).toBe("true"));
  expect(card().textContent).toContain("Situs ini sekarang terisolasi.");
  expect(card().textContent).not.toContain("sedang dimulai ulang");
});

it("off while the site is open: it can be tried for 7 days", async () => {
  info = { ...closed, tunnel };
  const c = await ready(/Coba dulu 7 hari/);
  fireEvent.click(c.getByRole("button", { name: "Mulai percobaan" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/isolate/on", { trial: true }]]));
});

it("a job that fails, or a request that is refused, says why and leaves the switch usable", async () => {
  info = { ...closed, tunnel };
  const c = await ready(/dimulai ulang sebentar/);
  fireEvent.click(main(c));
  await waitFor(() => expect(finish.length).toBe(1));
  finish[0]({ status: "gagal", output: "langkah 1\nmacpanel: situsnya tidak menjawab" });
  await waitFor(() => expect(within(card()).getByRole("alert").textContent).toMatch(/situsnya tidak menjawab/i));
  expect(main().disabled).toBe(false);
  refuse = "pekerjaan lain sedang berjalan";
  fireEvent.click(main());
  await waitFor(() => expect(within(card()).getByRole("alert").textContent).toContain("pekerjaan lain sedang berjalan"));
  expect(main().disabled).toBe(false);
});

it("on: turning it off first says what that means", async () => {
  box = on;
  const c = await ready(/Terisolasi/);
  expect(card().querySelector("dl")!.textContent).toMatch(/Keadaan.*Sejak/);
  fireEvent.click(main(c));
  let dialog = screen.getByRole("dialog", { name: "Matikan isolasi toko?" });
  expect(dialog.textContent).toContain("bisa membaca berkas pribadi Anda");
  expect(dialog.textContent).not.toContain("terbuka ke internet");
  fireEvent.click(within(dialog).getByRole("button", { name: "Batal" }));
  expect(posts).toEqual([]);
  cleanup();
  info = { ...closed, tunnel };
  fireEvent.click(main(await ready(/Terisolasi/)));
  dialog = screen.getByRole("dialog", { name: "Matikan isolasi toko?" });
  expect(dialog.textContent).toContain("sedang terbuka ke internet");
  fireEvent.click(within(dialog).getByRole("button", { name: "Matikan isolasi" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/isolate/off", {}]]));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("trial: how long it still runs, and what will be refused", async () => {
  box = { ...on, state: "trial", trial_until: NOW + 5.5 * 86400, denied: { readable: true, rows: [{ ...rows[0], trial: true }, rows[1]] } };
  await ready(/Percobaan/);
  expect(card().textContent).toContain("(6 hari lagi)");
  expect(heads()).toEqual(["Berlakukan sekarang", "Yang akan ditolak"]);
  const tr = [...card().querySelectorAll("tbody tr")].map((x) => x.textContent);
  expect(tr[0]).not.toContain("Sudah ditolak sekarang");
  expect(tr[1]).toContain("Sudah ditolak sekarang");
  fireEvent.click(within(card()).getByRole("button", { name: "Akhiri percobaan" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/isolate/on", {}]]));
  cleanup();
  setLang("en");
  box = { ...box, trial_until: NOW + 3600, denied: { readable: true, rows: [] } };
  show();
  await waitFor(() => expect(card("Isolation").textContent).toContain("(1 day left)"));
  expect(card("Isolation").textContent).toContain("Nothing would be refused so far.");
});

it("failed: the reason in the language of the page, and a way on and a way off", async () => {
  box = { ...on, state: "failed", error: "catatan isolasi tidak terbaca (server/isolate/isolate.json), jadi tidak ada yang diubah" };
  let c = await ready(/Bermasalah/);
  expect(c.queryByRole("switch")).toBeNull();
  expect(card().textContent).not.toContain("tidak bisa membaca berkas pribadi"); // nobody knows that now
  expect(c.getByRole("alert").textContent).toContain("Catatan isolasi tidak terbaca");
  fireEvent.click(c.getByRole("button", { name: "Nyalakan ulang isolasi" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/isolate/on", {}]]));
  cleanup();
  posts = [];
  box = { ...box, since: 0, denied: null }; // turning it off was cut short: there is no list
  c = await ready(/Bermasalah/);
  expect(heads()).toEqual([]);
  fireEvent.click(c.getByRole("button", { name: "Matikan isolasi" }));
  fireEvent.click(within(screen.getByRole("dialog", { name: "Matikan isolasi toko?" })).getByRole("button", { name: "Matikan isolasi" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/isolate/off", {}]]));
  cleanup();
  setLang("en");
  show();
  await waitFor(() => expect(within(card("Isolation")).getByRole("alert").textContent).toContain("The isolation record cannot be read"));
});

it("none: every reason is one sentence while the site is open, without a switch and without a warning", async () => {
  for (const why of ["copy", "static"]) { // it does not need it, so there is nothing to say
    info = { ...closed, tunnel };
    box = { ...base, state: "none", why };
    show();
    await screen.findByText("Akses publik");
    await new Promise((r) => setTimeout(r, 30)); // its state has been read by then
    expect(card()).toBeUndefined();
    cleanup();
  }
  for (const lang of ["id", "en"] as const) {
    for (const why of ["missing", "system", "apache", "foreign", "disk"]) {
      setLang(lang);
      box = { ...base, state: "none", why };
      show();
      const title = lang === "id" ? "Isolasi" : "Isolation";
      await waitFor(() => expect(card(title)?.querySelector("p")).toBeTruthy());
      expect(card(title).textContent).not.toContain("iso.why");
      expect(card(title).querySelectorAll("p").length).toBe(1);
      expect(card(title).querySelector("[role=switch], .alert")).toBeNull();
      cleanup();
    }
  }
});

it("a damaged record is not shown as off", async () => {
  box = { ...base, state: "unknown" };
  await ready(/Catatan isolasi rusak/);
  expect(card().querySelector("[role=switch]")).toBeNull();
  expect(screen.queryByRole("switch", { name: "Isolasi situs ini" })).toBeNull();
});

// ---------- what was refused, and what is allowed ----------

it("what was refused reads as a sentence, and only what can be allowed has a button", async () => {
  box = on;
  await ready(/Yang ditolak/);
  const tr = [...card().querySelectorAll<HTMLElement>("tbody tr")];
  expect(tr.map((x) => x.querySelector("th")!.textContent)).toEqual([
    "php-fpm membaca/srv/lain/a.txt", "php-fpm menghubungiport 6379 di Mac ini", "sh membaca/srv/kunci/id_xTidak pernah bisa diizinkan", "node memakai layanan macOScom.contoh.layanan",
  ]);
  expect(tr.map((x) => within(x).queryAllByRole("button").length)).toEqual([1, 1, 0, 0]);
  expect(tr[0].querySelector("td")!.textContent).toBe("3");
});

it("allowing says exactly what is opened, and asks before it does", async () => {
  box = on;
  const c = await ready(/Yang ditolak/);
  fireEvent.click(c.getByRole("button", { name: /^Izinkan ?\/srv\/lain\/a\.txt$/ }));
  let dialog = screen.getByRole("dialog", { name: "Izinkan toko membaca folder ini?" });
  expect(dialog.querySelector(".mono")!.textContent).toBe("/srv/lain"); // the folder, not the file
  expect(dialog.textContent).toContain("dimulai ulang");
  expect(posts).toEqual([]);
  fireEvent.click(within(dialog).getByRole("button", { name: "Batal" }));
  fireEvent.click(c.getByRole("button", { name: /^Izinkan ?port 6379 di Mac ini$/ }));
  dialog = screen.getByRole("dialog", { name: "Izinkan toko memakai port ini?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Izinkan" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/isolate/allow", { kind: "port", what: "6379" }]]));
});

it("nothing refused is one sentence; a log that cannot be read, or that is not for this account, is said", async () => {
  box = { ...on, denied: { readable: true, rows: [] } };
  await ready(/Belum ada yang ditolak/);
  expect(card().querySelector("table")).toBeNull();
  for (const [part, words] of [[{ denied: { readable: false, rows: [] } }, /hanya bisa dibaca akun administrator/], [{ denied: null }, /belum bisa dibaca/], [{ denied: null, hidden: true }, /Hanya admin/]] as const) {
    cleanup();
    box = { ...on, ...part };
    await ready(words);
    expect(card().textContent).not.toContain("Belum ada yang ditolak");
  }
});

it("what is allowed is only listed when there is something, and can be taken back", async () => {
  box = on;
  await ready(/Yang ditolak/);
  expect(heads()).toEqual(["Yang ditolak"]);
  cleanup();
  box = { ...on, allow: [{ kind: "write", what: "/srv/data", at: NOW }] };
  const c = await ready(/Yang diizinkan/);
  expect(card().querySelectorAll(".part").length).toBe(2);
  fireEvent.click(c.getByRole("button", { name: /^Cabut ?\/srv\/data$/ }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/isolate/revoke", { kind: "write", what: "/srv/data" }]]));
});

// ---------- while a site is opened ----------

it("a site is isolated when it is opened, unless somebody turns that off", async () => {
  show();
  await waitFor(() => expect(option()?.getAttribute("aria-checked")).toBe("true"));
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Buka ke publik" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/public/on", { ttl_min: 120, ack: true, isolate: true }]]));
  cleanup();
  posts = [];
  show();
  await waitFor(() => expect(option()).toBeTruthy());
  fireEvent.click(option()!);
  expect(option()!.getAttribute("aria-checked")).toBe("false");
  fireEvent.click(document.querySelector<HTMLInputElement>("input[value=fixed]")!);
  expect(option()!.getAttribute("aria-checked")).toBe("false"); // the choice stays with the other kind of address
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: /^Buka/ }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/public/fixed", { host: "toko", ack: true, isolate: false }]]));
});

it("there is no choice for a site that is isolated already, or that has no isolation", async () => {
  for (const x of [on, { ...on, state: "trial", trial_until: NOW + 86400 }, { ...on, state: "failed", error: "x" }]) {
    box = x;
    show();
    await waitFor(() => expect(card()?.querySelector("p")).toBeTruthy());
    expect(option()).toBeNull();
    cleanup();
  }
  box = on;
  show();
  await waitFor(() => expect(card()?.querySelector("table")).toBeTruthy());
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Buka ke publik" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/public/on", { ttl_min: 120, ack: true }]]));
});

// ---------- the check before it is opened ----------

const check = () => card("Pemeriksaan sebelum dibuka");

it("the check names a site that is not isolated and an administrator account of the database", async () => {
  items = [{ id: "isolate", level: "warn", detail: "off" }, { id: "dbadmin", level: "bad", detail: "root" }];
  show();
  await screen.findByText("Situs ini memakai akun administrator database");
  const li = [...check().querySelectorAll("li")].map((x) => x.textContent); // the worst first
  expect(li[0]).toContain("root");
  expect(check().querySelector("a")!.getAttribute("href")).toBe("#/website/toko/env");
  expect(li[1]).toContain("Situs ini belum terisolasi");
  expect(li[1]).not.toContain("off");
  cleanup();
  items = [{ id: "isolate", level: "ok", detail: "" }, { id: "dbadmin", level: "ok", detail: "toko" }];
  show();
  await waitFor(() => expect(check()?.textContent).toContain("isolasi, akun database"));
});

it("the check says why a site cannot be isolated, and is silent when it does not need to be", async () => {
  items = [{ id: "isolate", level: "warn", detail: "apache" }];
  show();
  await screen.findByText("Situs ini tidak bisa diisolasi");
  expect(check().textContent).toContain("Situs yang memakai Apache belum bisa diisolasi.");
  for (const detail of ["static", "copy"]) {
    cleanup();
    items = [{ id: "isolate", level: "ok", detail }];
    show();
    await screen.findByText("Tidak ada yang perlu diperbaiki");
    expect(check().querySelector("li")).toBeNull();
    expect(check().textContent).not.toContain("isolasi"); // it is not isolated, so that is not called fine either
  }
});
