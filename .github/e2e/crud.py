#!/usr/bin/env python3
"""End-to-end test of MacPanel on a disposable machine: sign in, token, then really create, change and delete through the panel API.

Do NOT run this on a Mac that is in use. The script deletes sites, databases, workers, cron jobs and project folders, so it refuses to run outside a GitHub
runner. `--tiruan URL` is only for trying out the script itself against a test server.

Every check looks at the real effect (a page opens, a file is added, a process is gone), not only at the API response. The site and the worker named `tetap`
are left behind on purpose for the uninstall step in e2e.yml.
"""

import argparse
import base64
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WWW = Path(os.environ.get("MACPANEL_HOME", Path.home() / "MacPanel")) / "wwwroot"
NONCE = secrets.token_hex(8)
SELESAI = {"ok", "gagal", "timeout", "terputus", "sebagian"}


class Gagal(Exception):
    pass


class Aplikasi(SimpleHTTPRequestHandler):
    """A small app behind a reverse proxy."""

    def log_message(self, format, *args):
        pass


def pastikan(syarat, pesan):
    if not syarat:
        raise Gagal(pesan)
    print(f"  ok  {pesan}", flush=True)


def tunggu(fungsi, pesan, detik=30, jeda=1.0):
    akhir = time.monotonic() + detik
    while not fungsi():
        if time.monotonic() > akhir:
            raise Gagal(f"{pesan} (ditunggu {detik} dtk)")
        time.sleep(jeda)
    print(f"  ok  {pesan}", flush=True)


def totp(rahasia):
    kunci = base64.b32decode(rahasia + "=" * (-len(rahasia) % 8))
    h = hmac.new(kunci, struct.pack(">Q", int(time.time()) // 30), hashlib.sha1).digest()
    o = h[-1] & 15
    return f"{(struct.unpack('>I', h[o : o + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


class Mesin:
    """All requests go to 127.0.0.1 with the right host name, so they do not depend on the runner's DNS."""

    def __init__(self, tld, tiruan=None):
        self.tld, self.port, self.ctx = tld, 443, None
        if tiruan:
            self.port = int(tiruan.rsplit(":", 1)[1])
        else:
            ca = Path(subprocess.run(["mkcert", "-CAROOT"], capture_output=True, text=True, check=True).stdout.strip()) / "rootCA.pem"
            self.ctx = ssl.create_default_context(cafile=str(ca))

    def minta(self, nama, metode, jalur, isi=None, kepala=None):
        host = f"{nama}.{self.tld}"
        sok = socket.create_connection(("127.0.0.1", self.port), 200)
        try:
            if self.ctx:
                sok = self.ctx.wrap_socket(sok, server_hostname=host)
            k = http.client.HTTPConnection(host)
            k.sock = sok
            k.request(metode, jalur, isi, {"Connection": "close", **(kepala or {})})
            r = k.getresponse()
            return r.status, r.headers, r.read().decode(errors="replace")
        finally:
            sok.close()

    def halaman(self, nama):
        """The page content, or '' when the site is not served (nginx refuses unknown names)."""
        try:
            kode, _, isi = self.minta(nama, "GET", "/")
        except (OSError, http.client.HTTPException):
            return ""
        return isi if kode == 200 else ""


class Panel:
    def __init__(self, mesin, token=None):
        self.mesin, self.token, self.kue, self.csrf = mesin, token, "", ""

    def __call__(self, metode, jalur, isi=None, **ganti):
        kepala = {"Accept": "application/json", "Content-Type": "application/json", "Origin": f"https://panel.{self.mesin.tld}"}
        if self.token:
            kepala["Authorization"] = "Bearer " + self.token
        if self.kue:
            kepala["Cookie"] = self.kue
        if self.csrf:
            kepala["X-CSRF-Token"] = self.csrf
        kepala = {k: v for k, v in {**kepala, **ganti.get("kepala", {})}.items() if v}
        kode, h, teks = self.mesin.minta("panel", metode, jalur, None if metode == "GET" else json.dumps(isi or {}), kepala)
        for c in h.get_all("Set-Cookie") or []:
            self.kue = c.split(";", 1)[0]
        try:
            data = json.loads(teks) if teks.strip() else {}
        except ValueError:
            data = {"mentah": teks[:300]}
        if isinstance(data, dict) and data.get("csrf"):
            self.csrf = data["csrf"]
        return kode, data

    def wajib(self, metode, jalur, isi=None):
        """An action that must succeed. One that runs in the background (202) is awaited until it finishes, also while it is still queued."""
        kode, d = self(metode, jalur, isi)
        if kode == 202:
            akhir, nomor = time.monotonic() + 1500, d["job"]
            while d.get("status") not in SELESAI:
                if time.monotonic() > akhir:
                    raise Gagal(f"{metode} {jalur}: pekerjaan {nomor} tidak selesai")
                time.sleep(1)
                k, baru = self("GET", f"/api/jobs/{nomor}")
                d = baru if k == 200 else d
        if kode not in (200, 202) or d.get("status", "ok") != "ok":
            raise Gagal(f"{metode} {jalur}: {kode} {json.dumps(d, ensure_ascii=False)[-1500:]}")
        return d

    def ditolak(self, kode, metode, jalur, isi, pesan):
        k, d = self(metode, jalur, isi)
        pastikan(k == kode, f"{pesan} ({kode})" if k == kode else f"{pesan}: harusnya {kode}, dapat {k} {str(d)[:200]}")


def masuk(mesin, nama, sandi, rahasia):
    print("== Masuk, sesi, dan token", flush=True)
    tamu = Panel(mesin)
    pastikan(tamu("GET", "/api/sites")[0] == 401, "tanpa sesi ditolak")
    pastikan(Panel(mesin)("POST", "/api/auth/login", {"name": nama, "password": sandi + "x"})[0] == 401, "kata sandi salah ditolak")
    p = Panel(mesin)
    kode, d = p("POST", "/api/auth/login", {"name": nama, "password": sandi})
    pastikan(kode == 200 and d.get("need_totp"), "kata sandi benar meminta kode 2FA")
    pastikan(p("GET", "/api/sites")[0] == 401, "belum masuk sebelum kode 2FA")
    kode, d = p("POST", "/api/auth/totp", {"code": totp(rahasia)})
    pastikan(kode == 200 and d.get("ok"), "kode 2FA diterima (kunci Keychain terbaca)")
    kode, d = p("GET", "/api/me")
    pastikan(kode == 200 and d.get("user") == nama, "sesi milik akun yang benar")
    kode, _ = p("POST", "/api/me/lang", {"lang": "id"}, kepala={"X-CSRF-Token": ""})
    pastikan(kode == 403, "tanpa token CSRF ditolak")
    baru = {"name": "e2e", "scope": "full", "days": 1}
    p.ditolak(403, "POST", "/api/me/tokens", baru, "membuat token butuh kata sandi ulang")
    p.wajib("POST", "/api/auth/stepup", {"password": sandi})
    token = {s: p.wajib("POST", "/api/me/tokens", {**baru, "name": "e2e " + s, "scope": s}) for s in ("read", "operate", "full")}
    baca, ubah, penuh = (Panel(mesin, token[s]["token"]) for s in ("read", "operate", "full"))
    pastikan(baca("GET", "/api/sites")[0] == 200, "token read bisa membaca")
    baca.ditolak(403, "POST", "/api/sites", {"name": "x", "target": "3000"}, "token read tidak bisa mengubah")
    ubah.ditolak(403, "POST", "/api/sites/tetap/remove", {"confirm": "tetap"}, "token operate tidak bisa menghapus")
    penuh.ditolak(403, "GET", "/api/me/tokens", None, "token tidak bisa membaca daftar token")
    return p, penuh, token["full"]["id"]


def folder(nama, berkas, isi):
    d = WWW / nama
    d.mkdir(parents=True, exist_ok=True)
    (d / berkas).write_text(isi)
    return str(d)


def situs(mesin, api, php):
    print("== Situs", flush=True)
    daftar = lambda: {s["name"]: s for s in api.wajib("GET", "/api/sites")["sites"]}  # noqa: E731
    for n in ("toko", "toko-2", "tetap"):
        api.wajib("POST", "/api/sites", {"name": n, "target": folder(n, "index.html", f"{n} {NONCE}")})
        tunggu(lambda n=n: f"{n} {NONCE}" in mesin.halaman(n), f"situs statis {n} terbuka lewat HTTPS")
    api.wajib("POST", "/api/sites/toko/disable")
    tunggu(lambda: not mesin.halaman("toko"), "situs yang dijeda tidak dilayani")
    pastikan(NONCE in mesin.halaman("toko-2"), "menjeda toko tidak menyentuh toko-2")
    pastikan(daftar()["toko"]["enabled"] is False, "daftar menandai toko dijeda")
    api.wajib("POST", "/api/sites/toko/enable")
    tunggu(lambda: NONCE in mesin.halaman("toko"), "situs yang diaktifkan lagi terbuka")
    if php:
        api.wajib("POST", "/api/sites", {"name": "coba-php", "target": folder("coba-php", "index.php", "<?php echo 'php ', 6 * 7;"), "php": php})
        tunggu(lambda: "php 42" in mesin.halaman("coba-php"), f"PHP {php} benar-benar dijalankan")
        api.wajib("POST", "/api/sites/coba-php/remove", {"confirm": "coba-php"})
    belakang = ThreadingHTTPServer(("127.0.0.1", 0), partial(Aplikasi, directory=str(WWW / "toko")))
    threading.Thread(target=belakang.serve_forever, daemon=True).start()
    api.wajib("POST", "/api/sites", {"name": "terusan", "target": str(belakang.server_address[1])})
    tunggu(lambda: NONCE in mesin.halaman("terusan"), "reverse proxy meneruskan ke port aplikasi")
    api.wajib("POST", "/api/sites/terusan/remove", {"confirm": "terusan"})
    belakang.shutdown()
    api.ditolak(400, "POST", "/api/sites/toko/remove", {"confirm": "toko-2"}, "hapus dengan nama ulang yang salah ditolak")
    api.ditolak(400, "POST", "/api/sites/panel/remove", {"confirm": "panel"}, "situs panel tidak bisa dihapus")
    api.wajib("POST", "/api/sites/toko/remove", {"confirm": "toko"})
    tunggu(lambda: not mesin.halaman("toko"), "situs yang dihapus tidak dilayani")
    ada = daftar()
    pastikan("toko" not in ada and {"toko-2", "tetap"} <= set(ada), "hanya toko yang hilang dari daftar")
    pastikan(NONCE in mesin.halaman("toko-2"), "toko-2 tetap terbuka")
    pastikan((WWW / "toko/index.html").exists(), "folder proyek tidak ikut terhapus")
    api.wajib("POST", "/api/sites/toko-2/remove", {"confirm": "toko-2"})


def install_parts(api, engines):
    """The install buttons of the panel. A missing part is really downloaded; one that is already there must keep running with its data."""
    print("== Install from the panel, and installation health", flush=True)
    plan = lambda part: api.wajib("GET", f"/api/setup/plan/{part}?lang=en")  # noqa: E731
    if engines:
        api.wajib("POST", f"/api/db/{engines[0]}/install", {"lang": "en"})
        api.wajib("POST", "/api/db", {"name": "sebelum", "engine": engines[0]})
    for part in (*engines, "redis", "mise"):
        api.wajib("POST", f"/api/setup/{part}/install" if part in ("redis", "mise") else f"/api/db/{part}/install", {"lang": "en"})
        pastikan(plan(part)["ready"], f"{part} is installed and answers after installing it from the panel")
    if engines:
        pastikan("sebelum" in api.wajib("GET", "/api/db")["databases"][engines[0]], "installing again does not touch existing databases")
        api.wajib("POST", f"/api/db/{engines[0]}/sebelum/drop", {"confirm": "sebelum"})
    rows = {r["id"]: r for r in api.wajib("GET", "/api/setup/check?fresh=1&lang=en")["checks"]}
    failing = [r["what"] for r in rows.values() if r["level"] == "must" and not r["ok"]]
    pastikan(not failing, f"installation health: nothing the panel needs is failing {failing or ''}".rstrip())
    pastikan(all(rows[p]["ok"] for p in (*engines, "redis", "mise", "database")), "installation health sees every installed part")
    api.wajib("POST", "/api/setup/card", {"hidden": True})
    pastikan(api.wajib("GET", "/api/setup/check?card=1&lang=en")["hidden"] is True, "the closed Start here card stays closed")


def database(api, mesin_db):
    for eng in mesin_db:
        print(f"== Database {eng}", flush=True)
        ada = lambda: set(api.wajib("GET", "/api/db")["databases"][eng])  # noqa: E731, B023
        for n in ("toko", "toko_2"):
            api.wajib("POST", "/api/db", {"name": n, "engine": eng})
        pastikan({"toko", "toko_2"} <= ada(), "database baru ada di daftar")
        k, _ = api("POST", "/api/db", {"name": "toko", "engine": eng})
        pastikan(k == 422, "membuat nama yang sudah ada ditolak")
        api.wajib("POST", f"/api/db/{eng}/toko/dump")
        pastikan(api.wajib("GET", f"/api/db/{eng}/toko/dumps").get("dumps"), "dump tersimpan")
        api.ditolak(400, "POST", f"/api/db/{eng}/toko/drop", {"confirm": "toko_2"}, "hapus dengan nama ulang yang salah ditolak")
        api.wajib("POST", f"/api/db/{eng}/toko/drop", {"confirm": "toko"})
        pastikan("toko" not in ada() and "toko_2" in ada(), "hanya toko yang terhapus, toko_2 tetap")
        api.wajib("POST", f"/api/db/{eng}/toko_2/drop", {"confirm": "toko_2"})


def baris(f):
    return len(f.read_text().splitlines()) if f.exists() else 0


def tugas(api):
    print("== Worker dan cron", flush=True)
    d = Path(folder("tugas", "baca.txt", "uji"))
    detak = lambda n: {"name": n, "type": "shell", "dir": str(d), "script": f"while :; do date >> {n}.log; sleep 1; done"}  # noqa: E731
    for n in ("kerja", "kerja-2", "tetap"):
        api.wajib("POST", "/api/tasks/worker", detak(n))
        tunggu(lambda n=n: baris(d / f"{n}.log") >= 2, f"worker {n} berjalan")
    satu = lambda n: next((t for t in api.wajib("GET", "/api/tasks/worker")["tasks"] if t["name"] == n), None)  # noqa: E731
    lama = satu("kerja")["pid"]
    pastikan(lama.isdigit(), "daftar menampilkan PID worker")
    os.kill(int(lama), 9)
    tunggu(lambda: satu("kerja")["pid"] not in (lama, "-", ""), "worker yang mati dinyalakan lagi oleh launchd", 60)
    api.ditolak(400, "POST", "/api/tasks/worker/kerja/remove", {"confirm": "kerja-2"}, "hapus dengan nama ulang yang salah ditolak")
    api.wajib("POST", "/api/tasks/worker/kerja/remove", {"confirm": "kerja"})
    time.sleep(3)
    berhenti, lain = baris(d / "kerja.log"), baris(d / "kerja-2.log")
    time.sleep(4)
    pastikan(baris(d / "kerja.log") == berhenti, "worker yang dihapus benar-benar berhenti")
    pastikan(baris(d / "kerja-2.log") > lain and satu("kerja") is None, "kerja-2 tetap berjalan, kerja hilang dari daftar")
    api.wajib("POST", "/api/tasks/worker/kerja-2/remove", {"confirm": "kerja-2"})
    api.wajib("POST", "/api/tasks/job", {"name": "tiap-menit", "type": "shell", "dir": str(d), "script": "date >> cron.log", "every": "1m"})
    tunggu(lambda: baris(d / "cron.log") >= 1, "cron tiap menit benar-benar jalan", 150, 2)
    api.wajib("POST", "/api/tasks/job/tiap-menit/remove", {"confirm": "tiap-menit"})
    api.ditolak(400, "POST", "/api/tasks/worker", {**detak("luar"), "dir": "/etc"}, "folder di luar wwwroot ditolak")


def pulih(mesin, sesi, api, sandi, eng, kunci):
    print("== Backup, hapus, lalu pulihkan dari panel", flush=True)
    d = Path(folder("pulih", "index.html", f"pulih {NONCE}"))
    (d / ".env").write_text("CATATAN=uji\n")
    api.wajib("POST", "/api/sites", {"name": "pulih", "target": str(d)})
    api.wajib("POST", "/api/tasks/job", {"name": "pulih", "type": "shell", "dir": str(d), "script": "date >> cron.log", "every": "1h"})
    if eng:
        api.wajib("POST", "/api/db", {"name": "pulih", "engine": eng, "env": str(d / ".env")})
    env = (d / ".env").read_text()
    lama = {b["name"] for b in api.wajib("GET", "/api/backups")["backups"]}
    api.wajib("POST", "/api/backups/run")
    baru = [b for b in api.wajib("GET", "/api/backups")["backups"] if b["name"] not in lama]
    pastikan(len(baru) == 1 and baru[0]["size"] > 0, "backup baru ada di daftar dan tidak kosong")
    api.wajib("POST", "/api/tasks/job/pulih/remove", {"confirm": "pulih"})
    api.wajib("POST", "/api/sites/pulih/remove", {"confirm": "pulih"})
    if eng:
        api.wajib("POST", f"/api/db/{eng}/pulih/drop", {"confirm": "pulih"})
    shutil.rmtree(d)
    pastikan(not mesin.halaman("pulih"), "situs, database, cron, dan foldernya sudah hilang")
    isi = {"loc": baru[0]["loc"], "name": baru[0]["name"], "key": kunci, "sites": ["pulih"], "tasks": ["com.lab.job.pulih"]}
    if eng:
        isi["dbs"] = [f"{eng}:pulih"]
    api.ditolak(403, "POST", "/api/restore/run", isi, "pemulihan tidak tersedia lewat token")
    sesi.wajib("POST", "/api/auth/stepup", {"password": sandi})
    sesi.wajib("POST", "/api/restore/run", isi)
    tunggu(lambda: f"pulih {NONCE}" in mesin.halaman("pulih"), "situs yang dipulihkan terbuka lagi")
    pastikan((d / ".env").exists() and (d / ".env").read_text() == env, ".env kembali persis seperti sebelum dihapus")
    if eng:
        pastikan("pulih" in api.wajib("GET", "/api/db")["databases"][eng], "database kembali")
    cron = {t["name"]: t["status"] for t in api.wajib("GET", "/api/tasks/job")["tasks"]}
    pastikan(cron.get("pulih") == "nonaktif", "cron kembali dalam keadaan mati")
    api.wajib("POST", "/api/tasks/job/pulih/enable")
    cron = {t["name"]: t["status"] for t in api.wajib("GET", "/api/tasks/job")["tasks"]}
    pastikan(cron.get("pulih") == "terjadwal", "cron bisa dinyalakan lagi")
    api.wajib("POST", "/api/tasks/job/pulih/remove", {"confirm": "pulih"})
    api.wajib("POST", "/api/sites/pulih/remove", {"confirm": "pulih"})


def keluar(mesin, sesi, api, nomor):
    print("== Cabut akses", flush=True)
    sesi.wajib("POST", "/api/me/tokens/revoke", {"id": nomor})
    pastikan(api("GET", "/api/sites")[0] == 401, "token yang dicabut langsung mati")
    sesi.wajib("POST", "/api/auth/logout")
    pastikan(sesi("GET", "/api/me")[0] == 401, "sesi mati setelah keluar")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--akun", required=True, help="berkas keluaran `panel user add` (berisi kunci 2FA)")
    ap.add_argument("--sandi", required=True, help="berkas berisi kata sandi akun itu")
    ap.add_argument("--kunci-age", help="berkas age-keygen untuk membuka .env di backup")
    ap.add_argument("--db", default="", help="mesin database yang terpasang, dipisah koma")
    ap.add_argument("--php", default="", help="versi PHP yang terpasang")
    ap.add_argument("--tld", default="lab")
    ap.add_argument("--tiruan", metavar="URL", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.tiruan:
        if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]+", a.tiruan) or a.tiruan.endswith(":9100"):
            sys.exit("--tiruan hanya menerima server uji di 127.0.0.1, bukan panel sungguhan")
    elif os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        sys.exit("ditolak: skrip ini menghapus situs dan database. Hanya boleh berjalan di runner GitHub sekali pakai.")
    akun = Path(a.akun).read_text()
    nama = re.search(r"^User dibuat: (\S+)", akun, re.M)
    rahasia = re.search(r"secret=([A-Z2-7]+)", akun)
    if not nama or not rahasia:
        sys.exit(f"{a.akun}: bukan keluaran `panel user add`")
    sandi = Path(a.sandi).read_text().strip()
    mesin_db = [x for x in a.db.split(",") if x]
    mesin = Mesin(a.tld, a.tiruan)
    try:
        sesi, api, nomor = masuk(mesin, nama[1], sandi, rahasia[1])
        situs(mesin, api, a.php)
        install_parts(api, mesin_db)
        database(api, mesin_db)
        tugas(api)
        pulih(mesin, sesi, api, sandi, mesin_db[0] if mesin_db else "", Path(a.kunci_age).read_text() if a.kunci_age else "")
        keluar(mesin, sesi, api, nomor)
    except Gagal as e:
        print(f"GAGAL: {e}", file=sys.stderr)
        return 1
    print("SEMUA LULUS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
