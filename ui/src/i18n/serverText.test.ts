// @vitest-environment jsdom
/// <reference types="node" />
import { afterEach, describe, expect, it } from "vitest";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { alertDetail, auditDetail, auditUser, errFromBody, errMsg, failReason, matchServerText, phpExtLabel, summaryLine, svcDesc } from "../serverText";
import { errText, ApiError } from "../api";
import { jobLabel, jobSummary, lastLineText } from "../jobs";
import { LOCALES, setLang } from "./index";

const repo = join(process.cwd(), "..");

/** All source files (not tests) that end in ext below dir, recursively. */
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

describe("server texts in the bilingual UI", () => {
  afterEach(() => setLang("id"));

  it("labels of PHP extensions with a description are translated (the English panel used to show \"serialisasi cepat\")", () => {
    const src = readFileSync(join(repo, "cli/labcli/ext.py"), "utf8");
    const labels = [...src.matchAll(/^ {4}"(\w+)": dict\(\s*label="([^"]+)"/gm)].map((m) => ({ name: m[1], label: m[2] }));
    expect(labels.length).toBeGreaterThanOrEqual(10);
    for (const e of labels.filter((x) => x.label.includes("("))) {
      expect(LOCALES.id.messages[`dev.php.ext.${e.name}`], e.name).toBe(e.label);
      expect(LOCALES.en.messages[`dev.php.ext.${e.name}`], e.name).toBeTruthy();
    }
    setLang("en");
    expect(phpExtLabel({ name: "igbinary", label: "igbinary (serialisasi cepat)" })).toBe("igbinary (fast serialization)");
    expect(phpExtLabel({ name: "baru", label: "Baru" })).toBe("Baru");
  });

  it("every literal WriteError message in internal/** is known to the err.* dictionary and has an en translation", () => {
    let n = 0;
    for (const f of files(join(repo, "internal"), ".go")) {
      for (const m of readFileSync(f, "utf8").matchAll(/WriteError\(w, \d+, "((?:[^"\\]|\\.)*)"\)/g)) {
        const msg = JSON.parse(`"${m[1]}"`) as string;
        n++;
        const hit = matchServerText("err.", msg);
        expect(hit?.key, `not registered (add it to internal/core/errtexts.go, then make gen-api): ${msg}`).toMatch(/^err\./);
        expect(LOCALES.en.messages[hit!.key], `missing en translation: ${hit!.key}`).toBeTruthy();
      }
    }
    expect(n).toBeGreaterThan(300);
  });

  it("the en values of err.*, jobsum.*, and job.* contain no Indonesian words", () => {
    for (const [k, v] of Object.entries(LOCALES.en.messages)) {
      if (!/^(err|jobsum|job)\./.test(k)) continue;
      expect(ID_WORDS.test(v.replace("type hapus", "")), `${k}: ${v}`).toBe(false);
    }
  });

  it("errFromBody uses code+args from the server, and arguments that are server messages are translated too", () => {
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

  it("errText: 403 for a read-only account, a validation error, and a failed action (422 without error) in en", () => {
    setLang("en");
    expect(errText(new ApiError(403, "akun ini hanya-baca", { error: "akun ini hanya-baca", code: "err.core.account_readonly" }))).toBe("this account is read-only");
    expect(errText(new ApiError(400, "aksi harus start, stop, atau restart", { error: "aksi harus start, stop, atau restart" }))).toBe("action must be start, stop or restart");
    expect(errText(new ApiError(422, "HTTP 422", { job: 3, status: "gagal", output: "lab: x" }))).toBe("Failed\nlab: x");
  });

  it("offsite messages from the CLI are registered and translated too", () => {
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

  it("an error reads the same with the name macpanel in front as in the jobs from before 1.10.0, which say lab; their suggestions too", () => {
    setLang("en");
    const said = "kunci deploy belum dibuat: macpanel deploy key --create";
    for (const name of ["macpanel", "lab"]) {
      expect(errMsg(`${name}: ${DOCKER_DISK}`)).toMatch(/^the external disk 'HDD - RA'/);
      expect(errMsg(`${name}: ${said.replace("macpanel", name)}`)).toBe("there is no deploy key yet: macpanel deploy key --create");
      expect(failReason(`${name}: sesuatu yang belum dikenal`)).toBe("sesuatu yang belum dikenal");
    }
    expect(errMsg("gitlab: x")).toBe("gitlab: x");
  });

  it("refusals of the lab CLI (Docker, Updates, external disks) are registered; the prefix 'lab: ' is removed before matching", () => {
    const py = (f: string) => readFileSync(join(repo, "cli/labcli", f), "utf8");
    expect(py("dockerloc.py")).toContain("yang menyimpan data Docker belum terpasang ({vol}). ");
    expect(py("update.py")).toContain("Buka kuncinya dulu di halaman Pembaruan");
    setLang("en");
    expect(errMsg(DOCKER_DISK)).toBe(
      "the external disk 'HDD - RA' that holds the Docker data is not mounted (/Volumes/HDD - RA). Docker was not started so Colima does not run without its data disk. Connect the disk first, then start Docker again",
    );
    expect(errMsg(`lab: ${DOCKER_DISK}`)).toMatch(/^the external disk 'HDD - RA'/);
    expect(errMsg("lab: folder data Docker tidak ditemukan: /x/colima. Docker tidak dinyalakan; periksa disk tempat data Docker (macpanel docker location status)")).toMatch(/^Docker data folder not found: \/x\/colima\. Docker was not started/);
    expect(errMsg("fzf: versinya dikunci. Buka kuncinya dulu di halaman Pembaruan bila memang ingin menaikkan versi mayornya")).toBe("the version of fzf is locked. Unlock it on the Updates page first if you really want to move to its major version");
    expect(errMsg("upgrade fzf merusak paket yang versinya dikunci: mysql@8.4 memakainya, dan Homebrew belum membangun ulang versinya")).toMatch(/^upgrading fzf would break .* mysql@8\.4 uses it/);
    expect(errMsg("upgrade versi mayor hanya untuk aplikasi npm, aplikasi Docker, alat CLI, dan pustaka yang dilewati karena versi mayor")).toMatch(/libraries skipped for a major version/);
    // nested reasons: "tidak dilepas: <reason>" and "diskutil gagal (kode N). <advice>"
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

  it("every message that can reach the System tab (firewall, exposure, cleanup) is registered and has an en translation", () => {
    const src = (f: string) => readFileSync(join(repo, f), "utf8");
    // f-string: {expression} is replaced with a sample value, so what is checked is the fixed part
    const py = (f: string, re: RegExp) => [...src(f).matchAll(re)].map((m) => m[1].replace(/\{[^{}]*\}/g, "7"));
    const msgs = [
      ...py("cli/labcli/firewall.py", /raise (?:FirewallError|HelperUnavailable)\((?:r\.get\("error"\) or )?f?"((?:[^"\\]|\\.)*)"/g),
      ...py("cli/labcli/exposure.py", /errors\.append\(f?"((?:[^"\\]|\\.)*)"/g).map((s) => (s.endsWith(": ") ? `${s}x` : s)),
      ...[...src("internal/diskclean/diskclean.go").matchAll(/pass\(w, .*, "([^"]+)"\)/g)].map((m) => m[1]),
      // LabJSON takes its message as an argument, so the WriteError check above does not see it
      ...files(join(repo, "internal"), ".go").flatMap((f) => [...readFileSync(f, "utf8").matchAll(/core\.LabJSON\(a, w, .*"([^"]+)"\)$/gm)].map((m) => m[1])),
    ];
    expect(msgs.length).toBeGreaterThan(60);
    const missing = msgs.filter((m) => {
      const hit = matchServerText("err.", m);
      return !hit || !LOCALES.en.messages[hit.key];
    });
    expect(missing).toEqual([]);
    setLang("en");
    // the pattern is matched against the WHOLE line: real lines from firewall.py, not pieces of them
    for (const line of [
      "OK: port 8025 diblokir dari jaringan rumah (Tailscale tetap boleh). Aturannya terbukti berlaku di kernel.",
      "OK: port 8025 diblokir dari semua perangkat lain, termasuk Tailscale. Aturannya terbukti berlaku di kernel.",
      "PERINGATAN: tertulis tetapi belum aktif: 21118, 21119",
    ]) expect(ID_WORDS.test(summaryLine(line)!.text) || /diblokir|tertulis/.test(summaryLine(line)!.text), line).toBe(false);
    expect(errMsg("lab: aturan tertulis tetapi belum aktif di kernel; lihat /var/log/macminiops-pf-block.log")).toMatch(/is not active yet in the kernel/);
  });

  it("errText: job output with a known lab refusal is translated, other lines stay as they are", () => {
    const output = `==> colima start\nlab: ${DOCKER_DISK}`;
    setLang("en");
    const s = errText(new ApiError(422, "HTTP 422", { job: 4, status: "gagal", output }));
    expect(s).toBe("Failed\n==> colima start\nthe external disk 'HDD - RA' that holds the Docker data is not mounted (/Volumes/HDD - RA). Docker was not started so Colima does not run without its data disk. Connect the disk first, then start Docker again");
    expect(s).not.toMatch(/belum terpasang/);
    setLang("id");
    expect(errText(new ApiError(422, "HTTP 422", { job: 4, status: "gagal", output }))).toBe(`Gagal\n${output}`);
  });

  it("refusals of the Docker catalog and the compose policy: every text in the CLI is registered and translated", () => {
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

  it("every lab.*, policy.*, jobsum.*, and joblog.* entry finds its own translation and is not hidden by another, more general pattern", () => {
    const { id, en } = LOCALES;
    const shape = (k: string) => en.messages[k]?.replace(/\{\w+\}/g, "{}"); // placeholder names may differ, the result on the screen is the same
    const bad: string[] = [];
    const n = { jobsum: 0, joblog: 0, lab: 0 };
    for (const [k, v] of Object.entries(id.messages)) {
      const own = /^(jobsum|joblog)\./.exec(k)?.[1] as "jobsum" | "joblog" | undefined;
      if (!own && !/^(lab|policy)\./.test(k)) continue;
      n[own ?? "lab"]++;
      const hit = matchServerText(own ? `${own}.` : ["err.", "policy.", "lab."], v.replace(/\{(\w+)\}/g, (_, a) => (a === "term" ? "jam" : `<${a}>`)));
      const want = k.replace(/\.one$/, "");
      if (!hit || shape(hit.key) !== shape(want)) bad.push(`${k} -> ${hit?.key}`);
    }
    expect(n.lab + n.jobsum).toBeGreaterThan(600);
    expect(n.joblog).toBeGreaterThan(200);
    expect(bad).toEqual([]);
  });

  it("lab CLI reasons: refusals, reasons inside reasons, and messages of several lines are translated", () => {
    setLang("en");
    expect(errMsg("lab: simpan 1-60 backup")).toBe("keep 1-60 backups");
    expect(errMsg("lab: pecl install gagal (penyebab di atas)")).toBe("pecl install failed (see the cause above)");
    expect(errMsg("lab: sumber 'tor' belum melayani di 127.0.0.1:9050")).toBe("connection 'tor' is not serving on 127.0.0.1:9050 yet");
    // nested reasons, and fixed words inside a message
    expect(errMsg("lab: --cron: jam: di luar rentang 0-23")).toBe("--cron: hour: outside the range 0-23");
    expect(errMsg("lab: brew uninstall gagal")).toBe("brew uninstall failed");
    // the first line is from lab, the rest is tool output as it is
    expect(errMsg("lab: nginx -t menolak konfigurasi baru:\nnginx: [emerg] unexpected end of file")).toBe("nginx -t rejected the new configuration:\nnginx: [emerg] unexpected end of file");
    // the script addsite.sh refuses without the prefix "lab: "
    expect(errText(new ApiError(422, "HTTP 422", { job: 4, status: "gagal", output: "FPM 8.3 belum jalan (brew services start php@8.3)" }))).toBe("Failed\nFPM 8.3 is not running yet (brew services start php@8.3)");
    expect(summaryLine("PERINGATAN LOKASI BACKUP: rsync gagal (salinan kerja: /b/1)")).toMatchObject({ kind: "warn", text: "BACKUP LOCATION: rsync failed (working copy: /b/1)" });
    // the word that has to be typed is not translated
    expect(errMsg("ketik pasang untuk konfirmasi")).toBe("type pasang to confirm");
    setLang("id");
    expect(errMsg("lab: simpan 1-60 backup")).toBe("simpan 1-60 backup");
  });

  it("the detail of the offsite alert translates the server error", () => {
    setLang("en");
    const d = alertDetail({ title: "x", detail: "mentah", code: "backup.offsite", args: { err: "disk tujuan tidak terpasang atau salinan hilang" } });
    expect(d).toMatch(/not mounted/);
    expect(d).not.toMatch(/tidak/);
  });

  it("a php service of a new version uses the translated description, not the Indonesian text of the server", () => {
    setLang("en");
    expect(svcDesc("php-8.9", "Pool dev (unix socket); log master FPM")).toMatch(/Dev pool/);
    expect(svcDesc("zz-tak-dikenal", "teks server")).toBe("teks server");
    setLang("id");
    expect(svcDesc("php-8.9", "x")).toMatch(/Pool dev/);
  });
});

describe("job title, status, and summary", () => {
  afterEach(() => setLang("id"));

  it("job title from the action name; docker_start without a detail = Docker, with a detail = container; an unknown action stays as it is", () => {
    setLang("en");
    expect(jobLabel("service_restart nginx")).toBe("Restart service nginx");
    expect(jobLabel("docker_start ")).toBe("Start Docker");
    expect(jobLabel("docker_start web-1")).toBe("Start container web-1");
    expect(jobLabel("aksi_baru x")).toBe("aksi_baru x");
  });

  it("a registered lab refusal becomes a Failed summary line; the lines about external disks and the usernet cleanup are translated too", () => {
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

  it("lab summary lines are recognized and translated; other log lines are not changed", () => {
    setLang("en");
    const out = "==> Downloading php\nmengunduh paket...\nOK: PHP 8.4 terpasang, FPM socket aktif. Pakai: macpanel site add <nama> <folder> --php 8.4\nPERINGATAN KERAS: pin redis GAGAL dipasang lagi. Jalankan: brew pin redis";
    const s = jobSummary(out);
    expect(s.map((x) => x.kind)).toEqual(["ok", "strong"]);
    expect(s[0].label).toBe("Done");
    expect(s[0].text).toBe("PHP 8.4 installed, FPM socket active. Use: macpanel site add <name> <folder> --php 8.4");
    expect(s[1].text).toBe("pin redis could NOT be set again. Run: brew pin redis");
    expect(summaryLine("GAGAL: sesuatu yang belum dikenal")).toMatchObject({ kind: "fail", label: "Failed", text: "sesuatu yang belum dikenal" });
    expect(summaryLine("GAGAL pada langkah 2: boom. Berhenti.")).toMatchObject({ kind: "failStep", text: "2: boom. Stopped." });
    expect(summaryLine("mengunduh paket...")).toBeNull();
    expect(lastLineText("x\nSARAN: verifikasi tanda tangan rilis ditolak oleh mise versi ini. Perbarui mise dulu (Pembaruan > Alat > mise, atau: macpanel update apply mise), lalu ulangi. Jangan mematikan verifikasi.")).toMatch(/^Tip: this mise version/);
    expect(lastLineText("==> Pouring x")).toBe("==> Pouring x");
    setLang("id");
    expect(jobSummary(out)[0].text).toBe("PHP 8.4 terpasang, FPM socket aktif. Pakai: macpanel site add <nama> <folder> --php 8.4");
  });

  it("the reason for an update held by a pin is shown in the UI language", () => {
    setLang("en");
    expect(failReason("lab: upgrade php@8.2 ditahan: ikut menaikkan krb5, yang dipakai postgresql@17 (versi dikunci). Tunggu Homebrew membangun ulang postgresql@17, lalu periksa lagi")).toBe(
      "upgrading php@8.2 is on hold: it would also raise krb5, which postgresql@17 (version locked) uses. Wait for Homebrew to rebuild postgresql@17, then check again",
    );
    expect(failReason("belum naik: krb5")).toBe("not upgraded: krb5");
  });

  it("fixed words from lab inside a summary are translated too (package/library)", () => {
    setLang("en");
    expect(summaryLine("GAGAL: tidak ada pustaka yang naik. Cek: brew doctor")?.text).toBe("none of the libraries were upgraded. Check: brew doctor");
    expect(summaryLine("OK: 3 paket diperbarui, 2 dependent ikut")?.text).toBe("3 packages updated, 2 dependents along");
    expect(summaryLine("OK: 1 pustaka diperbarui")?.text).toBe("1 library updated");
    expect(summaryLine("OK: 1 backup dihapus, 12 MB dibebaskan")?.text).toBe("1 backup deleted, 12 MB freed");
    expect(summaryLine("OK: backup harian pukul 03:15, simpan 7 terakhir")?.text).toBe("backup daily at 03:15, keeping the last 7");
    expect(summaryLine("OK: backup tiap 3 hari pukul 03:15, simpan 7 terakhir")?.text).toBe("backup every 3 days at 03:15, keeping the last 7");
    expect(summaryLine("OK: DNS terenkripsi menyala. Langkah: paket, dnscrypt-proxy, doh menjawab, rantai ok, dns sistem")?.text).toBe(
      "encrypted DNS is on. Steps: package, dnscrypt-proxy, DoH answers, chain ok, system DNS",
    );
    expect(summaryLine("OK: imagick enable pada PHP 8.4; FPM dimulai ulang dan termuat (php -m)")?.text).toBe("imagick enable on PHP 8.4; FPM restarted and loaded (php -m)");
    expect(summaryLine("SEBAGIAN BERHASIL. Perlu perhatian:")).toMatchObject({ kind: "partial", label: "Partly done", text: "needs attention:" });
  });
});

describe("log audit", () => {
  afterEach(() => setLang("id"));
  const go = () => files(join(repo, "internal"), ".go").filter((f) => !f.includes("/testenv/")).map((f) => readFileSync(f, "utf8")).join("\n");
  const CODE = "[a-z0-9]+(?:_[a-z0-9]+)+";
  // Actions that are put together in Go ("docker_"+act): the possible values are listed here, a new prefix makes this test fail.
  const BUILT: Record<string, string[]> = {
    docker_: ["start", "stop", "restart", "remove"],
    docker_compose_: ["up", "down"],
    catalog_source_: ["sync", "remove"],
    site_: ["enable", "disable"],
    public_https_: ["on", "off"],
    public_auth_: ["on", "off"],
    folder_: ["restore", "purge"],
    install_: ["wordpress", "laravel", "nextjs", "python", "go"],
    drive_: ["mount", "unmount", "eject"],
    egress_: ["start", "stop", "remove", "use", "refresh"],
    egress_server_: ["add", "remove", "rename"],
    tun_: ["setup", "trial", "keep", "off", "remove"],
    warp_: ["install", "uninstall"],
    ext_: ["install", "enable", "disable", "remove"],
    composer_: ["install", "update"],
    service_: ["start", "stop", "restart"],
    service_autostart_: ["on", "off"],
    _add: ["worker", "job"],
    _restart: ["worker", "job"],
    _enable: ["worker", "job"],
    _edit: ["worker", "job"],
    restore_: ["undo", "forget"],
    _disable: ["worker", "job"],
    _remove: ["worker", "job"],
  };

  it("every action the server records (Audit, Record, StartAsync, RunSudo) has a label in both languages", () => {
    const src = go();
    const seen = new Set<string>(["deploy"]);
    for (const m of src.matchAll(new RegExp(`(?:\\.Audit|\\.Record|StartAsync(?:Then|Limit)?|StartUrgent|[rR]unSudo)\\([^\\n"]*(?:"(?:webhook|otomatis)", )?"(${CODE})"`, "g"))) seen.add(m[1]);
    for (const m of src.matchAll(new RegExp(`\\b(?:act|action|kind) :?= "(${CODE})"`, "g"))) seen.add(m[1]);
    for (const m of src.matchAll(/(?:\.Audit|\.Record|StartAsync(?:Then|Limit)?|StartUrgent|[rR]unSudo)\([^\n]*?(?:"([a-z0-9_]+_)" ?\+|\+ ?"(_[a-z_]+)")/g)) {
      const part = m[1] ?? m[2];
      expect(BUILT, `new action prefix, write what it can hold in BUILT: ${part}`).toHaveProperty(part);
      for (const x of BUILT[part]) seen.add(m[1] ? part + x : x + part);
    }
    expect(seen.size).toBeGreaterThan(190);
    for (const l of Object.values(LOCALES)) expect([...seen].filter((a) => !(`audit.act.${a}` in l.messages))).toEqual([]);
  });

  it("audit details in Indonesian from the server have a translation", () => {
    const base = Object.entries(LOCALES.id.messages).filter(([k]) => k.startsWith("audit.det.")).map(([, v]) => v);
    const bad: string[] = [];
    let n = 0;
    for (const m of go().matchAll(/(?:\.Audit|\.Record|StartAsync(?:Then|Limit)?|StartUrgent)\((.*)$/gm)) {
      for (const s of m[1].matchAll(/"((?:[^"\\]|\\.)*)"/g)) {
        const text = s[1].replace(/^ -> /, "").trim();
        if (!/\b(sesi|perangkat|dicabut|hari|baris|salah|sebelum|lokal|mulai|gagal|bawaan|nama|dipasang|untuk|tidak|nonaktif|aktif)\b/.test(text)) continue;
        n++;
        const fixed = text.split(/%[sd]/).map((x) => x.trim()).filter((x) => x.length > 2);
        if (!base.some((v) => fixed.every((x) => v.includes(x)))) bad.push(text);
      }
    }
    expect(n).toBeGreaterThan(8);
    expect(bad).toEqual([]);
  });

  it("audit details and actors are shown in the UI language; names and other values are not touched", () => {
    setLang("en");
    expect(auditDetail("lokal -> mulai")).toBe("local -> started");
    expect(auditDetail("- -> gagal")).toBe("failed");
    expect(auditDetail("toko [pull,build] a1b2c3 -> ok")).toBe("toko [pull,build] a1b2c3 -> ok");
    expect(auditDetail("budi -> viewer (sesi dan token dicabut)")).toBe("budi -> viewer (sessions and tokens revoked)");
    expect(auditDetail("1 sesi")).toBe("1 session");
    expect(auditDetail("Chrome di macOS, 100.64.0.1")).toBe("Chrome on macOS, 100.64.0.1");
    expect(auditDetail("server, tingkat=warn, topik diganti, aktif")).toBe("server, level=warn, topic changed, on");
    expect(auditDetail("#7 dipasang 2, dilewati 1; jq 1.7 -> 1.8; fd 9 -> 10; gagal: git -> failed")).toBe("#7 installed 2, skipped 1; jq 1.7 -> 1.8; fd 9 -> 10; failed: git -> failed");
    expect(auditDetail("audit 90->30 hari, job 30->7 hari, dipangkas sekarang: audit 12, job 3")).toBe("audit 90->30 days, jobs 30->7 days, pruned now: audit 12, jobs 3");
    expect(auditDetail("#12 docker_app_install x (gagal)")).toBe("#12 docker_app_install x (failed)");
    expect(auditDetail("30/7 -> 90/14 hari")).toBe("30/7 -> 90/14 days");
    expect(auditDetail("teks lain apa adanya")).toBe("teks lain apa adanya");
    // records from before 1.6.1 stay in the database with the old word
    for (const w of ["password", "kata sandi"]) {
      expect(auditDetail(`${w} salah`)).toBe("wrong password");
      expect(auditDetail(`diblokir sementara: terlalu banyak ${w} salah`)).toBe("temporarily blocked: too many wrong passwords");
    }
    expect([auditUser("otomatis"), auditUser("budi")]).toEqual(["automatic", "budi"]);
    setLang("id");
    expect(auditDetail("lokal -> mulai")).toBe("lokal -> mulai");
    expect(auditDetail("password salah")).toBe("kata sandi salah");
  });
});
