// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { LOCALES, setLang } from "../../i18n";
import type { DnsReport, MacSide, NetSide } from "./dns";

const ME = "100.64.0.9";
const MAC: MacSide = { state: "ok", ip: "127.0.0.1", server: "127.0.0.1", port: 5354, cause: null, steps: [] };
const NET: NetSide = { state: "ok", ip: ME, server: ME, port: 53, cause: null, steps: [], route: "set" };
let report: DnsReport;
vi.mock("../../api", () => ({ get: async (p: string) => (p === "/api/doh" || p === "/api/dns/lock" ? new Promise(() => {}) : report), post: async () => ({}), errText: String }));

import DnsTab from "./DnsTab";

const show = async (over: Partial<DnsReport> = {}) => {
  report = { tld: "lab", mac: MAC, tailnet: NET, sites: { total: 10, bad: [] }, config: [`address=/lab/${ME}`], resolver: "nameserver 127.0.0.1\nport 5354", tailscale_ip: ME, ...over };
  render(<DnsTab />);
  await screen.findByText(/Di Mac ini|On this Mac/, { selector: "strong" });
};
const line = () => document.querySelector(".px-line")!.textContent;
const row = (name: string) => within(screen.getByText(name, { selector: "strong" }).closest("li")!);

describe("tab DNS", () => {
  beforeEach(() => setLang("id"));
  afterEach(() => { cleanup(); setLang("id"); });

  it("semua beres: jawaban dulu, dua jalur dengan alamatnya, satu baris untuk situs, tanpa perintah", async () => {
    await show();
    expect(line()).toBe("Alamat situs .lab dikenali di Mac ini dan di perangkat Tailscale.");
    expect(row("Di Mac ini").getByText("127.0.0.1")).toBeTruthy();
    expect(row("Di Mac ini").getByText(/resolver lokal di Mac ini, port 5354.*tanpa internet/)).toBeTruthy();
    expect(row("Di perangkat Tailscale").getByText(ME)).toBeTruthy();
    expect(screen.getByText("10 situs diperiksa, semuanya mengarah ke Mac ini.")).toBeTruthy();
    expect(screen.queryAllByRole("button")).toEqual([]);
    // isi berkas mentah hanya di dalam rincian yang tertutup
    const raw = screen.getByText(/nameserver 127/);
    expect(raw.closest("details")?.open).toBe(false);
  });

  it("resolver Mac ini mati: sisi yang rusak disebut, langkahnya bisa disalin, situs tidak dilaporkan satu per satu", async () => {
    await show({ mac: { ...MAC, state: "down", ip: null, cause: "local", steps: [{ code: "restart", cmd: "launchctl kickstart -k x" }] } });
    expect(line()).toBe("Mac ini tidak bisa membuka situs .lab.");
    expect(row("Di Mac ini").getByText("Resolver lokal di 127.0.0.1 port 5354 tidak menjawab.")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Perbaiki di Mac ini" })).getByText("launchctl kickstart -k x")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Perbaiki untuk perangkat Tailscale" })).toBeNull();
  });

  it("tanpa Tailscale dan tanpa resolver lokal bukan kerusakan", async () => {
    await show({ tld: "test", tailscale_ip: null, mac: { ...MAC, server: null, port: null }, tailnet: { ...NET, state: "off", ip: null, server: null, port: null, cause: "absent", route: "unknown" }, resolver: null, config: [] });
    expect(line()).toBe("Alamat situs .test dikenali di Mac ini.");
    expect(row("Di perangkat Tailscale").getByText("Tidak terpasang")).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/\.lab|5354|tanpa internet/);
  });

  it("what the panel can repair leads to its card, not to Terminal", async () => {
    await show({ mac: { ...MAC, state: "down", ip: null, cause: "norecord", steps: [{ code: "lock", cmd: "lab dns lock --local" }] } });
    const fix = within(screen.getByRole("region", { name: "Perbaiki di Mac ini" }));
    expect(fix.getByText("Atur dan jalankan dnsmasq")).toBeTruthy();
    expect(fix.getByRole("button", { name: "Buka kartu Berkas dnsmasq" })).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/lab dns lock|di Terminal|di konsol/);
    cleanup();
    await show({ mac: { ...MAC, state: "down", ip: null, cause: "nodnsmasq", steps: [{ code: "install", cmd: "brew install dnsmasq" }, { code: "lock", cmd: "lab dns lock --local" }] } });
    expect(screen.getByText("brew install dnsmasq")).toBeTruthy();
    expect(document.body.textContent).toMatch(/Jalankan perintahnya di Terminal/);
  });

  it("split DNS belum diisi: gagal walau dnsmasq menjawab, dengan nilai yang harus diisi", async () => {
    await show({ tailnet: { ...NET, state: "down", cause: "noroute", route: "none", steps: [{ code: "route", ip: ME, zone: "lab" }] } });
    expect(line()).toBe("Perangkat Tailscale tidak bisa membuka situs .lab.");
    expect(row("Di perangkat Tailscale").getByText("Belum diarahkan")).toBeTruthy();
    expect(screen.getByText(new RegExp(`domain lab, nameserver ${ME}`))).toBeTruthy();
    expect(screen.getByRole("link", { name: /konsol|DNS Tailscale/ }).getAttribute("href")).toMatch(/^https:\/\/login\.tailscale\.com\//);
  });

  it("situs hanya didaftar bila salah, dihitung per nama", async () => {
    await show({ sites: { total: 10, bad: [{ name: "a.lab", where: "mac", ip: "10.0.0.7" }, { name: "a.lab", where: "tailnet", ip: null }] } });
    expect(line()).toBe("1 situs mengarah ke alamat yang salah.");
    expect(screen.getAllByText("a.lab").length).toBe(2);
    expect(screen.queryByText(/situs diperiksa/)).toBeNull();
  });

  it("setiap kode dari CLI punya kalimat di semua bahasa", () => {
    const keys = [
      ...["local", "remote", "nodnsmasq", "noresolver", "elsewhere", "norecord", "address", "cache", "hosts"].map((c) => `mac.${c}`),
      ...["absent", "stopped", "local", "stale", "norecord", "nodnsmasq", "otherserver", "noroute", "ok", "routeUnknown"].map((c) => `net.${c}`),
      ...["edit", "restart", "install", "resolver", "flush", "route"].map((c) => `step.${c}`),
      ...["local", "other", "system"].map((c) => `via.${c}`),
      ...["both", "mac", "macBad", "netBad", "allBad", "sites"].map((c) => `h.${c}`),
      ...["ok", "down", "wrong", "noroute", "absent", "stopped"].map((c) => `c.${c}`),
    ];
    for (const l of Object.values(LOCALES)) for (const k of keys) expect(l.messages[`system.dns.${k}`], k).toBeTruthy();
  });
});
