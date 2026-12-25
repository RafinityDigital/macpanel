import { describe, expect, it } from "vitest";
import { liveState, type EgressSource } from "./egressModel";
import { asksInsecure, bySpeed, isPlainHttp, suggestName, typeList, type ProxyServer } from "./serverModel";

const sv = (key: string, o: Partial<ProxyServer> = {}): ProxyServer => ({ key, name: key, type: "trojan", host: "***.example.com", ms: null, ok: null, insecure: "", plain: false, blocked: false, ...o });

describe("serverModel", () => {
  it("sorts: fastest, not tested, failed, not used", () => {
    const rows = [sv("gagal", { ok: false }), sv("baru1"), sv("blok", { blocked: true }), sv("lambat", { ok: true, ms: 300 }), sv("cepat", { ok: true, ms: 20 }), sv("baru2")];
    expect(bySpeed(rows).map((r) => r.key)).toEqual(["cepat", "lambat", "baru1", "baru2", "gagal", "blok"]);
    expect(rows[0].key).toBe("gagal"); // the input is not changed
  });
  it("recognizes an http subscription, not links or https", () => {
    expect(isPlainHttp(" http://sub.example/x \n")).toBe(true);
    for (const s of ["https://sub.example/x", "trojan://a@b.example:1", "http://a b", ""]) expect(isPlainHttp(s)).toBe(false);
  });
  it("only a certificate refusal brings up the choice", () => {
    const e = (output: string) => ({ data: { output } });
    expect(asksInsecure(e("lab: 2 dari 5 server meminta sertifikat TLS tidak diperiksa; pilih dulu: tetap diperiksa, atau izinkan tanpa pemeriksaan"))).toEqual({ n: "2", m: "5" });
    expect(asksInsecure(e("lab: sumber 'x' sudah ada"))).toBeNull();
    expect(asksInsecure(new Error("x"))).toBeNull();
    expect(asksInsecure(null)).toBeNull();
  });
  it("types are shown under their usual names", () => {
    expect(typeList({ trojan: 2, ss: 1 })).toBe("Trojan, Shadowsocks");
    expect(typeList(undefined)).toBe("");
  });
  it("the state of an account connection follows the test results of its servers, not just the port", () => {
    const s = (o: Partial<EgressSource>): EgressSource => ({ id: "a", kind: "proxy", port: 40300, alive: true, running: true, installed: true, ...o });
    expect(liveState(s({}))).toBe("ready");
    expect(liveState(s({ alive: false, why: "all_down" }))).toBe("failing");
    expect(liveState(s({ alive: false, why: "" }))).toBe("connecting");
    expect(liveState(s({ alive: false, running: false }))).toBe("stopped");
    expect(liveState(s({ installed: false }))).toBe("missing");
  });
});

it("a name is suggested from the account; hashes, subscription URLs, and broken content do not become names", () => {
  const vmess = `vmess://${btoa(JSON.stringify({ ps: "SG VMess", add: "a.example" }))}`;
  expect(suggestName("trojan://pw@a.example:443?sni=x#SG%2001")).toBe("SG 01");
  expect(suggestName("trojan://pw@a.example:443#SG\nvless://u@b.example:443#ID")).toBe("SG +1");
  expect(suggestName(vmess)).toBe("SG VMess");
  expect(suggestName('proxies:\n  - {name: "JP 1", type: ss, server: a.example}\n  - name: JP 2\n    server: b.example')).toBe("JP 1 +1");
  for (const s of ["", "trojan://pw@a.example:443", "trojan://pw@a.example:443#21b8603d", "https://sub.example/x?token=abc", "vmess://!!", "trojan://pw@a.example:443#%E0%A4%A"]) expect(suggestName(s), s).toBe("");
});
