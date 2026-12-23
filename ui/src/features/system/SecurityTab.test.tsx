// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const posts: { path: string; body: unknown }[] = [];
const data: Record<string, unknown> = {};
let onPost: (path: string) => void = () => {};
vi.mock("../../api", async (orig) => ({
  ...(await orig<object>()),
  get: async (p: string) => {
    const v = data[p];
    if (v instanceof Error) throw v;
    return structuredClone(v);
  },
  post: async (path: string, body: unknown) => {
    posts.push({ path, body });
    onPost(path);
    return {};
  },
}));

import { refreshAll } from "../../refresh";
import SecurityTab from "./SecurityTab";

const item = (o: Record<string, unknown>) => ({ key: "x:1", proc: "x", pid: 1, port: 1, bind: "*", scope: "all", system: false, lan_reachable: true, service: "", hidden: false, status: "flagged", ...o });
const helper = (o: Record<string, unknown> = {}) => ({ installed: true, reachable: true, version: 1, outdated: false, pf_enabled: true, active: [21118], pending: null, error: "", ...o });
const fw = (h: Record<string, unknown> = {}, ports = [{ port: 21118, mode: "tailnet" }]) => ({ helper: helper(h), rustdesk_legacy: false, ports, port_tertulis_diblokir: ports.map((p) => p.port), install_cmd: "lab firewall install", protected_any: [22], protected_none: [443], max_revert: 600 });
const opt = (value: string, is_default = false) => ({ value, is_default });

const card = (title: string) => screen.getByRole("heading", { level: 2, name: title }).closest<HTMLElement>("section")!;
const row = (name: string) => screen.getByText(name, { selector: "strong" }).closest("tr")!;

beforeEach(() => {
  posts.length = 0;
  onPost = () => {};
  data["/api/exposure"] = {
    now: { at: 1, lan_ip: "192.0.2.10", errors: [] }, stale: false, allowed: ["?:22"], defaults: ["?:22"], findings: 1, confirm_samples: 2, interval: 300, can_edit: true,
    items: [
      item({ key: "?:22", proc: "?", port: 22, bind: "?", hidden: true, service: "ssh", status: "allowed" }),
      item({ key: "mailpit:8025", proc: "mailpit", port: 8025 }),
      item({ key: "rustdesk:21118", proc: "RustDesk", port: 21118, pf_guarded: true, status: "guarded" }),
      item({ key: "redis:6379", proc: "redis", port: 6379, bind: "127.0.0.1", scope: "loopback", lan_reachable: null, status: "loopback" }),
    ],
  };
  data["/api/firewall"] = fw();
  data["/api/sys/security"] = { firewall: true, ssh: { password_auth: opt("no"), root_login: opt("no"), kbd_interactive: opt("no"), unreadable: [] } };
});
afterEach(cleanup);

describe("tab Firewall & port", () => {
  it("port yang aturannya berlaku tampil Diblokir, SSH terdaftar tanpa tombol blokir", async () => {
    render(<SecurityTab />);
    await waitFor(() => expect(row("RustDesk").textContent).toContain("Diblokir"));
    await waitFor(() => expect(row("SSH").textContent).toContain("Login butuh kunci"));
    expect(row("SSH").textContent).toContain("Tidak ada aturan yang memblokirnya");
    expect(within(row("SSH")).queryByRole("button")).toBeNull();
    expect(within(row("RustDesk")).queryByRole("button")).toBeNull();
    expect(screen.getByText("1 layanan lain hanya bisa dibuka dari Mac ini")).toBeTruthy();
  });

  it("Blokir dari LAN: dialog, satu permintaan, barisnya berubah jadi Diblokir dan hasilnya mendapat fokus", async () => {
    render(<SecurityTab />);
    const btn = await screen.findByRole("button", { name: "Blokir port 8025 dari jaringan rumah" });
    onPost = () => { data["/api/firewall"] = fw({ active: [8025, 21118] }, [{ port: 8025, mode: "tailnet" }, { port: 21118, mode: "tailnet" }]); };
    fireEvent.click(btn);
    const dlg = screen.getByRole("dialog");
    expect(dlg.textContent).toContain("mailpit");
    expect(posts).toEqual([]);
    fireEvent.click(within(dlg).getByRole("button", { name: "Blokir" }));
    await waitFor(() => expect(row("mailpit").textContent).toContain("Diblokir"));
    expect(posts).toEqual([{ path: "/api/firewall/rules", body: { port: 8025, mode: "tailnet", revert_after: 0 } }]);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement?.textContent).toContain("Port 8025 sekarang diblokir");
  });

  it("blokir yang gagal: dialog tetap terbuka dengan sebabnya, baris tidak berubah", async () => {
    render(<SecurityTab />);
    onPost = () => { throw new Error("helper menolak"); };
    fireEvent.click(await screen.findByRole("button", { name: "Blokir port 8025 dari jaringan rumah" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Blokir" }));
    expect((await screen.findByRole("alert")).textContent).toContain("helper menolak");
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(row("mailpit").textContent).toContain("Perlu perhatian");
  });

  it("tombol Pertahankan tetap ada dan bekerja walau semua muat ulang gagal", async () => {
    data["/api/firewall"] = fw({ pending: { until: Date.now() / 1000 + 50 } });
    render(<SecurityTab />);
    const keep = await screen.findByRole("button", { name: "Pertahankan" });
    // paling atas di tab: waktunya terbatas, dan di ponsel kartu port ada jauh di bawah
    expect(keep.compareDocumentPosition(document.querySelector(".card")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(document.activeElement!.contains(keep)).toBe(true);
    for (const p of Object.keys(data)) data[p] = new Error("putus");
    await act(async () => { await refreshAll(); });
    expect(screen.getAllByRole("alert").length).toBeGreaterThanOrEqual(3); // ketiga kartu melaporkan gagal memuat
    fireEvent.click(screen.getByRole("button", { name: "Pertahankan" }));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/firewall/confirm", body: {} }]));
  });

  it("aturan yang tidak berlaku menyebut langkah berikutnya", async () => {
    data["/api/firewall"] = fw({ active: [] }, [{ port: 21118, mode: "tailnet" }]);
    render(<SecurityTab />);
    await screen.findByText(/^Aturan bertanda Tidak berlaku/);
    expect(within(card("Port yang diblokir")).getByText("lab firewall install", { selector: "code" })).toBeTruthy(); // bisa disalin, bukan di tengah kalimat
  });

  it.each([
    ["helper belum terpasang", { installed: false, reachable: false, active: [] }, /aktif setelah helper firewall terpasang/],
    ["pf mati", { pf_enabled: false }, /firewall paket macOS \(pf\) mati/],
  ])("tombol Blokir tidak hilang saat %s: mati, dengan sebabnya", async (_n, h, why) => {
    data["/api/firewall"] = fw(h, []);
    render(<SecurityTab />);
    const btn = await screen.findByRole<HTMLButtonElement>("button", { name: "Blokir port 8025 dari jaringan rumah" });
    expect(btn.disabled).toBe(true);
    expect(document.getElementById(btn.getAttribute("aria-describedby")!)!.textContent).toMatch(why);
    expect(within(row("SSH")).queryByRole("button")).toBeNull();
  });

  it("blokir semua perangkat selalu dikirim dengan pembatalan otomatis 60 detik", async () => {
    render(<SecurityTab />);
    fireEvent.click(await screen.findByRole("button", { name: "Tambah aturan" }));
    fireEvent.change(screen.getByLabelText("Port"), { target: { value: "8080" } });
    fireEvent.change(screen.getByLabelText("Blokir dari"), { target: { value: "none" } });
    expect(card("Port yang diblokir").textContent).toContain("60 detik");
    fireEvent.click(screen.getByRole("button", { name: "Blokir" }));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/firewall/rules", body: { port: 8080, mode: "none", revert_after: 60 } }]));
  });

  it("port 22 ditolak di formulir, dan 443 hanya boleh dari jaringan rumah", async () => {
    render(<SecurityTab />);
    fireEvent.click(await screen.findByRole("button", { name: "Tambah aturan" }));
    const go = () => screen.getByRole<HTMLButtonElement>("button", { name: "Blokir" });
    fireEvent.change(screen.getByLabelText("Port"), { target: { value: "22" } });
    expect(go().disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Port"), { target: { value: "443" } });
    expect(go().disabled).toBe(false);
    fireEvent.change(screen.getByLabelText("Blokir dari"), { target: { value: "none" } });
    expect(go().disabled).toBe(true);
  });

  it("status SSH gagal dibaca: dua kartu lain tetap tampil", async () => {
    data["/api/sys/security"] = new Error("gagal baca");
    render(<SecurityTab />);
    await waitFor(() => expect(row("mailpit")).toBeTruthy());
    expect(within(card("Login SSH")).getByRole("alert")).toBeTruthy();
    expect(row("SSH").textContent).not.toContain("kunci"); // tidak tahu, jadi tidak menjanjikan
  });
});
