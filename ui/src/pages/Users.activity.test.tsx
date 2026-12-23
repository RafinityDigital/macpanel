// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, waitFor } from "@testing-library/react";

let accounts: unknown[] = [];
let role = "admin";
let gets = 0;
vi.mock("../api", () => ({ getRole: () => role, get: async () => { gets++; return { accounts }; }, post: async () => ({}), errText: String, fmtTime: (n: number) => `T${n}` }));
vi.mock("./DbUsers", () => ({ SecretDialog: () => null }));
import Users from "./Users";

const acc = (o: Record<string, unknown>) => ({ name: "ani", role: "admin", disabled: false, totp_on: true, must_change: false, created: 1, self: false, display_name: "", avatar: "", ...o });
const line = (name: string) => [...document.querySelectorAll("li.user-row")].find((l) => l.textContent!.includes(`@${name}`))?.querySelector(".user-activity")?.textContent ?? null;
afterEach(cleanup);

describe("halaman Pengguna: aktivitas akun", () => {
  it("menampilkan login terakhir dan jumlah sesi aktif; akun yang belum pernah login dijelaskan", async () => {
    accounts = [acc({ name: "ani", last_login: 1700, sessions: 2 }), acc({ name: "budi", last_login: 0, sessions: 0 })];
    render(<Users />);
    await waitFor(() => expect(line("ani")).toBeTruthy());
    expect(line("ani")).toMatch(/T1700/);
    expect(line("ani")).toMatch(/2/);
    expect(line("budi")).toMatch(/never signed in|Belum pernah login/);
    expect(line("budi")).not.toMatch(/session|sesi/i);
  });
  it("server lama tanpa field baru: tidak error dan tidak menampilkan NaN/undefined", async () => {
    accounts = [acc({ name: "ani" })];
    render(<Users />);
    await waitFor(() => expect(line("ani")).toBeTruthy());
    expect(line("ani")).not.toMatch(/undefined|NaN/);
  });
  it("hanya-baca: dijelaskan hanya untuk admin, tanpa permintaan yang pasti ditolak dan tanpa tombol Tambah", () => {
    role = "viewer";
    gets = 0;
    render(<Users />);
    expect(document.body.textContent).toMatch(/Hanya admin|Only an admin/);
    expect(document.querySelectorAll("button")).toHaveLength(0);
    expect(gets).toBe(0);
    role = "admin";
  });
});
