// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import { setRole } from "../../role";
import type { Role } from "./model";

let roles: Role[] = [];
const posts: [string, any][] = [];
vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (p: string) => {
    if (p === "/api/roles") return { roles };
    if (p === "/api/accounts") return { accounts: [{ name: "sari", role: "frontend", access: { sites: ["toko"], dbs: [] }, created: 1, display_name: "Sari", avatar: "" }, { name: "intan", role: "magang", access: { sites: ["toko"], dbs: [] }, created: 1, display_name: "", avatar: "" }] };
    if (p === "/api/sites") return { sites: [{ name: "toko", system: false, isolate: "on" }, { name: "blog", system: false, isolate: "off" }, { name: "profil", system: false, isolate: "no" }] };
    return { databases: { mariadb: ["toko_db"] }, system: [] };
  },
  post: async (p: string, b: any) => {
    posts.push([p, b]);
    if (p === "/api/roles/frontend") Object.assign(roles.find((r) => r.id === "frontend")!, b);
    return { id: "konten", name: "x" };
  },
}));
import Users from "../../pages/Users";

const role = (id: string, name: string, o: Partial<Role> = {}): Role => ({ id, name, desc: "", on: true, fixed: false, rights: ["view"], users: [], ...o });
beforeEach(() => {
  setLang("id");
  setRole("admin");
  posts.length = 0;
  location.hash = "";
  roles = [
    role("admin", "", { fixed: true }),
    role("viewer", "", { fixed: true }),
    role("kelola", "Kelola", { rights: ["view", "deploy", "env", "dbBackup"] }),
    role("frontend", "Frontend", { desc: "Salinan uji", rights: ["view", "copies"], users: [{ name: "sari", display_name: "Sari" }] }),
    role("magang", "Magang", { on: false, users: [{ name: "intan", display_name: "" }] }),
  ];
});
afterEach(cleanup);

const row = async (name: string) => within((await screen.findByRole("link", { name })).closest("tr")!);
const right = (name: string) => screen.getByRole<HTMLButtonElement>("switch", { name });
const page = async (id: string) => { render(<Users sub="peran" tab={id} />); await screen.findByRole("heading", { name: "Selalu khusus admin" }); };

it("built-in roles can be looked at; only Read-only can be copied, and neither can be changed or deleted", async () => {
  render(<Users sub="peran" />);
  const buttons = async (r: string) => (await row(r)).queryAllByRole("button").map((b) => b.textContent!.trim().split(" ")[0]);
  expect((await row("Admin")).getByRole("link", { name: /^Lihat/ })).toBeTruthy();
  expect([await buttons("Admin"), await buttons("Hanya-baca"), await buttons("Kelola"), await buttons("Magang")]).toEqual([[], ["Salin"], ["Salin", "Nonaktifkan", "Hapus"], ["Salin", "Aktifkan", "Hapus"]]);
});

it("without the right to view sites the other Website rights are off and say why; they come back with it, and a database right stays", async () => {
  await page("kelola");
  const view = right("Lihat situs, log, dan trafik");
  expect([right("Deploy").getAttribute("aria-checked"), right("Backup dan restore").getAttribute("aria-checked")]).toEqual(["true", "true"]);
  fireEvent.click(view);
  expect([right("Deploy").getAttribute("aria-checked"), right("Deploy").disabled, right("Backup dan restore").getAttribute("aria-checked")]).toEqual(["false", true, "true"]);
  expect(document.getElementById(right("Deploy").getAttribute("aria-describedby")!)!.textContent).toMatch(/ikut mati/);
  fireEvent.click(view);
  expect([right("Deploy").getAttribute("aria-checked"), right("Deploy").disabled]).toEqual(["true", false]);
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Simpan" }).disabled).toBe(true); // back to what is saved: nothing to save
});

it("nothing is sent before Save, which says how many accounts it reaches; leaving with unsaved changes asks first", async () => {
  await page("frontend");
  fireEvent.click(right("Deploy"));
  expect(posts).toEqual([]);
  expect(screen.getByText("Belum disimpan").parentElement!.textContent).toMatch(/1 akun/);
  fireEvent.click(screen.getByRole("link", { name: "Semua peran" }));
  expect(screen.getByRole("dialog").textContent).toMatch(/belum disimpan/);
  fireEvent.click(screen.getByRole("button", { name: "Tetap di sini" }));
  fireEvent.click(screen.getByRole("button", { name: "Simpan" }));
  await waitFor(() => expect(posts).toEqual([["/api/roles/frontend", { name: "Frontend", desc: "Salinan uji", rights: ["view", "copies", "deploy"] }]]));
  await waitFor(() => expect(screen.queryByText("Belum disimpan")).toBeNull());
});

it("disabling names the accounts that are shut out; a role in use is not deleted but leads to its accounts", async () => {
  render(<Users sub="peran" />);
  fireEvent.click((await row("Frontend")).getByRole("button", { name: /^Nonaktifkan/ }));
  expect(screen.getByRole("dialog").textContent).toMatch(/Sari @sari/);
  expect(posts).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Batal" }));
  fireEvent.click((await row("Frontend")).getByRole("button", { name: /^Hapus/ }));
  const box = within(screen.getByRole("dialog"));
  expect(box.queryByRole("button", { name: /^Hapus/ })).toBeNull();
  fireEvent.click(box.getByRole("button", { name: /^Ganti peran/ }));
  expect(location.hash).toBe("#/pengguna");
  expect(posts).toEqual([]);
});

it("a new role starts empty or from another one, and not with a name that is taken", async () => {
  render(<Users sub="peran" />);
  await screen.findByRole("link", { name: "Frontend" });
  fireEvent.click(screen.getByRole("button", { name: "Buat peran" }));
  const box = within(screen.getByRole("dialog"));
  expect(box.getAllByRole("option").map((o) => o.textContent)).toEqual(["Kosong", "Salin Hanya-baca", "Salin Kelola", "Salin Frontend", "Salin Magang"]);
  fireEvent.change(box.getByLabelText("Nama"), { target: { value: "frontend " } });
  expect(box.getByRole<HTMLButtonElement>("button", { name: "Buat peran" }).disabled).toBe(true);
  fireEvent.change(box.getByLabelText("Nama"), { target: { value: "Konten" } });
  fireEvent.change(box.getByLabelText("Mulai dari"), { target: { value: "kelola" } });
  fireEvent.click(box.getByRole("button", { name: "Buat peran" }));
  await waitFor(() => expect(location.hash).toBe("#/pengguna/peran/konten"));
  expect(posts).toEqual([["/api/roles", { name: "Konten", from: "kelola" }]]);
});

it("an account gets one of the roles that are on; sites that are not isolated are marked, never blocked, and a role without database rights asks for none", async () => {
  render(<Users />);
  fireEvent.click(await screen.findByRole("button", { name: /^Kelola\s*sari$/ }));
  const box = within(await screen.findByRole("dialog"));
  expect(box.getAllByRole("option").map((o) => o.textContent)).toEqual(["Admin", "Hanya-baca", "Kelola", "Frontend"]);
  const blog = await box.findByLabelText<HTMLInputElement>(/^blog\s*Belum terisolasi$/);
  expect([blog.disabled, box.getByLabelText<HTMLInputElement>(/^profil\s*Tidak bisa diisolasi$/).disabled]).toEqual([false, false]);
  expect(box.queryByLabelText("mariadb/toko_db")).toBeNull();
  fireEvent.change(box.getByLabelText("Peran"), { target: { value: "kelola" } });
  expect(box.getByLabelText("mariadb/toko_db")).toBeTruthy();
});

it("an account whose role is off says so in the list, and keeps that role in its form until another one is chosen", async () => {
  render(<Users />);
  const intan = (await screen.findByRole("button", { name: /^Kelola\s*intan$/ })).closest("tr")!;
  expect(intan.textContent).toMatch(/Peran nonaktif/);
  fireEvent.click(within(intan).getByRole("button"));
  const box = within(await screen.findByRole("dialog"));
  expect(box.getByLabelText<HTMLSelectElement>("Peran").selectedOptions[0].textContent).toBe("Magang (nonaktif)");
});
