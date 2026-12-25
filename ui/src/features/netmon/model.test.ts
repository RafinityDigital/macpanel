import { describe, expect, it } from "vitest";
import { dnsStatus, fmtMs, internetStatus, netFreshness, tailscaleStatus, uptimePct, type NetData } from "./model";

const ts = (o: object = {}) => ({ state: "Running", self_online: true, peers: 6, peers_online: 2, health: [], ...o });

describe("tailscaleStatus", () => {
  it("connected", () => expect(tailscaleStatus(ts())).toEqual({ tone: "ok", text: "Tersambung" }));
  it("stopped and needs login are important, because remote access is gone", () => {
    expect(tailscaleStatus(ts({ state: "Stopped" }))).toEqual({ tone: "bad", text: "Berhenti" });
    expect(tailscaleStatus(ts({ state: "NeedsLogin" }))).toEqual({ tone: "bad", text: "Perlu login" });
    expect(tailscaleStatus(ts({ state: "Starting" })).tone).toBe("bad");
  });
  it("running but not online", () => expect(tailscaleStatus(ts({ self_online: false }))).toEqual({ tone: "bad", text: "Tidak online" }));
  it("unreadable is not 'connected'", () => expect(tailscaleStatus(null).tone).toBe("mute"));
});

describe("internetStatus", () => {
  it("normal, slow (above the server's threshold), disconnected", () => {
    expect(internetStatus({ ok: true, ms: 6 }, 300).tone).toBe("ok");
    expect(internetStatus({ ok: true, ms: 300 }, 300).tone).toBe("ok");
    expect(internetStatus({ ok: true, ms: 301 }, 300)).toEqual({ tone: "warn", text: "Lambat" });
    expect(internetStatus({ ok: false, ms: null }, 300)).toEqual({ tone: "bad", text: "Terputus" });
    expect(internetStatus(undefined, 300).tone).toBe("mute");
  });
});

describe("dnsStatus", () => {
  it("not tested is not failed", () => expect(dnsStatus(null).tone).toBe("mute"));
  it("answered and failed", () => {
    expect(dnsStatus({ name: "a", ok: true, ms: 1 }).tone).toBe("ok");
    expect(dnsStatus({ name: "a", ok: false, ms: null }).tone).toBe("bad");
  });
});

describe("uptimePct", () => {
  it("without samples no number is made up", () => expect(uptimePct(0, 0)).toBe("n/a"));
  it("all good = 100", () => expect(uptimePct(0, 500)).toBe("100%"));
  it("with any failure it is never rounded up to 100", () => {
    expect(uptimePct(1, 5000)).toBe("99,9%");
    expect(uptimePct(1, 100000)).toBe("99,9%");
  });
  it("ordinary numbers", () => {
    expect(uptimePct(5, 100)).toBe("95%");
    expect(uptimePct(1, 3)).toBe("66,7%");
  });
});

const base = (o: Partial<NetData> = {}): NetData => ({
  now: { at: 1000, tailscale: null, internet: { ok: true, ms: 5 }, dns_local: null, dns_public: null, errors: [] },
  stale: false, range: "1h", bucket: 60, interval: 60, series: {}, samples: 1, ts_down: 0, inet_down: 0, dns_local_down: 0, dns_local_n: 0, inet_max_ms: 0, thresholds: { slow_ms: 300 },
  ...o,
});

describe("netFreshness and fmtMs", () => {
  it("no sample yet", () => expect(netFreshness(null, 5).tone).toBe("mute"));
  it("stale", () => expect(netFreshness(base({ stale: true }), 1000 + 1200).text).toContain("20 menit"));
  it("an error from the source is shown", () => {
    const d = base();
    d.now = { ...d.now!, errors: ["tailscale tidak ditemukan"] };
    expect(netFreshness(d, 1010)).toEqual({ tone: "warn", text: "tailscale tidak ditemukan" });
  });
  it("normal", () => expect(netFreshness(base(), 1030).text).toBe("Diperbarui 30 detik lalu."));
  it("the ms format uses a comma and makes nothing up", () => {
    expect(fmtMs(5.8)).toBe("5,8 ms");
    expect(fmtMs(123.4)).toBe("123 ms");
    expect(fmtMs(null)).toBe("n/a");
    expect(fmtMs(NaN)).toBe("n/a");
  });
});
