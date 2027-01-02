"""Command table of `macpanel` (and of `lab`, its old name): one parser for all modules, then a dispatch to the function of each domain.

The form of the commands (arguments, choices, help texts) is kept identical to the old CLI by the golden tests in tests/cli.
To add a command: write its function in the domain module, register the parser in the matching reg_* function, add it to HANDLERS.
"""

import argparse
import json
import sys
from pathlib import Path

from labcli import dbaccess, oldname, panelcmd, selfupdate
from labcli.apache import apache
from labcli.attack import attack
from labcli.attackset import LENGTHS
from labcli.autoupdate import auto_cmd
from labcli.backup import backup
from labcli.clean import clean_cmd, mem_cmd
from labcli.composer import composer
from labcli.core import PHPS, PROG, both, link_command
from labcli.db import cmd_active, cmd_create, cmd_drop, cmd_dump, cmd_list, cmd_restore, cmd_sizes
from labcli.dbcfg import dbcfg
from labcli.dbcore import ENGINES
from labcli.dbcutdrv import cmd_switch
from labcli.dblogin import cmd_login
from labcli.dbrecover import cmd_recover
from labcli.dbslowset import cmd_slow
from labcli.dbswitch import cmd_install, cmd_rehearse, cmd_upgrade, cmd_versions
from labcli.dbusers import (
    PRIVS,
    cmd_creds,
    cmd_passwd,
    cmd_root_passwd,
    cmd_user_add,
    cmd_user_list,
    cmd_user_passwd,
    cmd_user_privs,
    cmd_user_remove,
    cmd_users,
)
from labcli.deployrun import deploy_cmd
from labcli.dnslock import dns_cmd
from labcli.docker import (
    cmd_compose,
    cmd_container,
    cmd_image,
    containers,
    dk,
    images,
    jlines,
    need_running,
    projects,
    status,
)
from labcli.domain import run as domain_run
from labcli.emergency import emergency
from labcli.ext import ext_cmd
from labcli.firewall import firewall_cmd
from labcli.ini import ini_get, ini_set
from labcli.install import app_install, site_clone
from labcli.isolate import isolate
from labcli.laravel import run as laravel_run
from labcli.laravelqueue import run as laravel_queue
from labcli.laravelsetup import ENGINES as LARAVEL_ENGINES
from labcli.laravelsetup import run as laravel_setup
from labcli.nginx import nginx
from labcli.pages import OWN_CODES
from labcli.panelcmd import open_page, restart, short_help, show_logs, show_status, show_version
from labcli.php import php
from labcli.phpdefault import php_default
from labcli.pkg import pkg_cmd
from labcli.pkgaudit import cmd as audit_cmd
from labcli.preview import preview
from labcli.proxysrc import egress_cmd
from labcli.public import public
from labcli.publiccheck import check as public_check
from labcli.redis import redis_cmd
from labcli.regproxy import proxy_cmd
from labcli.repos import cmd as repos_cmd
from labcli.restore import restore_cmd
from labcli.restoredb import cmd_restore_quiet
from labcli.runtime import runtime
from labcli.securedns import PROVIDERS as DOH_PROVIDERS
from labcli.securedns import doh_cmd
from labcli.services import app, service
from labcli.setup import setup_cmd
from labcli.sitepages import pages_cmd
from labcli.sitesrc import run as site
from labcli.support import cmd as support_cmd
from labcli.sysinfo import sysx
from labcli.tailscale import tailscale_cmd
from labcli.tun import tun_cmd
from labcli.uninstall import uninstall_cmd
from labcli.update import apply, apply_pin, check, inventory, plan
from labcli.waf import KINDS, LIMITS, MODES, RATES, public_auth, public_https, waf_cmd
from labcli.wafbody import body_cmd
from labcli.waflists import lists_cmd
from labcli.warp import warp_cmd
from labcli.webrtc import webrtc_cmd
from labcli.worker import TYPES, run

# ---------- parser registration, one function per command group ----------


def reg_db(top):
    db = top.add_parser("db").add_subparsers(dest="act", required=True)
    db.add_parser("list").set_defaults(f=cmd_list)
    db.add_parser("sizes", help="ukuran tiap database per mesin (JSON, byte)").set_defaults(f=cmd_sizes)
    q = db.add_parser("slow", help="query yang paling lambat, tanpa nilai di dalamnya; juga menyalakan, mematikan, dan mengosongkan pencatatannya")
    q.add_argument("engine", choices=ENGINES)
    q.add_argument(
        "do",
        nargs="?",
        choices=["on", "off", "clear", "clear-log", "grant"],
        help="tanpa ini hanya menampilkan; clear-log: hapus berkas log MySQL dan arsipnya; grant: jadikan akun MacPanel administrator PostgreSQL",
    )
    q.add_argument("--json", action="store_true")
    q.add_argument("--yes", action="store_true", help="setuju bila mesin harus dimulai ulang, daftarnya dihapus, atau izinnya diberikan")
    q.set_defaults(f=cmd_slow)
    q = db.add_parser("rehearse", help="latihan pindah versi mayor pada data live (hanya dibaca); tidak mengubah apa pun")
    q.add_argument("engine", choices=ENGINES)
    q.add_argument("version")
    q.add_argument("--json", action="store_true")
    q.set_defaults(f=cmd_rehearse)
    q = db.add_parser("switch", help="pindah versi mayor: bekukan tulis, migrasi, verifikasi, tukar layanan, rollback otomatis")
    q.add_argument("engine", choices=ENGINES)
    q.add_argument("version")
    q.add_argument("--yes", action="store_true", help="benar-benar jalankan (tanpa ini hanya menampilkan rencana)")
    q.add_argument("--dry-run", action="store_true")
    q.set_defaults(f=cmd_switch)
    q = db.add_parser("versions", help="versi tersedia dan terpasang untuk satu mesin (JSON)")
    q.add_argument("engine", choices=ENGINES)
    q.set_defaults(f=cmd_versions)
    q = db.add_parser("install", help="pasang formula versi tujuan (tanpa mengganti apa pun)")
    q.add_argument("engine", choices=ENGINES)
    q.add_argument("version")
    q.set_defaults(f=cmd_install)
    q = db.add_parser("upgrade", help="alur terpandu: pasang, latih, lalu ganti versi (gunakan --rehearse-only untuk berhenti setelah latihan)")
    q.add_argument("engine", choices=ENGINES)
    q.add_argument("version")
    q.add_argument("--rehearse-only", action="store_true")
    q.add_argument("--yes", action="store_true")
    q.set_defaults(f=cmd_upgrade)
    q = db.add_parser("recover", help="diagnosis atau pemulihan sisa pindah versi yang terhenti di tengah jalan (tanpa --yes hanya mendiagnosis)")
    q.add_argument("engine", nargs="?", choices=ENGINES)
    q.add_argument("--yes", action="store_true")
    q.set_defaults(f=cmd_recover)
    q = db.add_parser("active", help="versi aktif tiap mesin database")
    q.add_argument("engine", nargs="?", choices=ENGINES, default="pgsql")
    q.add_argument("field", nargs="?", choices=["bin", "formula", "version", "datadir", "all"], default="all")
    q.set_defaults(f=cmd_active)
    for nm, fn in (("create", cmd_create), ("dump", cmd_dump), ("drop", cmd_drop), ("restore", cmd_restore), ("users", cmd_users), ("passwd", cmd_passwd), ("creds", cmd_creds)):
        p = db.add_parser(nm)
        p.add_argument("name")
        p.add_argument("--engine", choices=ENGINES, default="mariadb")
        p.set_defaults(f=fn)
        if nm == "create":
            p.add_argument("--env")
        if nm == "restore":
            p.add_argument("--file")
            p.add_argument("--events-off", action="store_true", help="jadwal di dalam dump (EVENT) dibuat dalam keadaan mati, untuk salinan situs yang aslinya masih berjalan")
            p.set_defaults(f=lambda a: (cmd_restore_quiet if a.events_off else cmd_restore)(a))
        if nm == "passwd":
            p.add_argument("--password-stdin", action="store_true")
    du = db.add_parser("user").add_subparsers(dest="uact", required=True)
    for nm, fn in (("list", cmd_user_list), ("add", cmd_user_add), ("passwd", cmd_user_passwd), ("privs", cmd_user_privs), ("remove", cmd_user_remove)):
        p = du.add_parser(nm)
        p.add_argument("name")
        p.add_argument("--engine", choices=ENGINES, default="mariadb")
        p.set_defaults(f=fn)
        if nm != "list":
            p.add_argument("user")
        if nm in ("add", "privs"):
            p.add_argument("--privs", choices=PRIVS, required=True)
        if nm in ("add", "passwd"):
            p.add_argument("--password-stdin", action="store_true")
    p = db.add_parser("login", help="simpan kata sandi administrator yang berlaku sekarang, bila diganti di luar MacPanel; dicoba dulu, dan servernya tidak diubah")
    p.add_argument("engine", choices=ENGINES)
    p.add_argument("--password-stdin", action="store_true", help="baca dari baris pertama stdin (jangan lewat argumen); tanpa ini ditanyakan di Terminal")
    p.set_defaults(f=cmd_login)
    p = db.add_parser("root-passwd")
    p.add_argument("--engine", choices=ENGINES, required=True)
    p.add_argument("--password-stdin", action="store_true")
    p.set_defaults(f=cmd_root_passwd)


def reg_laravel(top):
    s = top.add_parser("laravel", help="proyek Laravel: deteksi, saran cron scheduler / worker queue, dan penyiapan awal").add_subparsers(dest="act", required=True)
    s.add_parser("detect", help="daftar proyek Laravel di nginx beserta saran (JSON)")
    s.add_parser("status", help="langkah penyiapan yang sudah dan belum (JSON, hanya membaca)").add_argument("site")
    q = s.add_parser("setup", help=".env, database, composer install, APP_KEY, migrasi, storage:link; yang sudah ada tidak diubah")
    q.add_argument("site")
    qu = s.add_parser("queue", help="job gagal dan error terakhir satu situs Laravel")
    qu.add_argument("qact", choices=["show", "retry", "forget"], help="show (JSON, hanya membaca), retry: antrekan lagi, forget: hapus dari daftar")
    qu.add_argument("site")
    qu.add_argument("ids", nargs="*", help="id job dari show; kosong = semua")
    q.add_argument("--db", choices=LARAVEL_ENGINES, help="mesin database bila .env belum menunjuk ke database (bawaan: menurut DB_CONNECTION)")
    dbaccess.option(q)


def reg_repos(top):
    s = top.add_parser("repos", help="repo git yang punya commit atau perubahan yang belum terkirim").add_subparsers(dest="act", required=True)
    s.add_parser("list", help="hasil pemeriksaan terakhir (JSON)")
    s.add_parser("scan", help="periksa lagi wwwroot, ~/Developer, dan folder tambahan di backup (JSON, tanpa jaringan)")
    for x, h in (("mute", "jangan ingatkan repo ini"), ("unmute", "ingatkan lagi")):
        s.add_parser(x, help=h).add_argument("path", help="seperti di daftar, mis. ~/Developer/proyek")


def reg_audit(top):
    s = top.add_parser("audit", help="celah keamanan yang sudah diketahui di paket composer, npm, dan pnpm proyek").add_subparsers(dest="act", required=True)
    s.add_parser("list", help="hasil pemeriksaan terakhir (JSON, tanpa jaringan)")
    q = s.add_parser("scan", help="periksa lagi; mengirim nama dan versi paket ke Packagist dan registry npm, tidak menjalankan atau mengubah proyek")
    q.add_argument("--json", action="store_true", help="cetak hasilnya sebagai JSON")
    s.add_parser("auto", help="pemeriksaan mingguan oleh panel").add_argument("state", choices=["on", "off"])
    for x, h in (("mute", "jangan ingatkan proyek ini"), ("unmute", "ingatkan lagi")):
        s.add_parser(x, help=h).add_argument("path", help="seperti di daftar, mis. ~/MacPanel/wwwroot/toko")


def reg_support(top):
    s = top.add_parser("support", help="sampai kapan versi PHP, runtime, database, dan Laravel di Mac ini mendapat perbaikan keamanan").add_subparsers(dest="act", required=True)
    s.add_parser("list", help="semua versi yang terpasang, masa dukungannya, dan yang memakainya (JSON, tanpa jaringan)")


def reg_domain(top):
    d = top.add_parser("domain", help="akhiran domain lokal global (.lab, .test, ...): lihat, periksa, ganti, selesaikan, batalkan").add_subparsers(dest="act", required=True)
    d.add_parser("status", help="akhiran sekarang, situs, DNS, sertifikat, dan rujukan yang perlu perhatian (JSON, hanya membaca)")
    ck = d.add_parser("check", help="periksa calon akhiran dan tampilkan rencana perubahan nama (JSON, hanya membaca)")
    ck.add_argument("tld")
    st = d.add_parser("set", help="ganti akhiran; nama lama tetap dilayani berdampingan sampai `finish`; butuh sudo (dnsmasq, /etc/resolver)")
    st.add_argument("tld")
    st.add_argument("--accept-risk", dest="accept_risk", action="store_true", help="akhiran di luar daftar saran (mis. .corp) tetap dipakai")
    st.add_argument("--dry-run", dest="dry_run", action="store_true", help="tampilkan rencana tanpa mengubah apa pun")
    fn = d.add_parser("finish", help="matikan nama lama setelah semua perangkat memakai akhiran baru")
    rb = d.add_parser("rollback", help="batalkan migrasi yang belum diselesaikan dan pulihkan cadangan")
    rb.add_argument("--backup", default=None, help="nama folder cadangan (bawaan: terbaru)")
    for q in (st, fn, rb):
        q.add_argument("--password-stdin", dest="password_stdin", action="store_true", help="baca password sudo dari baris pertama stdin (dipakai panel; jangan lewat argumen)")


def reg_isolate(top):
    s = top.add_parser("isolate", help="isolasi: situs berjalan terpisah, supaya yang membobolnya tidak bisa membaca berkas lain di Mac ini").add_subparsers(dest="act", required=True)
    p = s.add_parser("status", help="situs mana yang terisolasi, dan yang tidak bisa beserta alasannya")
    p.add_argument("name", nargs="?")
    p.add_argument("--json", action="store_true")
    p = s.add_parser("on", help="isolasi situs, worker, dan jadwalnya; bila gagal, semuanya kembali seperti semula")
    p.add_argument("name")
    p.add_argument("--trial", action="store_true", help="masa percobaan 7 hari: yang akan ditolak hanya dicatat")
    p.add_argument("--if-possible", action="store_true", help=argparse.SUPPRESS)
    s.add_parser("off", help="matikan isolasi situs; izin yang sudah diberikan tetap disimpan").add_argument("name")
    for act, text in (("allow", "izinkan situs membuka satu folder atau satu port di Mac ini"), ("revoke", "cabut izin itu")):
        p = s.add_parser(act, help=text)
        p.add_argument("name")
        p.add_argument("kind", choices=["read", "write", "port"])
        p.add_argument("what")
    p = s.add_parser("denied", help="yang ditolak oleh isolasi sebuah situs")
    p.add_argument("name")
    p.add_argument("--json", action="store_true")
    s.add_parser("_serve").add_argument("name")
    s.add_parser("_php").add_argument("name")
    s.add_parser("_forget").add_argument("name")
    p = s.add_parser("_exec")
    p.add_argument("name")
    p.add_argument("argv", nargs=argparse.REMAINDER)
    s.add_parser("_renew")
    s.add_parser("_collect")


def reg_preview(top):
    s = top.add_parser("preview", help="salinan uji: satu cabang Git sebuah situs di alamat sendiri, dengan database sendiri dan tanpa sambungan keluar").add_subparsers(dest="act", required=True)
    q = s.add_parser("list", help="salinan yang ada")
    q.add_argument("name", nargs="?", metavar="situs")
    q.add_argument("--json", action="store_true")
    for act, text in (("branches", "cabang di server Git dan salinannya"), ("check", "apakah situs ini bisa punya salinan, dan berapa besar isinya")):
        q = s.add_parser(act, help=text)
        q.add_argument("name", metavar="situs")
        q.add_argument("--json", action="store_true")
        if act == "check":
            dbaccess.option(q)
    q = s.add_parser("create", help="buat salinan dari satu cabang")
    q.add_argument("name", metavar="situs")
    q.add_argument("--branch", required=True)
    q.add_argument("--data", choices=["copy", "empty"], required=True, help="copy = salin isi database situsnya; empty = mulai kosong")
    q.add_argument("--uploads", action="store_true", help="salin juga berkas unggahan")
    dbaccess.option(q)
    for act, text in (
        ("update", "ambil versi terbaru cabangnya; bila gagal, kode dan database kembali"),
        ("refill", "salin ulang isi database dari situsnya"),
        ("keep", "masih dipakai: mundurkan pengingatnya"),
        ("remove", "hapus alamat, folder, database, dan prosesnya"),
    ):
        q = s.add_parser(act, help=text)
        q.add_argument("name", metavar="salinan")
        if act == "refill":
            dbaccess.option(q)
    q = s.add_parser("net", help="aplikasi di salinan ini boleh menghubungi luar, atau tidak lagi")
    q.add_argument("name", metavar="salinan")
    q.add_argument("--for", choices=["1h", "8h", "always", "off"], required=True)
    q = s.add_parser("settings", help="pengaturan semua salinan sebuah situs")
    q.add_argument("name", metavar="situs")
    q.add_argument("--auto", choices=["on", "off"], help="perbarui salinan setiap ada push")
    q.add_argument("--steps", help="langkah sesudah kode diambil, dipisah koma")
    s.add_parser("_serve").add_argument("name")  # started by launchd
    s.add_parser("_skip").add_argument("what", choices=["paths", *ENGINES])  # asked by backup.sh
    s.add_parser("_renew")  # asked by `setup upgrade`


def reg_worker(top):
    for kind in ("worker", "job"):
        s = top.add_parser(kind).add_subparsers(dest="act", required=True)
        s.add_parser("list")
        for act in ("add", "edit"):
            new = act == "add"
            p = s.add_parser(act, **({} if new else {"help": "ubah pilihan yang diberikan saja; yang lain tetap, dan versi lama dikembalikan bila yang baru gagal"}))
            p.add_argument("name")
            p.add_argument("--dir", help="folder kerja di bawah ~/MacPanel/wwwroot" + (" (bawaan: akar wwwroot)" if new else ""))
            p.add_argument("--type", choices=list(TYPES), default="cmd" if new else None, help="cmd/php/node/python: --cmd; shell: skrip lewat --script-stdin; url: --url")
            p.add_argument("--cmd")
            p.add_argument("--url")
            p.add_argument("--script-stdin", dest="script_stdin", action="store_true", help="baca isi skrip shell dari stdin")
            if new:
                p.add_argument("--php", choices=PHPS)
            else:
                p.add_argument("--php", choices=[*PHPS, "auto"], help="auto: ikut versi situs pemilik foldernya")
            p.add_argument("--env", action="append", default=[], **({} if new else {"help": "menggantikan semua variabel yang ada"}))
            if kind == "worker":
                p.add_argument("--procs", type=int, default=1 if new else None)
            else:
                p.add_argument("--every")
                p.add_argument("--at")
                p.add_argument("--cron", help="5 kolom cron (menit jam tanggal bulan hari) atau @reboot/@hourly/@daily/@weekly/@monthly")
        helps = {
            "enable": "nyalakan yang dijeda atau yang baru dipulihkan dari backup",
            "disable": "jeda: hentikan dan simpan mati sampai `enable`",
            "show": "isi tugas dalam JSON",
            "runs": "riwayat: kapan jalan, berapa lama, dan hasilnya",
        }
        for x in ("status", "restart", "remove", "logs", "enable", "disable", "show", "runs"):
            q = s.add_parser(x, **({"help": helps[x]} if x in helps else {}))
            q.add_argument("name")
            if x == "logs":
                q.add_argument("-n", type=int, default=40)
            if x == "runs":
                q.add_argument("--json", action="store_true")


def reg_sys(top):
    s = top.add_parser("site").add_subparsers(dest="act", required=True)
    s.add_parser("list")
    p = s.add_parser("add")
    p.add_argument("name")
    p.add_argument("target")
    p.add_argument("--php", choices=PHPS)
    p.add_argument("--wordpress", action="store_true")
    p.add_argument("--apache", action="store_true", help="layani lewat Apache (.htaccess) di belakang nginx")
    p.add_argument("--build", action="store_true", help="folder hasil build yang belum ada dibuatkan, berisi halaman penunjuk")
    q = s.add_parser("remove")
    q.add_argument("name")
    q.add_argument("--delete-folder", dest="delete_folder", action="store_true", help="pindahkan juga folder proyeknya ke backup/replaced (hanya di wwwroot, tidak dipakai yang lain)")
    q.add_argument("--permanent", action="store_true", help="dengan --delete-folder: hapus langsung bila ruang untuk salinannya tidak cukup")
    q = s.add_parser("new", help="situs baru dengan folder baru di wwwroot, berisi halaman contoh")
    q.add_argument("name")
    q.add_argument("--php", choices=PHPS, help="situs PHP (folder public/); tanpa ini situs statis")
    q.add_argument("--apache", action="store_true")
    q = s.add_parser("clone", help="situs baru dari repositori git: https://host/path atau git@host:path")
    q.add_argument("name")
    q.add_argument("url")
    q.add_argument("--branch", default="", help="bawaan: cabang utama repositorinya")
    q.add_argument("--php", choices=[*PHPS, "none"], help="bawaan: menurut composer.json dan PHP yang terpasang; none = situs statis")
    q = s.add_parser("app-check", help="cara memasang aplikasi di sebuah folder wwwroot: jenis, versi, perintah, dan isian .env; hanya membaca")
    q.add_argument("folder", help="jalur di dalam wwwroot, seperti path di 'site folders'")
    q.add_argument("--json", action="store_true")
    q = s.add_parser("app", help="pasang aplikasi Go, Next.js, Node, atau Python yang sudah ada: paket, build, worker, lalu alamat https")
    q.add_argument("name")
    q.add_argument("--folder", required=True, help="jalur di dalam wwwroot; perintah, .env, dan database yang bukan bawaan dikirim sebagai JSON lewat stdin")
    s.add_parser("folders", help="folder di wwwroot yang belum menjadi situs, beserta jenis proyeknya (JSON)")
    s.add_parser("folder", help="folder proyek sebuah situs dan boleh tidaknya dihapus (JSON)").add_argument("name")
    r = s.add_parser("replaced", help="folder situs yang pernah dihapus dan masih tersimpan").add_subparsers(dest="ract", required=True)
    r.add_parser("list")
    for x, h in (("restore", "kembalikan ke wwwroot"), ("purge", "hapus permanen")):
        r.add_parser(x, help=h).add_argument("id")
    q = s.add_parser("cert")
    q.add_argument("name")
    q.add_argument("aliases", nargs="*")
    for x in ("enable", "disable"):
        s.add_parser(x).add_argument("name")
    sv = top.add_parser("service").add_subparsers(dest="act", required=True)
    q = sv.add_parser("list")
    q.add_argument("--json", action="store_true")
    for x in ("start", "stop", "restart"):
        sv.add_parser(x).add_argument("id")
    q = sv.add_parser("autostart", help="Docker (Colima): nyala sendiri saat login/reboot (on|off|status); tidak menyalakan atau mematikan VM")
    q.add_argument("id")
    q.add_argument("value", choices=["on", "off", "status"])
    q = sv.add_parser("logs")
    q.add_argument("id")
    q.add_argument("-n", default="40")
    ap_ = top.add_parser("app").add_subparsers(dest="act", required=True)
    ap_.add_parser("list")
    for x in ("install", "remove"):
        ap_.add_parser(x).add_argument("id")
    ax = top.add_parser("apache").add_subparsers(dest="act", required=True)
    ax.add_parser("config")
    ax.add_parser("sites")
    q = ax.add_parser("site-add")
    q.add_argument("name")
    q.add_argument("host")
    q.add_argument("dir")
    q.add_argument("--php", choices=PHPS)
    ax.add_parser("site-remove").add_argument("name")
    pb = top.add_parser("public", help="buka situs ke publik lewat Cloudflare Tunnel, di alamat sementara atau tetap").add_subparsers(dest="act", required=True)
    q = pb.add_parser("on")
    q.add_argument("name")
    q.add_argument("--ttl", default="120", help="batas waktu menit (5-1440, bawaan 120; 0 = tanpa batas)")
    q.add_argument("--no-isolate", action="store_true", help="buka tanpa menyalakan isolasi situs ini")
    q = pb.add_parser("ttl", help="ubah batas waktu tanpa mengganti alamat")
    q.add_argument("name")
    q.add_argument("minutes", help="menit dari sekarang (5-1440; 0 = tanpa batas)")
    pb.add_parser("resume", help="nyalakan lagi akses tanpa batas waktu setelah Mac dimulai ulang")
    q = pb.add_parser("off")
    q.add_argument("name", nargs="?")
    q.add_argument("--all", action="store_true")
    q.add_argument("--pause", action="store_true", help="situs dijeda: alamat tetapnya terbuka lagi bersama situsnya")
    q = pb.add_parser("status")
    q.add_argument("name", nargs="?")
    q.add_argument("--json", action="store_true")
    q = pb.add_parser("fixed", help="buka situs di alamat tetap di domain Anda; alamat sementaranya ditutup")
    q.add_argument("name")
    q.add_argument("--host", required=True, help="nama depan alamatnya, misalnya toko untuk toko.contoh.com")
    q.add_argument("--no-isolate", action="store_true", help="buka tanpa menyalakan isolasi situs ini")
    q = pb.add_parser("hook", help="alamat tetap untuk webhook GitHub")
    q.add_argument("value", choices=["on", "off"])
    q = pb.add_parser("https", help="alihkan pengunjung http ke https di alamat publik situs (bawaan: on)")
    q.add_argument("name")
    q.add_argument("value", choices=["on", "off"])
    q = pb.add_parser("check", help="yang perlu diketahui sebelum situs dibuka; hanya membaca, tidak menghalangi")
    q.add_argument("name")
    q.add_argument("--json", action="store_true")
    q = pb.add_parser("auth", help="minta kata sandi di alamat publik situs saja, dengan pengguna situs itu (bawaan: off)")
    q.add_argument("name")
    q.add_argument("value", choices=["on", "off"])
    q = pb.add_parser("emergency", help="mode darurat untuk semua alamat publik; alamat .lab dan Tailscale tetap terbuka")
    q.add_argument("level", choices=["maint", "cut", "off", "status"], help="maint = pengunjung melihat halaman perawatan, cut = semua tunnel berhenti, off = buka lagi")
    q.add_argument("--json", action="store_true")
    dm = pb.add_parser("domain", help="domain Cloudflare untuk alamat tetap").add_subparsers(dest="what", required=True)
    dm.add_parser("status").add_argument("--json", action="store_true")
    dm.add_parser("set", help="simpan domain; nameserver-nya harus sudah Cloudflare").add_argument("domain")
    dm.add_parser("login", help="mulai login dan cetak tautannya; tunnel dibuat setelah disetujui")
    dm.add_parser("remove", help="tutup semua alamat tetap, lalu hapus catatan DNS, tunnel, dan kredensialnya").add_argument("--yes", action="store_true")
    at = pb.add_parser("attack", help="situs sedang diserang: browser pengunjung diperiksa dulu dan lajunya dibatasi, di alamat publik saja")
    at = at.add_subparsers(dest="do", required=True)
    q = at.add_parser("status")
    q.add_argument("site", nargs="?")
    q.add_argument("--json", action="store_true")
    q = at.add_parser("on", help="nyalakan, atau mulai hitungan baru dari sekarang")
    q.add_argument("site")
    q.add_argument("--for", dest="length", choices=LENGTHS, default="1h", help="lama menyala (bawaan: 1h); manual = sampai Anda matikan")
    at.add_parser("off").add_argument("site")
    q = at.add_parser("free", help="alamat untuk program, seperti API dan webhook, yang tidak diperiksa; lajunya tetap dibatasi")
    q.add_argument("site")
    q.add_argument("--set", metavar="ALAMAT", help="/api,/webhook, termasuk semua di bawahnya; kosong = tidak ada. Tanpa ini: tampilkan")
    at.add_parser("_tidy")
    q = pb.add_parser("_run")
    q.add_argument("name")
    q.add_argument("port")
    pb.add_parser("_tunnel")
    pb.add_parser("_login")
    ng = top.add_parser("nginx").add_subparsers(dest="act", required=True)
    ng.add_parser("test")
    ng.add_parser("reload")
    wf = top.add_parser("waf", help="penjaga situs: aturan permintaan, daftar IP, batas laju, dan sumber statistik").add_subparsers(dest="act", required=True)
    wf.add_parser("status").add_argument("--json", action="store_true")
    wf.add_parser("install", help="pasang atau perbarui (juga dilakukan oleh macpanel setup upgrade)")
    q = wf.add_parser("site", help="atur satu situs")
    q.add_argument("name")
    q.add_argument("--mode", choices=MODES, help="untuk permintaan yang mirip serangan: log = catat saja, block = tolak, off = tidak diperiksa; daftar blokir selalu berlaku")
    q.add_argument("--rate", type=int, choices=[0, *RATES], help="permintaan per detik untuk tiap pengunjung; 0 = tanpa batas")
    q.add_argument("--login", choices=["on", "off"], help="batasi percobaan login: 10 per menit untuk tiap pengunjung")
    q = wf.add_parser("ip", help="blokir, selalu izinkan, atau keluarkan alamat dari daftar")
    q.set_defaults(act="ip")
    q.add_argument("what", choices=["block", "allow", "remove"])
    q.add_argument("ip", help="203.0.113.7 atau 203.0.113.0/24")
    r = wf.add_parser("rule", help="blokir menurut nama browser, alamat halaman, atau negara")
    r.set_defaults(act="rule")
    r.add_argument("what", choices=["add", "remove"])
    r.add_argument("kind", choices=KINDS, help="ua = nama browser, path = alamat halaman, country = negara (hanya pengunjung lewat Cloudflare)")
    r.add_argument("--value", required=True, help="AhrefsBot, /admin, /*.sql, atau ID")
    r.add_argument("--only", action="store_true", help="negara: hanya yang ada di daftar ini yang boleh masuk")
    for p in (q, r):
        p.add_argument("--site", action="append", help="hanya untuk situs ini, boleh diulang; tanpa ini berlaku di semua situs. Yang untuk satu situs menang atas yang untuk semua situs")
        p.add_argument("--note", default="")
    au = wf.add_parser("auto", help="blokir otomatis: alamat yang berkali-kali mencoba menyerang ditolak untuk sementara")
    au.set_defaults(act="auto")
    au = au.add_subparsers(dest="do", required=True)
    q = au.add_parser("set", help="nyalakan, matikan, atau ubah batasnya")
    q.add_argument("--on", action="store_true", default=None)
    q.add_argument("--off", action="store_false", dest="on", help="juga membuka semua yang sedang terblokir otomatis")
    q.add_argument("--limit", type=int, choices=sorted(LIMITS), help="tanda serangan dalam 5 menit sebelum alamatnya diblokir")
    q.add_argument("--home", choices=["on", "off"], help="jangan blokir alamat internet rumah ini; alamatnya ditanyakan ke Cloudflare. off juga menghapus alamat yang tersimpan")
    au.add_parser("ban", help="blokir daftar JSON dari stdin untuk sementara; dipanggil panel")
    au.add_parser("look", help="tanyakan alamat internet rumah ini sekarang")
    au.add_parser("tidy", help="buang yang sudah lewat waktunya")
    au.add_parser("release", help="buka satu alamat").add_argument("ip")
    bo = wf.add_parser("body", help="isi formulir di alamat publik: dicatat saja sampai Anda memilih untuk menolak")
    bo.set_defaults(act="body")
    bo = bo.add_subparsers(dest="do", required=True)
    bo.add_parser("status").add_argument("--json", action="store_true")
    q = bo.add_parser("set", help="atur satu situs")
    q.add_argument("site")
    q.add_argument("mode", choices=["off", "log", "block"], help="log = yang mirip serangan dicatat saja, block = ditolak, off = tidak diperiksa")
    for x, h in (("allow", "jangan periksa satu halaman, atau jangan pakai satu aturan di halaman itu"), ("revoke", "periksa lagi seperti semula")):
        q = bo.add_parser(x, help=h)
        q.add_argument("site")
        q.add_argument("--page", required=True, help="/tulisan/simpan, atau /hook/* untuk semua yang diawali itu")
        q.add_argument("--rule", type=int, default=0, help="nomor aturan dari temuan; tanpa ini halamannya tidak diperiksa sama sekali")
        q.add_argument("--field", default="", help="hanya untuk kolom ini; tanpa ini berlaku untuk semua kolom")
    q = bo.add_parser("found", help="yang ditemukan, terbaru dulu; isi kiriman tidak pernah dicatat")
    q.add_argument("site", nargs="?")
    q.add_argument("--json", action="store_true")
    q.add_argument("--limit", type=int, choices=range(1, 20001), default=100, metavar="1-20000")
    q.add_argument("--since", type=int, default=0, metavar="WAKTU", help="hanya yang sejak waktu ini, dalam detik Unix")
    bo.add_parser("_heal")
    bo.add_parser("_serve")
    li = wf.add_parser("lists", help="daftar alamat jahat: tolak jaringan yang dikenal dipakai penyerang; dicocokkan di Mac ini")
    li.set_defaults(act="lists")
    li = li.add_subparsers(dest="do", required=True)
    li.add_parser("status").add_argument("--json", action="store_true")
    q = li.add_parser("set", help="nyalakan, matikan, atau pilih sumbernya")
    q.add_argument("--on", action="store_true", default=None, help="unduh lalu langsung blokir; dengan ini Anda menyetujui syarat sumbernya")
    q.add_argument("--off", action="store_false", dest="on", help="lepas semuanya dan hapus unduhannya")
    q.add_argument("--sources", metavar="SUMBER", help="spamhaus (Spamhaus DROP), cins (CINS Army), atau keduanya dipisah koma; bawaannya spamhaus")
    q = li.add_parser("update", help="unduh sekarang; tiap sumber paling cepat sekali dalam satu jam")
    q.add_argument("--due", action="store_true", help="hanya bila sudah waktunya, sekali sehari; dipanggil panel")
    q = wf.add_parser("test", help="kirim contoh serangan yang tidak berbahaya ke nginx di Mac ini; tidak pernah sampai ke aplikasinya")
    q.add_argument("name")
    q.add_argument("--json", action="store_true")
    pg = top.add_parser("pages", help="halaman yang ditampilkan nginx: mode perawatan dan halaman sendiri per situs").add_subparsers(dest="act", required=True)
    q = pg.add_parser("status")
    q.add_argument("site", nargs="?", default="")
    q.add_argument("--json", action="store_true")
    q = pg.add_parser("maintenance", help="pengunjung melihat halaman perawatan; perangkat di Tailscale tetap membuka situsnya")
    q.add_argument("site")
    q.add_argument("state", choices=["on", "off"])
    q.add_argument("--note", help="teks untuk pengunjung; kosong = teks bawaan")
    q.add_argument("--note-stdin", action="store_true", help="teks dibaca dari stdin")
    for x, h in (("set", "pakai HTML dari stdin"), ("show", "tampilkan HTML yang dipakai"), ("reset", "kembali ke halaman bawaan")):
        q = pg.add_parser(x, help=h)
        q.add_argument("site")
        q.add_argument("code", choices=OWN_CODES, help="502 juga dipakai untuk 504, dan 503 untuk mode perawatan")
    ph = top.add_parser("php").add_subparsers(dest="act", required=True)
    ph.add_parser("list")
    for x in ("install", "remove"):
        ph.add_parser(x).add_argument("version")
    q = ph.add_parser("rotate", help="lepas seri PHP lama dari formula php ke php@X.Y agar berdampingan dengan seri terbaru")
    q.add_argument("--dry-run", action="store_true")
    ph.add_parser("default", help="PHP CLI default global (tanpa argumen: tampilkan)").add_argument("version", nargs="?")
    q = ph.add_parser("which", help="versi PHP CLI yang terpakai di folder ini dan alasannya")
    q.add_argument("dir", nargs="?")
    q = ph.add_parser("status", help="default CLI, shim, dan versi web per situs")
    q.add_argument("--json", action="store_true")
    q = ph.add_parser("shims", help="pasang shim php (memilih versi per proyek) dan blok PATH di ~/.zshrc")
    q.add_argument("--remove", action="store_true", help="hapus blok PATH dari ~/.zshrc")
    r = top.add_parser("runtime").add_subparsers(dest="act", required=True)
    r.add_parser("list")
    for x in ("install", "use", "remove"):
        q = r.add_parser(x)
        q.add_argument("tool")
        q.add_argument("version")
    up = top.add_parser("update", help=both("perbarui MacPanel; dengan kata di belakangnya: paket dan aplikasi lain", "update MacPanel; with a word after it: packages and other apps"))
    up.add_argument("--check", dest="only_check", action="store_true", help=both("hanya memeriksa versi baru MacPanel", "only look for a new version of MacPanel"))
    up.add_argument("--yes", dest="sure", action="store_true", help=both("pasang tanpa bertanya", "install it without a question"))
    u = up.add_subparsers(dest="act")
    q = u.add_parser("check")
    q.add_argument("--json", action="store_true", help="keluaran JSON terstruktur (dipakai panel)")
    q = u.add_parser("plan", help="rencana lengkap sebelum apply: yang diminta, dependent yang ikut, pin dilepas sementara, layanan di-restart")
    q.add_argument("target")
    q.add_argument("--json", action="store_true")
    q = u.add_parser("inventory", help="semua paket Homebrew terpasang (formula + cask): jenis, pin, dipakai oleh, usang")
    q.add_argument("--json", action="store_true")
    q = u.add_parser("pin", help="pin atau lepas pin sebuah formula Homebrew (tidak ikut brew upgrade)")
    q.add_argument("target")
    q.add_argument("--off", action="store_true")
    q = u.add_parser("apply")
    q.add_argument("target")
    q.add_argument("--allow-pinned", action="store_true")
    q.add_argument(
        "--allow-major", action="store_true", help="aplikasi npm, alat CLI Homebrew, dan pustaka yang dilewati karena mayor: izinkan versi mayor (npm: data dicadangkan, rollback bila tidak sehat)"
    )
    q.add_argument("--no-backup", action="store_true", help="setuju berjalan tanpa backup bila disk backup tidak terpasang (ditolak bila menyentuh database)")
    q.add_argument("--dry-run", action="store_true")
    q = u.add_parser("panel", help="versi MacPanel yang berjalan, yang terbaru, dan hasil pembaruan terakhir; memasang: macpanel update apply panel")
    q.add_argument("--json", action="store_true")
    q.add_argument("--notes", action="store_true", help="catatan versi terbaru yang sudah diambil, sebagai JSON; hanya membaca, tanpa jaringan")
    q = u.add_parser("auto", help="pembaruan otomatis terjadwal: hanya alat baris perintah yang aman; bawaan mati")
    q.add_argument(
        "auto",
        choices=["status", "on", "off", "set", "ack", "preview", "tick"],
        help="preview = nilai pembaruan sekarang (hanya baca); ack = lanjutkan setelah kegagalan; tick = dipanggil LaunchAgent",
    )
    q.add_argument("--mode", choices=["install", "notify"], help="install = pasang yang aman; notify = beri tahu saja")
    q.add_argument("--every", choices=["daily", "weekly"])
    q.add_argument("--day", choices=["sun", "mon", "tue", "wed", "thu", "fri", "sat"], help="untuk weekly")
    q.add_argument("--time", help="JJ:MM waktu lokal, bawaan 04:00")
    q.add_argument("--json", action="store_true")


def reg_pkg(top):
    pk = top.add_parser("pkg", help="hapus paket Homebrew (alat CLI, aplikasi Mac) dengan aman dan bersihkan pustaka yatim").add_subparsers(dest="act", required=True)
    q = pk.add_parser("remove", help="hapus satu alat CLI atau aplikasi Mac (cask); tanpa --yes hanya rencana")
    q.add_argument("name")
    q.add_argument("--cask", action="store_true", help="paket berupa aplikasi Mac (cask); data dan preferensinya tidak dihapus")
    q.add_argument("--dry-run", action="store_true", help="hanya rencana (bawaan bila tanpa --yes)")
    q.add_argument("--yes", action="store_true", help="jalankan setelah semua cek kelayakan diulang")
    q.add_argument("--json", action="store_true")
    q = pk.add_parser("autoremove", help="hapus pustaka yang tidak dipakai lagi (brew autoremove); tanpa --yes hanya pratinjau")
    q.add_argument("--dry-run", action="store_true", help="hanya pratinjau (bawaan bila tanpa --yes)")
    q.add_argument("--yes", action="store_true", help="jalankan")
    q.add_argument("--expect", default=None, help="kode daftar dari pratinjau; ditolak bila daftar sudah berubah")
    q.add_argument("--json", action="store_true")


def reg_dev(top):
    e = top.add_parser("ext").add_subparsers(dest="act", required=True)
    q = e.add_parser("list")
    q.add_argument("php")
    for x in ("install", "remove", "enable", "disable"):
        q = e.add_parser(x)
        q.add_argument("php")
        q.add_argument("name")
    i = top.add_parser("ini").add_subparsers(dest="act", required=True)
    q = i.add_parser("get")
    q.add_argument("php")
    q = i.add_parser("set")
    q.add_argument("php")
    q.add_argument("pairs", nargs="+")
    c = top.add_parser("composer").add_subparsers(dest="act", required=True)
    for x in ("status", "install", "update"):
        c.add_parser(x)
    q = c.add_parser("run")
    q.add_argument("site")
    q.add_argument("cmd", choices=["install", "install-nodev", "update", "dump-autoload", "validate"])
    d = top.add_parser("deploy").add_subparsers(dest="act", required=True)
    d.add_parser("info").add_argument("site")
    q = d.add_parser("run")
    q.add_argument("site")
    q.add_argument("steps")
    dbaccess.option(q)
    q = d.add_parser("history", help="deploy sebelumnya; tanda <- berarti masih bisa dibatalkan")
    q.add_argument("site")
    q.add_argument("--json", action="store_true")
    q = d.add_parser("rollback", help="kembalikan kode dan hasil build ke keadaan sebelum deploy ini (database tidak ikut)")
    q.add_argument("site")
    q.add_argument("id")
    q = d.add_parser("restore-db", help="kembalikan database ke isi sebelum migrasi deploy ini; isi sekarang disimpan dulu")
    q.add_argument("site")
    q.add_argument("id")
    dbaccess.option(q)
    q = d.add_parser("key", help="kunci publik MacPanel untuk ditempel di repositori privat")
    q.add_argument("--site", default="", help="kunci khusus situs ini (GitHub menolak satu kunci di dua repositori)")
    q.add_argument("--create", action="store_true", help="buat bila belum ada; yang ada tidak pernah diganti")
    q.add_argument("--json", action="store_true")
    q = d.add_parser("host", help="sidik jari server git: lihat, lalu terima sekali")
    q.add_argument("host")
    q.add_argument("--accept", default="", metavar="SHA256:...", help="catat sidik jari yang sudah Anda cocokkan")
    q.add_argument("--json", action="store_true")
    q = d.add_parser("use-key", help="kunci yang dipakai git pull sebuah situs")
    q.add_argument("site")
    q.add_argument("key", choices=["deploy", "account"], help="deploy = kunci deploy MacPanel; account = kunci SSH akun Mac Anda")
    ins = top.add_parser("appinstall")
    ins.add_argument("kind", choices=["laravel", "wordpress", "go", "python", "nextjs"])
    ins.add_argument("--runtime")
    ins.add_argument("--port", type=int)
    ins.add_argument("name")
    ins.add_argument("--php", default=None, help="versi PHP; bawaan: PHP CLI default, atau yang terbaru terpasang")
    ins.add_argument("--db", choices=["mariadb", "mysql"], default="mariadb")
    cl = top.add_parser("siteclone")
    cl.add_argument("src")
    cl.add_argument("dst")
    cl.add_argument("--with-db", action="store_true")
    rd = top.add_parser("redis").add_subparsers(dest="act", required=True)
    for x in ("info", "scan", "get", "del"):
        q = rd.add_parser(x)
        q.add_argument("--db", type=int, default=0)
        q.add_argument("arg", nargs="?", default="")
    rd.add_parser("password", help="kata sandi Redis: status | enable | disable").add_argument("mode", choices=["status", "enable", "disable"])
    px = top.add_parser("proxy", help="proxy registry npm lokal yang melanjutkan unduhan terputus")
    px.add_argument("mode", choices=["status", "enable", "disable", "purge", "serve"])
    fw = top.add_parser("firewall", help="blokir/izinkan port lewat pf; helper root terpasang sekali (install), sesudahnya tanpa sudo")
    fw.add_argument("mode", choices=["status", "block", "unblock", "verify", "install", "confirm", "uninstall"])
    fw.add_argument("port", nargs="?", type=int, help="nomor port (block/unblock)")
    fw.add_argument("--allow", choices=["tailnet", "none"], default="tailnet", help="block: Tailscale tetap boleh (bawaan) atau hanya loopback")
    fw.add_argument("--dry-run", action="store_true", help="tampilkan langkah tanpa menjalankan sudo")
    fw.add_argument("--password-stdin", dest="password_stdin", action="store_true", help="install: baca password sudo dari baris pertama stdin (dipakai panel; jangan lewat argumen)")
    fw.add_argument("--revert-after", dest="revert_after", type=int, default=0, help="block/unblock via helper: kembalikan otomatis setelah N detik kecuali `macpanel firewall confirm` (0-600)")
    un = top.add_parser("uninstall", help="lepas MacPanel dan aplikasi bundelnya (tanpa --apply hanya rencana)")
    un.add_argument("--level", type=int, choices=[1, 2, 3, 4], default=1, help="1 panel; 2 + aplikasi dihentikan; 3 + paket, data, dan ~/MacPanel dihapus; 4 HANYA Tailscale (berdiri sendiri)")
    un.add_argument("--backup-dir", default="", help="tingkat 3: folder backup akhir di LUAR ~/MacPanel")
    un.add_argument("--apply", action="store_true", help="jalankan; tanpa ini hanya mencetak rencana")
    un.add_argument("--yes", action="store_true", help="lewati pertanyaan tingkat 1-2 (tidak berlaku untuk tingkat 3)")
    un.add_argument("--with-docker-tools", action="store_true", help="tingkat 3: hapus juga colima, docker, docker-compose, lima")
    un.add_argument("--allow-remote-cut", action="store_true", help="tingkat 4: izinkan walau sesi SSH ini lewat Tailscale (sesi akan putus)")
    un.add_argument("--confirm-host", default="", help="tingkat 3 non-interaktif: nama mesin")
    un.add_argument("--lang", choices=["id", "en"], default="id", help="bahasa rencana dan pesannya")
    wp = top.add_parser("warp", help="Cloudflare WARP (status, hidup/mati, mode aman), plus proxy sistem macOS dan uji IP untuk koneksi aktif").add_subparsers(dest="act", required=True)
    wp.add_parser("status")
    wp.add_parser("connect")
    wp.add_parser("disconnect")
    wm = wp.add_parser("mode", help="proxy | doh | dot (mode terowongan penuh ditolak: memutus Tailscale)")
    wm.add_argument("value")
    wp.add_parser("ip", help="IP yang terlihat dunia luar: langsung vs lewat koneksi aktif (disamarkan)")
    wsx = wp.add_parser("sysproxy", help="proxy sistem macOS (Chrome/Safari) lewat koneksi aktif; mati otomatis bila koneksi itu putus, kecuali mode ketat")
    wsx.add_argument("value", choices=["status", "on", "off"])
    wp.add_parser("strict", help="mode ketat: koneksi yang mati menahan lalu lintas, proxy sistem tidak dimatikan").add_argument("value", choices=["status", "on", "off"])
    wp.add_parser("guard", help="dipanggil LaunchAgent: matikan proxy sistem bila koneksi aktif tidak melayani (mode ketat: tahan)")
    wa = wp.add_parser("app", help="proxy koneksi aktif untuk aplikasi Docker (katalog dan proyek Compose)").add_subparsers(dest="aact", required=True)
    wa.add_parser("status").add_argument("--no-probe", dest="no_probe", action="store_true", help="tanpa uji jangkauan dari container (lebih cepat)")
    for nm in ("on", "off"):
        wap = wa.add_parser(nm)
        wap.add_argument("app")
    for nm, hp in (("install", "pasang WARP (unduh resmi, installer, daftar, mode proxy); butuh sudo"), ("uninstall", "hapus WARP lewat penghapus resmi Cloudflare; butuh sudo")):
        wi = wp.add_parser(nm, help=hp)
        wi.add_argument("--password-stdin", dest="password_stdin", action="store_true", help="baca password sudo dari baris pertama stdin (dipakai panel; jangan lewat argumen)")
        wi.add_argument("--dry-run", dest="dry_run", action="store_true", help="tampilkan rencana tanpa mengubah apa pun")
    dh = top.add_parser("doh", help="DNS terenkripsi (DoH): menembus pencegatan DNS port 53 oleh operator jaringan").add_subparsers(dest="act", required=True)
    dh.add_parser("status", help="rantai DNS terenkripsi dan DNS tiap layanan jaringan")
    dh.add_parser("test", help="bandingkan resolver yang terlihat situs luar: DNS biasa vs DoH (berbeda = dicegat)").add_argument("--provider", choices=sorted(DOH_PROVIDERS), default=None)
    dh.add_parser("guard", help="dipanggil LaunchAgent: kembalikan DNS sistem bila rantai tidak menjawab")
    don = dh.add_parser("on", help="pasang dan nyalakan; butuh sudo satu kali (mulai ulang dnsmasq)")
    don.add_argument("--provider", choices=sorted(DOH_PROVIDERS), default="cloudflare")
    doff = dh.add_parser("off", help="kembalikan DNS sistem ke semula (tanpa sudo); dengan --password-stdin terusan dnsmasq ikut dihapus")
    for q in (don, doff):
        q.add_argument("--password-stdin", dest="password_stdin", action="store_true", help="baca password sudo dari baris pertama stdin (dipakai panel; jangan lewat argumen)")
    don.add_argument("--dry-run", dest="dry_run", action="store_true", help="tampilkan rencana tanpa mengubah apa pun")
    dn = top.add_parser("dns", help="dnsmasq (nama *.lab): kunci program dan konfigurasinya di folder milik root, atau kembali ke cara Homebrew").add_subparsers(dest="act", required=True)
    dn.add_parser("status", help="terkunci atau belum, apa yang dijawab, dan apakah perlu diperbarui (JSON)")
    dn.add_parser("script", help="cetak skrip yang dijalankan dengan sudo; tidak menjalankan apa pun").add_argument("kind", choices=["install", "apply", "remove"])
    dnl = dn.add_parser("lock", help="kunci, atau perbarui bila sudah terkunci (sudo); yang lama dikembalikan bila tidak menjawab")
    reach = dnl.add_mutually_exclusive_group()
    reach.add_argument("--tailnet", dest="reach", action="store_const", const="tailnet", help="jawab dengan alamat Tailscale Mac ini, juga untuk perangkat lain")
    reach.add_argument("--local", dest="reach", action="store_const", const="local", help="jawab dengan 127.0.0.1, hanya untuk Mac ini")
    dnl.add_argument("--dry-run", dest="dry_run", action="store_true", help="tampilkan rencana tanpa mengubah apa pun")
    for q in (dnl, dn.add_parser("unlock", help="kembali ke layanan dnsmasq Homebrew (sudo)")):
        q.add_argument("--password-stdin", dest="password_stdin", action="store_true", help="baca password sudo dari baris pertama stdin (dipakai panel; jangan lewat argumen)")
    px = top.add_parser("egress", help="sumber proxy keluar: WARP, Tor, proxy kustom, akun Trojan/VLESS/VMess/SS/Hysteria2 atau langganan; pilih yang aktif").add_subparsers(dest="pact", required=True)
    px.add_parser("status", help="semua sumber dan mana yang aktif")
    pxa = px.add_parser("add", help="daftarkan sumber (belum dijalankan)")
    pxa.add_argument("kind", choices=["tor", "custom", "proxy"], help="proxy: akun Trojan/VLESS/VMess/SS/Hysteria2, URL langganan, atau YAML Clash, dibaca dari stdin")
    pxa.add_argument("--id", default=None, help="id tetap sumber (bawaan: dari namanya, atau jenisnya)")
    pxa.add_argument("--name", default=None, help="nama tampil; proxy: bawaannya nama akun atau langganan")
    pxe = px.add_parser("edit", help="ubah nama atau isi koneksi; isi baru diuji dulu, yang lama tetap dipakai bila gagal")
    pxe.add_argument("id")
    pxe.add_argument("--name", default=None, help="nama tampil baru (kosong: kembali memakai id)")
    pxe.add_argument("--config-stdin", dest="config_stdin", action="store_true", help="proxy: ganti akun atau URL langganan dengan isi stdin")
    pxe.add_argument("--no-login", dest="no_login", action="store_true", help="custom: hapus login")
    pxv = px.add_parser("server", help="proxy: tambah, ganti nama, atau hapus server di satu koneksi").add_subparsers(dest="sact", required=True)
    pxn = pxv.add_parser("add", help="tambah server dari tautan akun atau YAML di stdin (bukan langganan)")
    pxn.add_argument("id")
    for nm, hp in (("rename", "ganti nama tampil server"), ("remove", "hapus server (bukan langganan)")):
        q = pxv.add_parser(nm, help=hp)
        q.add_argument("id")
        q.add_argument("server", help="kunci dari `macpanel egress servers`, atau nama persis")
        if nm == "rename":
            q.add_argument("name", help="nama baru (kosong: nama dari akunnya)")
    for q in (pxa, pxe, pxn):
        q.add_argument(
            "--tls", choices=["ask", "verify", "insecure"], default="ask", help="proxy: bila akun meminta sertifikat tidak diperiksa: tolak (ask), tetap diperiksa (verify), atau izinkan (insecure)"
        )
    for q in (pxa, pxe):
        q.add_argument("--allow-http", dest="allow_http", action="store_true", help="proxy: izinkan URL langganan http tanpa enkripsi")
        q.add_argument("--host", help="custom: alamat proxy hulu")
        q.add_argument("--user", help="custom: login proxy (password dibaca dari baris pertama stdin, bukan argumen)")
        q.add_argument("--scheme", choices=["http", "https", "socks5"], help="custom: jenis proxy hulu")
        q.add_argument("--up-port", dest="up_port", type=int, help="custom: port proxy hulu")
    for nm, hp in (
        ("start", "jalankan sumber (launchd)"),
        ("stop", "hentikan sumber"),
        ("remove", "hapus sumber"),
        ("use", "jadikan aktif (proxy sistem dan Docker mengikuti)"),
        ("test", "uji keluar lewat sumber: IP disamarkan, bandingkan dengan langsung"),
        ("servers", "proxy: daftar server (nama, jenis, alamat tersamar, jeda)"),
        ("delay", "proxy: uji jeda semua server"),
        ("refresh", "proxy: perbarui langganan sekarang"),
    ):
        pxs = px.add_parser(nm, help=hp)
        pxs.add_argument("id")
    pxk = px.add_parser("pick", help="proxy: pilih server, atau auto = yang tercepat")
    pxk.add_argument("id")
    pxk.add_argument("server", help="kunci dari `macpanel egress servers`, nama persis, atau auto")
    pxi = px.add_parser("install-tool", help="pasang tor, gost, atau mihomo (Homebrew, tanpa sudo)")
    pxi.add_argument("kind", choices=["tor", "custom", "proxy"])
    wr = top.add_parser("webrtc", help="WebRTC di browser: status, dan matikan di Firefox (satu-satunya yang bisa diatur tanpa root)").add_subparsers(dest="act", required=True)
    wr.add_parser("status", help="browser terpasang dan mana yang bisa diatur dari sini")
    wr.add_parser("on", help="matikan WebRTC di Firefox").add_argument("browser", choices=["firefox"])
    wr.add_parser("off", help="kembalikan pengaturan Firefox seperti semula").add_argument("browser", choices=["firefox"])
    tn = top.add_parser("tun", help='cakupan "Semua aplikasi" lewat koneksi yang dipilih (TUN); bagian root-nya dipasang sekali dengan sudo').add_subparsers(dest="act", required=True)
    tn.add_parser("status", help="terpasang, mati, percobaan, menyala, ditahan, atau gagal")
    tn.add_parser("script", help="cetak skrip yang dijalankan dengan sudo; tidak menjalankan apa pun").add_argument("kind", choices=["install", "remove"])
    for act, hlp in (("setup", "pasang bagian root-nya (sudo); tidak menyalakan apa pun"), ("remove", "hapus bagian root-nya (sudo)")):
        q = tn.add_parser(act, help=hlp)
        q.add_argument("--password-stdin", dest="password_stdin", action="store_true", help="baca password sudo dari baris pertama stdin (dipakai panel; jangan lewat argumen)")
    tn.add_parser("trial", help="nyalakan 3 menit; kembali seperti semula sendiri bila tidak dipertahankan")
    tn.add_parser("keep", help="pertahankan percobaan yang sedang berjalan, juga sesudah Mac dimulai ulang")
    tn.add_parser("off", help="matikan dan kembalikan jaringan seperti semula")
    tn.add_parser("guard", help="satu putaran penjaga WARP (dipanggil otomatis selama WARP membawa semua aplikasi)")
    ts = top.add_parser("tailscale", help="status dan pemasangan Tailscale (tanpa --apply hanya rencana)").add_subparsers(dest="tact", required=True)
    ts.add_parser("status", help="terpasang, daemon, dan status Tailscale")
    ts.add_parser("devices", help="perangkat di Tailscale Anda (nama, OS, IP, online) sebagai JSON; hanya baca")
    ti = ts.add_parser("install", help="rencana pemasangan (Homebrew + daemon sistem)")
    ti.add_argument("--apply", action="store_true", help="jalankan; tanpa ini hanya rencana")
    for act, hlp in (
        ("start", "jalankan daemon (sudo)"),
        ("stop", "hentikan daemon (sudo; memutus akses jarak jauh)"),
        ("restart", "mulai ulang daemon (sudo)"),
        ("down", "putuskan sambungan Tailscale, daemon tetap hidup"),
    ):
        sp = ts.add_parser(act, help=hlp)
        sp.add_argument("--apply", action="store_true", help="jalankan; tanpa ini hanya rencana")
        sp.add_argument("--allow-remote-cut", action="store_true", help="izinkan walau sesi SSH ini lewat Tailscale (sesi akan putus)")
    cl = top.add_parser("clean", help="analisis disk dan pembersihan aman (tanpa --apply hanya pratinjau)").add_subparsers(dest="cact", required=True)
    cl.add_parser("scan", help="ukur katalog lokasi dan simpan hasilnya")
    cl.add_parser("last", help="tampilkan hasil analisis terakhir")
    q = cl.add_parser("run", help="bersihkan entri katalog (pratinjau bila tanpa --apply)")
    q.add_argument("ids", nargs="+", help="id entri dari macpanel clean scan")
    q.add_argument("--apply", action="store_true", help="jalankan; tanpa ini hanya pratinjau")
    q.add_argument("--confirm-careful", action="store_true", help="wajib untuk entri tingkat Hati-hati")
    q.add_argument("--confirm-review", action="store_true", help="wajib untuk cache terdeteksi kelas Tinjau")
    cl.add_parser("history", help="riwayat pembersihan nyata dan total ruang yang dibebaskan (JSON)").add_argument("--limit", type=int, default=50, help="jumlah entri terbaru (1-200)")
    lg = cl.add_parser("large", help="file besar di folder rumah (hanya membaca, tidak menghapus)").add_subparsers(dest="lact", required=True)
    lg.add_parser("scan", help="cari file >= 200 MB (maks 60 detik) dan simpan hasilnya (JSON)")
    lg.add_parser("last", help="tampilkan hasil terakhir (JSON, null bila belum ada)")
    op = cl.add_parser("optimize", help="tugas pemeliharaan macOS tingkat pengguna (opt-in, tanpa sudo)").add_subparsers(dest="oact", required=True)
    op.add_parser("scan", help="daftar tugas dan perkiraan dampaknya (hanya membaca, JSON)")
    orr = op.add_parser("run", help="jalankan tugas terpilih (pratinjau bila tanpa --apply)")
    orr.add_argument("ids", nargs="+", help="op:saved-state, op:ql-cache")
    orr.add_argument("--apply", action="store_true", help="jalankan; tanpa ini hanya pratinjau")
    ap_ = cl.add_parser("apps", help="hapus aplikasi macOS milik pengguna ke Tempat Sampah (tanpa sudo; data pribadi dipertahankan)").add_subparsers(dest="aact", required=True)
    ap_.add_parser("scan", help="daftar aplikasi, status, dan sisa datanya; simpan hasilnya (JSON)")
    ap_.add_parser("last", help="tampilkan hasil terakhir (JSON, null bila belum ada)")
    ar = ap_.add_parser("remove", help="pindahkan aplikasi terpilih ke Tempat Sampah (pratinjau bila tanpa --apply)")
    ar.add_argument("ids", nargs="+", help="id dari macpanel clean apps scan")
    ar.add_argument("--apply", action="store_true", help="jalankan; tanpa ini hanya pratinjau")
    ag = cl.add_parser("agents", help="LaunchAgent yatim (program tujuan hilang): lihat, nonaktifkan, atau pindahkan ke Tempat Sampah").add_subparsers(dest="gact", required=True)
    ag.add_parser("scan", help="daftar jadwal yang bukan ok (yatim/tak pasti/dilindungi), hanya membaca (JSON)")
    for nm, hp in (("disable", "nonaktifkan: bootout + ganti nama .disabled (bisa dikembalikan)"), ("trash", "bootout + pindah ke Tempat Sampah")):
        ap = ag.add_parser(nm, help=hp + " (pratinjau bila tanpa --apply)")
        ap.add_argument("ids", nargs="+", help="id dari macpanel clean agents scan")
        ap.add_argument("--apply", action="store_true", help="jalankan; tanpa ini hanya pratinjau")
    pg = cl.add_parser("purge", help="hapus node_modules/vendor proyek tidak aktif (bisa dipasang ulang dari lockfile)").add_subparsers(dest="pact", required=True)
    pg.add_parser("scan", help="cari node_modules/vendor dan nilai kelayakannya (maks 60 detik), simpan hasilnya (JSON)")
    pg.add_parser("last", help="tampilkan hasil pencarian terakhir (JSON, null bila belum ada)")
    pr = pg.add_parser("run", help="hapus folder terpilih (pratinjau bila tanpa --apply)")
    pr.add_argument("ids", nargs="+", help="id dari macpanel clean purge scan")
    pr.add_argument("--apply", action="store_true", help="jalankan; tanpa ini hanya pratinjau")
    ins = cl.add_parser("installers", help="cari installer lama (.dmg/.pkg/.iso) di Downloads/Desktop dan pindahkan ke Tempat Sampah").add_subparsers(dest="iact", required=True)
    ins.add_parser("scan", help="daftar installer (hanya membaca, JSON)")
    it = ins.add_parser("trash", help="pindahkan installer ke Tempat Sampah (pratinjau bila tanpa --apply)")
    it.add_argument("ids", nargs="+", help="id dari macpanel clean installers scan")
    it.add_argument("--apply", action="store_true", help="jalankan; tanpa ini hanya pratinjau")
    wl = cl.add_parser("whitelist", help="daftar entri yang dilindungi dari pembersihan").add_subparsers(dest="wact", required=True)
    wl.add_parser("list", help="tampilkan daftar perlindungan (JSON)")
    wl.add_parser("add", help="lindungi satu entri").add_argument("id")
    wl.add_parser("remove", help="cabut perlindungan satu entri").add_argument("id")
    mm = top.add_parser("mem", help="ringkasan memori dan saran penghematan").add_subparsers(dest="mact", required=True)
    mm.add_parser("top")
    mm.add_parser("swap", help="swap terpakai, tekanan memori, dan proses pemegang memori terkompresi/swap terbesar (JSON, hanya membaca)")
    sy = top.add_parser("sys").add_subparsers(dest="act", required=True)
    for x in ("security", "docker", "dns", "hw", "ssd", "exposure", "volumes", "tasks"):
        sy.add_parser(x)
    sy.add_parser("procs", help="proses milik pengguna ini, CPU terbesar dulu (JSON)").add_argument("--all", action="store_true", help="semua proses, bukan hanya 40 teratas")
    sy.add_parser("disk", help="pemakaian per folder di disk internal (du); hasil disimpan").add_argument(
        "--cached", action="store_true", help="tampilkan hasil tersimpan (seketika); hitung hanya bila belum ada"
    )
    sy.add_parser("folder", help="isi satu folder: ukuran tiap bagian dan kapan terakhir dipakai (JSON, hanya membaca)").add_argument(
        "path", nargs="?", default="~", help="mis. ~/Library/Application Support"
    )
    from labcli.drives import drive_id

    dr = sy.add_parser("drive", help="disk eksternal yang tercolok: daftar, pasang, lepas, keluarkan (diskutil, tanpa sudo)").add_subparsers(dest="dact", required=True)
    dr.add_parser("list", help="semua disk eksternal fisik beserta volumenya, terpasang atau belum (JSON)")
    q = dr.add_parser("check", help="apakah volume aman dilepas: Docker, backup, file terbuka (JSON)")
    q.add_argument("id", type=drive_id, help="pengenal volume, mis. disk5s1")
    q.add_argument("--eject", action="store_true", help="cek semua volume di disk fisiknya (untuk keluarkan)")
    q = dr.add_parser("mount", help="pasang volume yang belum terpasang (diskutil mount)")
    q.add_argument("id", type=drive_id, help="pengenal volume, mis. disk5s1")
    q.add_argument("--dry-run", action="store_true", help="tampilkan perintah tanpa menjalankannya")
    for x, h in (("unmount", "lepas volume; disk tetap tercolok dan bisa dipasang lagi"), ("eject", "keluarkan disk fisik volume ini; hilang sampai dicolok ulang")):
        q = dr.add_parser(x, help=h)
        q.add_argument("id", type=drive_id, help="pengenal volume, mis. disk5s1")
        q.add_argument("--force", action="store_true", help="tetap lepas walau ada file terbuka (tidak berlaku untuk Docker/backup yang berjalan)")
        q.add_argument("--dry-run", action="store_true", help="cek dan tampilkan perintah tanpa menjalankannya")
    vo = sy.add_parser("vol", help="pemakaian per folder dan file besar di disk eksternal (hanya membaca)").add_subparsers(dest="vact", required=True)
    vo.add_parser("scan", help="telusuri satu disk eksternal yang terpasang (maks 180 detik) dan simpan hasilnya").add_argument("mount", help="titik pasang, mis. /Volumes/NamaDisk")
    vo.add_parser("last", help="semua hasil tersimpan (JSON)")
    sy.add_parser("net").add_argument("--dns-name", default="", help="nama lokal yang dites resolusinya (mis. panel.lab)")
    sy.add_parser("kill").add_argument("pid", type=int)
    sy.add_parser("stats").add_argument("name")
    dc = top.add_parser("dbcfg").add_subparsers(dest="act", required=True)
    dc.add_parser("get").add_argument("engine", choices=["mariadb", "mysql", "redis"])
    dc.add_parser("slow", help="sama dengan `db slow`").add_argument("engine", choices=["mariadb", "mysql"])
    q = dc.add_parser("set")
    q.add_argument("engine", choices=["mariadb", "mysql", "redis"])
    q.add_argument("pairs", nargs="+")
    b = top.add_parser("backup").add_subparsers(dest="act", required=True)
    b.add_parser("list")
    b.add_parser("run")
    b.add_parser("catchup", help="dipakai launchd saat login: jalankan satu backup terjadwal yang terlewat karena Mac mati")
    q = b.add_parser("config")
    q.add_argument("cact", choices=["get", "set"])
    q.add_argument("--time")
    q.add_argument("--keep", type=int, default=7)
    q.add_argument("--days", type=int, default=0)
    q.add_argument("--extra-days", dest="extra_days", type=int, default=0)
    q.add_argument("--enabled", default="yes", help="yes atau no: nyalakan/matikan backup otomatis")
    q.add_argument("--every-days", dest="every_days", type=int, default=1, help="interval backup otomatis, 1-30 hari")
    q = b.add_parser("dest")
    q.add_argument("dact", choices=["status", "set", "clear", "install-age"])
    q.add_argument("--dir", default=None, help="folder tujuan offsite di bawah /Volumes/<disk>")
    q.add_argument("--age-recipient", dest="age_recipient", default=None, help="kunci PUBLIK age (age1...) untuk arsip rahasia terenkripsi; kosong = matikan")
    q = b.add_parser("loc")
    q.add_argument("lact", choices=["list", "set", "move", "forget"])
    q.add_argument("--loc", default=None, help="set: 'internal' atau /Volumes/<disk>[/sub]")
    q.add_argument("--names", nargs="+", default=None, help="move: nama backup (cap waktu) yang dipindahkan ke lokasi aktif")
    q.add_argument("--from", dest="src", nargs="+", default=None, help="move: lokasi asalnya; satu untuk semua nama, atau satu per nama dengan urutan yang sama")
    q = b.add_parser("prune")
    q.add_argument("--keep", type=int)
    q.add_argument("--days", type=int)
    q.add_argument("--dry-run", action="store_true")
    q.add_argument("--auto", action="store_true")
    q.add_argument("--expect", nargs="*", default=None, help="hapus hanya bila rencananya persis nama-nama ini (dari --dry-run)")
    q.add_argument("--loc", default="", help="dengan --expect: lokasi yang dihitung saat --dry-run")
    q = b.add_parser("delete")
    q.add_argument("names", nargs="+")
    q.add_argument("--loc", nargs="+", default=None, help="lokasi salinannya; satu untuk semua nama, atau satu per nama dengan urutan yang sama")
    q = b.add_parser("folders", help="folder tambahan di folder rumah yang ikut setiap backup, mis. Documents/kerja")
    q.add_argument(
        "fact", choices=["list", "add", "remove", "browse", "paths", "measure"], metavar="AKSI", help="list, add, remove, atau browse (isi satu folder); paths dan measure dipakai backup.sh"
    )
    q.add_argument("path", nargs="?", default="", help="folder, relatif terhadap folder rumah")
    b.add_parser("docker-missing", help="dipakai backup.sh: aplikasi Docker yang databasenya belum ada di backup mana pun").add_argument("folder")
    q = b.add_parser("extras")
    q.add_argument("act2", choices=["info", "db", "restore"])
    q.add_argument("--days", type=int, default=0)
    q.add_argument("--dry-run", action="store_true")
    q = b.add_parser("ls")
    q.add_argument("name")
    q.add_argument("part")
    q.add_argument("prefix", nargs="?", default="")
    q = b.add_parser("extract")
    q.add_argument("name")
    q.add_argument("part")
    q.add_argument("path")


def reg_docker(top):
    d = top.add_parser("docker").add_subparsers(dest="cmd", required=True)
    d.add_parser("status")
    d.add_parser("overview")
    d.add_parser("stats")
    c = d.add_parser("container").add_subparsers(dest="act", required=True)
    for x in ("start", "stop", "restart", "remove"):
        c.add_parser(x).add_argument("target")
    q = c.add_parser("logs")
    q.add_argument("target")
    q.add_argument("-n", type=int, default=100)
    i = d.add_parser("image").add_subparsers(dest="act", required=True)
    i.add_parser("pull").add_argument("ref")
    i.add_parser("remove").add_argument("ref")
    i.add_parser("prune")
    m = d.add_parser("compose").add_subparsers(dest="act", required=True)
    m.add_parser("list")
    for x in ("up", "down", "ps"):
        m.add_parser(x).add_argument("project")
    q = m.add_parser("logs")
    q.add_argument("project")
    q.add_argument("-n", type=int, default=100)
    lo = d.add_parser("location", help="di disk mana data Docker disimpan (internal atau disk eksternal APFS) dan memindahkannya").add_subparsers(dest="lact", required=True)
    lo.add_parser("status", help="lokasi sekarang, ukuran, tujuan yang bisa dipilih, dan cadangan (JSON)")
    lo.add_parser("move", help="hentikan Docker, salin, cek per byte, alihkan, nyalakan lagi; lokasi lama disimpan sebagai cadangan").add_argument(
        "target", help="internal atau titik pasang disk eksternal, mis. /Volumes/NamaDisk"
    )
    lo.add_parser("forget-backup", help="hapus cadangan dari pemindahan terakhir (lokasi aktif tidak disentuh)")
    ap = d.add_parser("app", help="katalog aplikasi Docker: pasang, hapus, pilih versi").add_subparsers(dest="act", required=True)
    ap.add_parser("list")
    ap.add_parser("versions").add_argument("id")
    ap.add_parser("inspect", help="ringkasan yang ditinjau sebelum memasang: image, port, volume, nama variabel .env").add_argument("id")
    q = ap.add_parser("install")
    q.add_argument("id")
    q.add_argument("--ref", required=True, help="tag atau cabang dari daftar `versions`")
    q.add_argument("--accept-unverified", dest="accept_unverified", action="store_true", help="wajib untuk aplikasi dari sumber katalog yang belum diverifikasi")
    sc = ap.add_parser("source", help="sumber katalog tambahan dari repo Git (aplikasi tidak terverifikasi)").add_subparsers(dest="sact", required=True)
    sc.add_parser("list")
    q = sc.add_parser("add")
    q.add_argument("url", help="URL https repo Git berisi <id>.json + <id>.compose.yml")
    q.add_argument("--id", default=None, help="nama sumber (bawaan: nama repo)")
    sc.add_parser("sync").add_argument("id")
    sc.add_parser("remove").add_argument("id")
    q = ap.add_parser("remove")
    q.add_argument("id")
    q.add_argument("--delete-data", action="store_true", help="hapus juga volume, image, folder, dan .env (tidak bisa dibatalkan)")
    q.add_argument("--yes", action="store_true")


def reg_setup(top):
    lang = lambda p: p.add_argument("--lang", choices=["id", "en"], default="id", help="bahasa keluaran")
    s = top.add_parser("setup", help="lengkapi pemasangan dari nol: pemeriksaan, jadwal, database, tumpukan yang umum (aman diulang)").add_subparsers(dest="act", required=True)
    q = s.add_parser("check", help="periksa tiap bagian; keluar 1 bila panel tidak bisa dipakai")
    q.add_argument("--json", action="store_true")
    q.add_argument("--wait", type=int, default=0, help="tunggu panel naik, maksimal sekian detik")
    lang(q)
    for nm, hp in (
        ("agents", "pasang jadwal backup dan rotasi log"),
        ("upgrade", "terapkan perubahan rilis di luar biner panel (dipanggil make deploy; aman diulang)"),
        ("certs", "buat ulang sertifikat situs yang berkasnya hilang"),
        ("workers", "pasang lagi worker dan cron yang disimpan uninstall tingkat 2"),
        ("old-name", "worker dan cron yang masih memanggil lab, nama yang berhenti di 1.13.0 (hanya membaca)"),
    ):
        lang(s.add_parser(nm, help=hp))
    q = s.add_parser("plan", help="sebelum memasang satu bagian: besar unduhan, ruang, port, dan yang menghalangi (hanya membaca)")
    q.add_argument("target", choices=[*ENGINES, "redis", "mise"])
    q.add_argument("--json", action="store_true")
    lang(q)
    q = s.add_parser("db", help="pasang satu database di loopback dan buat kata sandi root; data yang ada tidak ditimpa")
    q.add_argument("engine", choices=ENGINES)
    lang(q)
    lang(s.add_parser("redis", help="pasang Redis dan jalankan di loopback"))
    lang(s.add_parser("mise", help="pasang mise, pengelola versi Node, Go, Python, dan pnpm"))
    q = s.add_parser("stack", help="PHP, database, Redis, Composer, Node/Python/Go; tanpa --yes hanya rencana")
    q.add_argument("--php", default="8.4,8.5", help="versi dipisah koma, atau none")
    q.add_argument("--db", choices=[*ENGINES, "none"], default="mariadb")
    q.add_argument("--no-redis", action="store_true")
    q.add_argument("--no-runtimes", action="store_true")
    q.add_argument("--yes", action="store_true")
    lang(q)
    r = top.add_parser("restore", help="pulihkan dari backup: pindah ke Mac baru, atau kembalikan satu situs dan databasenya di Mac ini").add_subparsers(dest="act", required=True)
    q = r.add_parser("manifest", help="cetak daftar isi mesin ini (JSON); ikut di setiap backup")
    q.add_argument("--skipped", default="", metavar="MESIN", help="mesin database yang tidak ikut backup ini, dipisah koma (diisi backup.sh)")
    q.add_argument("--purpose", choices=["update"], default="", help="tandai sebagai backup yang dibuat untuk pembaruan (diisi backup.sh)")
    r.add_parser("files", help="berkas konfigurasi untuk backup.sh: plain (biasa) atau secret (hanya terenkripsi)").add_argument("kind", choices=["plain", "secret"])
    q = r.add_parser("plan", help="bandingkan backup dengan Mac ini (hanya membaca)")
    q.add_argument("backup", nargs="?", help="nama backup atau foldernya; bawaan: yang terbaru")
    q.add_argument("--json", action="store_true")
    lang(q)
    q = r.add_parser("packages", help="pasang paket dari manifest; tanpa --yes hanya rencana")
    q.add_argument("backup", nargs="?")
    q.add_argument("--casks", action="store_true", help="ikutkan aplikasi Mac")
    q.add_argument("--yes", action="store_true")
    lang(q)
    q = r.add_parser("db", help="muat dump ke mesin database yang masih kosong; tanpa --yes hanya rencana")
    q.add_argument("engine", choices=ENGINES)
    q.add_argument("backup", nargs="?")
    q.add_argument("--yes", action="store_true")
    lang(q)
    r.add_parser("list", help="backup di semua disk yang terpasang (JSON, hanya membaca)")
    q = r.add_parser("drill", help="uji pulih: pulihkan satu backup ke tempat sementara, cocokkan isinya, lalu buang; yang sedang dipakai tidak disentuh")
    q.add_argument("backup", nargs="?", help="nama backup atau foldernya; bawaan: yang terbaru")
    q.add_argument("--auto", action="store_true", help="dipakai backup.sh: hanya bila sudah waktunya")
    q.add_argument("--every", type=int, help="atur jarak uji otomatis dalam hari, 0 = mati")
    q.add_argument("--json", action="store_true", help="hasil terakhir dan jaraknya")
    lang(q)
    for nm, hp in (
        ("check", "periksa keutuhan backup dan baca isinya: situs, database, worker, cron"),
        ("show", "isi backup yang sudah diperiksa, keadaannya di Mac ini, dan hasil pemulihan (JSON)"),
        ("apply", "pulihkan yang dipilih; yang sudah ada hanya diganti bila disebut di --replace; tanpa --yes hanya rencana; aman diulang"),
    ):
        q = r.add_parser(nm, help=hp)
        q.add_argument("backup", nargs="?", help="nama backup atau foldernya; bawaan: yang terbaru")
        q.add_argument("--loc", default="", help="lokasi backup dari `macpanel restore list`")
        if nm != "show":
            q.add_argument("--key-stdin", dest="key_stdin", action="store_true", help="baca kunci privat age dari stdin (jangan lewat argumen); tidak disimpan")
        if nm == "apply":
            q.add_argument("--sites", default="", help="situs dipisah koma, atau all")
            q.add_argument("--dbs", default="", help="database dipisah koma (mis. mariadb:toko), atau all")
            q.add_argument("--tasks", default="", help="worker dan cron dipisah koma (mis. com.lab.job.toko), atau all; dipulihkan dalam keadaan mati")
            q.add_argument("--pair", action="append", help="database=situs bila backup tidak menyebutkannya, mis. mariadb:toko=toko")
            q.add_argument("--replace", default="", help="yang sudah ada di Mac ini dan boleh diganti, dipisah koma (mis. toko,mariadb:toko); versi sekarang disimpan dulu")
            q.add_argument("--no-build", dest="no_build", action="store_true", help="jangan memasang paket dan build (keduanya menjalankan kode proyek)")
            q.add_argument("--yes", action="store_true")
        lang(q)
    for nm, hp in (("undo", "tukar kembali dengan versi yang disimpan `apply --replace`; bisa diulang"), ("forget", "hapus versi yang disimpan; dump database tetap di backup/db")):
        q = r.add_parser(nm, help=hp)
        q.add_argument("id", help="dari `macpanel restore list` (kept)")
        lang(q)


class ShowVersion(argparse.Action):
    """Read only when asked for: calling git on every command would slow all of them down."""

    def __init__(self, *a, **kw):
        super().__init__(*a, nargs=0, **kw)

    def __call__(self, parser, *_):
        from labcli.updatecheck import read_version

        print("MacPanel", read_version(Path(__file__).resolve().parents[2]))
        parser.exit()


def build_parser():
    ap = argparse.ArgumentParser(prog=PROG)
    ap.add_argument("--version", action=ShowVersion, help="nomor versi, lalu selesai")
    top = ap.add_subparsers(dest="mod", required=True)
    panelcmd.reg(top)
    reg_db(top)
    reg_worker(top)
    reg_isolate(top)
    reg_preview(top)
    reg_laravel(top)
    reg_repos(top)
    reg_audit(top)
    reg_support(top)
    reg_domain(top)
    reg_sys(top)
    reg_pkg(top)
    reg_dev(top)
    reg_docker(top)
    reg_setup(top)
    return ap


# ---------- dispatch ----------


def run_docker(a):
    if a.cmd == "location":
        from labcli.dockerloc import location

        return location(a)
    if a.cmd == "app":
        from labcli.dockerapps import cmd_app

        return cmd_app(a)
    if a.cmd == "status":
        print(json.dumps(status()))
        return
    if a.cmd == "overview":
        st = status()
        if st["running"]:
            print(json.dumps(dict(status=st, containers=containers(), images=images(), projects=projects())))
        else:
            print(json.dumps(dict(status=st, containers=[], images=[], projects=projects())))
        return
    if a.cmd == "stats":
        need_running()
        print(
            json.dumps(
                dict(
                    stats=[
                        dict(name=s.get("Name", ""), cpu=s.get("CPUPerc", ""), mem=s.get("MemUsage", ""), memp=s.get("MemPerc", ""))
                        for s in jlines(dk("stats", "--no-stream", "--format", "{{json .}}", check=True, timeout=30).stdout)
                    ]
                )
            )
        )
        return
    {"container": cmd_container, "image": cmd_image, "compose": cmd_compose}[a.cmd](a)


def update_panel(a):
    rc = panelcmd.update(a)
    if rc is None:  # wanted: the same path as `update apply panel` and the button in the panel
        rc = apply(build_parser().parse_args(["update", "apply", "panel"]))
    return rc


def only_for_the_panel(a):
    build_parser().error(both(f"--check dan --yes hanya untuk update tanpa '{a.act}'", f"--check and --yes are only for update without '{a.act}'"))


HANDLERS = {
    "status": show_status,
    "open": open_page,
    "restart": restart,
    "logs": show_logs,
    "version": show_version,
    "help": short_help,
    "db": lambda a: a.f(a),
    "worker": lambda a: run("worker", a),
    "job": lambda a: run("job", a),
    "laravel": lambda a: laravel_run(a) if a.act == "detect" else laravel_queue(a) if a.act == "queue" else laravel_setup(a),
    "repos": repos_cmd,
    "audit": audit_cmd,
    "support": support_cmd,
    "domain": domain_run,
    "site": site,
    "isolate": isolate,
    "preview": preview,
    "php": lambda a: php_default(a) if a.act in ("default", "which", "status", "shims") else php(a),
    "runtime": runtime,
    "nginx": nginx,
    "waf": lambda a: body_cmd(a) if a.act == "body" else lists_cmd(a) if a.act == "lists" else waf_cmd(a),
    "pages": pages_cmd,
    "apache": apache,
    "public": lambda a: {"https": public_https, "auth": public_auth, "emergency": emergency, "check": public_check, "attack": attack}.get(a.act, public)(a),
    "service": service,
    "app": app,
    "pkg": pkg_cmd,
    "update": lambda a: (
        only_for_the_panel
        if a.act and (a.only_check or a.sure)
        else {None: update_panel, "check": check, "pin": apply_pin, "plan": plan, "inventory": inventory, "auto": auto_cmd, "panel": selfupdate.show}.get(a.act, apply)
    )(a),
    "ext": ext_cmd,
    "ini": lambda a: ini_get(a.php) if a.act == "get" else ini_set(a),
    "composer": composer,
    "deploy": deploy_cmd,
    "backup": backup,
    "dbcfg": lambda a: cmd_slow(a) if a.act == "slow" else dbcfg(a),
    "sys": sysx,
    "redis": redis_cmd,
    "egress": egress_cmd,
    "firewall": firewall_cmd,
    "clean": clean_cmd,
    "tailscale": tailscale_cmd,
    "warp": warp_cmd,
    "tun": tun_cmd,
    "webrtc": webrtc_cmd,
    "doh": doh_cmd,
    "dns": dns_cmd,
    "proxy": proxy_cmd,
    "mem": mem_cmd,
    "uninstall": uninstall_cmd,
    "appinstall": app_install,
    "siteclone": site_clone,
    "docker": run_docker,
    "setup": setup_cmd,
    "restore": restore_cmd,
}


def main():
    if PROG == "lab" and not oldname.called_by_us():
        sys.exit(panelcmd.old_name_ended(sys.argv[1:]))
    link_command()
    a = build_parser().parse_args(sys.argv[1:] or ["status"])
    rc = HANDLERS[a.mod](a)
    # The exit code must reflect a failure: scripts and the panel read it. A handler that returns no number = success.
    if isinstance(rc, int) and not isinstance(rc, bool) and rc:
        sys.exit(rc)
