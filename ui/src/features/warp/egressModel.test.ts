import { countryName, hasResult, internalAccess, vpsProblem } from "./egressModel";
import { describe, expect, it } from "vitest";
import { addBody, addProblem, canRemove, canStartStop, canUse, EMPTY_FORM, liveState, sourceReady, sourceState, type AddForm, type EgressSource } from "./egressModel";

const src = (o: Partial<EgressSource>): EgressSource => ({ id: "tor", kind: "tor", port: 40010, alive: true, running: true, installed: true, progress: 100, ...o });
const FP = "SHA256:" + "A".repeat(43);
const f = (o: Partial<AddForm>): AddForm => ({ ...EMPTY_FORM, ...o });

describe("sourceReady / sourceState", () => {
  it("Tor baru siap bila bootstrap 100%, walau portnya sudah menjawab", () => {
    expect(sourceReady(src({ progress: 60 }))).toBe(false);
    expect(sourceReady(src({ progress: 100 }))).toBe(true);
    expect(sourceReady(src({ alive: false }))).toBe(false);
    expect(sourceReady(src({ kind: "ssh", progress: undefined }))).toBe(true);
  });
  it("memilah aktif, siap, memulai, berhenti, belum terpasang", () => {
    expect(sourceState(src({}), "tor")).toBe("active");
    expect(sourceState(src({}), "warp")).toBe("ready");
    expect(sourceState(src({ progress: 40 }), "warp")).toBe("starting");
    expect(sourceState(src({ alive: false, running: false }), "warp")).toBe("stopped");
    expect(sourceState(src({ installed: false }), "warp")).toBe("missing");
    expect(sourceState(src({ installed: false }), "tor")).toBe("missing");
  });
});

describe("aksi yang diizinkan", () => {
  it("hanya yang siap dan belum aktif yang bisa dipakai", () => {
    expect(canUse(src({}), "warp")).toBe(true);
    expect(canUse(src({}), "tor")).toBe(false);
    expect(canUse(src({ progress: 50 }), "warp")).toBe(false);
    expect(canUse(src({ alive: false }), "warp")).toBe(false);
  });
  it("WARP dan sumber aktif tidak bisa dihapus; WARP tidak bisa dimulai/dihentikan dari sini", () => {
    expect(canRemove(src({ id: "warp", kind: "warp" }), "tor")).toBe(false);
    expect(canRemove(src({}), "tor")).toBe(false);
    expect(canRemove(src({}), "warp")).toBe(true);
    expect(canStartStop(src({ id: "warp", kind: "warp" }))).toBe(false);
    expect(canStartStop(src({ installed: false }))).toBe(false);
    expect(canStartStop(src({}))).toBe(true);
  });
});

describe("addProblem", () => {
  it("Tor tanpa isian lain sah; id harus berpola bila diisi", () => {
    expect(addProblem(f({ kind: "tor" }))).toBe("");
    expect(addProblem(f({ kind: "tor", id: "Bad Id" }))).toBe("id");
    expect(addProblem(f({ kind: "tor", id: "x" }))).toBe("id");
  });
  it("SSH butuh host, pengguna, port, jalur kunci absolut tanpa '..', dan sidik jari SHA256", () => {
    const ok = f({ kind: "ssh", host: "vps.example.com", user: "tunnel", key: "/opt/keys/.ssh/vps", fingerprint: FP });
    expect(addProblem(ok)).toBe("");
    expect(addProblem({ ...ok, host: "bad host" })).toBe("host");
    expect(addProblem({ ...ok, user: "a;b" })).toBe("user");
    expect(addProblem({ ...ok, ssh_port: "70000" })).toBe("port");
    expect(addProblem({ ...ok, key: "relatif" })).toBe("key");
    expect(addProblem({ ...ok, key: "/a/../b" })).toBe("key");
    expect(addProblem({ ...ok, fingerprint: "SHA256:pendek" })).toBe("fingerprint");
    expect(addProblem({ ...ok, fingerprint: "MD5:aa" })).toBe("fingerprint");
  });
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
  it("hanya mengirim kolom yang relevan, dan password hanya bila ada user", () => {
    expect(addBody(f({ kind: "tor", host: "sisa", password: "sisa" }))).toEqual({ kind: "tor" });
    const c = addBody(f({ kind: "custom", id: "kantor", host: "up.example", up_port: "3128", user: "u", password: "pw", key: "sisa" }));
    expect(c).toEqual({ kind: "custom", id: "kantor", scheme: "http", host: "up.example", up_port: 3128, user: "u", password: "pw" });
    expect(addBody(f({ kind: "custom", host: "up.example", up_port: "3128", password: "tanpa-user" }))).not.toHaveProperty("password");
    expect(addBody(f({ kind: "ssh", host: "h.example", user: "t", key: "/k", fingerprint: FP, password: "sisa" }))).toEqual({ kind: "ssh", host: "h.example", user: "t", ssh_port: 22, key: "/k", fingerprint: FP });
  });
});

describe("liveState", () => {
  it("keadaan sumber tidak tergantung sumber yang dipakai (chip Dipakai tampil terpisah)", () => {
    expect(liveState(src({}))).toBe("ready");
    expect(liveState(src({ alive: false, running: false }))).toBe("stopped");
    expect(liveState(src({ installed: false }))).toBe("missing");
  });
});

describe("tunnel VPS", () => {
  const vps = (o: Partial<EgressSource>) => src({ kind: "ssh", alive: false, running: true, ...o });
  it("sedang dijalankan tetapi belum melayani: menyambungkan, atau gagal bila alasannya diketahui", () => {
    expect(liveState(vps({}))).toBe("connecting");
    expect(liveState(vps({ why: "key_rejected" }))).toBe("failing");
    expect(liveState(vps({ alive: true, why: "" }))).toBe("ready");
    expect(liveState(vps({ running: false, why: "refused" }))).toBe("stopped");
  });
  it("akses internal: satu terbuka sudah cukup, diblokir hanya bila keduanya terbukti", () => {
    const c = (loopback: "blocked" | "open" | "unknown", metadata: "blocked" | "open" | "unknown") => internalAccess({ via: "", at: 0, internal: { loopback, metadata } });
    expect([c("blocked", "blocked"), c("blocked", "open"), c("blocked", "unknown"), c("open", "unknown")]).toEqual(["blocked", "open", "unknown", "open"]);
    expect(internalAccess(null)).toBeNull();
  });
  it("nama negara mengikuti bahasa; kode aneh diabaikan", () => {
    expect(countryName("SG", "id-ID")).toBe("Singapura");
    expect(countryName("T1", "id-ID")).toBe("");
    expect(countryName(undefined, "id-ID")).toBe("");
  });
  it("vpsProblem mewajibkan nama yang belum dipakai", () => {
    const f = { id: "vps-sg", host: "vps.example", ssh_port: "22" };
    expect(vpsProblem(f, [])).toBe("");
    expect(vpsProblem({ ...f, id: "" }, [])).toBe("id");
    expect(vpsProblem(f, ["vps-sg"])).toBe("taken");
    expect(vpsProblem({ ...f, host: "a;b" }, [])).toBe("host");
    expect(vpsProblem({ ...f, ssh_port: "70000" }, [])).toBe("port");
  });
  it("hasResult menerima baris yang terpotong lebar terminal, menolak yang tidak lengkap", () => {
    const line = `MACPANEL-PROXY v1 user=macpanel-proxy port=22 hostkey=SHA256:${"A".repeat(43)}`;
    expect(hasResult(`Selesai\n${line}\nroot@vps:~#`)).toBe(true);
    expect(hasResult(`${line.slice(0, 70)}\r\n${line.slice(70)}`)).toBe(true);
    expect(hasResult(line.slice(0, -5))).toBe(false);
    expect(hasResult("")).toBe(false);
  });
});
