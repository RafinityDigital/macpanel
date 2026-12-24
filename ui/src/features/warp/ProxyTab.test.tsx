// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import type { EgressSource, EgressStatus } from "./egressModel";
import type { WarpStatus } from "./model";
import type { TunStatus } from "./tunModel";

const T = 1_800_000_000;
const warpUp: WarpStatus = {
  installed: true, cli: true, registered: true, state: "connected", reason: "", mode: "proxy", mode_raw: "WarpProxy", mode_safe: true, proxy_port: 40000, proxy_alive: true,
  sysproxy: { enabled: false, services: [{ service: "Wi-Fi", enabled: false, server: "", port: 0, foreign: false }], guard: false, bypass: ["*.lab"], auto_off: null, last_off: null },
  safe_modes: ["proxy", "doh", "dot"], proxy_url: "socks5://127.0.0.1:40000", docker_proxy_url: "",
};
const WARP: EgressSource = { id: "warp", kind: "warp", port: 40000, alive: true, running: true, check: null };
const VPS: EgressSource = { id: "vps", kind: "custom", port: 40200, alive: true, running: true, scheme: "http", host: "vps.example", up_port: 3128, check: { via: "203.0.*.*", at: T } };

let warp: WarpStatus;
let tun: TunStatus;
let answersInTrial = true;
let tunDown = false;
let tunReads = 0;
let eg: EgressStatus;
let apps: Record<string, unknown>[];
let ip: Record<string, unknown>;
let browsers: Record<string, unknown>[];
let fail: Record<string, string>;
/** Jawaban putus karena jaringan berpindah; efeknya (bila ada) tetap terjadi di server. */
let cut: Record<string, () => void>;
const gets: string[] = [];
const posts: { path: string; body: unknown }[] = [];
vi.mock("../../api", () => ({
  get: async (p: string) => {
    gets.push(p);
    if (fail[p]) throw new Error(fail[p]);
    if (p === "/api/warp") return warp;
    if (p === "/api/egress") return eg;
    if (p.startsWith("/api/warp/apps")) return { apps };
    if (p === "/api/doh") return { installed: true, enabled: false, provider: "cloudflare", providers: ["cloudflare", "quad9"], agent: false, guard: false, snippet: true, upstream_ok: false, system_ok: false, services: [{ name: "Wi-Fi", dns: [], ours: false }] };
    if (p === "/api/webrtc") return { browsers };
    if (p === "/api/tun") {
      if (tunDown && posts.length) { tunReads++; throw new Error("putus"); }
      return tun;
    }
    return {};
  },
  post: async (path: string, body: unknown) => {
    posts.push({ path, body });
    if (fail[path]) throw new Error(fail[path]);
    if (cut[path]) { cut[path](); throw new NetError("putus"); }
    if (path === "/api/warp/sysproxy") sys((body as { enabled: boolean }).enabled);
    if (path === "/api/tun/trial") tun = { ...tun, state: "trial", reason: "", left: 161, answers: answersInTrial, source: eg.active };
    if (path === "/api/tun/keep") tun = { ...tun, state: "on", left: 0 };
    if (path === "/api/tun/off") tun = { ...tun, state: "off", reason: "stopped" };
    return path === "/api/warp/ip" ? ip : {};
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
  fmtTime: (n: number) => `jam-${n}`,
}));

import ProxyTab from "./ProxyTab";
import { NetError } from "../../netError";
import { movePace } from "./moving";
import { pace } from "./turnOnAll";

/** Proxy sistem menyala lewat koneksi terpilih, atau mati. */
const sys = (on: boolean) => {
  const port = eg.sources.find((s) => s.id === eg.active)?.port ?? 0;
  warp = { ...warp, sysproxy: { ...warp.sysproxy, enabled: on, services: [{ service: "Wi-Fi", enabled: on, server: on ? "127.0.0.1" : "", port: on ? port : 0, foreign: false }] } };
};
const show = async () => {
  render(<ProxyTab />);
  await screen.findByRole("switch", { name: "Proxy" });
};
const card = (title: RegExp) => screen.getByRole("heading", { name: title }).closest("section, .card") as HTMLElement;
const statusCard = () => card(/^\s*Status$/);
const row = (name: string) => screen.getByText(name, { selector: "strong" }).closest("li") as HTMLElement;
const sw = () => screen.getByRole("switch", { name: "Proxy" }) as HTMLButtonElement;
const click = (name: RegExp | string, root: HTMLElement = document.body) => fireEvent.click(within(root).getByRole("button", { name }));
const openRow = (name: string) => {
  const b = within(row(name)).getByRole("button", { name: `Rincian ${name}` });
  if (b.getAttribute("aria-expanded") === "false") fireEvent.click(b);
};
const type = (word: string) => fireEvent.change(within(screen.getByRole("dialog")).getByPlaceholderText(word), { target: { value: word } });

beforeEach(() => {
  setLang("id");
  pace.ms = 0;
  movePace.ms = 0;
  cut = {};
  answersInTrial = true;
  tunDown = false;
  tunReads = 0;
  warp = structuredClone(warpUp);
  eg = { active: "vps", sources: [WARP, VPS] };
  tun = { installed: false, state: "absent", trial: 180 };
  apps = [];
  browsers = [{ id: "chrome", name: "Google Chrome", can_set: false, on: null, why: "" }, { id: "safari", name: "Safari", can_set: false, on: null, why: "" }];
  ip = { source: "vps", direct: { ip: "198.51.*.*", colo: "SIN", warp: "off", error: "" }, proxy: { ip: "203.0.*.*", colo: "SIN", warp: "off", error: "" }, hidden: true, unknown: false, at: T };
  fail = {};
  gets.length = posts.length = 0;
});
afterEach(() => { cleanup(); setLang("id"); });

describe("kartu Status", () => {
  it("mati: langsung tanpa proxy; koneksi terpilih netral, tanpa ancaman penjaga", async () => {
    eg.sources = [WARP, { ...VPS, alive: false, running: false }];
    await show();
    expect(within(statusCard()).getByText("Langsung, tanpa proxy")).toBeTruthy();
    expect(sw().getAttribute("aria-checked")).toBe("false");
    expect(sw().disabled).toBe(true);
    expect(row("vps").querySelectorAll(".chip")).toHaveLength(1);
    expect(row("vps").textContent).toMatch(/Berhenti.*Koneksi ini dipilih\. Proxy masih mati/);
    expect(within(row("vps")).queryByText("Dipakai")).toBeNull();
    expect(row("vps").textContent).not.toMatch(/penjaga/i);
  });

  it("menyala dan sehat: menyebut koneksi yang dipakai, IP tersamar, dan tidak pernah WARP", async () => {
    sys(true);
    await show();
    const s = statusCard();
    expect(within(s).getByText(/Keluar lewat: vps/)).toBeTruthy();
    expect(within(s).getByText("203.0.*.*")).toBeTruthy();
    expect(s.textContent).not.toMatch(/WARP/);
    expect(within(row("vps")).getByText("Dipakai")).toBeTruthy();
    fireEvent.click(sw());
    await waitFor(() => expect(posts).toEqual([{ path: "/api/warp/sysproxy", body: { enabled: false } }]));
    await within(statusCard()).findByText("Langsung, tanpa proxy");
  });

  it("menyala tetapi koneksinya mati: keadaan dan akibatnya jelas", async () => {
    sys(true);
    eg.sources = [WARP, { ...VPS, alive: false, running: true }];
    await show();
    const s = statusCard();
    expect(within(s).getByText("Tidak menjawab")).toBeTruthy();
    expect(within(s).getByRole("alert").textContent).toMatch(/vps tidak menjawab.*45 detik/);
    expect(sw().disabled).toBe(false);
  });

  it("dimatikan penjaga: menyebut waktu dan nama koneksinya", async () => {
    warp.sysproxy.auto_off = { at: 7 };
    await show();
    expect(within(statusCard()).getByText(/penjaga pukul jam-7 karena vps/)).toBeTruthy();
  });

  it("tidak ada yang dipilih: sakelar terkunci dengan petunjuk, tidak jatuh ke WARP yang sehat", async () => {
    eg.active = null;
    ip = { ...ip, source: null, hidden: false, unknown: true, proxy: { ip: "", colo: "", warp: "", error: "belum ada koneksi" } };
    await show();
    expect(sw().disabled).toBe(true);
    expect(document.getElementById(sw().getAttribute("aria-describedby")!)!.textContent).toMatch(/Pilih koneksi dulu/);
    expect(screen.queryByText("Dipilih")).toBeNull();
    click("Cek IP");
    expect(await within(statusCard()).findByText(/198\.51\.\*\.\*/)).toBeTruthy();
    expect(within(statusCard()).queryByText(/Tidak bisa dipastikan|belum ada koneksi/)).toBeNull();
  });

  it("Cek IP membandingkan langsung dan koneksi terpilih; saat proxy mati dikatakan masih langsung", async () => {
    await show();
    click("Cek IP");
    expect(await within(statusCard()).findByText("Lewat vps")).toBeTruthy();
    expect(within(statusCard()).getByText(/aplikasi masih keluar tanpa proxy/)).toBeTruthy();
    expect(posts).toEqual([{ path: "/api/warp/ip", body: {} }]);
  });

  it("proxy lain di macOS tidak disebut 'tanpa proxy'", async () => {
    warp.sysproxy.services = [{ service: "Wi-Fi", enabled: false, server: "kantor", port: 3128, foreign: true }];
    await show();
    expect(within(statusCard()).getByText(/proxy lain di pengaturan macOS/)).toBeTruthy();
    expect(within(statusCard()).queryByText("Langsung, tanpa proxy")).toBeNull();
  });
});

describe("kartu Koneksi", () => {
  it("memilih koneksi yang siap; yang belum tersambung terkunci", async () => {
    warp.state = "disconnected";
    eg.active = null;
    await show();
    expect((within(row("Cloudflare WARP")).getByRole("button", { name: "Pilih Cloudflare WARP" }) as HTMLButtonElement).disabled).toBe(true);
    click("Pilih vps");
    await waitFor(() => expect(posts).toEqual([{ path: "/api/egress/vps/use", body: {} }]));
  });

  it("hal khusus WARP hanya ada di rinciannya; mode tidak aman membukanya sendiri", async () => {
    await show();
    expect(screen.queryByLabelText("Mode WARP")).toBeNull();
    openRow("Cloudflare WARP");
    expect(within(row("Cloudflare WARP")).getByLabelText("Mode WARP")).toBeTruthy();
    cleanup();
    warp = { ...warp, mode: "warp", mode_raw: "Warp", mode_safe: false, state: "disconnected" };
    await show();
    const r = row("Cloudflare WARP");
    expect(within(r).getByText("Tidak diatur panel")).toBeTruthy();
    expect(within(r).getByText(/bisa memutus Tailscale/)).toBeTruthy();
    expect((within(r).getByRole("button", { name: "Sambungkan WARP" }) as HTMLButtonElement).disabled).toBe(true);
    expect(statusCard().textContent).not.toMatch(/WARP/);
  });

  it("WARP tersambung hanya DNS tidak dianggap siap", async () => {
    warp.mode = "doh";
    eg.active = "warp";
    await show();
    expect(sw().disabled).toBe(true);
  });

  it("WARP belum terpasang: tidak ada barisnya, ditawarkan di Tambah koneksi", async () => {
    warp = { ...warp, installed: false, cli: false, registered: false, state: "unavailable", proxy_alive: false };
    eg = { active: null, sources: [] };
    await show();
    expect(screen.queryByText("Cloudflare WARP", { selector: "strong" })).toBeNull();
    expect(screen.getByText("Belum ada koneksi")).toBeTruthy();
    expect(within(statusCard()).getByText(/^Belum ada koneksi\. Tambahkan satu di kartu Koneksi/)).toBeTruthy();
    click("Tambah koneksi");
    fireEvent.change(screen.getByLabelText("Jenis koneksi"), { target: { value: "warp" } });
    expect(screen.getByRole("link", { name: "ketentuan layanan" }).getAttribute("href")).toMatch(/^https:\/\/www\.cloudflare\.com\//);
    const go = screen.getByRole("button", { name: "Pasang WARP" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(document.querySelector("input[type=password]")!, { target: { value: "pw" } });
    fireEvent.click(go);
    await waitFor(() => expect(posts).toEqual([{ path: "/api/warp/install", body: { password: "pw" } }]));
    expect(await screen.findByText(/WARP terpasang dalam mode Proxy/)).toBeTruthy();
  });

  it("WARP yang sudah terpasang tidak ditawarkan lagi", async () => {
    await show();
    click("Tambah koneksi");
    expect(within(screen.getByLabelText("Jenis koneksi")).queryByText(/WARP/)).toBeNull();
  });

  it("pemasangan WARP yang terhenti sebelum terdaftar: diselesaikan dari panel, bukan dari aplikasi WARP", async () => {
    warp = { ...warp, registered: false, state: "unavailable", proxy_alive: false };
    eg = { active: null, sources: [{ ...WARP, alive: false, running: false }] };
    await show();
    openRow("Cloudflare WARP");
    const r = row("Cloudflare WARP");
    expect(within(r).getByText(/Pemasangan WARP belum selesai/)).toBeTruthy();
    expect(within(r).queryByRole("button", { name: "Batal" })).toBeNull();
    fireEvent.change(within(r).getByLabelText("Kata sandi login Mac"), { target: { value: "pw" } });
    click("Selesaikan pemasangan", r);
    await waitFor(() => expect(posts).toEqual([{ path: "/api/warp/install", body: { password: "pw" } }]));
    expect(await screen.findByText(/WARP terpasang dalam mode Proxy/)).toBeTruthy();
  });
});

describe("menghapus koneksi", () => {
  it("proxy sistem mati: koneksi terpilih boleh dihapus, dialognya menyebut pilihan yang kosong", async () => {
    await show();
    openRow("vps");
    click("Hapus vps", row("vps"));
    const d = screen.getByRole("dialog").textContent!;
    expect(d).toMatch(/tidak ada koneksi yang dipilih/);
    type("vps");
    click("Hapus koneksi", screen.getByRole("dialog"));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/egress/vps/remove", body: {} }]));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("proxy sistem menyala: ditolak dengan alasan, lalu bisa dimatikan dulu dari dialog itu", async () => {
    sys(true);
    await show();
    openRow("vps");
    click("Hapus vps", row("vps"));
    expect(screen.getByRole("dialog").textContent).toMatch(/aplikasi keluar tanpa proxy/);
    expect(screen.queryByPlaceholderText("vps")).toBeNull();
    expect(posts).toEqual([]);
    click("Matikan proxy");
    await screen.findByPlaceholderText("vps");
    expect(posts).toEqual([{ path: "/api/warp/sysproxy", body: { enabled: false } }]);
  });

  it("gagal mematikan proxy sistem: tidak lanjut ke penghapusan", async () => {
    sys(true);
    fail["/api/warp/sysproxy"] = "gagal mematikan";
    await show();
    openRow("vps");
    click("Hapus vps", row("vps"));
    click("Matikan proxy");
    expect(await screen.findByText("gagal mematikan")).toBeTruthy();
    expect(screen.queryByPlaceholderText("vps")).toBeNull();
  });

  it("koneksi lain tetap bisa dihapus selama proxy sistem menyala", async () => {
    eg.active = "warp";
    sys(true);
    await show();
    openRow("vps");
    click("Hapus vps", row("vps"));
    expect(screen.getByPlaceholderText("vps")).toBeTruthy();
    expect(screen.getByRole("dialog").textContent).not.toMatch(/tidak ada koneksi yang dipilih/);
  });

  it("penolakan server tampil di dialog, bukan hilang", async () => {
    fail["/api/egress/vps/remove"] = "ditolak server";
    await show();
    openRow("vps");
    click("Hapus vps", row("vps"));
    type("vps");
    click("Hapus koneksi", screen.getByRole("dialog"));
    expect(await within(screen.getByRole("dialog")).findByText("ditolak server")).toBeTruthy();
  });

  it("WARP: menghapus berarti mencopot aplikasinya, dengan konfirmasi ketik", async () => {
    await show();
    openRow("Cloudflare WARP");
    click("Hapus Cloudflare WARP", row("Cloudflare WARP"));
    const d = screen.getByRole("dialog");
    expect(d.textContent).toMatch(/mencopot aplikasi Cloudflare WARP/);
    const go = within(d).getByRole("button", { name: "Hapus WARP" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(d.querySelector("input[type=password]")!, { target: { value: "pw" } });
    type("warp");
    fireEvent.click(go);
    await waitFor(() => expect(posts).toEqual([{ path: "/api/warp/uninstall", body: { password: "pw" } }]));
  });
});

describe("sisa versi lama", () => {
  it("SSH lama hanya bisa dihapus: tanpa Pilih, Rincian, Jalankan, atau Ubah", async () => {
    eg = { active: null, sources: [{ id: "vps-lama", kind: "old", port: 0, alive: false, running: false, check: null }] };
    await show();
    const r = row("vps-lama");
    expect(r.textContent).toMatch(/Tidak didukung lagi/);
    expect(within(r).getAllByRole("button").map((b) => b.textContent)).toEqual(["Hapus"]);
    click("Hapus vps-lama", r);
    expect(screen.getByRole("dialog").textContent).toMatch(/LaunchAgent lamanya dihapus.*tidak disentuh/);
    type("vps-lama");
    click("Hapus koneksi", screen.getByRole("dialog"));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/egress/vps-lama/remove", body: {} }]));
  });
  it("VPS lewat SSH tidak ditawarkan lagi", async () => {
    await show();
    click("Tambah koneksi");
    expect(screen.getByLabelText("Jenis koneksi").textContent).not.toMatch(/SSH|VPS/);
  });

  it("Tambah koneksi: fokus masuk ke formulirnya, dan Batal mengembalikannya ke tombol", async () => {
    await show();
    click("Tambah koneksi");
    expect(document.activeElement).toBe(screen.getByLabelText("Jenis koneksi"));
    click("Batal");
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Tambah koneksi" }));
  });
});

describe("mode ketat", () => {
  const strict = (o: object = {}) => { warp = { ...warp, sysproxy: { ...warp.sysproxy, strict: true, ...o } }; };
  it("koneksi mati: jelas ditahan, dengan tiga jalan keluar; tidak mengaku keluar langsung", async () => {
    sys(true);
    strict({ held: { at: 9 } });
    eg.sources = [WARP, { ...VPS, alive: false }];
    await show();
    const s = statusCard();
    expect(within(s).getByText(/Internet ditahan: vps tidak menjawab/)).toBeTruthy();
    expect(within(s).getByRole("alert").textContent).toMatch(/Sejak jam-9/);
    expect(s.textContent).not.toMatch(/45 detik, penjaga mematikan/);
    expect(within(s).getByRole("button", { name: "Pilih koneksi lain" })).toBeTruthy();
    click("Sambungkan lagi", s);
    await waitFor(() => expect(posts).toEqual([{ path: "/api/egress/vps/start", body: {} }]));
    click("Matikan proxy", s);
    await waitFor(() => expect(posts.at(-1)).toEqual({ path: "/api/warp/sysproxy", body: { enabled: false } }));
  });
  it("WARP yang putus disambungkan lewat jalurnya sendiri", async () => {
    eg.active = "warp";
    sys(true);
    strict();
    warp.state = "disconnected";
    await show();
    click("Sambungkan lagi", statusCard());
    await waitFor(() => expect(posts).toEqual([{ path: "/api/warp/connect", body: {} }]));
  });
  it("sakelar: menyalakan langsung; mematikan saat menahan bertanya dulu karena aplikasi akan keluar tanpa proxy", async () => {
    await show();
    fireEvent.click(screen.getByRole("switch", { name: "Mode ketat" }));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/warp/strict", body: { enabled: true } }]));
    cleanup();
    posts.length = 0;
    sys(true);
    strict({ held: { at: 9 } });
    await show();
    fireEvent.click(screen.getByRole("switch", { name: "Mode ketat" }));
    expect(screen.getByRole("dialog").textContent).toMatch(/keluar tanpa proxy/);
    expect(posts).toEqual([]);
    click("Matikan mode ketat", screen.getByRole("dialog"));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/warp/strict", body: { enabled: false } }]));
  });
});

describe("IP keluar sama dengan IP tanpa proxy", () => {
  it("dikatakan di baris dan di Status, tidak pernah Siap atau Dipakai", async () => {
    sys(true);
    eg.sources = [WARP, { ...VPS, label: "VPS rumah", check: { via: "198.51.*.*", at: T, different: false } }];
    await show();
    expect(within(row("VPS rumah")).getByText("IP tidak berubah")).toBeTruthy();
    expect(row("VPS rumah").textContent).toMatch(/tidak mengubah IP Anda/);
    expect(row("VPS rumah").textContent).not.toMatch(/Siap|Dipakai/);
    expect(statusCard().textContent).toMatch(/IP keluar VPS rumah sama dengan IP tanpa proxy.*VPN di router/);
  });
});

it("petunjuk 'tersambung dulu' hanya di baris yang tombolnya terkunci, dan terhubung ke tombolnya", async () => {
  await show();
  expect(screen.queryByText(/baru bisa dipilih setelah tersambung/)).toBeNull();
  cleanup();
  warp.state = "disconnected";
  await show();
  const r = row("Cloudflare WARP");
  const b = within(r).getByRole("button", { name: "Pilih Cloudflare WARP" });
  expect(document.getElementById(b.getAttribute("aria-describedby")!)!.textContent).toMatch(/setelah tersambung/);
  expect(screen.getAllByText(/baru bisa dipilih setelah tersambung/)).toHaveLength(1);
});

describe("aplikasi Docker dari kartu lama", () => {
  const app = (o: object) => ({ id: "scopeweaver", name: "ScopeWeaver", available: true, uses_warp: false, other: false, ...o });
  it("tidak menyala: tidak ada apa pun tentang Docker di tab ini, dan daftar dibaca tanpa uji container", async () => {
    apps = [app({}), app({ id: "x", other: true })];
    await show();
    await waitFor(() => expect(gets).toContain("/api/warp/apps?probe=0"));
    expect(document.body.textContent).not.toMatch(/Docker|ScopeWeaver/);
  });
  it("masih menyala: ada pemberitahuan dan tombol mematikannya", async () => {
    apps = [app({ uses_warp: true })];
    await show();
    const b = await screen.findByRole("button", { name: /Matikan proxy ScopeWeaver/ });
    apps = [app({})];
    fireEvent.click(b);
    await waitFor(() => expect(posts).toEqual([{ path: "/api/warp/apps", body: { id: "scopeweaver", enabled: false } }]));
    expect(await screen.findByText("ScopeWeaver kembali ke pengaturan semula.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Matikan proxy ScopeWeaver/ })).toBeNull();
  });
});

describe("Perlindungan dan bahasa", () => {
  it("DNS terenkripsi: tinggal satu baris keadaan dan tautan ke tab DNS; tidak ada janji anonim", async () => {
    await show();
    const row = (await screen.findByRole("heading", { name: "DNS terenkripsi" })).closest("section")!;
    expect(await within(row).findByText("Mati")).toBeTruthy();
    expect(within(row).getByRole("link", { name: "Buka tab DNS" }).getAttribute("href")).toBe("#/sistem/dns/terenkripsi");
    expect(within(row).queryAllByRole("button")).toEqual([]);
    expect(card(/Perlindungan/).textContent).not.toMatch(/anonim|100%/i);
  });

  it("WebRTC: hanya Firefox yang punya sakelar; browser lain berisi langkah, bukan sakelar palsu", async () => {
    browsers.push({ id: "firefox", name: "Firefox", can_set: true, on: false, why: "" });
    await show();
    const s = (await screen.findByText(/Google Chrome: atur sendiri/)).closest("section")!;
    expect(within(s).getAllByRole("switch")).toHaveLength(1);
    expect(within(s).getAllByRole("listitem", { hidden: true }).length).toBeGreaterThan(3);
    expect(within(s).getByText(/panggilan video di browser gagal/)).toBeTruthy();
    expect(within(s).getByText(/Tidak ditemukan pengaturan resmi/)).toBeTruthy();
    fireEvent.click(within(s).getByRole("switch"));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/webrtc/firefox", body: { enabled: true } }]));
  });

  it("Inggris: tidak ada kalimat Indonesia yang tersisa", async () => {
    setLang("en");
    sys(true);
    eg.sources.push({ id: "old1", kind: "old", port: 0, alive: false, running: false });
    render(<ProxyTab />);
    expect(await screen.findByText(/Going out through: vps/)).toBeTruthy();
    await screen.findByRole("link", { name: "Open the DNS tab" });
    expect(document.body.textContent).not.toMatch(/\b(yang|tidak|dengan|koneksi|lewat|Hapus|Rincian|Pilih|sumber)\b/);
  });
});

describe("cakupan proxy: satu sakelar, satu pilihan", () => {
  const ready = (o: Partial<TunStatus> = {}) => { tun = { installed: true, state: "off", reason: "", trial: 180, strict: false, answers: true, left: 0, changed: "", source: null, outdated: false, loaded: true, folder: "/Library/MacPanelTun", ...o }; };
  const opt = (name: RegExp) => screen.getByRole("radio", { name }) as HTMLInputElement;
  const allApps = () => fireEvent.click(opt(/^Semua aplikasi/));

  it("hanya satu sakelar di Status, dan memilih cakupan saja tidak mengubah apa pun", async () => {
    ready();
    await show();
    expect(within(statusCard()).getAllByRole("switch")).toHaveLength(1);
    expect(opt(/mengikuti proxy macOS/).checked).toBe(true);
    allApps();
    expect(opt(/^Semua aplikasi/).checked).toBe(true);
    expect(within(statusCard()).getByText(/Nyalakan supaya semua aplikasi keluar lewat vps\. Tetap menyala sampai Anda matikan/)).toBeTruthy();
    expect(posts).toEqual([]);
  });

  it("disiapkan dari panel: kata sandi dikirim sekali lalu kolomnya kosong", async () => {
    await show();
    allApps();
    const pw = within(statusCard()).getByLabelText("Kata sandi login Mac") as HTMLInputElement;
    expect((within(statusCard()).getByRole("button", { name: "Siapkan" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(pw, { target: { value: "rahasia" } });
    click("Siapkan");
    await waitFor(() => expect(posts).toEqual([{ path: "/api/tun/setup", body: { password: "rahasia" } }]));
    expect(document.querySelector<HTMLInputElement>("input[type=password]")?.value ?? "").toBe("");
  });

  it("bisa dihapus dari panel selama mati", async () => {
    ready();
    await show();
    allApps();
    click("Hapus dari Mac ini");
    fireEvent.change(within(statusCard()).getByLabelText("Kata sandi login Mac"), { target: { value: "rahasia" } });
    click("Hapus dari Mac ini");
    await waitFor(() => expect(posts).toEqual([{ path: "/api/tun/remove", body: { password: "rahasia" } }]));
  });

  it("belum disiapkan: langkah bernomor dengan perintah, sakelar terkunci, tidak ada tombol percobaan", async () => {
    await show();
    expect(within(statusCard()).getByText("Perlu disiapkan")).toBeTruthy();
    expect(sw().disabled).toBe(false);
    allApps();
    expect(sw().disabled).toBe(true);
    const steps = within(statusCard()).getByRole("heading", { name: "Siapkan sekali" }).parentElement!.querySelectorAll("ol > li");
    expect([...steps].map((x) => x.querySelector("code")?.textContent)).toEqual(["lab tun script install > ~/macpanel-tun.sh", "less ~/macpanel-tun.sh", "sudo /bin/bash ~/macpanel-tun.sh", undefined]);
    expect(within(statusCard()).queryByRole("button", { name: /Nyalakan untuk semua/ })).toBeNull();
    expect(posts).toEqual([]);
  });

  it("sekali tekan: diperiksa sendiri, lalu tetap menyala", async () => {
    ready();
    await show();
    allApps();
    fireEvent.click(sw());
    expect(await within(statusCard()).findByText(/kini keluar lewat koneksi ini, juga setelah Mac dimulai ulang/)).toBeTruthy();
    expect(posts.map((p) => p.path)).toEqual(["/api/tun/trial", "/api/tun/keep"]);
    expect(screen.queryByRole("timer")).toBeNull();
    expect(within(statusCard()).getByText("Semua aplikasi keluar lewat: vps")).toBeTruthy();
    expect(within(statusCard()).getByText(/Mode ketat mati: bila koneksinya mati, semua aplikasi keluar tanpa proxy/)).toBeTruthy();
    expect(sw().getAttribute("aria-checked")).toBe("true");
  });

  it("koneksinya berhenti menjawab saat diperiksa: dimatikan lagi, tidak dipertahankan", async () => {
    ready();
    await show();
    allApps();
    answersInTrial = false;
    fireEvent.click(sw());
    expect(await within(statusCard()).findByText(/vps berhenti menjawab saat diperiksa/)).toBeTruthy();
    expect(posts.map((p) => p.path)).toEqual(["/api/tun/trial", "/api/tun/off"]);
  });

  it("panel tidak terjangkau lagi: tidak ada yang mempertahankannya", async () => {
    ready();
    await show();
    allApps();
    tunDown = true;
    fireEvent.click(sw());
    await waitFor(() => expect(tunReads).toBeGreaterThan(9));
    await waitFor(() => expect(sw().disabled).toBe(false));
    expect(posts.map((p) => p.path)).toEqual(["/api/tun/trial"]);
  });

  it("pindah halaman saat diperiksa lalu kembali: tetap satu pemeriksaan, tidak meminta dipastikan sendiri, hasilnya tampil", async () => {
    ready();
    pace.ms = 40;
    await show();
    allApps();
    fireEvent.click(sw());
    await waitFor(() => expect(posts).toHaveLength(1));
    cleanup();
    await show();
    expect(within(statusCard()).getByText(/Menyalakan dan memeriksa koneksi/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Semua jalan, pertahankan" })).toBeNull();
    expect(sw().disabled).toBe(true);
    // Koneksi tidak bisa diganti di tengah pemeriksaan.
    expect((within(row("Cloudflare WARP")).getByRole("button", { name: /^Pilih/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(await within(statusCard()).findByText(/kini keluar lewat koneksi ini/)).toBeTruthy();
    expect(posts.map((p) => p.path)).toEqual(["/api/tun/trial", "/api/tun/keep"]);
  });

  it("gagal diperiksa saat halamannya ditinggalkan: sebabnya tampil saat kembali, sekali saja", async () => {
    ready();
    pace.ms = 20;
    await show();
    allApps();
    answersInTrial = false;
    fireEvent.click(sw());
    await waitFor(() => expect(posts).toHaveLength(1));
    cleanup();
    await waitFor(() => expect(posts).toHaveLength(2));
    await new Promise((r) => setTimeout(r, 80));
    await show();
    expect(await within(statusCard()).findByText(/vps berhenti menjawab saat diperiksa/)).toBeTruthy();
    cleanup();
    await show();
    expect(within(statusCard()).queryByText(/berhenti menjawab saat diperiksa/)).toBeNull();
  });

  it("percobaan yang belum dipastikan (dari Terminal, atau halamannya sempat ditutup): sisa waktu dan satu tombol", async () => {
    ready({ state: "trial", left: 161, source: "vps" });
    await show();
    expect((await screen.findByRole("timer")).textContent).toMatch(/mati sendiri dalam 2:4\d/);
    expect(statusCard().querySelectorAll(".btn-primary")).toHaveLength(1);
    click("Semua jalan, pertahankan");
    await waitFor(() => expect(posts.map((p) => p.path)).toEqual(["/api/tun/keep"]));
  });

  it("sedang menyala untuk sebagian aplikasi: pindah lewat satu tombol, dan dikatakan belum diterapkan", async () => {
    ready();
    sys(true);
    await show();
    allApps();
    expect(within(statusCard()).getByText(/Keluar lewat: vps/)).toBeTruthy();
    expect(within(statusCard()).getByText(/Belum diterapkan.*mengikuti proxy macOS/)).toBeTruthy();
    click("Nyalakan untuk semua aplikasi");
    await waitFor(() => expect(posts.map((p) => p.path)).toEqual(["/api/tun/trial", "/api/tun/keep"]));
  });

  it("mematikan sakelar mematikan semua cakupan, yang menjangkau semua aplikasi lebih dulu", async () => {
    ready({ state: "on", source: "vps" });
    sys(true);
    await show();
    fireEvent.click(sw());
    await waitFor(() => expect(posts.map((p) => p.path)).toEqual(["/api/tun/off", "/api/warp/sysproxy"]));
    await within(statusCard()).findByText("Langsung, tanpa proxy");
  });

  it("kembali ke aplikasi yang mengikuti proxy macOS", async () => {
    ready({ state: "on", source: "vps" });
    await show();
    fireEvent.click(opt(/mengikuti proxy macOS/));
    click("Pindah ke cakupan ini");
    await waitFor(() => expect(posts).toEqual([{ path: "/api/warp/sysproxy", body: { enabled: true } }, { path: "/api/tun/off", body: {} }]));
    expect(await within(statusCard()).findByText(/Keluar lewat: vps/)).toBeTruthy();
  });

  it("mode ketat menahan semua aplikasi: disebut di Status, tidak mengaku keluar lewat koneksi", async () => {
    ready({ state: "held", reason: "dead", strict: true, answers: false, source: "vps" });
    await show();
    const s = statusCard();
    expect(within(s).getByText(/Internet ditahan: vps tidak menjawab/)).toBeTruthy();
    expect(within(s).getByRole("alert").textContent).toMatch(/menahan semua aplikasi.*Tailscale.*tetap jalan/);
    expect(s.textContent).not.toMatch(/Semua aplikasi keluar lewat/);
    click("Matikan proxy", s);
    await waitFor(() => expect(posts[0]).toEqual({ path: "/api/tun/off", body: {} }));
  });

  it("program TUN berhenti saat mode ketat: alasannya sendiri, bukan 'koneksi tidak menjawab'", async () => {
    ready({ state: "held", reason: "crash", strict: true, source: "vps" });
    await show();
    expect(within(statusCard()).getByText("Internet semua aplikasi ditahan")).toBeTruthy();
    expect(within(statusCard()).getByRole("alert").textContent).toMatch(/program TUN berhenti sendiri/);
    expect(within(statusCard()).queryByRole("button", { name: "Sambungkan lagi" })).toBeNull();
  });

  it("terjeda tanpa mode ketat: dikatakan keluar tanpa proxy", async () => {
    ready({ state: "waiting", reason: "dead", answers: false, source: "vps" });
    await show();
    expect(within(statusCard()).getByText("Terjeda, keluar tanpa proxy")).toBeTruthy();
    expect(within(statusCard()).queryByText("Dipakai sekarang")).toBeNull();
    expect(sw().getAttribute("aria-checked")).toBe("true");
  });

  it("gagal menyala: satu pesan dengan alasannya, dan sakelar mati", async () => {
    ready();
    fail["/api/tun/trial"] = "internet tidak jalan lewat koneksi ini";
    await show();
    allApps();
    ready({ state: "failed", reason: "no_internet" });
    fireEvent.click(sw());
    expect(await within(statusCard()).findByText(/Semua aplikasi tidak bisa dipakai: internet tidak jalan.*kembali seperti sebelumnya/)).toBeTruthy();
    await waitFor(() => expect(within(statusCard()).getAllByText(/internet tidak jalan lewat koneksi ini/)).toHaveLength(1));
    expect(sw().getAttribute("aria-checked")).toBe("false");
  });

  it("menyalakan proxy cara lain ikut menutup pesan percobaan yang gagal", async () => {
    ready({ state: "failed", reason: "no_internet" });
    await show();
    fireEvent.click(opt(/mengikuti proxy macOS/));
    fireEvent.click(sw());
    await waitFor(() => expect(posts.map((p) => p.path)).toEqual(["/api/warp/sysproxy", "/api/tun/off"]));
  });

  it("pesan gagal bisa ditutup, dan pilihannya kembali", async () => {
    ready({ state: "failed", reason: "no_internet" });
    await show();
    click("Tutup pesan");
    await waitFor(() => expect(within(statusCard()).queryByText(/tidak bisa dipakai/)).toBeNull());
    expect(posts).toEqual([{ path: "/api/tun/off", body: {} }]);
    expect(screen.queryByRole("button", { name: "Tutup pesan" })).toBeNull();
  });

  it("percobaan habis waktunya: dikatakan, dan pilihannya tetap terlihat", async () => {
    ready({ reason: "timeout", changed: "dns" });
    await show();
    expect(opt(/^Semua aplikasi/).checked).toBe(true);
    expect(within(statusCard()).getByText(/tidak sempat dipastikan, jadi dibatalkan/)).toBeTruthy();
    expect(within(statusCard()).getByText(/Rute atau DNS Mac berbeda/)).toBeTruthy();
  });

  it("layanan root diam: tidak mengaku aman, dan memberi perintah darurat", async () => {
    ready({ state: "unknown", source: "vps" });
    await show();
    expect(within(statusCard()).getByText("Keadaannya tidak bisa dipastikan")).toBeTruthy();
    expect(within(statusCard()).getAllByText("sudo /bin/bash /Library/MacPanelTun/stop.sh").length).toBeGreaterThan(0);
  });

  it("WARP di luar mode Proxy: ditolak sebelum mencoba", async () => {
    ready();
    warp = { ...warp, mode: "warp", mode_raw: "Warp", mode_safe: false, state: "disconnected" };
    await show();
    allApps();
    expect(sw().disabled).toBe(true);
    expect(within(statusCard()).getByText(/koneksi lain tidak bisa membawa semua aplikasi/)).toBeTruthy();
  });

  it("mengatakan apakah UDP ikut", async () => {
    tun = { installed: true, loaded: true, outdated: false, state: "on", trial: 180, source: "vps", answers: true, strict: true, udp: true, folder: "/x" };
    await show();
    expect(within(statusCard()).getByText(/TCP dan UDP lewat/)).toBeTruthy();
    cleanup();
    tun = { ...tun, udp: false };
    await show();
    expect(within(statusCard()).getByText(/hanya membawa TCP, jadi UDP ditutup/)).toBeTruthy();
  });

  it("WARP sebagai terowongan penuh: bisa membawa semua aplikasi, tetapi bukan proxy sistem", async () => {
    ready();
    eg.active = "warp";
    warp = { ...warp, mode: "warp", mode_raw: "Warp", mode_safe: false, state: "connected", proxy_alive: false };
    await show();
    expect(within(statusCard()).getByText("Semua aplikasi keluar lewat: Cloudflare WARP")).toBeTruthy();
    expect(within(statusCard()).queryByText("Langsung, tanpa proxy")).toBeNull();
    expect(within(statusCard()).getByText(/dinyalakan dari aplikasinya, bukan dari panel ini/)).toBeTruthy();
    expect((screen.getByRole("radio", { name: /^Semua aplikasi/ }) as HTMLInputElement).checked).toBe(true);
    expect(sw().disabled).toBe(false);
    fireEvent.click(screen.getByRole("radio", { name: /mengikuti proxy macOS/ }));
    expect(sw().disabled).toBe(true);
    click("Ganti WARP ke mode Proxy", statusCard());
    await waitFor(() => expect(posts).toEqual([{ path: "/api/warp/mode", body: { mode: "proxy" } }]));
  });

  it("daftar mode WARP menampilkan mode yang sebenarnya, dan mode Penuh mengantar ke Semua aplikasi", async () => {
    ready();
    eg.active = "warp";
    await show();
    openRow("Cloudflare WARP");
    const mode = screen.getByLabelText("Mode WARP") as HTMLSelectElement;
    expect(mode.value).toBe("proxy");
    fireEvent.change(mode, { target: { value: "warp" } });
    expect(screen.queryByRole("button", { name: "Terapkan mode" })).toBeNull();
    click("Buka Semua aplikasi");
    expect((screen.getByRole("radio", { name: /^Semua aplikasi/ }) as HTMLInputElement).checked).toBe(true);
    expect(posts).toEqual([]);
    cleanup();
    warp = { ...warp, mode: "warp", mode_raw: "Warp", mode_safe: false, state: "connected", proxy_alive: false };
    await show();
    expect((screen.getByLabelText("Mode WARP") as HTMLSelectElement).value).toBe("warp");
    expect(screen.queryByText("Alamat proxy (SOCKS5)")).toBeNull();
    expect(within(row("Cloudflare WARP")).queryByRole("button", { name: "Uji" })).toBeNull();
  });

  it("mode Penuh untuk WARP yang tidak dipilih: diminta memilihnya dulu, bukan menyalakan koneksi lain", async () => {
    ready();
    await show();
    openRow("Cloudflare WARP");
    fireEvent.change(screen.getByLabelText("Mode WARP"), { target: { value: "warp" } });
    expect(screen.queryByRole("button", { name: "Buka Semua aplikasi" })).toBeNull();
    expect(screen.getByText(/Pilih Cloudflare WARP sebagai koneksi dulu/)).toBeTruthy();
  });

  it("perlu disiapkan ulang: terlihat tanpa harus memilih Semua aplikasi dulu", async () => {
    ready();
    tun = { ...tun, outdated: true };
    await show();
    click("Siapkan ulang", statusCard());
    expect(within(statusCard()).getByRole("heading", { name: "Siapkan ulang" })).toBeTruthy();
    expect(within(statusCard()).getAllByRole("button", { name: "Siapkan ulang" })).toHaveLength(1);
    expect(within(statusCard()).getByText(/Menyiapkan tidak menyalakan apa pun/)).toBeTruthy();
    await waitFor(() => expect(document.activeElement?.id).toBe("px-setup"));
  });

  it("menyala tetapi perlu disiapkan ulang: tetap disebut menyala, dengan akibat bila dimatikan, tanpa kalimat yang bertentangan", async () => {
    ready({ state: "on", source: "vps", outdated: true, udp: true, strict: true });
    await show();
    const s = statusCard();
    expect(within(s).getByText("Dipakai sekarang")).toBeTruthy();
    expect(within(s).getByText(/tidak bisa dinyalakan lagi bila dimatikan/)).toBeTruthy();
    expect(s.querySelector("input[type=password]")).toBeNull();
    click("Siapkan ulang", s);
    await waitFor(() => expect(document.activeElement?.id).toBe("px-setup"));
    expect(within(s).getByText(/sekitar setengah menit, semua aplikasi keluar tanpa proxy/)).toBeTruthy();
    expect(s.textContent).not.toMatch(/tidak menyalakan apa pun|diuji saat dinyalakan/);
    fireEvent.change(within(s).getByLabelText("Kata sandi login Mac"), { target: { value: "rahasia" } });
    click("Siapkan ulang", s);
    await waitFor(() => expect(posts).toEqual([{ path: "/api/tun/setup", body: { password: "rahasia" } }]));
    // Memilih cakupan lain selagi menyala: satu peringatan saja, yang di bawah pilihannya.
    fireEvent.click(opt(/mengikuti proxy macOS/));
    expect(within(s).queryByText(/perlu disiapkan ulang sebelum bisa dinyalakan/)).toBeNull();
  });

  it("Cek IP saat WARP penuh dari luar panel: satu baris, tidak disebut tanpa proxy", async () => {
    eg.active = "warp";
    warp = { ...warp, mode: "warp", mode_raw: "Warp", mode_safe: false, state: "connected", proxy_alive: false };
    ip = { ...ip, source: "warp", proxy: { ip: "", colo: "", warp: "", error: "x" }, hidden: false, unknown: true };
    await show();
    click("Cek IP");
    await within(statusCard()).findByText("Lewat Cloudflare WARP");
    expect(within(statusCard()).queryByText("Tanpa proxy")).toBeNull();
    expect(within(statusCard()).queryByText("Tidak bisa dipastikan")).toBeNull();
  });

  it("selama WARP membawa semua aplikasi, modenya tidak ditawarkan untuk diganti", async () => {
    eg.active = "warp";
    warp = { ...warp, mode: "warp", mode_raw: "Warp", mode_safe: true, full: true, state: "connected", proxy_alive: false };
    tun = { installed: true, loaded: true, outdated: false, state: "on", trial: 180, source: "warp", answers: true, strict: true, udp: true, folder: "/x" };
    await show();
    expect(within(row("Cloudflare WARP")).getByText("Dipakai")).toBeTruthy();
    openRow("Cloudflare WARP");
    expect(screen.queryByLabelText("Mode WARP")).toBeNull();
  });

  it("pindah koneksi: jawaban yang putus karena jaringan berganti bukan kegagalan", async () => {
    ready();
    tun = { ...tun, state: "on", source: "vps", answers: true, udp: true };
    await show();
    cut["/api/egress/warp/use"] = () => { eg = { ...eg, active: "warp" }; tun = { ...tun, state: "starting" }; setTimeout(() => { tun = { ...tun, state: "on", source: "warp" }; }, 30); };
    click("Pilih Cloudflare WARP");
    await screen.findByText("Proxy kini lewat Cloudflare WARP.");
    expect(screen.queryByText("putus")).toBeNull();
    expect(posts).toEqual([{ path: "/api/egress/warp/use", body: {} }]);
    // Tombol Pilih hilang dari koneksi yang dipilih; fokus keyboard tetap di barisnya.
    expect(screen.queryByRole("button", { name: "Pilih Cloudflare WARP" })).toBeNull();
    await waitFor(() => expect(document.activeElement?.getAttribute("aria-label")).toBe("Rincian Cloudflare WARP"));
  });

  it("layanan macet saat pindah: dikatakan belum berpindah, bukan server tidak terjangkau", async () => {
    ready();
    tun = { ...tun, state: "on", source: "vps", answers: true, udp: true };
    await show();
    cut["/api/egress/warp/use"] = () => { eg = { ...eg, active: "warp" }; tun = { ...tun, state: "unknown" }; };
    click("Pilih Cloudflare WARP");
    await screen.findByText(/Koneksi belum berpindah/);
    expect(within(statusCard()).getByRole("button", { name: "Siapkan ulang" })).toBeTruthy();
  });

  it("pindah koneksi yang benar-benar tidak terjadi tetap dilaporkan gagal", async () => {
    ready();
    tun = { ...tun, state: "on", source: "vps", answers: true, udp: true };
    await show();
    cut["/api/egress/warp/use"] = () => undefined;
    click("Pilih Cloudflare WARP");
    await screen.findByText(/Koneksi belum berpindah/);
  });

  it("menyalakan Semua aplikasi dari browser di Mac ini: putusnya jawaban tidak membatalkan penyalaan", async () => {
    ready();
    await show();
    allApps();
    cut["/api/tun/trial"] = () => { tun = { ...tun, state: "trial", reason: "", left: 161, answers: true, source: eg.active }; };
    fireEvent.click(sw());
    await waitFor(() => expect(posts.at(-1)?.path).toBe("/api/tun/keep"));
    expect(screen.queryByText("putus")).toBeNull();
  });

  it("Cek IP selama Semua aplikasi menyala tidak mengaku mengukur IP tanpa proxy", async () => {
    tun = { installed: true, loaded: true, outdated: false, state: "on", trial: 180, source: "vps", answers: true, folder: "/x" };
    ip = { ...ip, direct: { ip: "", colo: "", warp: "", error: "tidak bisa diukur selama Semua aplikasi menyala" }, hidden: false, unknown: true };
    await show();
    click("Cek IP");
    expect(await within(statusCard()).findByText(/tidak bisa diukur dari Mac ini/)).toBeTruthy();
    expect(within(statusCard()).queryByText("Tanpa proxy")).toBeNull();
    expect(within(statusCard()).queryByText("Tidak bisa dipastikan")).toBeNull();
  });

  it("koneksi yang dipakai semua aplikasi tidak bisa dihapus sebelum proxy dimatikan", async () => {
    ready({ state: "on", source: "vps" });
    await show();
    openRow("vps");
    click("Hapus vps", row("vps"));
    click("Matikan proxy", screen.getByRole("dialog"));
    await screen.findByPlaceholderText("vps");
    expect(posts).toEqual([{ path: "/api/tun/off", body: {} }]);
  });

  it("keadaan Semua aplikasi gagal dibaca: pilihannya terkunci dan sebabnya tertulis", async () => {
    fail = { "/api/tun": "putus" };
    await show();
    expect(await screen.findByText(/^Pilihan ini terkunci karena keadaan Semua aplikasi tidak terbaca/)).toBeTruthy();
    for (const r of screen.getAllByRole<HTMLInputElement>("radio")) expect(r.disabled).toBe(true);
  });

  it("status proxy gagal dibaca: Mode ketat tetap disebut, tidak hilang", async () => {
    fail = { "/api/warp": "putus" };
    render(<ProxyTab />);
    const h = await screen.findByRole("heading", { name: "Mode ketat" });
    expect(h.closest("section")!.textContent).toContain("Keadaannya tidak terbaca");
  });

  it("satu alasan gagal tidak ditulis dua kali, dan nama tombol salin bukan kunci mentah", async () => {
    eg = { active: "warp", sources: [WARP, { id: "akun", kind: "proxy", port: 40300, alive: false, running: true, check: null, count: 2, types: { trojan: 2 }, why: "timeout", why_first: "timeout" } as EgressSource] };
    await show();
    expect(await screen.findByText("Server tidak menjawab sampai batas waktu.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Rincian Cloudflare WARP" }));
    expect(await screen.findByRole("button", { name: "Salin" })).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/\b(fw|cmd)\.[a-z]+/);
  });
});

describe("keterangan lama tidak bertentangan dengan keadaan sekarang", () => {
  it("hasil Cek IP dari cakupan lain dibuang begitu cakupannya berubah", async () => {
    tun = { installed: true, loaded: true, outdated: false, state: "on", trial: 180, source: "vps", answers: true, folder: "/x" };
    ip = { ...ip, direct: { ip: "", colo: "", warp: "", error: "tidak bisa diukur" } };
    await show();
    click("Cek IP");
    await within(statusCard()).findByText(/Diperiksa/);
    fireEvent.click(sw());
    await within(statusCard()).findByText("Langsung, tanpa proxy");
    expect(within(statusCard()).queryByText("tidak bisa diukur")).toBeNull();
  });

  it("IP yang diukur sudah lama tidak lagi ditampilkan sebagai IP sekarang", async () => {
    eg.sources = [WARP, { ...VPS, check: { via: "203.0.*.*", at: Math.floor(Date.now() / 1000) - 53 * 60 } }];
    sys(true);
    await show();
    expect(within(statusCard()).queryByText("203.0.*.*")).toBeNull();
    expect(within(statusCard()).getByText(/terakhir diukur 53 menit lalu/)).toBeTruthy();
  });

  it("pesan hasil dan pesan galat hilang sendiri", async () => {
    await show();
    vi.useFakeTimers();
    try {
      fail["/api/warp/sysproxy"] = "tidak bisa";
      fireEvent.click(sw());
      await act(() => vi.advanceTimersByTimeAsync(50));
      expect(within(statusCard()).getByText("tidak bisa")).toBeTruthy();
      await act(() => vi.advanceTimersByTimeAsync(31_000));
      expect(within(statusCard()).queryByText("tidak bisa")).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });
});
