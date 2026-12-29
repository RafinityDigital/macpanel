// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import { setRole } from "../../role";

const posts: [string, unknown][] = [];
let dbDown = false;
vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (p: string) => {
    if (p === "/api/accounts") return { accounts: [{ name: "budi", role: "operator", access: { sites: ["toko"], dbs: [] }, created: 1, display_name: "", avatar: "" }] };
    if (p === "/api/sites") return { sites: [{ name: "toko", system: false }, { name: "blog", system: false }, { name: "panel", system: true }, { name: "toko-a", system: false, copy: { parent: "toko" } }] };
    if (dbDown) throw new Error("mati");
    return { databases: { mariadb: ["toko_db", "dev"], pgsql: [] }, system: ["dev"] };
  },
  post: async (p: string, b: unknown) => { posts.push([p, b]); return { name: "budi" }; },
}));
import Users from "../../pages/Users";
import { rank, PAGES } from "../search/model";
import { mayOpen } from "../../role";

beforeEach(() => { setLang("id"); setRole("admin"); posts.length = 0; dbDown = false; });
afterEach(cleanup);

it("an operator is saved with the chosen sites and databases, and not without a site", async () => {
  render(<Users />);
  fireEvent.click(await screen.findByRole("button", { name: /^Kelola/ }));
  const box = within(await screen.findByRole("dialog"));
  const save = () => box.getByRole<HTMLButtonElement>("button", { name: "Simpan peran" });
  const toko = await box.findByLabelText<HTMLInputElement>("toko");
  expect([toko.checked, save().disabled, box.queryByLabelText("panel"), box.queryByLabelText("mariadb/dev"), box.queryByLabelText("toko-a")]).toEqual([true, true, null, null, null]); // a test copy comes with its site
  fireEvent.click(toko);
  expect(save().disabled).toBe(true);
  fireEvent.click(box.getByLabelText("blog"));
  fireEvent.click(box.getByLabelText("mariadb/toko_db"));
  fireEvent.click(save());
  await waitFor(() => expect(posts).toEqual([["/api/accounts/budi/role", { role: "operator", sites: ["blog"], dbs: ["mariadb/toko_db"] }]]));
});

it("sites can be chosen while no database server runs", async () => {
  dbDown = true;
  render(<Users />);
  fireEvent.click(await screen.findByRole("button", { name: /^Kelola/ }));
  expect(await screen.findByLabelText("blog")).toBeTruthy();
  expect(screen.getByText("Belum ada database.")).toBeTruthy();
});

it("an operator only finds the pages that open for them", () => {
  const open = PAGES.filter((p) => !p.admin && mayOpen(p.hash.split("/")[1], "operator")).map((p) => p.id);
  expect(open).toEqual(["p-website", "p-database", "p-profil", "p-keamanan", "p-dokumen"]);
  expect(rank(PAGES, "firewall", "operator").every((h) => open.includes(h.item.id))).toBe(true);
  expect([mayOpen("pengguna", "viewer"), mayOpen("pengguna", "admin"), mayOpen("waf", "operator")]).toEqual([false, true, false]);
});
