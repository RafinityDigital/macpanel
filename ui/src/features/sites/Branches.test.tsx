// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import { setRole } from "../../role";

let api: Record<string, unknown>;
let posts: [string, unknown][];
let gets: string[];
let jobs: Record<number, { status: string; output: string }>;
let refuse = "";
vi.mock("../../api", async (load) => ({
  ...(await load<typeof import("../../api")>()),
  get: async (u: string) => {
    gets.push(u);
    const v = api[u];
    if (v === undefined) throw new Error(`no answer for ${u}`);
    return v;
  },
  post: async (u: string, b: unknown) => {
    posts.push([u, b]);
    if (refuse) throw new Error(refuse);
    return { job: 7 };
  },
  errText: (e: unknown) => (e as Error).message,
  fmtTime: (n: number) => `pukul-${n}`,
}));
vi.mock("../../jobs", async (load) => ({
  ...(await load<typeof import("../../jobs")>()),
  serverNow: () => 1000000,
  trackJob: (id: number, _label: string, done?: (j: unknown) => void) => void Promise.resolve().then(() => jobs[id] && done?.({ id, ...jobs[id] })),
}));

import { Branches } from "./Branches";
import { CopyPage } from "./CopyPage";
import { PublicAccess } from "./Public";
import { RemoveSite } from "./RemoveSite";
import { SiteDetail } from "./SiteDetail";
import { SiteList } from "./SiteList";

const LIST = "/api/sites/toko/previews";
const copy = { name: "toko-a", parent: "toko", branch: "feature/a", kind: "laravel", state: "ok", commit: "4f1c2ab", subject: "Masuk lewat email", created: 900000, updated: 996400, data: "copy", uploads: true, size: 457000000, net_until: 0, public: false, gone: false, old: false, blank: ["MAIL_PASSWORD", "MIDTRANS_SERVER_KEY"], error: "", job: 0 };
const list = { limits: { site: 5, mac: 10, remind_days: 14 }, auto: true, steps: ["composer_install"], copies: [copy], mac: 1, hook: true, other_repo: "" };
const check = { ok: true, why: "", kind: "laravel", db: { engine: "mariadb", bytes: 224000000 }, uploads: 1930000000, warn: ["real_data"] };
const branches = { default: "main", branches: [{ name: "main", copy: "", address: "toko-main" }, { name: "feature/a", copy: "toko-a", address: "" }, { name: "fix/b", copy: "", address: "toko-fix-b" }] };
const text = () => document.body.textContent ?? "";
const button = (name: RegExp | string) => screen.getByRole<HTMLButtonElement>("button", { name });
const show = () => render(<Branches name="toko" host="toko.lab" />);

beforeEach(() => {
  setLang("id");
  setRole("admin");
  posts = [];
  gets = [];
  refuse = "";
  jobs = { 7: { status: "ok", output: "OK: selesai" } };
  api = { [LIST]: list, [`${LIST}/check`]: check, [`${LIST}/branches`]: branches, "/api/sites/toko/deploy": { steps: [{ id: "git_pull", label: "git pull" }, { id: "composer_install", label: "composer install" }, { id: "node_build", label: "build" }] } };
});
afterEach(cleanup);

it("shows a copy with its address, its commit and what it holds", async () => {
  show();
  await screen.findByText("feature/a", { selector: "b" });
  expect(screen.getByRole("link", { name: /toko-a\.lab/ }).getAttribute("href")).toBe("https://toko-a.lab");
  for (const s of ["4f1c2ab Masuk lewat email · 1 jam lalu", "Berisi salinan data toko.lab · memakai 457 MB", "1 dari 5 salinan untuk situs ini.", "toko.lab tidak ikut berubah"]) expect(text()).toContain(s);
  expect(gets).not.toContain(`${LIST}/check`); // measuring a site takes a while; only without copies, or in the dialog
});

it("every state says what to do, and a copy that is being changed has no buttons to change it", async () => {
  api[LIST] = { ...list, copies: [
    { ...copy, name: "toko-f", branch: "gagal", state: "failed", error: "migrasi database gagal", job: 3 }, { ...copy, name: "toko-s", branch: "henti", state: "stuck" },
    { ...copy, name: "toko-u", branch: "jalan", state: "updating" }, { ...copy, name: "toko-o", branch: "lama", old: true, gone: true }, { ...copy, name: "toko-n", branch: "luar", net_until: 1234, public: true, data: "empty", uploads: false },
  ] };
  show();
  const row = async (b: string) => within((await screen.findByText(b, { selector: "b" })).closest("li")!);
  const failed = await row("gagal");
  expect(failed.getByRole("alert").textContent).toBe("Migrasi database gagal. Kode dan database salinan ini sudah kembali ke versi sebelumnya, jadi alamatnya tetap bisa dibuka.");
  expect(failed.getByRole("button", { name: /Lihat log/ })).toBeTruthy();
  const stuck = await row("henti");
  expect(stuck.getByRole("alert").textContent).toContain("berhenti di tengah jalan");
  expect(stuck.getByRole("button", { name: /Hapus/ })).toBeTruthy();
  const busy = await row("jalan");
  expect(busy.queryAllByRole("button")).toEqual([]);
  const old = await row("lama");
  for (const s of ["Lama tidak dipakai", "selama 14 hari", "sudah dihapus di server Git"]) expect(old.getByText(new RegExp(s))).toBeTruthy();
  const open = await row("luar");
  for (const s of [/menghubungi luar sampai pukul-1234/, /Alamat publiknya terbuka/, /Tanpa data dari toko\.lab/]) expect(open.getByText(s)).toBeTruthy();
  fireEvent.click(old.getByRole("button", { name: /Tandai masih dipakai/ }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko-o/preview/keep", {}]]));
  expect(await screen.findByText("toko-o.lab dicatat masih dipakai.")).toBeTruthy();
});

it("a failed update says why above the list", async () => {
  jobs[7] = { status: "gagal", output: "macpanel: migrasi database gagal" };
  show();
  fireEvent.click(await screen.findByRole("button", { name: /^Perbarui\s*feature/ }));
  await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/migrasi database gagal/i));
  expect(posts).toEqual([["/api/sites/toko-a/preview/update", {}]]);
});

it("without copies it says first whether this site can have one", async () => {
  api[LIST] = { ...list, copies: [], mac: 0 };
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Buat salinan" }));
  await screen.findByRole("dialog");
  await screen.findByLabelText("Cabang");
  expect(gets.filter((u) => u.endsWith("/check")).length).toBe(1); // the dialog uses the answer of the page
  cleanup();
  for (const [why, part] of [["not_git", "belum memakai Git"], ["many_db", "lebih dari satu database"], ["disk", "Ruang disk"], ["apache", "Apache"], ["unknown", "tidak dikenali"], ["limit_mac", "batas"], ["limit_site", "batas"], ["system", "MacPanel"], ["is_copy", "sebuah salinan"]]) {
    api[`${LIST}/check`] = { ...check, ok: false, why };
    show();
    await screen.findByText("Situs ini belum bisa punya salinan");
    expect(text(), why).toContain(part);
    expect(screen.queryByRole("button", { name: "Buat salinan" }), why).toBeNull();
    cleanup();
  }
});

it("creates a copy of the chosen branch and shows it while its job waits", async () => {
  jobs = {}; // still waiting
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Buat salinan" }));
  const branch = await screen.findByLabelText<HTMLSelectElement>("Cabang");
  expect([...branch.options].map((o) => o.value)).toEqual(["fix/b", "main"]); // without the one that has a copy, and the branch of the site last
  expect(text()).toContain("toko-fix-b.lab");
  expect(text()).toContain("224 MB, termasuk data pelanggan yang asli");
  const dialog = within(screen.getByRole("dialog"));
  fireEvent.click(dialog.getByRole("button", { name: "Buat salinan" }));
  await waitFor(() => expect(posts).toEqual([[LIST, { branch: "fix/b", data: "copy", uploads: true }]]));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.getByText("fix/b", { selector: "b" }).closest("li")!.textContent).toContain("Sedang dibuat");
});

it("a copy that starts empty takes no uploaded files along, unless somebody asks for them", async () => {
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Buat salinan" }));
  fireEvent.click(await screen.findByRole("radio", { name: /Mulai kosong/ }));
  expect(screen.getByRole<HTMLInputElement>("checkbox", { name: /berkas unggahan/ }).checked).toBe(false);
  refuse = "cabang ini sudah punya salinan";
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Buat salinan" }));
  await within(screen.getByRole("dialog")).findByText(refuse);
  expect(posts).toEqual([[LIST, { branch: "fix/b", data: "empty", uploads: false }]]);
});

it("an operator reads in the dialog why the data cannot be copied, and can still start empty", async () => {
  setRole("operator", ["view", "copies", "dbBackup"]);
  api[`${LIST}/check`] = { ...check, db: { engine: "mariadb", bytes: 0 }, warn: ["no_access"] };
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Buat salinan" }));
  const option = await screen.findByRole<HTMLInputElement>("radio", { name: /Salin isi dari toko\.lab/ });
  expect(option.disabled && !option.checked).toBe(true);
  expect(option.closest("label")!.textContent).toContain("belum dipilihkan untuk akun Anda. Minta admin memilihkannya di menu Pengguna, atau mulai kosong.");
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Buat salinan" }));
  await waitFor(() => expect(posts).toEqual([[LIST, { branch: "fix/b", data: "empty", uploads: false }]]));
});

it.each([["id", /^Database gudang \(mariadb\) belum dipilihkan untuk akun Anda.*Minta admin memilihkan database itu di menu Pengguna\./], ["en", /^The database gudang \(mariadb\) was not picked for your account.*Ask an admin to pick that database on the Users page\./]])("a refusal by the command is readable in %s", async (lang, want) => {
  setLang(lang as "id");
  jobs[7] = { status: "gagal", output: "macpanel: database gudang (mariadb) belum dipilihkan untuk akun Anda, jadi permintaan ini ditolak. Minta admin memilihkan database itu di menu Pengguna" };
  render(<CopyPage name="toko-a" parent="toko" />);
  fireEvent.click(await screen.findByRole("button", { name: lang === "id" ? "Salin ulang isi" : "Copy data again" }));
  const dialog = within(await screen.findByRole("dialog"));
  fireEvent.change(dialog.getByRole("textbox"), { target: { value: "toko-a" } });
  fireEvent.click(dialog.getByRole("button", { name: lang === "id" ? /Salin ulang/ : /Copy/ }));
  await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(want));
});

it("a site without a database is only asked about its files", async () => {
  api[`${LIST}/check`] = { ...check, kind: "static", db: { engine: "", bytes: 0 } };
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Buat salinan" }));
  await screen.findByLabelText("Cabang");
  expect(screen.queryByRole("radio")).toBeNull();
  expect(text()).not.toContain("Yang mati di salinan ini");
  const make = () => within(screen.getByRole("dialog")).getByRole("button", { name: "Buat salinan" });
  fireEvent.click(make());
  await waitFor(() => expect(posts[0]).toEqual([LIST, { branch: "fix/b", data: "empty", uploads: true }]));
});

it("data that cannot be copied leaves starting empty, and says why", async () => {
  for (const [answer, why] of [[{ ok: false, why: "remote_db", warn: [] }, "databasenya ada di server lain"], [{ db: { engine: "mysql", bytes: 5200000000 }, warn: ["real_data", "big_db"] }, "databasenya 5,2 GB"]] as const) {
    api[LIST] = { ...list, copies: [], mac: 0 };
    api[`${LIST}/check`] = { ...check, kind: "wordpress", ...answer };
    posts = [];
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Buat salinan" }));
    const copyData = await screen.findByRole<HTMLInputElement>("radio", { name: new RegExp(why) });
    expect([copyData.disabled, copyData.checked]).toEqual([true, false]);
    expect(text()).toContain("WordPress dimulai dari pemasangan awal");
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Buat salinan" }));
    await waitFor(() => expect(posts).toEqual([[LIST, { branch: "fix/b", data: "empty", uploads: false }]]));
    cleanup();
  }
});

it("at a limit there is no button, and the reason takes its place", async () => {
  const five = [1, 2, 3, 4, 5].map((n) => ({ ...copy, name: `toko-${n}`, branch: `b${n}` }));
  api[LIST] = { ...list, copies: five, mac: 5 };
  show();
  await screen.findByText(/Sudah 5 salinan, batas untuk satu situs/);
  expect(screen.queryByRole("button", { name: "Buat salinan" })).toBeNull();
  cleanup();
  api[LIST] = { ...list, mac: 10 };
  show();
  await screen.findByText(/Sudah 10 salinan di Mac ini/);
  expect(screen.queryByRole("button", { name: "Buat salinan" })).toBeNull();
});

it("removing asks for the name and stays open with the reason when it fails", async () => {
  jobs[7] = { status: "gagal", output: "macpanel: database masih dipakai" };
  show();
  fireEvent.click(await screen.findByRole("button", { name: /^Hapus\s*feature/ }));
  const go = button("Hapus salinan");
  expect(go.disabled).toBe(true);
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "toko-a" } });
  fireEvent.click(go);
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko-a/preview/remove", { confirm: "toko-a" }]]));
  await within(screen.getByRole("dialog")).findByText(/database masih dipakai/i);
});

it("automatic updates: the switch, the steps, and why a push did nothing", async () => {
  api[LIST] = { ...list, hook: false, other_repo: "orang/toko " };
  show();
  const auto = await screen.findByRole("switch", { name: "Perbarui otomatis" });
  expect(auto.getAttribute("aria-checked")).toBe("true");
  fireEvent.click(auto);
  await waitFor(() => expect(posts).toEqual([[`${LIST}/settings`, { auto: false }]]));
  expect(text()).toContain("Webhook situs ini belum dibuat");
  expect(text()).toContain("repositori lain (orang/toko)");
  expect(gets).not.toContain("/api/sites/toko/deploy");
  const fold = screen.getByText("Langkah saat diperbarui").closest("details")!;
  fold.open = true;
  fireEvent(fold, new Event("toggle"));
  const steps = within(fold);
  fireEvent.click((await steps.findAllByRole("checkbox"))[1]);
  expect(steps.getAllByRole("checkbox").length).toBe(2); // fetching the branch is no choice
  fireEvent.click(steps.getByRole("button", { name: "Simpan" }));
  await waitFor(() => expect(posts[1]).toEqual([`${LIST}/settings`, { steps: ["composer_install", "node_build"] }]));
});

it("the page of a copy: outgoing connections for a while, by an admin only", async () => {
  render(<CopyPage name="toko-a" parent="toko" />);
  await screen.findByText(/^Mati\. Aplikasi di salinan ini/);
  expect(text()).toContain("MAIL_PASSWORD, MIDTRANS_SERVER_KEY");
  fireEvent.change(screen.getByLabelText("Nyalakan selama"), { target: { value: "8h" } });
  api[LIST] = { ...list, copies: [{ ...copy, net_until: -1 }] };
  fireEvent.click(button("Nyalakan"));
  await screen.findByText("Aplikasi di salinan ini boleh menghubungi luar sampai dimatikan.");
  fireEvent.click(button("Matikan sekarang"));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko-a/preview/net", { for: "8h" }], ["/api/sites/toko-a/preview/net", { for: "off" }]]));
  cleanup();
  api[LIST] = { ...list, copies: [{ ...copy, kind: "static" }] };
  render(<CopyPage name="toko-a" parent="toko" />);
  await screen.findByText("feature/a");
  expect(text()).not.toContain("Sambungan keluar"); // nothing runs, so there is nothing to allow
  cleanup();
  api[LIST] = list;
  setRole("operator");
  render(<CopyPage name="toko-a" parent="toko" />);
  await screen.findByText("feature/a");
  expect(text()).not.toContain("Sambungan keluar");
});

it("the page of a copy: its data can be copied again, unless it started empty", async () => {
  render(<CopyPage name="toko-a" parent="toko" />);
  fireEvent.click(await screen.findByRole("button", { name: "Salin ulang isi" }));
  const dialog = within(screen.getByRole("dialog"));
  fireEvent.change(dialog.getByRole("textbox"), { target: { value: "toko-a" } });
  fireEvent.click(dialog.getByRole("button", { name: "Salin ulang isi" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko-a/preview/refill", {}]]));
  cleanup();
  api[LIST] = { ...list, copies: [{ ...copy, data: "empty" }] };
  render(<CopyPage name="toko-a" parent="toko" />);
  await screen.findByText(/Berisi berkas unggahan dari toko\.lab/);
  expect(screen.queryByRole("button", { name: "Salin ulang isi" })).toBeNull();
});

it("the page of a copy: it can be updated and removed there too, and it says why an update failed", async () => {
  api[LIST] = { ...list, copies: [{ ...copy, state: "failed", error: "migrasi database gagal", job: 3 }] };
  render(<CopyPage name="toko-a" parent="toko" />);
  expect((await screen.findByRole("alert")).textContent).toMatch(/^Migrasi database gagal\. Kode dan database salinan ini sudah kembali/);
  expect(button("Lihat log")).toBeTruthy();
  fireEvent.click(button("Perbarui"));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko-a/preview/update", {}]]));
  await waitFor(() => expect(button(/Hapus salinan toko-a\.lab/).disabled).toBe(false));
  fireEvent.click(button(/Hapus salinan toko-a\.lab/));
  const dialog = within(screen.getByRole("dialog"));
  fireEvent.change(dialog.getByRole("textbox"), { target: { value: "toko-a" } });
  fireEvent.click(dialog.getByRole("button", { name: "Hapus salinan" }));
  await waitFor(() => expect(location.hash).toBe("#/website/toko/cabang"));
  expect(posts[1]).toEqual(["/api/sites/toko-a/preview/remove", { confirm: "toko-a" }]);
});

it("the page of a copy: nothing changes it while a job is busy with it", async () => {
  api[LIST] = { ...list, copies: [{ ...copy, state: "updating", job: 3 }] };
  render(<CopyPage name="toko-a" parent="toko" />);
  await screen.findByText(/belum bisa dibuka sampai selesai/);
  expect(screen.getAllByRole("button").map((x) => x.textContent)).toEqual(["Lihat log"]);
  cleanup();
  api[LIST] = { ...list, copies: [{ ...copy, old: true }] };
  render(<CopyPage name="toko-a" parent="toko" />);
  fireEvent.click(await screen.findByRole("button", { name: "Tandai masih dipakai" }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko-a/preview/keep", {}]]));
});

it("a public address for a copy with real data names whose data that is", async () => {
  api["/api/sites/toko-a/public"] = { installed: true, ttl_default: 120, ttl_min: 5, ttl_max: 1440, tunnel: null, active_total: 0, real_data: "toko" };
  render(<PublicAccess name="toko-a" />);
  await screen.findByText(/berisi data asli dari toko\.lab/);
  fireEvent.click(screen.getByRole("checkbox", { name: /bisa melihat data asli toko\.lab/ }));
  fireEvent.click(button("Buka ke publik"));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko-a/public/on", { ttl_min: 120, ack: true, real_data: true }]]));
});

it("deleting a site names the copies that go with it", async () => {
  api["/api/sites/toko/folder"] = { dir: "/x/toko", kb: 1, ok: false, why: "none", users: [], keep: true, copies: ["toko-a", "toko-b"] };
  const gone = vi.fn();
  render(<RemoveSite name="toko" host="toko.lab" onClose={() => {}} onGone={gone} />);
  await screen.findByText("toko-b.lab");
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "toko" } });
  fireEvent.click(button("Hapus situs"));
  await waitFor(() => expect(gone).toHaveBeenCalled());
  expect(posts).toEqual([["/api/sites/toko/remove", { confirm: "toko", copies: ["toko-a", "toko-b"] }]]);
});

it("a copy has only the tabs that work for it, and nothing that belongs to its site", async () => {
  api["/api/sites/toko-a/settings"] = { kind: "php", model: null, system: false, laravel: true, folder: true, copy: { parent: "toko", branch: "feature/a", state: "ok" } };
  const tabs = () => screen.getAllByRole("tab").map((x) => x.textContent);
  render(<SiteDetail name="toko-a" start="config" />);
  await screen.findByText("Salinan ini");
  expect(tabs()).toEqual(["Umum", ".env", "Trafik", "Publik", "Log"]);
  expect(screen.queryByRole("button", { name: /Kloning|Hapus toko-a/ })).toBeNull();
  expect(gets.filter((u) => u.includes("/uptime"))).toEqual([]);
  cleanup();
  setRole("operator", ["view", "copies"]);
  render(<SiteDetail name="toko-a" />);
  await screen.findByText("Salinan ini");
  expect(tabs()).toEqual(["Umum", "Trafik", "Log"]);
});

it("the list of sites marks a copy, does not count it, and shows its own state", async () => {
  const site = { mode: "php", target: "", php: "8.4", system: false, enabled: true, http: 200, ms: 1, ssl_days: 90 };
  api["/api/sites"] = { sites: [{ ...site, name: "toko", host: "toko.lab" }, { ...site, name: "toko-a", host: "toko-a.lab", http: 0, copy: { parent: "toko", branch: "feature/a", state: "failed" } }] };
  render(<SiteList />);
  const row = (await screen.findByRole("link", { name: "toko-a.lab" })).closest("tr")!;
  for (const s of ["Salinan", "Cabang feature/a dari toko", "Gagal diperbarui"]) expect(row.textContent).toContain(s);
  expect(row.textContent).not.toContain("Jeda");
  expect(text()).toContain("1 dari 1 situs Anda aktif");
});
