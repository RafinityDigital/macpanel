// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import type { EgressSource } from "./egressModel";
import type { ProxyServer, ServerList } from "./serverModel";

let list: ServerList;
let fail: Record<string, unknown>;
const posts: { path: string; body: Record<string, unknown> }[] = [];
vi.mock("../../api", () => ({
  get: async () => list,
  post: async (path: string, body: Record<string, unknown>) => {
    posts.push({ path, body });
    if (fail[path]) { const e = fail[path]; delete fail[path]; throw e; }
    return path.endsWith("/delay") ? { ...list, servers: list.servers.map((s, i) => ({ ...s, ok: true, ms: 500 - i })) } : {};
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : "gagal"),
  fmtTime: (n: number) => `jam-${n}`,
}));

import AccountForm from "./AccountForm";
import ServerPicker, { SERVER_PAGE } from "./ServerPicker";

const sv = (i: number, o: Partial<ProxyServer> = {}): ProxyServer => ({ key: `k${i}`, name: `SG ${i}`, type: i % 2 ? "trojan" : "vless", host: "***.example.com", ms: null, ok: null, insecure: "", plain: false, blocked: false, ...o });
const SRC: EgressSource = { id: "akun", kind: "proxy", port: 40300, alive: true, running: true, installed: true, mode: "sub", count: 40, pick: "auto", updated: 5, usage: { used: 1024, total: 4096, expire: 4_000_000_000 }, skipped: { type: 3 }, tls: "verify" };
const LINK = "trojan://rahasia@a.example:443#SG";
const box = () => screen.getByLabelText("Akun atau langganan") as HTMLTextAreaElement;
const go = () => screen.getByRole("button", { name: "Tambahkan dan sambungkan" }) as HTMLButtonElement;
const paste = (v: string) => fireEvent.change(box(), { target: { value: v } });

beforeEach(() => {
  setLang("id");
  fail = {};
  posts.length = 0;
  list = { id: "akun", pick: "auto", now: "k1", running: true, servers: Array.from({ length: 40 }, (_, i) => sv(i + 1)) };
});
afterEach(cleanup);

describe("AccountForm", () => {
  it("menyimpan lalu langsung menyambungkan", async () => {
    const close = vi.fn();
    render(<AccountForm taken={[]} onClose={close} />);
    expect(go().disabled).toBe(true);
    paste(LINK);
    fireEvent.click(go());
    await waitFor(() => expect(close).toHaveBeenCalledWith({ tone: "ok", text: expect.stringContaining("tersambung") }));
    expect(posts).toEqual([{ path: "/api/egress/sources", body: { kind: "proxy", id: "proxy", accounts: LINK, tls: "ask", allow_http: false } }, { path: "/api/egress/proxy/start", body: {} }]);
  });

  it("server yang tidak menjawab: tersimpan, alasannya disampaikan", async () => {
    fail["/api/egress/proxy/start"] = new Error("server tidak menjawab");
    const close = vi.fn();
    render(<AccountForm taken={[]} onClose={close} />);
    paste(LINK);
    fireEvent.click(go());
    await waitFor(() => expect(close).toHaveBeenCalledWith({ tone: "bad", text: expect.stringMatching(/tersimpan, tetapi belum tersambung[^]*tidak menjawab/) }));
  });

  it("sertifikat: tidak pernah dilewati tanpa pilihan, dan bawaannya tetap diperiksa", async () => {
    fail["/api/egress/sources"] = { data: { output: "lab: 1 dari 2 server meminta sertifikat TLS tidak diperiksa; pilih dulu: tetap diperiksa, atau izinkan tanpa pemeriksaan" } };
    render(<AccountForm taken={[]} onClose={vi.fn()} />);
    paste(LINK);
    fireEvent.click(go());
    const q = await screen.findByRole("radiogroup");
    expect(q.textContent).toContain("1 dari 2 server");
    const [verify, insecure] = within(q).getAllByRole("radio") as HTMLInputElement[];
    expect([verify.checked, insecure.checked]).toEqual([true, false]);
    fireEvent.click(insecure);
    paste(LINK + "x"); // isi lain: izin tadi tidak ikut terbawa
    expect(screen.queryByRole("radiogroup")).toBeNull();
    fireEvent.click(go());
    await waitFor(() => expect(posts.filter((p) => p.path === "/api/egress/sources").map((p) => p.body.tls)).toEqual(["ask", "ask"]));
  });

  it("izin eksplisit dikirim apa adanya", async () => {
    fail["/api/egress/sources"] = { data: { output: "lab: 1 dari 1 server meminta sertifikat TLS tidak diperiksa; pilih dulu: tetap diperiksa, atau izinkan tanpa pemeriksaan" } };
    render(<AccountForm taken={[]} onClose={vi.fn()} />);
    paste(LINK);
    fireEvent.click(go());
    fireEvent.click(within(await screen.findByRole("radiogroup")).getAllByRole("radio")[1]);
    fireEvent.click(go());
    await waitFor(() => expect(posts[1]?.body.tls).toBe("insecure"));
  });

  it("langganan http terkunci sampai disetujui", async () => {
    render(<AccountForm taken={[]} onClose={vi.fn()} />);
    paste("http://sub.example/x");
    expect(go().disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(go());
    await waitFor(() => expect(posts[0]?.body.allow_http).toBe(true));
  });

  it("nama yang sudah dipakai ditolak sebelum dikirim", () => {
    render(<AccountForm taken={["proxy"]} onClose={vi.fn()} />);
    paste(LINK);
    expect(go().disabled).toBe(true);
    expect(screen.getByText(/sudah dipakai/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Nama koneksi/), { target: { value: "lain" } });
    expect(go().disabled).toBe(false);
  });
});

describe("ServerPicker", () => {
  const run = vi.fn(async (_k: string, call: () => Promise<unknown>) => { await call(); return true; });
  const show = async (s: EgressSource = SRC) => {
    render(<ServerPicker s={s} busy="" run={run} />);
    await screen.findByText("Otomatis");
  };

  it("ratusan server dipecah per halaman dan bisa dicari", async () => {
    await show();
    expect(screen.getAllByRole("listitem")).toHaveLength(SERVER_PAGE);
    fireEvent.change(screen.getByLabelText("Cari server"), { target: { value: "SG 37" } });
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Pilih SG 37" }));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/egress/akun/pick", body: { server: "k37" } }]));
  });

  it("menampilkan masa berlaku, kuota, yang dilewati, dan server yang dipakai", async () => {
    await show();
    const text = document.body.textContent!;
    expect(text).toContain("jam-5");
    expect(text).toContain("Berlaku sampai");
    expect(text).toMatch(/3 server tidak dipakai\. Jenis akun/);
    expect(within(screen.getByText("SG 1").closest("li")!).getByText("Aktif")).toBeTruthy();
  });

  it("saringan jenis: satu Semua, lalu tiap jenis yang ada", async () => {
    await show();
    const tabs = within(screen.getByRole("group", { name: "Saring menurut jenis" })).getAllByRole("button").map((b) => b.textContent!.replace(/\d+/, "").trim());
    expect(tabs).toEqual(["Semua", "Trojan", "VLESS"]);
  });

  it("uji jeda mengurutkan dari yang tercepat", async () => {
    await show();
    fireEvent.click(screen.getByRole("button", { name: "Uji jeda semua" }));
    await waitFor(() => expect(screen.getAllByRole("listitem")[0].textContent).toContain("SG 40"));
    expect(screen.getAllByRole("listitem")[0].textContent).toContain("461 ms");
  });

  it("berhenti: uji terkunci dengan alasan; akun tempelan tidak punya tombol perbarui", async () => {
    list.running = false;
    await show({ ...SRC, running: false, alive: false, mode: "links" });
    expect((screen.getByRole("button", { name: "Uji jeda semua" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Jalankan koneksi ini/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Perbarui langganan" })).toBeNull();
    expect(screen.queryByText("Aktif")).toBeNull();
  });

  it("server dengan alamat ditolak tidak bisa dipilih; izin sertifikat selalu terlihat", async () => {
    list.servers = [sv(1, { blocked: true }), sv(2, { insecure: "allowed" }), sv(3, { insecure: "refused", plain: true })];
    await show({ ...SRC, tls: "insecure" });
    expect((screen.getByRole("button", { name: "Pilih SG 1" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Sertifikat tidak diperiksa.")).toBeTruthy();
    expect(screen.getByText(/tetap diperiksa\./)).toBeTruthy();
    expect(screen.getByText(/Tanpa enkripsi/)).toBeTruthy();
    expect(screen.getByText(/sesuai izin Anda/)).toBeTruthy();
  });
});
