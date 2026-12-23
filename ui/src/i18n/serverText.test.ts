// @vitest-environment jsdom
/// <reference types="node" />
import { afterEach, describe, expect, it } from "vitest";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { alertDetail, errFromBody, errMsg, failReason, matchServerText, summaryLine, svcDesc } from "../serverText";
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
    expect(errMsg("pekerjaan masih berjalan; tunggu sampai selesai")).toBe("the job is still running; wait until it finishes");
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

  const DOCKER_DISK =
    "disk eksternal 'HDD - RA' yang menyimpan data Docker belum terpasang (/Volumes/HDD - RA). Docker tidak dinyalakan supaya Colima tidak berjalan tanpa disk datanya. Pasang disk itu dulu, lalu nyalakan Docker lagi";

  it("penolakan CLI lab (Docker, Pembaruan, disk eksternal) terdaftar; awalan 'lab: ' dibuang sebelum dicocokkan", () => {
    const py = (f: string) => readFileSync(join(repo, "cli/labcli", f), "utf8");
    expect(py("dockerloc.py")).toContain("yang menyimpan data Docker belum terpasang ({vol}). ");
    expect(py("update.py")).toContain("lepas pin dulu di halaman Pembaruan");
    setLang("en");
    expect(errMsg(DOCKER_DISK)).toBe(
      "the external disk 'HDD - RA' that holds the Docker data is not mounted (/Volumes/HDD - RA). Docker was not started so Colima does not run without its data disk. Connect the disk first, then start Docker again",
    );
    expect(errMsg(`lab: ${DOCKER_DISK}`)).toMatch(/^the external disk 'HDD - RA'/);
    expect(errMsg("lab: folder data Docker tidak ditemukan: /x/colima. Docker tidak dinyalakan; periksa disk tempat data Docker (lab docker location status)")).toMatch(/^Docker data folder not found: \/x\/colima\. Docker was not started/);
    expect(errMsg("fzf di-pin: lepas pin dulu di halaman Pembaruan bila memang ingin menaikkan versi mayornya")).toBe("fzf is pinned: unpin it on the Updates page first if you really want to move to its major version");
    expect(errMsg("upgrade fzf merusak formula ter-pin tanpa versi pengganti: dipakai oleh mysql@8.4 yang di-pin, belum ada versi yang dibangun ulang")).toMatch(/^upgrading fzf would break .* used by mysql@8\.4, which are pinned/);
    expect(errMsg("upgrade versi mayor hanya untuk aplikasi npm, alat CLI, dan pustaka yang dilewati karena versi mayor")).toMatch(/libraries skipped for a major version/);
    // alasan bertingkat: "tidak dilepas: <alasan>" dan "diskutil gagal (kode N). <saran>"
    expect(errMsg("tidak dilepas: disk masih dipakai oleh: Preview, Terminal. Tutup aplikasi itu (atau file yang terbuka di disk ini), lalu coba lagi")).toBe(
      "not unmounted: the disk is still in use by: Preview, Terminal. Close those apps (or the files open on this disk), then try again",
    );
    expect(errMsg("diskutil gagal (kode 1). macOS meminta izin yang tidak dimiliki panel (panel tidak memakai sudo)")).toBe("diskutil failed (code 1). macOS asked for a permission the panel does not have (the panel does not use sudo)");
    expect(errMsg("diskutil gagal (kode 1)")).toBe("diskutil failed (code 1)");
    expect(errMsg("Data Docker tersimpan di 'SSD - Ext'. Docker tidak bisa dinyalakan sampai disk ini dipasang lagi")).toBe("Docker data is stored on 'SSD - Ext'. Docker cannot start until this disk is mounted again");
    expect(errMsg("lab: sesuatu yang lain")).toBe("lab: sesuatu yang lain");
    setLang("id");
    expect(errMsg(DOCKER_DISK)).toBe(DOCKER_DISK);
  });

  it("semua pesan yang bisa sampai ke tab Sistem (firewall, paparan, pembersihan) terdaftar dan punya terjemahan en", () => {
    const src = (f: string) => readFileSync(join(repo, f), "utf8");
    // f-string: {ekspresi} diganti contoh nilai, jadi yang diperiksa adalah bagian tetapnya
    const py = (f: string, re: RegExp) => [...src(f).matchAll(re)].map((m) => m[1].replace(/\{[^{}]*\}/g, "7"));
    const msgs = [
      ...py("cli/labcli/firewall.py", /raise (?:FirewallError|HelperUnavailable)\((?:r\.get\("error"\) or )?f?"((?:[^"\\]|\\.)*)"/g),
      ...py("cli/labcli/exposure.py", /errors\.append\(f?"((?:[^"\\]|\\.)*)"/g).map((s) => (s.endsWith(": ") ? `${s}x` : s)),
      ...[...src("internal/diskclean/diskclean.go").matchAll(/pass\(w, .*, "([^"]+)"\)/g)].map((m) => m[1]),
      // LabJSON menerima pesannya sebagai argumen, jadi tidak terlihat oleh pemeriksaan WriteError di atas
      ...files(join(repo, "internal"), ".go").flatMap((f) => [...readFileSync(f, "utf8").matchAll(/core\.LabJSON\(a, w, .*"([^"]+)"\)$/gm)].map((m) => m[1])),
    ];
    expect(msgs.length).toBeGreaterThan(60);
    const missing = msgs.filter((m) => {
      const hit = matchServerText("err.", m);
      return !hit || !LOCALES.en.messages[hit.key];
    });
    expect(missing).toEqual([]);
    setLang("en");
    // pola dicocokkan ke SELURUH baris: baris nyata dari firewall.py, bukan potongannya
    for (const line of [
      "OK: port 8025 diblokir dari jaringan rumah (Tailscale tetap boleh). Aturannya terbukti berlaku di kernel.",
      "OK: port 8025 diblokir dari semua perangkat lain, termasuk Tailscale. Aturannya terbukti berlaku di kernel.",
      "PERINGATAN: tertulis tetapi belum aktif: 21118, 21119",
    ]) expect(ID_WORDS.test(summaryLine(line)!.text) || /diblokir|tertulis/.test(summaryLine(line)!.text), line).toBe(false);
    expect(errMsg("lab: aturan tertulis tetapi belum aktif di kernel; lihat /var/log/macminiops-pf-block.log")).toMatch(/is not active yet in the kernel/);
  });

  it("errText: keluaran job dengan penolakan lab yang dikenal diterjemahkan, baris lain apa adanya", () => {
    const output = `==> colima start\nlab: ${DOCKER_DISK}`;
    setLang("en");
    const s = errText(new ApiError(422, "HTTP 422", { job: 4, status: "gagal", output }));
    expect(s).toBe("Failed\n==> colima start\nthe external disk 'HDD - RA' that holds the Docker data is not mounted (/Volumes/HDD - RA). Docker was not started so Colima does not run without its data disk. Connect the disk first, then start Docker again");
    expect(s).not.toMatch(/belum terpasang/);
    setLang("id");
    expect(errText(new ApiError(422, "HTTP 422", { job: 4, status: "gagal", output }))).toBe(`Gagal\n${output}`);
  });

  it("penolakan katalog Docker dan kebijakan compose: semua teks di CLI terdaftar dan diterjemahkan", () => {
    const src = (f: string) => readFileSync(join(repo, "cli/labcli", f), "utf8");
    const cat = src("catalogsrc.py");
    const pol = src("docker.py");
    const fill = (s: string) => s.replace(/\\"/g, '"').replace(/\{p\.get\("target"\)\}/g, "80").replace(/\{[^{}]*\}/g, "7");
    const manifest = cat.slice(cat.indexOf("def validate_manifest"), cat.indexOf("def scan_clone"));
    const scan = cat.slice(cat.indexOf("def scan_clone"), cat.indexOf("def external_manifests"));
    const msgs = [
      ...[...manifest.matchAll(/return "([^"]+)"/g)].map((m) => m[1]),
      ...["name", "desc"].map((k) => `${k} tidak valid`), // f"{k} tidak valid"
      ...[...scan.matchAll(/(?:f\.name, |why = )"([^"]+)"/g)].map((m) => m[1]),
      ...[...cat.matchAll(/die\(f?"([^"]+)"/g)].map((m) => fill(m[1])).map((s) => (s.endsWith(": ") ? `${s}x` : s)),
      ...[...pol.slice(pol.indexOf("def policy_errors"), pol.indexOf("def compose_cfg")).matchAll(/errs\.append\(f(?:"([^"]+)"|'([^']+)')\)/g)].map((m) => fill(m[1] ?? m[2])),
    ];
    expect(msgs.length).toBeGreaterThan(32);
    setLang("en");
    expect(msgs.filter((m) => errMsg(m) === m || ID_WORDS.test(errMsg(m)))).toEqual([]);
    expect(errMsg("lab: ditolak oleh kebijakan keamanan: web: privileged tidak diizinkan; db: port 5432 harus diikat ke 127.0.0.1 (tulis \"127.0.0.1:5432:5432\")")).toBe(
      'refused by the security policy: web: privileged is not allowed; db: port 5432 must be bound to 127.0.0.1 (write "127.0.0.1:5432:5432")',
    );
    setLang("id");
    expect(errMsg("web: privileged tidak diizinkan")).toBe("web: privileged tidak diizinkan");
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

  it("penolakan lab yang terdaftar menjadi baris ringkasan Gagal; baris disk eksternal dan pembersihan usernet ikut diterjemahkan", () => {
    setLang("en");
    const out = "$ diskutil unmount disk5s1\ncatatan: x\nlab: tidak dilepas: Backup sedang berjalan dan disk 'SSD - Ext' adalah tujuannya. Tunggu backup selesai, lalu lepas disk ini";
    expect(jobSummary(out)).toEqual([
      expect.objectContaining({ kind: "fail", label: "Failed", text: "not unmounted: A backup is running and disk 'SSD - Ext' is its destination. Wait for the backup to finish, then unmount this disk" }),
    ]);
    expect(summaryLine("lab: sesuatu yang belum dikenal")).toBeNull();
    expect(summaryLine("OK: volume HDD - RA terpasang")?.text).toBe("volume HDD - RA mounted");
    expect(summaryLine("OK: SSD - Ext dilepas. Disk tetap tercolok dan bisa dipasang lagi dari panel")?.text).toMatch(/^SSD - Ext unmounted\. The disk stays connected/);
    expect(summaryLine("OK: disk SA400 dikeluarkan. Aman dicabut; colok ulang untuk memakainya lagi")?.text).toBe("disk SA400 ejected. Safe to unplug; plug it in again to use it");
    expect(summaryLine("PERINGATAN: membersihkan 3 proses limactl usernet yatim dari start Colima yang gagal")).toMatchObject({ kind: "warn", text: "cleaned up 3 orphaned limactl usernet processes left by failed Colima starts" });
    expect(lastLineText(out)).toMatch(/^Failed: not unmounted: A backup is running/);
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

  it("alasan pembaruan yang ditahan pin tampil dalam bahasa UI", () => {
    setLang("en");
    expect(failReason("lab: upgrade php@8.2 ditahan: ikut menaikkan krb5, yang dipakai postgresql@17 (di-pin). Tunggu Homebrew membangun ulang postgresql@17, lalu periksa lagi")).toBe(
      "upgrading php@8.2 is on hold: it would also raise krb5, which pinned postgresql@17 uses. Wait for Homebrew to rebuild postgresql@17, then check again",
    );
    expect(failReason("belum naik: krb5")).toBe("not upgraded: krb5");
  });

  it("kata tetap dari lab di dalam ringkasan ikut diterjemahkan (paket/pustaka)", () => {
    setLang("en");
    expect(summaryLine("GAGAL: tidak ada pustaka yang naik. Cek: brew doctor")?.text).toBe("none of the libraries were upgraded. Check: brew doctor");
    expect(summaryLine("OK: 3 paket diperbarui, 2 dependent ikut")?.text).toBe("3 packages updated, 2 dependents along");
    expect(summaryLine("SEBAGIAN BERHASIL. Perlu perhatian:")).toMatchObject({ kind: "partial", label: "Partly done", text: "needs attention:" });
  });
});
