// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import { setRole } from "../../role";
import type { Role } from "./model";

let roles: Role[] = [];
let sites: { name: string; system: boolean; isolate: string }[] = [];
const posts: [string, any][] = [];
vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (p: string) => {
    if (p === "/api/roles") return { roles };
    if (p === "/api/accounts") return { accounts: [{ name: "sari", role: "frontend", access: { sites: ["toko"], dbs: [] }, created: 1, display_name: "Sari", avatar: "" }, { name: "intan", role: "magang", access: { sites: ["toko"], dbs: [] }, created: 1, display_name: "", avatar: "" }] };
    if (p === "/api/sites") return { sites };
    return { databases: { mariadb: ["toko_db"] }, system: [] };
  },
  post: async (p: string, b: any) => {
    posts.push([p, b]);
    if (p === "/api/roles/frontend") Object.assign(roles.find((r) => r.id === "frontend")!, b);
    return { id: "konten", name: "x" };
  },
}));
import Users from "../../pages/Users";

const role = (id: string, name: string, o: Partial<Role> = {}): Role => ({ id, seed: "", name, desc: "", on: true, fixed: false, rights: ["view"], users: [], ...o });
beforeEach(() => {
  setLang("id");
  setRole("admin");
  posts.length = 0;
  location.hash = "";
  sites = [{ name: "toko", system: false, isolate: "on" }, { name: "blog", system: false, isolate: "off" }, { name: "profil", system: false, isolate: "no" }];
  roles = [
    role("admin", "", { fixed: true }),
    role("viewer", "", { fixed: true }),
    role("pengelola", "Pengelola", { rights: ["view", "deploy", "env", "hook", "dbBackup"] }),
    role("frontend", "Frontend", { desc: "Salinan uji", rights: ["view", "copies"], users: [{ name: "sari", display_name: "Sari" }] }),
    role("magang", "Magang", { on: false, users: [{ name: "intan", display_name: "" }] }),
  ];
});
afterEach(cleanup);

const right = (name: string) => screen.getByRole<HTMLButtonElement>("switch", { name });
const state = (name: string) => [right(name).getAttribute("aria-checked"), right(name).disabled];
const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>("button", { name });
const open = async (sub: string, tab = "") => { render(<Users sub={sub} tab={tab} />); await screen.findByRole("heading", { name: "Selalu khusus admin" }); };
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const why = (b: HTMLElement) => document.getElementById(b.getAttribute("aria-describedby")!)!.textContent;

it("a row of the list opens or copies a role and nothing else; only Read-only of the built-in ones can be copied", async () => {
  render(<Users sub="peran" />);
  const acts = async (name: string) => within((await screen.findByRole("link", { name })).closest("tr")!).queryAllByRole("link").slice(1).map((b) => b.textContent!.trim().split(" ")[0]);
  expect([await acts("Admin"), await acts("Hanya-baca"), await acts("Pengelola"), await acts("Magang")]).toEqual([["Lihat"], ["Lihat", "Salin"], ["Ubah", "Salin"], ["Ubah", "Salin"]]);
  expect(screen.queryByRole("button", { name: /^(Nonaktifkan|Hapus)/ })).toBeNull();
  expect(screen.getByRole("link", { name: /^Salin\s*Pengelola$/ }).getAttribute("href")).toBe("#/pengguna/peran-baru/pengelola");
});

it("without the right to view sites the other Website rights are off and say why; they come back with it, and a database right stays", async () => {
  await open("peran", "pengelola");
  const view = right("Lihat situs, log, dan trafik");
  expect([state("Deploy"), state("Backup dan restore")]).toEqual([["true", false], ["true", false]]);
  fireEvent.click(view);
  expect([state("Deploy"), state("Webhook"), state("Backup dan restore")]).toEqual([["false", true], ["false", true], ["true", false]]);
  expect(why(right("Deploy"))).toMatch(/ikut mati/);
  fireEvent.click(view);
  expect([state("Deploy"), state("Webhook")]).toEqual([["true", false], ["true", false]]);
  expect(button("Simpan").disabled).toBe(true); // back to what is saved: nothing to save
});

it("a webhook needs Deploy: it goes off with it, says why, and comes back with it", async () => {
  await open("peran", "pengelola");
  fireEvent.click(right("Deploy"));
  expect([state("Webhook"), state("Isi .env")]).toEqual([["false", true], ["true", false]]);
  expect(why(right("Webhook"))).toMatch(/Webhook ikut mati/);
  fireEvent.click(button("Simpan"));
  await waitFor(() => expect(posts.at(-1)![1].rights).toEqual(["view", "env", "dbBackup"]));
});

it("nothing is sent before Save, which says how many accounts it reaches; leaving with unsaved changes asks first", async () => {
  await open("peran", "frontend");
  fireEvent.click(right("Deploy"));
  expect(posts).toEqual([]);
  expect(screen.getByText("Belum disimpan").parentElement!.textContent).toMatch(/1 akun/);
  fireEvent.click(screen.getByRole("link", { name: "Semua peran" }));
  expect((await screen.findByRole("dialog")).textContent).toMatch(/belum disimpan/);
  fireEvent.click(button("Tetap di sini"));
  fireEvent.click(button("Simpan"));
  await waitFor(() => expect(posts).toEqual([["/api/roles/frontend", { name: "Frontend", desc: "Salinan uji", rights: ["view", "copies", "deploy"] }]]));
  await waitFor(() => expect(screen.queryByText("Belum disimpan")).toBeNull());
});

it("disabling names the accounts that are shut out; a role in use is not deleted but leads to its accounts", async () => {
  await open("peran", "frontend");
  fireEvent.click(button("Nonaktifkan"));
  expect(screen.getByRole("dialog").textContent).toMatch(/Sari @sari/);
  expect(posts).toEqual([]);
  fireEvent.click(button("Batal"));
  fireEvent.click(button("Hapus"));
  const box = within(screen.getByRole("dialog"));
  expect(box.queryByRole("button", { name: /^Hapus/ })).toBeNull();
  fireEvent.click(box.getByRole("button", { name: /^Ganti peran/ }));
  expect(location.hash).toBe("#/pengguna");
  expect(posts).toEqual([]);
});

it("a new role needs a free name and at least one right, says what is missing, and exists only after Create role", async () => {
  await open("peran-baru");
  const create = () => button("Buat peran");
  expect([create().disabled, why(create())]).toEqual([true, "Belum lengkap: nama, minimal satu hak."]);
  type("Nama", "frontend ");
  expect([screen.getByLabelText("Nama").getAttribute("aria-invalid"), why(screen.getByLabelText("Nama")), why(create())]).toEqual(["true", "Sudah ada peran bernama frontend.", "Belum lengkap: nama yang belum dipakai, minimal satu hak."]);
  type("Nama", "Konten");
  expect(why(create())).toBe("Belum lengkap: minimal satu hak.");
  fireEvent.click(right("Lihat situs, log, dan trafik"));
  expect(posts).toEqual([]);
  fireEvent.click(create());
  await waitFor(() => expect(posts).toEqual([["/api/roles", { name: "Konten", desc: "", rights: ["view"] }]]));
  await waitFor(() => expect(location.hash).toBe("#/pengguna/peran"));
});

it("cancelling a new role sends nothing, and asks first once something is filled in", async () => {
  await open("peran-baru");
  type("Nama", "Konten");
  fireEvent.click(screen.getByRole("link", { name: "Batal" }));
  fireEvent.click(await screen.findByRole("button", { name: "Buang perubahan" }));
  await waitFor(() => expect(location.hash).toBe("#/pengguna/peran"));
  expect(posts).toEqual([]);
});

it("a copy starts with the rights of its role; another start replaces changed switches only after asking", async () => {
  await open("peran-baru", "pengelola");
  const from = screen.getByLabelText<HTMLSelectElement>("Mulai dari");
  expect([...from.options].map((o) => o.textContent)).toEqual(["Kosong", "Salin Hanya-baca", "Salin Pengelola", "Salin Frontend", "Salin Magang"]);
  expect([from.value, state("Deploy"), state("Salinan uji")]).toEqual(["pengelola", ["true", false], ["false", false]]);
  type("Mulai dari", "frontend"); // nothing changed yet: no question
  expect([screen.queryByRole("dialog"), state("Deploy"), state("Salinan uji")]).toEqual([null, ["false", false], ["true", false]]);
  fireEvent.click(right("Antrean"));
  type("Mulai dari", "pengelola");
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Batal" }));
  expect([from.value, state("Antrean")]).toEqual(["frontend", ["true", false]]);
  type("Mulai dari", "");
  fireEvent.click(button("Ganti hak"));
  expect([from.value, right("Lihat situs, log, dan trafik").getAttribute("aria-checked")]).toEqual(["", "false"]);
});

it("an account gets one of the roles that are on; sites that are not isolated are marked, never blocked, and a role without database rights asks for none", async () => {
  render(<Users />);
  fireEvent.click(await screen.findByRole("button", { name: /^Kelola\s*sari$/ }));
  const box = within(await screen.findByRole("dialog"));
  expect(box.getAllByRole("option").map((o) => o.textContent)).toEqual(["Admin", "Hanya-baca", "Pengelola", "Frontend"]);
  const blog = await box.findByLabelText<HTMLInputElement>(/^blog\s*Belum terisolasi$/);
  expect([blog.disabled, box.getByLabelText<HTMLInputElement>(/^profil\s*Tidak bisa diisolasi$/).disabled]).toEqual([false, false]);
  expect(box.queryByLabelText(/^toko_db/)).toBeNull();
  fireEvent.change(box.getByLabelText("Peran"), { target: { value: "pengelola" } });
  expect(box.getByLabelText(/^toko_db\s*MariaDB$/)).toBeTruthy();
});

it("an account whose role is off says so in the list, and keeps that role in its form until another one is chosen", async () => {
  render(<Users />);
  const intan = (await screen.findByRole("button", { name: /^Kelola\s*intan$/ })).closest("tr")!;
  expect(intan.textContent).toMatch(/Peran nonaktif/);
  fireEvent.click(within(intan).getByRole("button"));
  const box = within(await screen.findByRole("dialog"));
  expect(box.getByLabelText<HTMLSelectElement>("Peran").selectedOptions[0].textContent).toBe("Magang (nonaktif)");
});

it("adding an account shows what the role may do, says what is missing, and sends the full name only when it is filled in", async () => {
  render(<Users />);
  fireEvent.click(await screen.findByRole("button", { name: "Tambah pengguna" }));
  const box = within(await screen.findByRole("dialog"));
  const create = box.getByRole<HTMLButtonElement>("button", { name: "Buat akun" });
  expect([create.disabled, why(create)]).toEqual([true, "Belum lengkap: nama pengguna."]);
  fireEvent.change(box.getByLabelText("Peran"), { target: { value: "pengelola" } });
  expect(box.getByText("Yang boleh dilakukan").closest("summary")!.textContent).toMatch(/5 hak, 2 berisiko/);
  const name = box.getByLabelText("Nama pengguna");
  fireEvent.change(name, { target: { value: "sari" } });
  expect([name.getAttribute("aria-invalid"), why(name)]).toEqual(["true", "Sudah ada akun bernama sari."]);
  fireEvent.change(name, { target: { value: "raka" } });
  expect(why(create)).toBe("Belum lengkap: situs atau database.");
  await box.findByLabelText("toko");
  const need = () => box.getByText("Pilih minimal satu situs atau database.").className;
  expect(need()).toMatch(/field-err/);
  fireEvent.click(box.getByLabelText("toko"));
  expect([need().includes("field-err"), create.disabled]).toEqual([false, false]); // the line stays, or the list would jump
  fireEvent.change(box.getByLabelText("Nama lengkap (opsional)"), { target: { value: " Raka Pratama " } });
  fireEvent.click(create);
  await waitFor(() => expect(posts).toEqual([["/api/accounts", { name: "raka", display_name: "Raka Pratama", role: "pengelola", sites: ["toko"], dbs: [] }]]));
});

it("a long list can be searched; what the search hides stays chosen, and the buttons only touch what is shown", async () => {
  sites = ["toko", ...[1, 2, 3, 4, 5, 6].map((i) => `cabang-${i}`)].map((name) => ({ name, system: false, isolate: "on" }));
  render(<Users />);
  fireEvent.click(await screen.findByRole("button", { name: /^Kelola\s*sari$/ }));
  const box = within(await screen.findByRole("dialog"));
  const find = await box.findByRole("searchbox", { name: /Situs untuk akun ini/ });
  const status = () => box.getAllByRole("status")[0].textContent;
  expect(status()).toBe("1 dari 7 dipilih");
  fireEvent.change(find, { target: { value: "cabang" } });
  fireEvent.click(box.getByRole("button", { name: /^Pilih hasil ini/ }));
  expect(status()).toBe("7 dari 7 dipilih. 1 di antaranya tidak tampil karena pencarian.");
  fireEvent.click(box.getByRole("button", { name: /^Kosongkan hasil ini/ }));
  fireEvent.keyDown(find, { key: "Escape" }); // clears the search and leaves the dialog open
  expect([box.getByLabelText<HTMLInputElement>("toko").checked, status()]).toEqual([true, "1 dari 7 dipilih"]);
  fireEvent.click(box.getByRole("button", { name: /^Kosongkan/ }));
  expect([status(), box.getByRole<HTMLButtonElement>("button", { name: "Simpan peran" }).disabled]).toEqual(["0 dari 7 dipilih", true]);
});

it("an example role reads in the language of the reader, and keeps doing so when something else of it is saved", async () => {
  roles.push(role("r7", "", { seed: "deploy", rights: ["view", "deploy"] }));
  setLang("en");
  render(<Users sub="peran" tab="r7" />);
  expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Deploy");
  expect([screen.getByLabelText<HTMLInputElement>("Name").value, screen.getByLabelText<HTMLInputElement>("Description (optional)").value]).toEqual(["Deploy", "Runs deploys and checks the result."]);
  expect(button("Save").disabled).toBe(true); // the words of the dictionary are not a change
  act(() => setLang("id"));
  expect([screen.getByLabelText<HTMLInputElement>("Keterangan (opsional)").value, button("Simpan").disabled]).toEqual(["Menjalankan deploy dan melihat hasilnya.", true]);
  act(() => setLang("en"));
  fireEvent.click(screen.getByRole("switch", { name: "Test copies" }));
  fireEvent.click(button("Save"));
  await waitFor(() => expect(posts).toEqual([["/api/roles/r7", { name: "", desc: "", rights: ["view", "deploy", "copies"] }]]));
});

it("another name for an example role is sent, and a name that the panel uses itself is not taken", async () => {
  roles.push(role("r6", "", { seed: "manager" }), role("r7", "", { seed: "deploy", rights: ["view", "deploy"] }));
  roles.splice(2, 1);
  await open("peran", "r7");
  type("Nama", "Manager"); // what the other example is called for somebody who reads English
  expect([button("Simpan").disabled, document.body.textContent!.includes("Nama Manager dipakai panel sendiri")]).toEqual([true, true]);
  for (const kept of ["operator", "Read-only", "VIEWER"]) { type("Nama", kept); expect(button("Simpan").disabled, kept).toBe(true); }
  type("Nama", "Rilis");
  fireEvent.click(button("Simpan"));
  await waitFor(() => expect(posts).toEqual([["/api/roles/r7", { name: "Rilis", desc: "", rights: ["view", "deploy"] }]]));
});

it("the list shows the example roles with the words of the dictionary", async () => {
  roles.push(role("r6", "", { seed: "manager" }));
  roles.splice(2, 1);
  render(<Users sub="peran" />);
  const row = (await screen.findByRole("link", { name: "Pengelola" })).closest("tr")!;
  expect(row.textContent).toContain("Mengurus situs dan databasenya, termasuk config dan .env.");
});
