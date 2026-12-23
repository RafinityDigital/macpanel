// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import type { EgressSource, EgressStatus } from "./egressModel";
import type { WarpStatus } from "./model";

const T = 1_800_000_000;
const warpUp: WarpStatus = {
  installed: true, cli: true, registered: true, state: "connected", reason: "", mode: "proxy", mode_raw: "WarpProxy", mode_safe: true, proxy_port: 40000, proxy_alive: true,
  sysproxy: { enabled: false, services: [{ service: "Wi-Fi", enabled: false, server: "", port: 0, foreign: false }], guard: false, bypass: ["*.lab"], auto_off: null, last_off: null },
  safe_modes: ["proxy", "doh", "dot"], proxy_url: "socks5://127.0.0.1:40000", docker_proxy_url: "",
};
const WARP: EgressSource = { id: "warp", kind: "warp", port: 40000, alive: true, running: true, check: null };
const VPS: EgressSource = { id: "vps", kind: "custom", port: 40200, alive: true, running: true, scheme: "http", host: "vps.example", up_port: 3128, check: { via: "203.0.*.*", at: T } };

let warp: WarpStatus;
let eg: EgressStatus;
let apps: Record<string, unknown>[];
let ip: Record<string, unknown>;
let browsers: Record<string, unknown>[];
let fail: Record<string, string>;
const gets: string[] = [];
const posts: { path: string; body: unknown }[] = [];
vi.mock("../../api", () => ({
  get: async (p: string) => {
    gets.push(p);
    if (p === "/api/warp") return warp;
    if (p === "/api/egress") return eg;
    if (p.startsWith("/api/warp/apps")) return { apps };
    if (p === "/api/doh") return { installed: true, enabled: false, provider: "cloudflare", providers: ["cloudflare", "quad9"], agent: false, guard: false, snippet: true, upstream_ok: false, system_ok: false, services: [{ name: "Wi-Fi", dns: [], ours: false }] };
    if (p === "/api/webrtc") return { browsers };
    return {};
  },
  post: async (path: string, body: unknown) => {
    posts.push({ path, body });
    if (fail[path]) throw new Error(fail[path]);
    if (path === "/api/warp/sysproxy") sys((body as { enabled: boolean }).enabled);
    return path === "/api/warp/ip" ? ip : {};
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
  fmtTime: (n: number) => `jam-${n}`,
}));

import ProxyTab from "./ProxyTab";

/** Proxy sistem menyala lewat koneksi terpilih, atau mati. */
const sys = (on: boolean) => {
  const port = eg.sources.find((s) => s.id === eg.active)?.port ?? 0;
  warp = { ...warp, sysproxy: { ...warp.sysproxy, enabled: on, services: [{ service: "Wi-Fi", enabled: on, server: on ? "127.0.0.1" : "", port: on ? port : 0, foreign: false }] } };
};
const show = async () => {
  render(<ProxyTab />);
  await screen.findByRole("switch", { name: "Proxy sistem macOS" });
};
const card = (title: RegExp) => screen.getByRole("heading", { name: title }).closest("section, .card") as HTMLElement;
const statusCard = () => card(/^\s*Status$/);
const row = (name: string) => screen.getByText(name, { selector: "strong" }).closest("li") as HTMLElement;
const sw = () => screen.getByRole("switch", { name: "Proxy sistem macOS" }) as HTMLButtonElement;
const click = (name: RegExp | string, root: HTMLElement = document.body) => fireEvent.click(within(root).getByRole("button", { name }));
const openRow = (name: string) => {
  const b = within(row(name)).getByRole("button", { name: `Rincian ${name}` });
  if (b.getAttribute("aria-expanded") === "false") fireEvent.click(b);
};
const type = (word: string) => fireEvent.change(within(screen.getByRole("dialog")).getByPlaceholderText(word), { target: { value: word } });

beforeEach(() => {
  setLang("id");
  warp = structuredClone(warpUp);
  eg = { active: "vps", sources: [WARP, VPS] };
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
    expect(row("vps").textContent).toMatch(/Berhenti.*Koneksi ini dipilih\. Proxy sistem masih mati/);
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
    expect(within(statusCard()).getByText(/aplikasi masih keluar langsung/)).toBeTruthy();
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
    expect(within(r).getByText("Mode tidak aman")).toBeTruthy();
    expect(within(r).getByRole("alert").textContent).toMatch(/Tailscale/);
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
    click("Tambah koneksi");
    fireEvent.change(screen.getByLabelText("Jenis koneksi"), { target: { value: "warp" } });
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
    expect(screen.getByRole("dialog").textContent).toMatch(/keluar langsung dengan IP rumah/);
    expect(screen.queryByPlaceholderText("vps")).toBeNull();
    expect(posts).toEqual([]);
    click("Matikan proxy sistem");
    await screen.findByPlaceholderText("vps");
    expect(posts).toEqual([{ path: "/api/warp/sysproxy", body: { enabled: false } }]);
  });

  it("gagal mematikan proxy sistem: tidak lanjut ke penghapusan", async () => {
    sys(true);
    fail["/api/warp/sysproxy"] = "gagal mematikan";
    await show();
    openRow("vps");
    click("Hapus vps", row("vps"));
    click("Matikan proxy sistem");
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
    click("Matikan proxy sistem", s);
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
  it("sakelar: menyalakan langsung; mematikan saat menahan bertanya dulu karena IP rumah akan terbuka", async () => {
    await show();
    fireEvent.click(screen.getByRole("switch", { name: "Mode ketat" }));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/warp/strict", body: { enabled: true } }]));
    cleanup();
    posts.length = 0;
    sys(true);
    strict({ held: { at: 9 } });
    await show();
    fireEvent.click(screen.getByRole("switch", { name: "Mode ketat" }));
    expect(screen.getByRole("dialog").textContent).toMatch(/IP rumah/);
    expect(posts).toEqual([]);
    click("Matikan mode ketat", screen.getByRole("dialog"));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/warp/strict", body: { enabled: false } }]));
  });
});

describe("IP keluar sama dengan IP rumah", () => {
  it("dikatakan di baris dan di Status, tidak pernah Siap atau Dipakai", async () => {
    sys(true);
    eg.sources = [WARP, { ...VPS, label: "VPS rumah", check: { via: "198.51.*.*", at: T, different: false } }];
    await show();
    expect(within(row("VPS rumah")).getByText("IP rumah terlihat")).toBeTruthy();
    expect(row("VPS rumah").textContent).toMatch(/tidak menyembunyikan IP rumah/);
    expect(row("VPS rumah").textContent).not.toMatch(/Siap|Dipakai/);
    expect(statusCard().textContent).toMatch(/VPS rumah keluar dengan IP yang sama dengan IP rumah/);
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
  it("DNS terenkripsi: password baru diminta setelah tombolnya ditekan; tidak ada janji anonim", async () => {
    await show();
    const btn = await screen.findByRole("button", { name: "Nyalakan DNS terenkripsi" });
    expect(document.querySelector("input[type=password]")).toBeNull();
    fireEvent.click(btn);
    expect(document.querySelector("input[type=password]")).toBeTruthy();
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
    await screen.findByRole("button", { name: "Turn on encrypted DNS" });
    expect(document.body.textContent).not.toMatch(/\b(yang|tidak|dengan|koneksi|lewat|Hapus|Rincian|Pilih|sumber)\b/);
  });
});
