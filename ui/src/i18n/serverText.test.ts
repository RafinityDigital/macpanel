// @vitest-environment jsdom
/// <reference types="node" />
import { afterEach, describe, expect, it } from "vitest";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { alertDetail, errFromBody, errMsg, matchServerText, summaryLine, svcDesc } from "../serverText";
import { errText, ApiError } from "../api";
import { jobLabel, jobSummary, lastLineText } from "../jobs";
import { LOCALES, setLang } from "./index";

const repo = join(process.cwd(), "..");

/** Semua berkas sumber (bukan tes) berakhiran ext di bawah dir, rekursif. */
function files(dir: string, ext: string): string[] {
  const out: string[] = [];
  for (const n of readdirSync(dir)) {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) {
      if (n !== "__pycache__") out.push(...files(p, ext));
    } else if (n.endsWith(ext) && !n.endsWith(`_test${ext}`)) out.push(p);
  }
  return out;
}

const ID_WORDS = /\b(tidak|gagal|harus|sudah|belum|untuk|dengan|ketik|ulang|hanya|tanpa|atau|lewat|dulu|situs|berkas|pengguna|layanan|dihapus|terpasang)\b/i;

describe("teks server di UI dua bahasa", () => {
  afterEach(() => setLang("id"));

  it("setiap pesan literal WriteError di internal/** dikenali kamus err.* dan punya terjemahan en", () => {
    let n = 0;
    for (const f of files(join(repo, "internal"), ".go")) {
      for (const m of readFileSync(f, "utf8").matchAll(/WriteError\(w, \d+, "((?:[^"\\]|\\.)*)"\)/g)) {
        const msg = JSON.parse(`"${m[1]}"`) as string;
        n++;
        const hit = matchServerText("err.", msg);
        expect(hit?.key, `belum terdaftar (tambahkan di internal/core/errtexts.go, lalu make gen-api): ${msg}`).toMatch(/^err\./);
        expect(LOCALES.en.messages[hit!.key], `terjemahan en hilang: ${hit!.key}`).toBeTruthy();
      }
    }
    expect(n).toBeGreaterThan(300);
  });

  it("nilai en untuk err.*, jobsum.*, dan job.* tidak memuat kata Indonesia", () => {
    for (const [k, v] of Object.entries(LOCALES.en.messages)) {
      if (!/^(err|jobsum|job)\./.test(k)) continue;
      expect(ID_WORDS.test(v.replace("type hapus", "")), `${k}: ${v}`).toBe(false);
    }
  });

  it("errFromBody memakai code+args dari server, dan argumen yang berupa pesan server ikut diterjemahkan", () => {
    setLang("en");
    expect(errFromBody({ error: "pengaturan tidak didukung: x", code: "err.common.unsupported_setting", args: { key: "x" } }, "")).toBe("unsupported setting: x");
    expect(errMsg("ditolak kebijakan: baris 3: direktif 'lua' tidak diizinkan")).toBe("refused by policy: line 3: directive 'lua' is not allowed");
    expect(errMsg("baris 4: listen: hanya 80, [::]:80, 443 ssl, [::]:443 ssl")).toBe("line 4: listen: only 80, [::]:80, 443 ssl, [::]:443 ssl");
    expect(errMsg("job masih berjalan; tunggu sampai selesai")).toBe("the job is still running; wait until it finishes");
    expect(errFromBody({ error: "teks baru tanpa kode" }, "HTTP 500")).toBe("teks baru tanpa kode");
    expect(errFromBody({ code: "err.tidak.ada" }, "HTTP 500")).toBe("HTTP 500");
    setLang("id");
    expect(errFromBody({ error: "akun ini hanya-baca", code: "err.core.account_readonly" }, "")).toBe("akun ini hanya-baca");
    expect(errMsg("ditolak kebijakan: baris 3: direktif 'lua' tidak diizinkan")).toBe("ditolak kebijakan: baris 3: direktif 'lua' tidak diizinkan");
  });

  it("errText: 403 akun hanya-baca, galat validasi, dan aksi gagal (422 tanpa error) dalam bahasa en", () => {
    setLang("en");
    expect(errText(new ApiError(403, "akun ini hanya-baca", { error: "akun ini hanya-baca", code: "err.core.account_readonly" }))).toBe("this account is read-only");
    expect(errText(new ApiError(400, "aksi harus start, stop, atau restart", { error: "aksi harus start, stop, atau restart" }))).toBe("action must be start, stop or restart");
    expect(errText(new ApiError(422, "HTTP 422", { job: 3, status: "gagal", output: "lab: x" }))).toBe("Failed\nlab: x");
  });

  it("pesan offsite dari CLI ikut terdaftar dan diterjemahkan", () => {
    const py = readFileSync(join(repo, "cli/labcli/backupdest.py"), "utf8");
    expect(py).toContain("disk tujuan tidak terpasang atau salinan hilang");
    setLang("en");
    expect(errMsg("disk tujuan tidak terpasang atau salinan hilang")).toMatch(/not mounted/);
    expect(errMsg("arsip tidak ada (disk lokasinya mungkin sedang tidak terpasang)")).toMatch(/not available.*unplugged/);
    expect(errMsg("gagal membaca isi arsip")).toMatch(/could not read/);
    setLang("id");
    expect(errMsg("disk tujuan tidak terpasang atau salinan hilang")).toBe("disk tujuan tidak terpasang atau salinan hilang");
    expect(errMsg("pesan yang tidak dikenal")).toBe("pesan yang tidak dikenal");
  });

  it("detail peringatan offsite menerjemahkan galat server", () => {
    setLang("en");
    const d = alertDetail({ title: "x", detail: "mentah", code: "backup.offsite", args: { err: "disk tujuan tidak terpasang atau salinan hilang" } });
    expect(d).toMatch(/not mounted/);
    expect(d).not.toMatch(/tidak/);
  });

  it("layanan php versi baru memakai deskripsi terjemahan, bukan teks Indonesia server", () => {
    setLang("en");
    expect(svcDesc("php-8.9", "Pool dev (unix socket); log master FPM")).toMatch(/Dev pool/);
    expect(svcDesc("zz-tak-dikenal", "teks server")).toBe("teks server");
    setLang("id");
    expect(svcDesc("php-8.9", "x")).toMatch(/Pool dev/);
  });
});

describe("judul, status, dan ringkasan job", () => {
  afterEach(() => setLang("id"));

  it("judul job dari nama aksi; docker_start tanpa detail = Docker, dengan detail = container; aksi tak dikenal apa adanya", () => {
    setLang("en");
    expect(jobLabel("service_restart nginx")).toBe("Restart service nginx");
    expect(jobLabel("docker_start ")).toBe("Start Docker");
    expect(jobLabel("docker_start web-1")).toBe("Start container web-1");
    expect(jobLabel("aksi_baru x")).toBe("aksi_baru x");
  });

  it("baris ringkasan lab dikenali dan diterjemahkan; log lain tidak diubah", () => {
    setLang("en");
    const out = "==> Downloading php\nmengunduh paket...\nOK: PHP 8.4 terpasang, FPM socket aktif. Pakai: lab site add <nama> <folder> --php 8.4\nPERINGATAN KERAS: pin redis GAGAL dipasang lagi. Jalankan: brew pin redis";
    const s = jobSummary(out);
    expect(s.map((x) => x.kind)).toEqual(["ok", "strong"]);
    expect(s[0].label).toBe("Done");
    expect(s[0].text).toBe("PHP 8.4 installed, FPM socket active. Use: lab site add <name> <folder> --php 8.4");
    expect(s[1].text).toBe("pin redis could NOT be set again. Run: brew pin redis");
    expect(summaryLine("GAGAL: sesuatu yang belum dikenal")).toMatchObject({ kind: "fail", label: "Failed", text: "sesuatu yang belum dikenal" });
    expect(summaryLine("GAGAL pada langkah 2: boom. Berhenti.")).toMatchObject({ kind: "failStep", text: "2: boom. Stopped." });
    expect(summaryLine("mengunduh paket...")).toBeNull();
    expect(lastLineText("x\nSARAN: verifikasi tanda tangan rilis ditolak oleh mise versi ini. Perbarui mise dulu (Pembaruan > Alat > mise, atau: lab update apply mise), lalu ulangi. Jangan mematikan verifikasi.")).toMatch(/^Tip: this mise version/);
    expect(lastLineText("==> Pouring x")).toBe("==> Pouring x");
    setLang("id");
    expect(jobSummary(out)[0].text).toBe("PHP 8.4 terpasang, FPM socket aktif. Pakai: lab site add <nama> <folder> --php 8.4");
  });

  it("setiap pola ringkasan jobsum.* masih ada di sumber CLI lab (setiap bagian tetapnya)", () => {
    const all = files(join(repo, "cli/labcli"), ".py")
      .map((p) => readFileSync(p, "utf8"))
      .join("\n");
    for (const [k, v] of Object.entries(LOCALES.id.messages)) {
      if (!k.startsWith("jobsum.")) continue;
      for (const part of v.split(/\{\w+\}/)) {
        const fixed = part.replace(/^[\s,.:;]+|[\s,.:;]+$/g, "");
        if (fixed.length >= 3) expect(all.includes(fixed), `${k}: "${fixed}" tidak ditemukan di cli/labcli`).toBe(true);
      }
    }
  });

  it("kata tetap dari lab di dalam ringkasan ikut diterjemahkan (paket/pustaka)", () => {
    setLang("en");
    expect(summaryLine("GAGAL: tidak ada pustaka yang naik. Cek: brew doctor. Backup ada di ~/MacPanel/backup/staging")?.text).toBe("none of the libraries were upgraded. Check: brew doctor. The backup is in ~/MacPanel/backup/staging");
    expect(summaryLine("OK: 3 paket diperbarui, 2 dependent ikut")?.text).toBe("3 packages updated, 2 dependents along");
    expect(summaryLine("SEBAGIAN BERHASIL. Perlu perhatian:")).toMatchObject({ kind: "partial", label: "Partly done", text: "needs attention:" });
  });
});
