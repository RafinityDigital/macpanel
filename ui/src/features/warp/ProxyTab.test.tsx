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
/** The response breaks off because the network moves; the effect (if any) still happens on the server. */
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
    if (fail[path]) throw Object.assign(new Error(fail[path]), { data: { error: fail[path] } }); // as ApiError carries it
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

/** The system proxy is on through the chosen connection, or off. */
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

describe("Status card", () => {
  it("off: direct, without a proxy; the chosen connection is neutral and does not threaten with the guard", async () => {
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

  it("on and healthy: names the connection in use and the masked IP, and never WARP", async () => {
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

  it("on but the connection is down: the state and its consequence are clear", async () => {
    sys(true);
    eg.sources = [WARP, { ...VPS, alive: false, running: true }];
    await show();
    const s = statusCard();
    expect(within(s).getByText("Tidak menjawab")).toBeTruthy();
    expect(within(s).getByRole("alert").textContent).toMatch(/vps tidak menjawab.*45 detik/);
    expect(sw().disabled).toBe(false);
  });

  it("turned off by the guard: names the time and the connection", async () => {
    warp.sysproxy.auto_off = { at: 7 };
    await show();
    expect(within(statusCard()).getByText(/penjaga pukul jam-7 karena vps/)).toBeTruthy();
  });

  it("nothing chosen: the switch is locked with a hint, no fallback to a healthy WARP", async () => {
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

  it("Check IP compares direct with the chosen connection; while the proxy is off it says that traffic is still direct", async () => {
    await show();
    click("Cek IP");
    expect(await within(statusCard()).findByText("Lewat vps")).toBeTruthy();
    expect(within(statusCard()).getByText(/aplikasi masih keluar tanpa proxy/)).toBeTruthy();
    expect(posts).toEqual([{ path: "/api/warp/ip", body: {} }]);
  });

  it("another proxy in macOS is not called 'tanpa proxy'", async () => {
    warp.sysproxy.services = [{ service: "Wi-Fi", enabled: false, server: "kantor", port: 3128, foreign: true }];
    await show();
    expect(within(statusCard()).getByText(/proxy lain di pengaturan macOS/)).toBeTruthy();
    expect(within(statusCard()).queryByText("Langsung, tanpa proxy")).toBeNull();
  });
});

describe("Connections card", () => {
  it("a ready connection can be chosen; one that is not connected is locked", async () => {
    warp.state = "disconnected";
    eg.active = null;
    await show();
    expect((within(row("Cloudflare WARP")).getByRole("button", { name: "Pilih Cloudflare WARP" }) as HTMLButtonElement).disabled).toBe(true);
    click("Pilih vps");
    await waitFor(() => expect(posts).toEqual([{ path: "/api/egress/vps/use", body: {} }]));
  });

  it("what is specific to WARP is only in its details; an unsafe mode opens them on its own", async () => {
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

  it("WARP connected for DNS only does not count as ready", async () => {
    warp.mode = "doh";
    eg.active = "warp";
    await show();
    expect(sw().disabled).toBe(true);
  });

  it("WARP not installed: it has no row and is offered in Add connection", async () => {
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

  it("an installed WARP is not offered again", async () => {
    await show();
    click("Tambah koneksi");
    expect(within(screen.getByLabelText("Jenis koneksi")).queryByText(/WARP/)).toBeNull();
  });

  it("a WARP install that stopped before registration: finished from the panel, not from the WARP app", async () => {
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

describe("deleting a connection", () => {
  it("system proxy off: the chosen connection may be deleted, and the dialog says that nothing will be chosen", async () => {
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

  it("system proxy on: refused with a reason, and it can then be turned off first from that dialog", async () => {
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

  it("turning off the system proxy fails: does not go on to the deletion", async () => {
    sys(true);
    fail["/api/warp/sysproxy"] = "gagal mematikan";
    await show();
    openRow("vps");
    click("Hapus vps", row("vps"));
    click("Matikan proxy");
    expect(await screen.findByText("gagal mematikan")).toBeTruthy();
    expect(screen.queryByPlaceholderText("vps")).toBeNull();
  });

  it("another connection can still be deleted while the system proxy is on", async () => {
    eg.active = "warp";
    sys(true);
    await show();
    openRow("vps");
    click("Hapus vps", row("vps"));
    expect(screen.getByPlaceholderText("vps")).toBeTruthy();
    expect(screen.getByRole("dialog").textContent).not.toMatch(/tidak ada koneksi yang dipilih/);
  });

  it("a refusal by the server is shown in the dialog instead of getting lost", async () => {
    fail["/api/egress/vps/remove"] = "ditolak server";
    await show();
    openRow("vps");
    click("Hapus vps", row("vps"));
    type("vps");
    click("Hapus koneksi", screen.getByRole("dialog"));
    expect(await within(screen.getByRole("dialog")).findByText("ditolak server")).toBeTruthy();
  });

  it("WARP: deleting means uninstalling the app, with a typed confirmation", async () => {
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

describe("leftovers of an old version", () => {
  it("an old SSH connection can only be deleted: no Select, Details, Start, or Edit", async () => {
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
  it("a VPS over SSH is no longer offered", async () => {
    await show();
    click("Tambah koneksi");
    expect(screen.getByLabelText("Jenis koneksi").textContent).not.toMatch(/SSH|VPS/);
  });

  it("Add connection: the focus goes into the form, and Cancel returns it to the button", async () => {
    await show();
    click("Tambah koneksi");
    expect(document.activeElement).toBe(screen.getByLabelText("Jenis koneksi"));
    click("Batal");
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Tambah koneksi" }));
  });
});

describe("strict mode", () => {
  const strict = (o: object = {}) => { warp = { ...warp, sysproxy: { ...warp.sysproxy, strict: true, ...o } }; };
  it("connection down: clearly on hold, with three ways out; does not claim that traffic goes out directly", async () => {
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
  it("a disconnected WARP is connected through its own route", async () => {
    eg.active = "warp";
    sys(true);
    strict();
    warp.state = "disconnected";
    await show();
    click("Sambungkan lagi", statusCard());
    await waitFor(() => expect(posts).toEqual([{ path: "/api/warp/connect", body: {} }]));
  });
  it("switch: turning on is immediate; turning off while it holds traffic asks first, because apps will go out without a proxy", async () => {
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

describe("the exit IP is the same as the IP without a proxy", () => {
  it("said in the row and in Status, never Ready or In use", async () => {
    sys(true);
    eg.sources = [WARP, { ...VPS, label: "VPS rumah", check: { via: "198.51.*.*", at: T, different: false } }];
    await show();
    expect(within(row("VPS rumah")).getByText("IP tidak berubah")).toBeTruthy();
    expect(row("VPS rumah").textContent).toMatch(/tidak mengubah IP Anda/);
    expect(row("VPS rumah").textContent).not.toMatch(/Siap|Dipakai/);
    expect(statusCard().textContent).toMatch(/IP keluar VPS rumah sama dengan IP tanpa proxy.*VPN di router/);
  });
});

it("the 'connect first' hint is only in the row whose button is locked, and is linked to that button", async () => {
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

describe("Docker apps from the old card", () => {
  const app = (o: object) => ({ id: "scopeweaver", name: "ScopeWeaver", available: true, uses_warp: false, other: false, ...o });
  it("not on: nothing about Docker in this tab, and the list is read without testing containers", async () => {
    apps = [app({}), app({ id: "x", other: true })];
    await show();
    await waitFor(() => expect(gets).toContain("/api/warp/apps?probe=0"));
    expect(document.body.textContent).not.toMatch(/Docker|ScopeWeaver/);
  });
  it("still on: there is a notice and a button to turn it off", async () => {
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

describe("Protection and language", () => {
  it("encrypted DNS: only one status line and a link to the DNS tab; no promise of anonymity", async () => {
    await show();
    const row = (await screen.findByRole("heading", { name: "DNS terenkripsi" })).closest("section")!;
    expect(await within(row).findByText("Mati")).toBeTruthy();
    expect(within(row).getByRole("link", { name: "Buka tab DNS" }).getAttribute("href")).toBe("#/sistem/dns/terenkripsi");
    expect(within(row).queryAllByRole("button")).toEqual([]);
    expect(card(/Perlindungan/).textContent).not.toMatch(/anonim|100%/i);
  });

  it("WebRTC: only Firefox has a switch; other browsers show steps, not a fake switch", async () => {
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

  it("English: no Indonesian sentence is left", async () => {
    setLang("en");
    sys(true);
    eg.sources.push({ id: "old1", kind: "old", port: 0, alive: false, running: false });
    render(<ProxyTab />);
    expect(await screen.findByText(/Going out through: vps/)).toBeTruthy();
    await screen.findByRole("link", { name: "Open the DNS tab" });
    expect(document.body.textContent).not.toMatch(/\b(yang|tidak|dengan|koneksi|lewat|Hapus|Rincian|Pilih|sumber)\b/);
  });
});

describe("proxy coverage: one switch, one choice", () => {
  const ready = (o: Partial<TunStatus> = {}) => { tun = { installed: true, state: "off", reason: "", trial: 180, strict: false, answers: true, left: 0, changed: "", source: null, outdated: false, loaded: true, folder: "/Library/MacPanelTun", ...o }; };
  const opt = (name: RegExp) => screen.getByRole("radio", { name }) as HTMLInputElement;
  const allApps = () => fireEvent.click(opt(/^Semua aplikasi/));

  it("only one switch in Status, and choosing a coverage alone changes nothing", async () => {
    ready();
    await show();
    expect(within(statusCard()).getAllByRole("switch")).toHaveLength(1);
    expect(opt(/mengikuti proxy macOS/).checked).toBe(true);
    allApps();
    expect(opt(/^Semua aplikasi/).checked).toBe(true);
    expect(within(statusCard()).getByText(/Nyalakan supaya semua aplikasi keluar lewat vps\. Tetap menyala sampai Anda matikan/)).toBeTruthy();
    expect(posts).toEqual([]);
  });

  it("set up from the panel: the password is sent once and then the field is empty", async () => {
    await show();
    allApps();
    const pw = within(statusCard()).getByLabelText("Kata sandi login Mac") as HTMLInputElement;
    expect((within(statusCard()).getByRole("button", { name: "Siapkan" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(pw, { target: { value: "rahasia" } });
    click("Siapkan");
    await waitFor(() => expect(posts).toEqual([{ path: "/api/tun/setup", body: { password: "rahasia" } }]));
    expect(document.querySelector<HTMLInputElement>("input[type=password]")?.value ?? "").toBe("");
  });

  it.each([["Siapkan", "/api/tun/setup"], ["Hapus dari Mac ini", "/api/tun/remove"]])("a wrong Mac password is said at the field of %s, and nowhere else", async (verb, path) => {
    if (path.endsWith("remove")) ready();
    await show();
    allApps();
    if (path.endsWith("remove")) click(verb);
    fail[path] = "password sudo salah";
    const pw = within(statusCard()).getByLabelText<HTMLInputElement>("Kata sandi login Mac");
    fireEvent.change(pw, { target: { value: "keliru" } });
    click(verb);
    await waitFor(() => expect(pw.getAttribute("aria-invalid")).toBe("true"));
    expect(document.getElementById(pw.getAttribute("aria-describedby")!)!.textContent).toBe("Password sudo salah.");
    await waitFor(() => expect(document.activeElement).toBe(pw));
    expect(within(statusCard()).getAllByText(/password sudo salah/i)).toHaveLength(1);
  });

  it("can be removed from the panel while it is off", async () => {
    ready();
    await show();
    allApps();
    click("Hapus dari Mac ini");
    fireEvent.change(within(statusCard()).getByLabelText("Kata sandi login Mac"), { target: { value: "rahasia" } });
    click("Hapus dari Mac ini");
    await waitFor(() => expect(posts).toEqual([{ path: "/api/tun/remove", body: { password: "rahasia" } }]));
  });

  it("not set up: numbered steps with commands, the switch is locked, no trial button", async () => {
    await show();
    expect(within(statusCard()).getByText("Perlu disiapkan")).toBeTruthy();
    expect(sw().disabled).toBe(false);
    allApps();
    expect(sw().disabled).toBe(true);
    const steps = within(statusCard()).getByRole("heading", { name: "Siapkan sekali" }).parentElement!.querySelectorAll("ol > li");
    expect([...steps].map((x) => x.querySelector("code")?.textContent)).toEqual(["macpanel tun script install > ~/macpanel-tun.sh", "less ~/macpanel-tun.sh", "sudo /bin/bash ~/macpanel-tun.sh", undefined]);
    expect(within(statusCard()).queryByRole("button", { name: /Nyalakan untuk semua/ })).toBeNull();
    expect(posts).toEqual([]);
  });

  it("a single press: checked automatically, then stays on", async () => {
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

  it("the connection stops answering during the check: turned off again, not kept", async () => {
    ready();
    await show();
    allApps();
    answersInTrial = false;
    fireEvent.click(sw());
    expect(await within(statusCard()).findByText(/vps berhenti menjawab saat diperiksa/)).toBeTruthy();
    expect(posts.map((p) => p.path)).toEqual(["/api/tun/trial", "/api/tun/off"]);
  });

  it("the panel can no longer be reached: nothing keeps it on", async () => {
    ready();
    await show();
    allApps();
    tunDown = true;
    fireEvent.click(sw());
    await waitFor(() => expect(tunReads).toBeGreaterThan(9));
    await waitFor(() => expect(sw().disabled).toBe(false));
    expect(posts.map((p) => p.path)).toEqual(["/api/tun/trial"]);
  });

  it("leaving the page during the check and coming back: still one check, no request to confirm by hand, the result is shown", async () => {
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
    // The connection cannot be changed in the middle of a check.
    expect((within(row("Cloudflare WARP")).getByRole("button", { name: /^Pilih/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(await within(statusCard()).findByText(/kini keluar lewat koneksi ini/)).toBeTruthy();
    expect(posts.map((p) => p.path)).toEqual(["/api/tun/trial", "/api/tun/keep"]);
  });

  it("the check fails after leaving the page: the reason is shown on return, only once", async () => {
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

  it("a trial not yet confirmed (from Terminal, or the page was closed): the time left and one button", async () => {
    ready({ state: "trial", left: 161, source: "vps" });
    await show();
    expect((await screen.findByRole("timer")).textContent).toMatch(/mati sendiri dalam 2:4\d/);
    expect(statusCard().querySelectorAll(".btn-primary")).toHaveLength(1);
    click("Semua jalan, pertahankan");
    await waitFor(() => expect(posts.map((p) => p.path)).toEqual(["/api/tun/keep"]));
  });

  it("on for some apps: one button switches over, and it says that this is not applied yet", async () => {
    ready();
    sys(true);
    await show();
    allApps();
    expect(within(statusCard()).getByText(/Keluar lewat: vps/)).toBeTruthy();
    expect(within(statusCard()).getByText(/Belum diterapkan.*mengikuti proxy macOS/)).toBeTruthy();
    click("Nyalakan untuk semua aplikasi");
    await waitFor(() => expect(posts.map((p) => p.path)).toEqual(["/api/tun/trial", "/api/tun/keep"]));
  });

  it("turning the switch off turns off every coverage, the one that reaches all apps first", async () => {
    ready({ state: "on", source: "vps" });
    sys(true);
    await show();
    fireEvent.click(sw());
    await waitFor(() => expect(posts.map((p) => p.path)).toEqual(["/api/tun/off", "/api/warp/sysproxy"]));
    await within(statusCard()).findByText("Langsung, tanpa proxy");
  });

  it("going back to apps that follow the macOS proxy", async () => {
    ready({ state: "on", source: "vps" });
    await show();
    fireEvent.click(opt(/mengikuti proxy macOS/));
    click("Pindah ke cakupan ini");
    await waitFor(() => expect(posts).toEqual([{ path: "/api/warp/sysproxy", body: { enabled: true } }, { path: "/api/tun/off", body: {} }]));
    expect(await within(statusCard()).findByText(/Keluar lewat: vps/)).toBeTruthy();
  });

  it("strict mode holds all apps: said in Status, which does not claim that they go out through the connection", async () => {
    ready({ state: "held", reason: "dead", strict: true, answers: false, source: "vps" });
    await show();
    const s = statusCard();
    expect(within(s).getByText(/Internet ditahan: vps tidak menjawab/)).toBeTruthy();
    expect(within(s).getByRole("alert").textContent).toMatch(/menahan semua aplikasi.*Tailscale.*tetap jalan/);
    expect(s.textContent).not.toMatch(/Semua aplikasi keluar lewat/);
    click("Matikan proxy", s);
    await waitFor(() => expect(posts[0]).toEqual({ path: "/api/tun/off", body: {} }));
  });

  it("the TUN program stops in strict mode: its own reason, not 'the connection is not answering'", async () => {
    ready({ state: "held", reason: "crash", strict: true, source: "vps" });
    await show();
    expect(within(statusCard()).getByText("Internet semua aplikasi ditahan")).toBeTruthy();
    expect(within(statusCard()).getByRole("alert").textContent).toMatch(/program TUN berhenti sendiri/);
    expect(within(statusCard()).queryByRole("button", { name: "Sambungkan lagi" })).toBeNull();
  });

  it("paused without strict mode: says that traffic goes out without a proxy", async () => {
    ready({ state: "waiting", reason: "dead", answers: false, source: "vps" });
    await show();
    expect(within(statusCard()).getByText("Terjeda, keluar tanpa proxy")).toBeTruthy();
    expect(within(statusCard()).queryByText("Dipakai sekarang")).toBeNull();
    expect(sw().getAttribute("aria-checked")).toBe("true");
  });

  it("fails to turn on: one message with the reason, and the switch is off", async () => {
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

  it("turning the proxy on the other way also closes the message of the failed trial", async () => {
    ready({ state: "failed", reason: "no_internet" });
    await show();
    fireEvent.click(opt(/mengikuti proxy macOS/));
    fireEvent.click(sw());
    await waitFor(() => expect(posts.map((p) => p.path)).toEqual(["/api/warp/sysproxy", "/api/tun/off"]));
  });

  it("the failure message can be closed, and the choice goes back", async () => {
    ready({ state: "failed", reason: "no_internet" });
    await show();
    click("Tutup pesan");
    await waitFor(() => expect(within(statusCard()).queryByText(/tidak bisa dipakai/)).toBeNull());
    expect(posts).toEqual([{ path: "/api/tun/off", body: {} }]);
    expect(screen.queryByRole("button", { name: "Tutup pesan" })).toBeNull();
  });

  it("the trial times out: this is said, and the choice stays visible", async () => {
    ready({ reason: "timeout", changed: "dns" });
    await show();
    expect(opt(/^Semua aplikasi/).checked).toBe(true);
    expect(within(statusCard()).getByText(/tidak sempat dipastikan, jadi dibatalkan/)).toBeTruthy();
    expect(within(statusCard()).getByText(/Rute atau DNS Mac berbeda/)).toBeTruthy();
  });

  it("the root service is silent: does not claim to be safe, and gives the emergency command", async () => {
    ready({ state: "unknown", source: "vps" });
    await show();
    expect(within(statusCard()).getByText("Keadaannya tidak bisa dipastikan")).toBeTruthy();
    expect(within(statusCard()).getAllByText("sudo /bin/bash /Library/MacPanelTun/stop.sh").length).toBeGreaterThan(0);
  });

  it("WARP outside Proxy mode: refused before trying", async () => {
    ready();
    warp = { ...warp, mode: "warp", mode_raw: "Warp", mode_safe: false, state: "disconnected" };
    await show();
    allApps();
    expect(sw().disabled).toBe(true);
    expect(within(statusCard()).getByText(/koneksi lain tidak bisa membawa semua aplikasi/)).toBeTruthy();
  });

  it("says whether UDP is included", async () => {
    tun = { installed: true, loaded: true, outdated: false, state: "on", trial: 180, source: "vps", answers: true, strict: true, udp: true, folder: "/x" };
    await show();
    expect(within(statusCard()).getByText(/TCP dan UDP lewat/)).toBeTruthy();
    cleanup();
    tun = { ...tun, udp: false };
    await show();
    expect(within(statusCard()).getByText(/hanya membawa TCP, jadi UDP ditutup/)).toBeTruthy();
  });

  it("WARP as a full tunnel: can carry all apps, but not the system proxy", async () => {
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

  it("the WARP mode list shows the actual mode, and the Full mode leads to All apps", async () => {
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

  it("Full mode for a WARP that is not chosen: asks to choose it first instead of turning on another connection", async () => {
    ready();
    await show();
    openRow("Cloudflare WARP");
    fireEvent.change(screen.getByLabelText("Mode WARP"), { target: { value: "warp" } });
    expect(screen.queryByRole("button", { name: "Buka Semua aplikasi" })).toBeNull();
    expect(screen.getByText(/Pilih Cloudflare WARP sebagai koneksi dulu/)).toBeTruthy();
  });

  it("needs to be set up again: visible without having to choose All apps first", async () => {
    ready();
    tun = { ...tun, outdated: true };
    await show();
    click("Siapkan ulang", statusCard());
    expect(within(statusCard()).getByRole("heading", { name: "Siapkan ulang" })).toBeTruthy();
    expect(within(statusCard()).getAllByRole("button", { name: "Siapkan ulang" })).toHaveLength(1);
    expect(within(statusCard()).getByText(/Menyiapkan tidak menyalakan apa pun/)).toBeTruthy();
    await waitFor(() => expect(document.activeElement?.id).toBe("px-setup"));
  });

  it("on but needs to be set up again: still called on, with the consequence of turning it off, without contradictory sentences", async () => {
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
    // Choosing another coverage while it is on: only one warning, the one below the choice.
    fireEvent.click(opt(/mengikuti proxy macOS/));
    expect(within(s).queryByText(/perlu disiapkan ulang sebelum bisa dinyalakan/)).toBeNull();
  });

  it("Check IP with full WARP started outside the panel: one line, not labeled as without a proxy", async () => {
    eg.active = "warp";
    warp = { ...warp, mode: "warp", mode_raw: "Warp", mode_safe: false, state: "connected", proxy_alive: false };
    ip = { ...ip, source: "warp", proxy: { ip: "", colo: "", warp: "", error: "x" }, hidden: false, unknown: true };
    await show();
    click("Cek IP");
    await within(statusCard()).findByText("Lewat Cloudflare WARP");
    expect(within(statusCard()).queryByText("Tanpa proxy")).toBeNull();
    expect(within(statusCard()).queryByText("Tidak bisa dipastikan")).toBeNull();
  });

  it("while WARP carries all apps, changing its mode is not offered", async () => {
    eg.active = "warp";
    warp = { ...warp, mode: "warp", mode_raw: "Warp", mode_safe: true, full: true, state: "connected", proxy_alive: false };
    tun = { installed: true, loaded: true, outdated: false, state: "on", trial: 180, source: "warp", answers: true, strict: true, udp: true, folder: "/x" };
    await show();
    expect(within(row("Cloudflare WARP")).getByText("Dipakai")).toBeTruthy();
    openRow("Cloudflare WARP");
    expect(screen.queryByLabelText("Mode WARP")).toBeNull();
  });

  it("switching connections: a response that breaks off because the network changes is not a failure", async () => {
    ready();
    tun = { ...tun, state: "on", source: "vps", answers: true, udp: true };
    await show();
    cut["/api/egress/warp/use"] = () => { eg = { ...eg, active: "warp" }; tun = { ...tun, state: "starting" }; setTimeout(() => { tun = { ...tun, state: "on", source: "warp" }; }, 30); };
    click("Pilih Cloudflare WARP");
    await screen.findByText("Proxy kini lewat Cloudflare WARP.");
    expect(screen.queryByText("putus")).toBeNull();
    expect(posts).toEqual([{ path: "/api/egress/warp/use", body: {} }]);
    // The Pilih button disappears from the chosen connection; the keyboard focus stays in its row.
    expect(screen.queryByRole("button", { name: "Pilih Cloudflare WARP" })).toBeNull();
    await waitFor(() => expect(document.activeElement?.getAttribute("aria-label")).toBe("Rincian Cloudflare WARP"));
  });

  it("the service is stuck during the switch: says that it has not switched yet, not that the server cannot be reached", async () => {
    ready();
    tun = { ...tun, state: "on", source: "vps", answers: true, udp: true };
    await show();
    cut["/api/egress/warp/use"] = () => { eg = { ...eg, active: "warp" }; tun = { ...tun, state: "unknown" }; };
    click("Pilih Cloudflare WARP");
    await screen.findByText(/Koneksi belum berpindah/);
    expect(within(statusCard()).getByRole("button", { name: "Siapkan ulang" })).toBeTruthy();
  });

  it("a connection switch that really did not happen is still reported as failed", async () => {
    ready();
    tun = { ...tun, state: "on", source: "vps", answers: true, udp: true };
    await show();
    cut["/api/egress/warp/use"] = () => undefined;
    click("Pilih Cloudflare WARP");
    await screen.findByText(/Koneksi belum berpindah/);
  });

  it("turning on All apps from a browser on this Mac: a broken response does not cancel turning it on", async () => {
    ready();
    await show();
    allApps();
    cut["/api/tun/trial"] = () => { tun = { ...tun, state: "trial", reason: "", left: 161, answers: true, source: eg.active }; };
    fireEvent.click(sw());
    await waitFor(() => expect(posts.at(-1)?.path).toBe("/api/tun/keep"));
    expect(screen.queryByText("putus")).toBeNull();
  });

  it("Check IP while All apps is on does not claim to have measured the IP without a proxy", async () => {
    tun = { installed: true, loaded: true, outdated: false, state: "on", trial: 180, source: "vps", answers: true, folder: "/x" };
    ip = { ...ip, direct: { ip: "", colo: "", warp: "", error: "tidak bisa diukur selama Semua aplikasi menyala" }, hidden: false, unknown: true };
    await show();
    click("Cek IP");
    expect(await within(statusCard()).findByText(/tidak bisa diukur dari Mac ini/)).toBeTruthy();
    expect(within(statusCard()).queryByText("Tanpa proxy")).toBeNull();
    expect(within(statusCard()).queryByText("Tidak bisa dipastikan")).toBeNull();
  });

  it("the connection used by all apps cannot be deleted before the proxy is turned off", async () => {
    ready({ state: "on", source: "vps" });
    await show();
    openRow("vps");
    click("Hapus vps", row("vps"));
    click("Matikan proxy", screen.getByRole("dialog"));
    await screen.findByPlaceholderText("vps");
    expect(posts).toEqual([{ path: "/api/tun/off", body: {} }]);
  });

  it("the state of All apps cannot be read: the choice is locked and the reason is shown", async () => {
    fail = { "/api/tun": "putus" };
    await show();
    expect(await screen.findByText(/^Pilihan ini terkunci karena keadaan Semua aplikasi tidak terbaca/)).toBeTruthy();
    for (const r of screen.getAllByRole<HTMLInputElement>("radio")) expect(r.disabled).toBe(true);
  });

  it("the proxy status cannot be read: Strict mode is still mentioned and does not disappear", async () => {
    fail = { "/api/warp": "putus" };
    render(<ProxyTab />);
    const h = await screen.findByRole("heading", { name: "Mode ketat" });
    expect(h.closest("section")!.textContent).toContain("Keadaannya tidak terbaca");
  });

  it("one failure reason is not written twice, and the name of the copy button is not a raw key", async () => {
    eg = { active: "warp", sources: [WARP, { id: "akun", kind: "proxy", port: 40300, alive: false, running: true, check: null, count: 2, types: { trojan: 2 }, why: "timeout", why_first: "timeout" } as EgressSource] };
    await show();
    expect(await screen.findByText("Server tidak menjawab sampai batas waktu.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Rincian Cloudflare WARP" }));
    expect(await screen.findByRole("button", { name: "Salin" })).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/\b(fw|cmd)\.[a-z]+/);
  });
});

describe("old information does not contradict the current state", () => {
  it("a Check IP result from another coverage is dropped as soon as the coverage changes", async () => {
    tun = { installed: true, loaded: true, outdated: false, state: "on", trial: 180, source: "vps", answers: true, folder: "/x" };
    ip = { ...ip, direct: { ip: "", colo: "", warp: "", error: "tidak bisa diukur" } };
    await show();
    click("Cek IP");
    await within(statusCard()).findByText(/Diperiksa/);
    fireEvent.click(sw());
    await within(statusCard()).findByText("Langsung, tanpa proxy");
    expect(within(statusCard()).queryByText("tidak bisa diukur")).toBeNull();
  });

  it("an IP measured long ago is no longer shown as the current IP", async () => {
    eg.sources = [WARP, { ...VPS, check: { via: "203.0.*.*", at: Math.floor(Date.now() / 1000) - 53 * 60 } }];
    sys(true);
    await show();
    expect(within(statusCard()).queryByText("203.0.*.*")).toBeNull();
    expect(within(statusCard()).getByText(/terakhir diukur 53 menit lalu/)).toBeTruthy();
  });

  it("result messages and error messages disappear on their own", async () => {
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
