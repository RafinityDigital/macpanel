import { describe, expect, it } from "vitest";
import { addBody, addProblem, countryName, EMPTY_FORM, liveState, showsHomeIp, slug, sourceReady, type AddForm, type EgressSource } from "./egressModel";

const src = (o: Partial<EgressSource>): EgressSource => ({ id: "tor", kind: "tor", port: 40010, alive: true, running: true, installed: true, progress: 100, ...o });
const f = (o: Partial<AddForm>): AddForm => ({ ...EMPTY_FORM, ...o });

describe("sourceReady / liveState", () => {
  it("Tor baru siap bila bootstrap 100%, walau portnya sudah menjawab", () => {
    expect(sourceReady(src({ progress: 60 }))).toBe(false);
    expect(sourceReady(src({ progress: 100 }))).toBe(true);
    expect(sourceReady(src({ alive: false }))).toBe(false);
    expect(sourceReady(src({ kind: "proxy", progress: undefined }))).toBe(true);
  });
  it("memilah siap, memulai, berhenti, belum terpasang", () => {
    expect(liveState(src({}))).toBe("ready");
    expect(liveState(src({ progress: 40 }))).toBe("starting");
    expect(liveState(src({ alive: false, running: false }))).toBe("stopped");
    expect(liveState(src({ installed: false }))).toBe("missing");
  });
});

describe("addProblem", () => {
  it("Tor tanpa isian lain sah", () => expect(addProblem(f({ kind: "tor" }))).toBe(""));
  it("proxy kustom: skema, host, port, dan login berpasangan tanpa spasi", () => {
    const ok = f({ kind: "custom", scheme: "http", host: "up.example", up_port: "3128" });
    expect(addProblem(ok)).toBe("");
    expect(addProblem({ ...ok, scheme: "ftp" })).toBe("scheme");
    expect(addProblem({ ...ok, up_port: "0" })).toBe("port");
    expect(addProblem({ ...ok, user: "u", password: "ok-pass" })).toBe("");
    expect(addProblem({ ...ok, user: "u", password: "ada spasi" })).toBe("login");
    expect(addProblem({ ...ok, user: "u", password: "" })).toBe("login");
    expect(addProblem({ ...ok, user: "", password: "tanpa-user" })).toBe("login");
  });
});

describe("addBody", () => {
  it("hanya mengirim kolom yang relevan; id dibuat dari nama, nama bawaan dari alamat", () => {
    expect(addBody(f({ kind: "tor", host: "sisa", password: "sisa" }), [])).toEqual({ kind: "tor" });
    expect(addBody(f({ kind: "tor", name: "Tor rumah" }), [])).toEqual({ kind: "tor", name: "Tor rumah" });
    const c = f({ kind: "custom", name: "Proxy Kantor", host: "up.example", up_port: "3128", user: "u", password: "pw" });
    expect(addBody(c, ["proxy-kantor"])).toEqual({ kind: "custom", id: "proxy-kantor-2", name: "Proxy Kantor", scheme: "http", host: "up.example", up_port: 3128, user: "u", password: "pw" });
    expect(addBody({ ...c, name: "", user: "", password: "sisa" }, [])).toEqual({ kind: "custom", id: "up-example", name: "up.example", scheme: "http", host: "up.example", up_port: 3128 });
  });
});

it("slug sama dengan aturan id di lab, tidak pernah memakai id yang dicadangkan", () => {
  expect([slug("Singapura 01", []), slug("Café Paris", []), slug("🇸🇬", []), slug("9 Naga", []), slug("proxy", []), slug("tor", [])]).toEqual(["singapura-01", "cafe-paris", "akun", "naga", "proxy-2", "tor-2"]);
  expect(slug("Langganan Singapura Cepat Sekali", ["langganan-singap"])).toBe("langganan-singap-2");
  for (const n of ["a", "-x-", "x".repeat(60), "a b c d e f g h i j k"]) expect(slug(n, [])).toMatch(/^[a-z][a-z0-9-]{1,19}$/);
});

describe("akun lewat mihomo", () => {
  const acc = (o: Partial<EgressSource>) => src({ kind: "proxy", alive: false, running: true, ...o });
  it("sedang dijalankan tetapi belum melayani: menyambungkan, atau gagal bila alasannya diketahui", () => {
    expect([liveState(acc({})), liveState(acc({ why: "auth" })), liveState(acc({ alive: true, why: "" })), liveState(acc({ running: false, why: "refused" }))]).toEqual(["connecting", "failing", "ready", "stopped"]);
  });
  it("IP rumah terlihat hanya bila server memastikannya sama; tidak tahu bukan berarti sama", () => {
    const c = (different?: boolean | null) => showsHomeIp(acc({ check: { via: "1.2.*.*", at: 1, different } }));
    expect([c(false), c(true), c(null), c(), showsHomeIp(acc({ check: null }))]).toEqual([true, false, false, false, false]);
  });
  it("nama negara mengikuti bahasa; kode aneh diabaikan", () => {
    expect([countryName("SG", "id-ID"), countryName("T1", "id-ID"), countryName(undefined, "id-ID")]).toEqual(["Singapura", "", ""]);
  });
});
