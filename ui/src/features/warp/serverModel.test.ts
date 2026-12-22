import { describe, expect, it } from "vitest";
import { liveState, type EgressSource } from "./egressModel";
import { asksInsecure, bySpeed, isPlainHttp, typeList, type ProxyServer } from "./serverModel";

const sv = (key: string, o: Partial<ProxyServer> = {}): ProxyServer => ({ key, name: key, type: "trojan", host: "***.example.com", ms: null, ok: null, insecure: "", plain: false, blocked: false, ...o });

describe("serverModel", () => {
  it("mengurutkan: tercepat, belum diuji, gagal, tidak dipakai", () => {
    const rows = [sv("gagal", { ok: false }), sv("baru1"), sv("blok", { blocked: true }), sv("lambat", { ok: true, ms: 300 }), sv("cepat", { ok: true, ms: 20 }), sv("baru2")];
    expect(bySpeed(rows).map((r) => r.key)).toEqual(["cepat", "lambat", "baru1", "baru2", "gagal", "blok"]);
    expect(rows[0].key).toBe("gagal"); // masukan tidak diubah
  });
  it("mengenali langganan http, bukan tautan atau https", () => {
    expect(isPlainHttp(" http://sub.example/x \n")).toBe(true);
    for (const s of ["https://sub.example/x", "trojan://a@b.example:1", "http://a b", ""]) expect(isPlainHttp(s)).toBe(false);
  });
  it("hanya penolakan sertifikat yang memunculkan pilihan", () => {
    const e = (output: string) => ({ data: { output } });
    expect(asksInsecure(e("lab: 2 dari 5 server meminta sertifikat TLS tidak diperiksa; pilih dulu: tetap diperiksa, atau izinkan tanpa pemeriksaan"))).toEqual({ n: "2", m: "5" });
    expect(asksInsecure(e("lab: sumber 'x' sudah ada"))).toBeNull();
    expect(asksInsecure(new Error("x"))).toBeNull();
    expect(asksInsecure(null)).toBeNull();
  });
  it("jenis tampil dengan nama lazimnya", () => {
    expect(typeList({ trojan: 2, ss: 1 })).toBe("Trojan, Shadowsocks");
    expect(typeList(undefined)).toBe("");
  });
  it("keadaan koneksi akun mengikuti hasil uji server, bukan port saja", () => {
    const s = (o: Partial<EgressSource>): EgressSource => ({ id: "a", kind: "proxy", port: 40300, alive: true, running: true, installed: true, ...o });
    expect(liveState(s({}))).toBe("ready");
    expect(liveState(s({ alive: false, why: "all_down" }))).toBe("failing");
    expect(liveState(s({ alive: false, why: "" }))).toBe("connecting");
    expect(liveState(s({ alive: false, running: false }))).toBe("stopped");
    expect(liveState(s({ installed: false }))).toBe("missing");
  });
});
