// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, waitFor } from "@testing-library/react";

let sizesReply: unknown = null;
let sizeCalls = 0;
vi.mock("../api", () => ({
  get: async (u: string) => {
    if (u === "/api/db") return { databases: { mariadb: [], mysql: ["untung_demo", "kosong"], pgsql: ["dev", "proj"] }, system: ["dev"] };
    if (u === "/api/db/sizes") {
      sizeCalls++;
      if (sizesReply instanceof Error) throw sizesReply;
      return sizesReply;
    }
    return { services: [] };
  },
  post: async () => ({}),
  upload: async () => ({}),
  errText: (e: unknown) => String(e),
  fmtTime: String,
}));
vi.mock("../data", () => ({ useServices: () => ({ data: { services: [] }, loading: false, error: "", reload: () => {} }) }));
vi.mock("../jobs", () => ({ trackJob: () => {}, useTrackedJobs: () => [], isActive: () => false }));
vi.mock("./DbUsers", () => ({ RootPasswords: () => null }));
vi.mock("./DbConfig", () => ({ default: () => null }));
vi.mock("./DbAccess", () => ({ default: () => null }));
vi.mock("./RedisBrowser", () => ({ default: () => null }));
vi.mock("../features/db/VersionSwitch", () => ({ VersionSwitch: () => null }));

import Databases from "./Databases";

const sizeOf = (name: string) => [...document.querySelectorAll("li.list-row")].find((l) => l.querySelector(".mono")?.textContent === name)?.querySelector(".db-size")?.textContent ?? null;

describe("daftar database menampilkan ukuran", () => {
  beforeEach(() => { sizesReply = null; sizeCalls = 0; });
  afterEach(cleanup);

  it("ukuran tiap database tampil di barisnya (nol juga tampil), per mesin", async () => {
    sizesReply = { sizes: { mariadb: {}, mysql: { untung_demo: 5783552, kosong: 0 }, pgsql: { dev: 7960243, proj: 123456789 } } };
    render(<Databases />);
    await waitFor(() => expect(sizeOf("untung_demo")).toMatch(/^5[.,]78 MB$/));
    expect(sizeOf("kosong")).toMatch(/^0/);
    expect(sizeOf("proj")).toMatch(/^123 MB$/);
  });

  it("ukuran dimuat ulang tiap daftar database berubah (setelah buat/hapus/restore angkanya tidak basi)", async () => {
    sizesReply = { sizes: { mariadb: {}, mysql: { untung_demo: 1 }, pgsql: {} } };
    render(<Databases />);
    await waitFor(() => expect(sizeOf("untung_demo")).toBeTruthy());
    expect(sizeCalls).toBeGreaterThanOrEqual(2);
  });

  it("ukuran gagal dibaca: daftar tetap tampil tanpa ukuran dan tanpa galat di layar", async () => {
    sizesReply = new Error("gagal membaca ukuran database");
    render(<Databases />);
    await waitFor(() => expect(document.body.textContent).toContain("untung_demo"));
    await new Promise((r) => setTimeout(r, 50));
    expect(document.querySelectorAll(".db-size")).toHaveLength(0);
    expect(document.body.textContent).not.toContain("gagal membaca ukuran");
  });

  it("nama database yang sama di dua mesin tidak saling menimpa ukuran", async () => {
    sizesReply = { sizes: { mariadb: {}, mysql: { untung_demo: 1048576 }, pgsql: { untung_demo: 5 * 1048576 } } };
    render(<Databases />);
    await waitFor(() => expect(sizeOf("untung_demo")).toBeTruthy());
    expect(sizeOf("untung_demo")).toMatch(/^1[.,]05 MB$/);
  });
});
