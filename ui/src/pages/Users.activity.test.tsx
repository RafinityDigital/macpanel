// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

let accounts: unknown[] = [];
let role = "admin";
let gets = 0;
const posts: string[] = [];
vi.mock("../api", () => ({ getRole: () => role, get: async () => { gets++; return { accounts }; }, post: async (u: string) => { posts.push(u); return {}; }, errText: String, fmtTime: (n: number) => `T${n}` }));
vi.mock("./DbUsers", () => ({ SecretDialog: () => null }));
import Users from "./Users";

const acc = (o: Record<string, unknown>) => ({ name: "ani", role: "admin", disabled: false, totp_on: true, must_change: false, created: 1, self: false, display_name: "", avatar: "", ...o });
const row = (name: string) => screen.queryAllByRole("row").find((r) => r.querySelector(".user-who")?.textContent?.includes(name));
const line = (name: string) => row(name)?.querySelector(".user-activity")?.textContent ?? null;
afterEach(cleanup);

describe("Users page: account activity", () => {
  it("shows the last sign-in and the number of active sessions; an account that has never signed in is explained", async () => {
    accounts = [acc({ name: "ani", last_login: 1700, sessions: 2 }), acc({ name: "budi", last_login: 0, sessions: 0 })];
    render(<Users />);
    await waitFor(() => expect(line("ani")).toBeTruthy());
    expect(line("ani")).toMatch(/T1700/);
    expect(line("ani")).toMatch(/2/);
    expect(line("budi")).toMatch(/^(Never|Belum pernah)$/);
    expect(line("budi")).not.toMatch(/session|sesi/i);
  });
  it("every account says in its own row who it is, what it may do, and whether something needs attention", async () => {
    accounts = [
      acc({ name: "ani", self: true }),
      acc({ name: "budi", display_name: "Budi S", role: "operator", totp_on: false, access: { sites: ["toko", "blog"], dbs: ["toko_db"] } }),
      acc({ name: "cici", role: "viewer", must_change: true }),
      acc({ name: "dodi", role: "operator", disabled: true, must_change: true, access: { sites: ["blog"], dbs: [] } }),
    ];
    render(<Users />);
    await waitFor(() => expect(row("ani")).toBeTruthy());
    const cells = (name: string) => [...row(name)!.children].map((c) => (c.querySelector(".user-who") ?? c).textContent!); // without the initials in the avatar
    expect(cells("ani")[0]).toMatch(/^ani(You|Anda)$/); // without a display name the account name is not shown twice
    expect(row("ani")!.querySelector("a")?.getAttribute("href")).toBe("#/profil");
    expect(row("ani")!.querySelector("button")).toBeNull();
    expect(cells("budi")[0]).toBe("Budi S@budi");
    expect(cells("budi")[1]).toMatch(/^Operator(2 sites, 1 database|2 situs, 1 database)$/);
    expect(cells("budi")[2]).toMatch(/^(Active|Aktif)$/);
    expect(cells("budi")[3]).toMatch(/^(Off|Mati)$/);
    expect(cells("cici")[2]).toMatch(/Temporary password|sandi sementara/);
    expect(cells("dodi")[1]).toMatch(/^Operator(1 site|1 situs)$/);
    expect(cells("dodi")[2]).toMatch(/^(Disabled|Nonaktif)$/); // a disabled account cannot sign in, so that comes before the password
  });
  it("Manage says what each action does before it is pressed, for an account that is on and one that is off", async () => {
    accounts = [acc({ name: "ani", totp_on: false }), acc({ name: "budi", disabled: true })];
    render(<Users />);
    await waitFor(() => expect(row("ani")).toBeTruthy());
    const parts = () => [...screen.getByRole("dialog").querySelectorAll(".user-part")].map((p) => [p.querySelector("h3")!.textContent, p.querySelector("p")!.textContent!, p.querySelector("button")?.textContent ?? ""]);
    fireEvent.click(row("ani")!.querySelector("button")!);
    expect(parts()).toHaveLength(4);
    expect(parts().every(([, desc]) => desc.length > 20)).toBe(true);
    expect(parts()[1][2]).toBe(""); // 2FA that is off can only be turned on by its owner
    expect(parts()[2][2]).toMatch(/^(Disable account|Nonaktifkan akun)$/);
    fireEvent.click(screen.getByRole("dialog").querySelector("button[aria-label]")!);
    fireEvent.click(row("budi")!.querySelector("button")!);
    expect(parts()[1][2]).toMatch(/^(Turn off 2FA|Matikan 2FA)$/);
    expect(parts()[2][2]).toMatch(/^(Enable account|Aktifkan akun)$/);
  });
  it("an old server without the new fields: no error and no NaN/undefined on the screen", async () => {
    accounts = [acc({ name: "ani" })];
    render(<Users />);
    await waitFor(() => expect(line("ani")).toBeTruthy());
    expect(line("ani")).not.toMatch(/undefined|NaN/);
  });
  it("read-only: says that this is only for admins, without a request that is sure to be refused and without an Add button", () => {
    role = "viewer";
    gets = 0;
    render(<Users />);
    expect(document.body.textContent).toMatch(/Hanya admin|Only an admin/);
    expect(document.querySelectorAll("button")).toHaveLength(0);
    expect(gets).toBe(0);
    role = "admin";
  });
  it("turning off 2FA of another account names the consequence first; Cancel sends nothing", async () => {
    accounts = [acc({ name: "ani" })];
    render(<Users />);
    await waitFor(() => expect(line("ani")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /Kelola|Manage/ }));
    const open = () => fireEvent.click(screen.getByRole("button", { name: /^(Matikan 2FA|Turn off 2FA)$/ }));
    open();
    expect(posts).toEqual([]);
    expect(screen.getByRole("dialog").textContent).toMatch(/recovery code-nya dihapus|recovery codes are deleted/);
    expect(document.activeElement?.textContent).toMatch(/recovery code-nya dihapus|recovery codes are deleted/); // the focus does not fall to <body>
    fireEvent.click(screen.getByRole("button", { name: /^(Batal|Cancel)$/ }));
    expect(document.activeElement?.textContent).toMatch(/^(Matikan 2FA|Turn off 2FA)$/);
    open();
    expect(posts).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: /^(Matikan 2FA|Turn off 2FA)$/ }));
    await waitFor(() => expect(posts).toEqual(["/api/accounts/ani/2fa-off"]));
    // The result sticks to the list card: at the top of the page the message would be off a phone screen as soon as there are more than a few accounts.
    await waitFor(() => expect(document.querySelector(".card .act-note")?.textContent).toMatch(/ani/));
  });
});
