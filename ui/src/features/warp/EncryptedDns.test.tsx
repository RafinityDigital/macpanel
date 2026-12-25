// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";
import type { DohStatus, DohTest } from "./dohModel";

const OFF: DohStatus = { installed: true, enabled: false, provider: "", providers: ["cloudflare", "quad9", "google"], agent: false, guard: false, snippet: false, upstream_ok: false, system_ok: false, services: [{ name: "Wi-Fi", dns: [], ours: false }] };
const ON: DohStatus = { ...OFF, enabled: true, provider: "quad9", agent: true, guard: true, snippet: true, upstream_ok: true, system_ok: true, services: [{ name: "Wi-Fi", dns: ["127.0.0.1"], ours: true }, { name: "Ethernet", dns: ["9.9.9.9"], ours: false }] };
let doh: DohStatus;
let result: DohTest;
let fail: Record<string, string>;
let hang = false;
const posts: { path: string; body: unknown }[] = [];
vi.mock("../../api", () => ({
  get: async (p: string) => {
    if (hang) return new Promise(() => {});
    if (fail[p]) throw new Error(fail[p]);
    return p === "/api/doh" ? doh : new Promise(() => {});
  },
  post: async (path: string, body: unknown) => {
    posts.push({ path, body });
    if (fail[path]) throw new Error(fail[path]);
    if (path === "/api/doh/on") doh = { ...ON, provider: (body as { provider: string }).provider };
    if (path === "/api/doh/off") doh = OFF;
    return result;
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));

import EncryptedDnsCard, { EncryptedDnsLine } from "./EncryptedDns";
import DnsTab from "../system/DnsTab";

const btn = (name: string) => screen.getByRole("button", { name });
const text = () => document.body.textContent!;

describe("encrypted DNS in the DNS tab", () => {
  beforeEach(() => { doh = OFF; fail = {}; hang = false; posts.length = 0; result = { provider: "cloudflare", plain: "182.0.*.*", doh: "104.22.*.*", system: "", intercepted: true, system_uses_doh: false }; });
  afterEach(() => { cleanup(); setLang("id"); location.hash = ""; });

  it("turning on: the password is only asked for after the button is pressed, is sent once together with the provider, and is then gone", async () => {
    render(<EncryptedDnsCard />);
    expect(await screen.findByText("Mati")).toBeTruthy();
    expect(document.querySelector("input[type=password]")).toBeNull();
    fireEvent.click(btn("Nyalakan DNS terenkripsi"));
    expect(text()).toMatch(/Tujuan pertanyaan terenkripsi.*Dipakai sekali untuk memulai ulang layanan DNS lokal/);
    fireEvent.change(screen.getByLabelText("Penyedia DNS-over-HTTPS"), { target: { value: "google" } });
    const pw = document.querySelector<HTMLInputElement>("input[type=password]")!;
    fireEvent.change(pw, { target: { value: "rahasia" } });
    fireEvent.click(btn("Nyalakan DNS terenkripsi"));
    expect(pw.value).toBe("");
    expect(await screen.findByText("DNS terenkripsi menyala. Jalankan uji untuk memastikan.")).toBeTruthy();
    expect(posts).toEqual([{ path: "/api/doh/on", body: { password: "rahasia", provider: "google" } }]);
    expect(screen.getByText("Google (8.8.8.8)")).toBeTruthy();
    expect(document.querySelector("input[type=password]")).toBeNull();
    expect(text()).not.toMatch(/anonim|100%/i);
  });

  it("turning on fails: the reason is shown and the form stays", async () => {
    fail["/api/doh/on"] = "password sudo salah";
    render(<EncryptedDnsCard />);
    fireEvent.click(await screen.findByRole("button", { name: "Nyalakan DNS terenkripsi" }));
    fireEvent.change(document.querySelector("input[type=password]")!, { target: { value: "x" } });
    fireEvent.click(btn("Nyalakan DNS terenkripsi"));
    expect(await screen.findByText("password sudo salah")).toBeTruthy();
    expect(document.querySelector("input[type=password]")).toBeTruthy();
  });

  it("the focus moves along: into the form, back to the button on Cancel, and to Turn off once it is on", async () => {
    render(<EncryptedDnsCard />);
    fireEvent.click(await screen.findByRole("button", { name: "Nyalakan DNS terenkripsi" }));
    expect(document.activeElement).toBe(screen.getByLabelText("Penyedia DNS-over-HTTPS"));
    fireEvent.click(btn("Batal"));
    expect(document.activeElement).toBe(btn("Nyalakan DNS terenkripsi"));
    fireEvent.click(btn("Nyalakan DNS terenkripsi"));
    fireEvent.change(document.querySelector("input[type=password]")!, { target: { value: "x" } });
    fireEvent.click(btn("Nyalakan DNS terenkripsi"));
    await waitFor(() => expect(document.activeElement?.textContent).toMatch(/^\s*Matikan/));
  });

  it("full WARP replaces the DNS: the card says so instead of writing as if the chosen provider were in use", async () => {
    doh = { ...ON, provider: "google", taken_by: "warp" };
    render(<EncryptedDnsCard />);
    expect(await screen.findByText("Ditangani WARP")).toBeTruthy();
    expect(screen.queryByText("Menyala")).toBeNull();
    expect(text()).toMatch(/lewat Cloudflare\. Google \(8\.8\.8\.8\) dipakai lagi/);
  });

  it("on: the provider, the test with three resolvers, the DNS of each service, and turning off without a password", async () => {
    doh = ON;
    result = { ...result, plain: "a", doh: "a", system: "b", intercepted: false };
    render(<EncryptedDnsCard />);
    expect(await screen.findByText("Menyala")).toBeTruthy();
    expect(screen.getByText("Quad9 (9.9.9.9)")).toBeTruthy();
    expect(text()).toMatch(/Operator jaringan bisa mencegat DNS biasa.*Yang berubah hanya resolver/);
    expect(text()).toMatch(/Wi-Fi 127\.0\.0\.1Terenkripsi.*Ethernet 9\.9\.9\.9Diatur manual/);
    fireEvent.click(btn("Uji pencegatan"));
    expect(await screen.findByText(/^Tidak dicegat/)).toBeTruthy();
    expect(screen.getByText("Lewat Mac ini menampilkan resolver")).toBeTruthy();
    fireEvent.click(btn("Matikan dan kembalikan DNS"));
    expect(await screen.findByText("DNS dikembalikan seperti sebelumnya.")).toBeTruthy();
    expect(posts.map((p) => p.path)).toEqual(["/api/doh/test", "/api/doh/off"]);
  });

  it("test: intercepted, and no conclusion yet when one path is silent", async () => {
    render(<EncryptedDnsCard />);
    fireEvent.click(await screen.findByRole("button", { name: "Uji pencegatan" }));
    expect(await screen.findByText(/^Dicegat/)).toBeTruthy();
    expect(screen.queryByText("Lewat Mac ini menampilkan resolver")).toBeNull();
    result = { ...result, doh: "" };
    fireEvent.click(btn("Uji pencegatan"));
    expect(await screen.findByText(/^Belum bisa disimpulkan/)).toBeTruthy();
    expect(screen.getByText("tidak ada jawaban")).toBeTruthy();
  });

  it("test while All apps is on: says that no test is needed, not that plain DNS does not answer", async () => {
    result = { ...result, plain: "", intercepted: false, carried: true };
    render(<EncryptedDnsCard />);
    fireEvent.click(await screen.findByRole("button", { name: "Uji pencegatan" }));
    expect(await screen.findByText(/^Tidak perlu diuji: selama Semua aplikasi menyala/)).toBeTruthy();
    expect(screen.queryByText("tidak ada jawaban")).toBeNull();
    expect(screen.queryByText("DNS biasa menampilkan resolver")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("on but not answering: the problem is explained and it can be turned off", async () => {
    doh = { ...ON, upstream_ok: false };
    render(<EncryptedDnsCard />);
    expect(await screen.findByText("Menyala, tidak menjawab")).toBeTruthy();
    expect(screen.getByText(/^DoH lokal tidak menjawab/)).toBeTruthy();
    expect(btn("Matikan dan kembalikan DNS")).toBeTruthy();
  });

  it("not installed: says that the panel installs it, and the button stays", async () => {
    doh = { ...OFF, installed: false };
    render(<EncryptedDnsCard />);
    expect(await screen.findByText(/dnscrypt-proxy belum terpasang/)).toBeTruthy();
    expect(btn("Nyalakan DNS terenkripsi")).toBeTruthy();
  });

  it("cannot be read: the card title stays and it can be tried again", async () => {
    fail["/api/doh"] = "gagal membaca status DNS terenkripsi";
    render(<EncryptedDnsCard />);
    expect(await screen.findByText(/^Gagal membaca status/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "DNS terenkripsi" })).toBeTruthy();
    fail = {};
    fireEvent.click(screen.getByRole("button"));
    expect(await screen.findByText("Mati")).toBeTruthy();
  });

  it("DNS tab: local addresses first, this card after them; the link lands on this card", async () => {
    location.hash = "#/sistem/dns/terenkripsi";
    render(<DnsTab />);
    await waitFor(() => expect(document.activeElement?.id).toBe("px-doh"));
    const h = screen.getAllByRole("heading", { level: 2 }).map((x) => x.textContent!.trim());
    expect(h).toHaveLength(3);
    expect(h[2]).toBe("DNS terenkripsi");
  });

  it("opening the DNS tab the normal way does not move the focus", async () => {
    location.hash = "#/sistem/dns";
    render(<DnsTab />);
    await screen.findByText("Mati");
    expect(document.activeElement).toBe(document.body);
  });
});

describe("one encrypted DNS line in the Proxy tab", () => {
  beforeEach(() => { doh = OFF; fail = {}; hang = false; });
  afterEach(() => { cleanup(); setLang("id"); });

  it("names its state and links to the DNS tab, also while loading or after a failure", async () => {
    const link = () => screen.getByRole("link").getAttribute("href");
    const cases: [string, () => void][] = [
      ["Mati", () => {}],
      ["Menyala", () => { doh = ON; }],
      ["Menyala, tidak menjawab", () => { doh = { ...ON, system_ok: false }; }],
      ["Keadaannya tidak terbaca. Tekan Muat ulang.", () => { fail["/api/doh"] = "x"; }],
      ["Memuat…", () => { hang = true; }],
    ];
    for (const [want, set] of cases) {
      doh = OFF; fail = {}; hang = false;
      set();
      render(<EncryptedDnsLine />);
      expect(await screen.findByText(want)).toBeTruthy();
      expect(link()).toBe("#/sistem/dns/terenkripsi");
      expect(screen.queryAllByRole("button")).toEqual([]);
      cleanup();
    }
  });
});
