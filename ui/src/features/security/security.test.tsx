// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { refreshAll } from "../../refresh";

const posts: { path: string; body: unknown }[] = [];
let data: Record<string, unknown> = {};
vi.mock("../../api", () => ({
  get: async (p: string) => data[p.split("?")[0]],
  post: async (path: string, body: unknown) => {
    posts.push({ path, body });
    return { revoked: 2 };
  },
  getRole: () => "admin",
  errText: String,
  fmtTime: (n: number) => `T${n}`,
}));
import SessionsCard from "./SessionsCard";
import PanelAccessCard from "./PanelAccessCard";

afterEach(() => {
  cleanup();
  posts.length = 0;
});

const sess = (o: Record<string, unknown>) => ({ id: 1, browser: "Chrome", os: "Linux", ip: "100.64.0.20", device: "laptop", created: 1, last_seen: 2, expires: 3, current: false, ...o });

describe("kartu Sesi aktif", () => {
  it("sesi ini ditandai dan tidak punya tombol Keluarkan; sesi lain bisa dikeluarkan lewat konfirmasi", async () => {
    data = { "/api/me/sessions": { sessions: [sess({ id: 1, current: true }), sess({ id: 2, browser: "", os: "", ip: "192.168.1.9", device: "" })], tailnet_error: null, idle_minutes: 30 } };
    render(<SessionsCard />);
    await waitFor(() => expect(document.querySelectorAll("tbody tr").length).toBe(2));
    const [mine, other] = [...document.querySelectorAll("tbody tr")];
    expect(mine.textContent).toMatch(/Perangkat ini|This device/);
    expect(mine.querySelector("button")).toBeNull();
    expect(other.textContent).toContain("-"); // browser tidak dikenal: tidak ditebak
    expect(other.textContent).toContain("192.168.1.9");
    fireEvent.click(other.querySelector("button")!);
    const dialog = await screen.findByRole("dialog");
    fireEvent.click([...dialog.querySelectorAll("button.btn-danger")][0]);
    await waitFor(() => expect(posts).toEqual([{ path: "/api/me/sessions/revoke", body: { id: 2 } }]));
  });
  it("tanpa sesi lain: tombol keluarkan semua tidak tampil", async () => {
    data = { "/api/me/sessions": { sessions: [sess({ current: true })], tailnet_error: null, idle_minutes: 30 } };
    render(<SessionsCard />);
    await waitFor(() => expect(document.querySelectorAll("tbody tr").length).toBe(1));
    expect(document.querySelector(".card-head button")).toBeNull();
  });
});

const dev = (o: Record<string, unknown>) => ({ name: "x", dns: "", os: "linux", ips: ["100.64.0.9"], online: true, self: false, allowed: false, partial: false, client: false, ...o });
const access = (o: Record<string, unknown> = {}) => ({
  mode: "devices",
  host: "panel.test",
  sha: "abc",
  exists: true,
  custom: 0,
  devices: [dev({ name: "mini", self: true, allowed: true, ips: ["100.64.0.10"] }), dev({ name: "laptop", allowed: true, client: true, ips: ["100.64.0.20"] }), dev({ name: "phone", ips: ["100.64.0.30"] })],
  others: [],
  client_ip: "100.64.0.20",
  client_device: "laptop",
  client_local: false,
  tailnet_error: null,
  backups: 0,
  ...o,
});
const box = (name: string) => [...document.querySelectorAll<HTMLLIElement>("li.sec-pick")].find((l) => l.textContent!.includes(name))!.querySelector("input")!;
const saveBtn = () => document.querySelector<HTMLButtonElement>(".sec-foot .btn-primary")!;

describe("kartu Perangkat yang boleh membuka panel", () => {
  it("Mac mini terkunci tercentang; mencabut perangkat yang sedang dipakai menonaktifkan Simpan dengan alasan", async () => {
    data = { "/api/security/panel-access": access() };
    render(<PanelAccessCard />);
    await waitFor(() => expect(document.querySelectorAll("li.sec-pick").length).toBe(3));
    const miniRow = [...document.querySelectorAll("li.sec-pick")].find((l) => l.textContent!.includes("mini"))!;
    expect(miniRow.querySelector("input")).toBeNull(); // selalu diizinkan: ikon kunci, bukan kotak centang
    expect(miniRow.textContent).toMatch(/Selalu diizinkan|Always allowed/);
    expect(saveBtn().disabled).toBe(true); // belum ada perubahan
    fireEvent.click(box("phone"));
    expect(saveBtn().disabled).toBe(false);
    fireEvent.click(box("laptop"));
    expect(saveBtn().disabled).toBe(true);
    expect(document.querySelector(".sec-foot [role=status]")!.textContent).toMatch(/laptop/);
    fireEvent.click(box("laptop"));
    fireEvent.click(saveBtn());
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toMatch(/mini/);
    fireEvent.click(dialog.querySelector<HTMLButtonElement>(".btn-primary")!);
    await waitFor(() => expect(posts).toEqual([{ path: "/api/security/panel-access", body: { ips: ["100.64.0.20", "100.64.0.30"], sha: "abc", enable: false } }]));
  });
  it("centang yang belum disimpan tidak hilang saat data dimuat ulang", async () => {
    data = { "/api/security/panel-access": access() };
    render(<PanelAccessCard />);
    await waitFor(() => expect(document.querySelectorAll("li.sec-pick").length).toBe(3));
    fireEvent.click(box("phone"));
    data = { "/api/security/panel-access": access({ sha: "baru" }) };
    await act(async () => { await refreshAll(); });
    expect(box("phone").checked).toBe(true);
    expect(saveBtn().disabled).toBe(false);
    fireEvent.click(document.querySelector<HTMLButtonElement>(".sec-foot .row-end .btn:not(.btn-primary)")!); // Batalkan perubahan
    expect(box("phone").checked).toBe(false);
  });
  it("belum aktif: tombol Aktifkan, semua perangkat tercentang, dan peringatan jelas", async () => {
    data = { "/api/security/panel-access": access({ mode: "tailnet", exists: false, sha: "", devices: access().devices.map((d) => ({ ...d, allowed: true })) }) };
    render(<PanelAccessCard />);
    await waitFor(() => expect(saveBtn()).toBeTruthy());
    expect(saveBtn().textContent).toMatch(/Aktifkan|Enable/);
    expect(saveBtn().disabled).toBe(false);
    expect(box("phone").checked).toBe(true);
    expect(document.body.textContent).toMatch(/Belum aktif|Not enabled/);
  });
  it("tailnet tidak terbaca atau config tak dikenal: tidak bisa diubah", async () => {
    data = { "/api/security/panel-access": access({ tailnet_error: "timeout" }) };
    render(<PanelAccessCard />);
    await waitFor(() => expect(document.querySelector("fieldset")).toBeTruthy());
    expect(document.querySelector<HTMLFieldSetElement>("fieldset")!.disabled).toBe(true);
    expect(document.querySelector(".sec-foot")).toBeNull();
    cleanup();
    data = { "/api/security/panel-access": access({ mode: "unknown" }) };
    render(<PanelAccessCard />);
    await waitFor(() => expect(document.body.textContent).toMatch(/Tidak dikenali|Not recognized/));
    expect(document.querySelector(".sec-foot")).toBeNull();
  });
});
