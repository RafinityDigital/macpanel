// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const LINE = `MACPANEL-PROXY v1 user=macpanel-proxy port=22 hostkey=SHA256:${"A".repeat(43)}`;
const T = 1_800_000_000;
const vps = { id: "vps", kind: "ssh", port: 40100, alive: true, running: true, host: "vps.example", ssh_port: 22, user: "ubuntu", why: "", since: T, last_down: null, check: null };
let status: { active: string; sources: Record<string, unknown>[]; pending: unknown[] };
const posts: { path: string; body: unknown }[] = [];
let fail: Record<string, string> = {};
let onFinish = () => {};
const warp = { installed: true, cli: true, registered: true, state: "disconnected", mode: "proxy", mode_raw: "", mode_safe: true, proxy_alive: false, safe_modes: ["proxy"], proxy_url: "", sysproxy: { enabled: false, services: [], guard: false, bypass: [] } };
vi.mock("../../api", () => ({
  get: async (p: string) => {
    if (p === "/api/egress") return status;
    if (p === "/api/warp") return warp;
    if (p.startsWith("/api/warp/apps")) return { apps: [] };
    if (p === "/api/doh") return new Promise(() => {}); // kartu Perlindungan tidak diuji di sini
    return { id: "vps-sg", host: "vps.example", ssh_port: 22, user: "macpanel-proxy", setup: "PERINTAH-SIAP", undo: "PERINTAH-BATAL" };
  },
  post: async (path: string, body: unknown) => {
    posts.push({ path, body });
    if (path.endsWith("/finish")) onFinish();
    if (fail[path]) throw new Error(fail[path]);
    return {};
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
  fmtTime: (n: number) => `jam-${n}`,
}));

import ProxyTab from "./ProxyTab";

const btn = (re: RegExp) => screen.getByRole("button", { name: re }) as HTMLButtonElement;
const start = async () => {
  render(<ProxyTab />);
  fireEvent.click(await screen.findByRole("button", { name: /^(Tambah koneksi|Add connection)$/ }));
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "ssh" } });
};
const address = async () => {
  await start();
  fireEvent.change(screen.getByLabelText(/^(Nama koneksi|Connection name)$/), { target: { value: "vps-sg" } });
  fireEvent.change(screen.getByLabelText(/^(Alamat host|Host address)$/), { target: { value: "vps.example" } });
  fireEvent.click(btn(/Buat kunci|Create key/));
  await screen.findByText("PERINTAH-SIAP");
};
const paste = (v: string) => fireEvent.change(screen.getByLabelText(/^(Baris hasil|Result line)/), { target: { value: v } });

describe("panduan VPS", () => {
  beforeEach(() => {
    status = { active: "vps", sources: [vps], pending: [] };
    posts.length = 0;
    fail = {};
    onFinish = () => {};
  });
  afterEach(cleanup);

  it("alamat -> perintah -> tempel hasil; baris yang belum lengkap tidak bisa dikirim", async () => {
    await address();
    expect(posts[0]).toEqual({ path: "/api/egress-vps", body: { id: "vps-sg", host: "vps.example", ssh_port: 22 } });
    const go = btn(/Cocokkan|Verify/);
    paste(LINE.slice(0, 60));
    expect(go.disabled).toBe(true);
    expect(screen.getByRole("alert")).toBeTruthy();
    paste(LINE);
    expect(go.disabled).toBe(false);
    fireEvent.click(go);
    await waitFor(() => expect(posts[1]).toEqual({ path: "/api/egress-vps/vps-sg/finish", body: { result: LINE } }));
    await waitFor(() => expect(screen.queryByText("PERINTAH-SIAP")).toBeNull());
    expect(screen.getByText(/^vps-sg (tersambung|is connected)/)).toBeTruthy();
  });

  it("sidik jari berbeda: panduan tetap terbuka dengan alasannya dan tempelannya", async () => {
    await address();
    fail["/api/egress-vps/vps-sg/finish"] = "TIDAK cocok";
    paste(LINE);
    fireEvent.click(btn(/Cocokkan|Verify/));
    expect(await screen.findByText("TIDAK cocok")).toBeTruthy();
    expect(screen.getByText("PERINTAH-SIAP")).toBeTruthy();
    expect(btn(/Cocokkan|Verify/).disabled).toBe(false);
  });

  it("tersimpan tetapi tunnel gagal: panduan selesai, alasannya tetap tampil", async () => {
    await address();
    fail["/api/egress-vps/vps-sg/finish"] = "belum tersambung";
    onFinish = () => {
      status = { ...status, sources: [vps, { ...vps, id: "vps-sg", alive: false, why: "key_rejected", managed: true }] };
    };
    paste(LINE);
    fireEvent.click(btn(/Cocokkan|Verify/));
    await waitFor(() => expect(screen.queryByText("PERINTAH-SIAP")).toBeNull());
    expect(screen.getByText("belum tersambung")).toBeTruthy();
    expect(await screen.findByText(/^(VPS menolak kunci|The VPS refused the key)/)).toBeTruthy();
  });

  it("isi manual tetap ada", async () => {
    await start();
    fireEvent.click(btn(/Isi manual|Fill in manually/));
    expect(screen.getByLabelText(/Jalur kunci privat|Private key path/)).toBeTruthy();
    expect(screen.getByLabelText(/Sidik jari|fingerprint/)).toBeTruthy();
  });

  it("penyiapan yang belum selesai bisa dilanjutkan", async () => {
    status.pending = [{ id: "vps-sg", host: "vps.example", ssh_port: 22 }];
    render(<ProxyTab />);
    fireEvent.click(await screen.findByRole("button", { name: /^(Lanjutkan|Continue)$/ }));
    expect(await screen.findByText("PERINTAH-SIAP")).toBeTruthy();
    expect(posts).toEqual([]);
  });

  it("kartu: waktu putus perkiraan ditandai, akses internal terbuka diberi penjelasan", async () => {
    status.sources = [{ ...vps, last_down: 5, down_approx: true, check: { via: "203.0.*.*", country: "SG", ms: 42, at: T, internal: { loopback: "open", metadata: "blocked" } } }];
    render(<ProxyTab />);
    fireEvent.click(await screen.findByRole("button", { name: /^(Rincian|Details for) vps$/ }));
    expect(await screen.findByText(/^(sebelum|before) jam-5$/)).toBeTruthy();
    expect(screen.getByText(/^(Singapura|Singapore)$/)).toBeTruthy();
    expect(screen.getByText(/^(Terbuka|Open)$/)).toBeTruthy();
    expect(screen.getByText(/pembatas|has no limits/)).toBeTruthy();
  });

  it("menghapus sumber dari panduan menyertakan perintah pembatalan untuk VPS", async () => {
    status = { active: "warp", sources: [{ ...vps, id: "vps-sg", managed: true }], pending: [] };
    render(<ProxyTab />);
    fireEvent.click(await screen.findByRole("button", { name: /^(Rincian|Details for) vps-sg$/ }));
    fireEvent.click(btn(/^(Hapus|Remove) vps-sg$/));
    expect(await screen.findByText("PERINTAH-BATAL")).toBeTruthy();
  });
});
