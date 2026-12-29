import { describe, expect, it } from "vitest";
import type { FwStatus } from "../firewall/model";
import { canBlock, displayName, exRows, localServices, rowStatus, statusInfo, summary, type ExItem, type ExView, type RowStatus } from "./model";

const it_ = (o: Partial<ExItem>): ExItem => ({ key: "x:1", proc: "x", pid: 1, port: 1, bind: "*", scope: "all", system: false, lan_reachable: true, service: "", hidden: false, status: "flagged", ...o });
const view = (o: Partial<ExView> = {}): ExView => ({ now: { at: 1, lan_ip: "192.0.2.10", errors: [] }, stale: false, items: [], allowed: [], defaults: [], findings: 0, confirm_samples: 2, interval: 300, can_edit: true, ...o });
const fw = (ports: number[], helper: Partial<FwStatus["helper"]> = {}): FwStatus => ({
  helper: { installed: true, reachable: true, version: 1, outdated: false, pf_enabled: true, active: ports, pending: null, error: "", ...helper },
  rustdesk_legacy: false,
  ports: ports.map((port) => ({ port, mode: "tailnet" as const })),
  port_tertulis_diblokir: ports,
  install_cmd: "macpanel firewall install",
  protected_any: [22],
  protected_none: [443],
  max_revert: 600,
});
const say = (v: ExView, f: FwStatus | null = null) => summary(v, exRows(v, f)).text;

describe("statusInfo", () => {
  const all: RowStatus[] = ["flagged", "allowed", "system", "guarded", "tailnet", "blocked", "unknown", "loopback", "off", "unproven"];
  it("every status has a text and a hint (not only a color)", () => {
    for (const s of all) {
      const i = statusInfo(s);
      expect(i.label.length, s).toBeGreaterThan(3);
      expect(i.hint.length, s).toBeGreaterThan(10);
    }
  });
  it("the tone is bad only when the port is open without a decision to keep it open", () => {
    expect(all.filter((s) => statusInfo(s).tone === "bad").sort()).toEqual(["flagged", "off"]);
  });
  it("label unik per status", () => expect(new Set(all.map((s) => statusInfo(s).label)).size).toBe(all.length));
});

describe("rowStatus: by the rules in force, not by the check of 5 minutes ago", () => {
  it("a rule in force = Blocked, even when the last check does not know about it yet", () => {
    expect(rowStatus(it_({ port: 8025, status: "flagged" }), [], fw([8025]))).toBe("guarded");
    expect(rowStatus(it_({ port: 5000, status: "system", system: true }), [], fw([5000]))).toBe("guarded");
  });
  it("written but not applied by the firewall: not called Blocked", () => {
    const g = it_({ port: 21118, status: "guarded", pf_guarded: true });
    expect(rowStatus(g, [], fw([21118], { active: [] }))).toBe("off");
    expect(rowStatus(g, [], fw([21118], { pf_enabled: false }))).toBe("off");
  });
  it("the helper does not answer or there is no status yet: unproven", () => {
    const g = it_({ port: 21118, status: "guarded", pf_guarded: true });
    expect(rowStatus(g, [], fw([21118], { reachable: false, active: [] }))).toBe("unproven");
    expect(rowStatus(g, [], null)).toBe("unproven");
  });
  it("a rule that was just removed: judged as open again at once", () => {
    const g = it_({ key: "rustdesk:21118", port: 21118, status: "guarded", pf_guarded: true });
    expect(rowStatus(g, [], fw([]))).toBe("flagged");
    expect(rowStatus(g, ["rustdesk:21118"], fw([]))).toBe("allowed");
    expect(rowStatus({ ...g, lan_reachable: null }, [], fw([]))).toBe("unknown");
    expect(rowStatus({ ...g, lan_reachable: false }, [], fw([]))).toBe("blocked");
  });
});

describe("exRows", () => {
  const items = [
    it_({ key: "a:5", proc: "a", port: 5, status: "loopback", scope: "loopback" }),
    it_({ key: "n:80", proc: "nginx", port: 80, status: "allowed" }),
    it_({ key: "m:8025", proc: "mailpit", port: 8025, status: "flagged" }),
    it_({ key: "r:9", proc: "rapportd", port: 9, status: "system" }),
    it_({ key: "z:1", proc: "z", port: 1, status: "flagged" }),
  ];
  it("those that need attention first, then by port; those only reachable from this Mac are left out", () => {
    expect(exRows(view({ items }), null).map((r) => r.item.key)).toEqual(["z:1", "m:8025", "n:80", "r:9"]);
  });
  it("IPv4 and IPv6 become one row, with the status that needs more attention", () => {
    const two = [it_({ key: "p:7", port: 7, bind: "100.64.0.1", scope: "tailnet", status: "tailnet" }), it_({ key: "p:7", port: 7, bind: "[::]", status: "flagged" })];
    const rows = exRows(view({ items: two }), null);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ status: "flagged", binds: ["100.64.0.1", "[::]"] });
  });
  it("local services are merged by name and port", () => {
    const lo = (bind: string, port: number, proc: string) => it_({ key: `${proc}:${port}`, proc, port, bind, scope: "loopback", status: "loopback" });
    expect(localServices([lo("[::1]", 6379, "redis"), lo("127.0.0.1", 6379, "redis"), lo("127.0.0.1", 1025, "mailpit")])).toEqual(["mailpit 1025", "redis 6379"]);
  });
});

describe("displayName", () => {
  it("a visible process uses its own name", () => expect(displayName({ proc: "mailpit", hidden: false, service: "", port: 8025 })).toBe("mailpit"));
  it("SSH and Screen Sharing (`Berbagi Layar`) are recognized by port; the others name the guess", () => {
    expect(displayName({ proc: "?", hidden: true, service: "ssh", port: 22 })).toBe("SSH");
    expect(displayName({ proc: "?", hidden: true, service: "", port: 5900 })).toBe("Berbagi Layar");
    expect(displayName({ proc: "?", hidden: true, service: "domain", port: 53 })).toBe("Layanan sistem (domain)");
    expect(displayName({ proc: "?", hidden: true, service: "", port: 7 })).toBe("Layanan sistem tak dikenal");
  });
});

describe("summary", () => {
  it("no data yet", () => expect(say(view({ now: null }))).toContain("Belum ada pemeriksaan"));
  it("stale data is not shown as the current state", () => expect(say(view({ stale: true, items: [it_({})] }))).toContain("berhenti"));
  it("without a LAN IP: says honestly that it was not tested, not 'safe'", () => {
    const s = say(view({ now: { at: 1, lan_ip: null, errors: [] } }));
    expect(s).toContain("tidak dapat diuji");
    expect(s).not.toContain("Tidak ada layanan");
  });
  it("counts those that need attention", () => expect(say(view({ items: [it_({}), it_({ key: "y:2" })] }))).toBe("2 layanan terbuka tanpa tanda wajar."));
  it("rules that are not in force are named first, without hiding other open services", () => expect(say(view({ items: [it_({ port: 9 }), it_({ key: "y:2" })] }), fw([9], { active: [] }))).toBe("1 layanan terbuka karena aturan blokirnya tidak berlaku. 1 layanan terbuka tanpa tanda wajar."));
  it("safe: only when there really are none", () => expect(say(view({ items: [it_({ status: "allowed" })] }))).toBe("Tidak ada layanan tak terduga yang terbuka."));
});

describe("canBlock", () => {
  const row = (o: Partial<ExItem>, f: FwStatus | null) => exRows(view({ items: [it_(o)] }), f)[0];
  it("never for SSH, what is already blocked, or what is reachable only over the tailnet", () => {
    const f = fw([88]);
    expect(canBlock(row({ port: 8025 }, f), f)).toBe(true);
    expect(canBlock(row({ port: 443, status: "allowed" }, f), f)).toBe(true); // blocking from the LAN is allowed; a total block is what is forbidden
    expect(canBlock(row({ port: 22, status: "allowed", hidden: true }, f), f)).toBe(false);
    expect(canBlock(row({ port: 88 }, f), f)).toBe(false);
    expect(canBlock(row({ port: 9119, status: "tailnet", scope: "tailnet" }, f), f)).toBe(false);
  });
  it("not offered when the helper is not ready or pf is off: the rule would not take effect", () => {
    for (const f of [null, fw([], { reachable: false }), fw([], { outdated: true }), fw([], { pf_enabled: false })]) expect(canBlock(row({ port: 8025 }, f), f)).toBe(false);
  });
});
