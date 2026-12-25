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
const line = (name: string) => [...document.querySelectorAll("li.user-row")].find((l) => l.textContent!.includes(`@${name}`))?.querySelector(".user-activity")?.textContent ?? null;
afterEach(cleanup);

describe("Users page: account activity", () => {
  it("shows the last sign-in and the number of active sessions; an account that has never signed in is explained", async () => {
    accounts = [acc({ name: "ani", last_login: 1700, sessions: 2 }), acc({ name: "budi", last_login: 0, sessions: 0 })];
    render(<Users />);
    await waitFor(() => expect(line("ani")).toBeTruthy());
    expect(line("ani")).toMatch(/T1700/);
    expect(line("ani")).toMatch(/2/);
    expect(line("budi")).toMatch(/never signed in|Belum pernah login/);
    expect(line("budi")).not.toMatch(/session|sesi/i);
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
    const open = () => fireEvent.click(screen.getByRole("button", { name: /mis\. ponsel hilang|lost phone/ }));
    open();
    expect(posts).toEqual([]);
    expect(screen.getByRole("dialog").textContent).toMatch(/recovery code-nya dihapus|recovery codes are deleted/);
    expect(document.activeElement?.textContent).toMatch(/recovery code-nya dihapus|recovery codes are deleted/); // the focus does not fall to <body>
    fireEvent.click(screen.getByRole("button", { name: /^(Batal|Cancel)$/ }));
    expect(document.activeElement?.textContent).toMatch(/mis\. ponsel hilang|lost phone/);
    open();
    expect(posts).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: /^(Matikan 2FA|Turn off 2FA)$/ }));
    await waitFor(() => expect(posts).toEqual(["/api/accounts/ani/2fa-off"]));
    // The result sticks to the list card: at the top of the page the message would be off a phone screen as soon as there are more than a few accounts.
    await waitFor(() => expect(document.querySelector(".card .act-note")?.textContent).toMatch(/ani/));
  });
});
