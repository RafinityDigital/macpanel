"""The short commands about MacPanel itself: status, open, restart, logs, version, help, and `update` without anything after it.

`status` reads the socket of the menu bar app (internal/menubar), so it needs no token and sees what the panel shows. Every text here is in both languages."""

import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys

from labcli import launchd, oldname, selfupdate, updatecheck
from labcli.core import ENV, HOME, LABBIN, OPS, UID, both, die, lang, sh, tld

SOCKET = HOME / ".config/macminiops/menubar.sock"
LABEL = "com.macminiops.panel"
AGENT = HOME / f"Library/LaunchAgents/{LABEL}.plist"
LOG = HOME / "Library/Logs/panel.log"
REPO = OPS / "panel"
HEALTH = selfupdate.HEALTH
ANSWER_MAX = 1 << 20
# The pages of the panel (page() in ui/src/App.tsx).
PAGES = (
    "ringkasan",
    "pantau",
    "analitik",
    "website",
    "aplikasi",
    "database",
    "runtime",
    "docker",
    "tugas",
    "sistem",
    "backup",
    "pembaruan",
    "aktivitas",
    "pengaturan",
    "keamanan",
    "waf",
    "pengguna",
    "profil",
    "dokumen",
)
STARTS_IN = 60  # seconds
JOBS_WAIT = 600


def reg(top):
    top.add_parser("status", help=both("panel hidup atau tidak, masalah yang ada, dan alamatnya", "whether the panel runs, the problems there are, and its address"))
    q = top.add_parser("open", help=both("buka panel di browser", "open the panel in the browser"))
    q.add_argument("page", nargs="?", default="ringkasan", help=both("halaman, misalnya backup atau website/toko", "a page, for example backup or website/toko"))
    top.add_parser("restart", help=both("jalankan ulang panel; situs dan database tidak tersentuh", "restart the panel; sites and databases are not touched"))
    q = top.add_parser("logs", help=both("baris terakhir log panel", "the last lines of the panel log"))
    q.add_argument("-f", "--follow", action="store_true", help=both("terus tampilkan baris baru; Ctrl+C untuk berhenti", "keep showing new lines; Ctrl+C stops"))
    q.add_argument("-n", "--lines", type=int, default=100, help=both("jumlah baris, bawaan 100", "number of lines, 100 by default"))
    top.add_parser("version", help=both("versi MacPanel yang terpasang", "the installed version of MacPanel"))
    top.add_parser("help", help=both("perintah yang sering dipakai", "the commands that are used most"))


def panel_url(page=""):
    return f"https://panel.{tld()}" + (f"/#/{page}" if page else "")


class _Socket(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("menubar", timeout=3)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(str(self.path))


def summary():
    """What the panel says on its socket, None when it does not answer there."""
    c = _Socket(SOCKET)
    try:
        c.request("GET", f"/v1/summary?lang={lang()}")
        r = c.getresponse()
        d = json.loads(r.read(ANSWER_MAX)) if r.status == 200 else None
        return d if isinstance(d, dict) and d.get("api") == 1 else None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        c.close()


def show_status(_a):
    s = summary()
    running = (s or {}).get("version") or updatecheck.fetch_version(HEALTH)
    rows = [(both("Alamat", "Address"), panel_url())]
    if not running:
        print("MacPanel", updatecheck.read_version(REPO))
        rows.insert(0, ("Panel", both("tidak menjawab. Jalankan: macpanel restart", "not responding. Run: macpanel restart")))
    else:
        print("MacPanel", running)
        alerts = (s or {}).get("alerts") or []
        known = bool(s and s.get("known"))
        rows[:0] = [
            ("Panel", both("berjalan", "running")),
            (both("Masalah", "Problems"), (str(len(alerts)) if alerts else both("tidak ada", "none")) if known else both("belum diketahui", "not known yet")),
            *(("", f"- {x['title']}" + (f" ({x['detail']})" if x.get("detail") else "")) for x in (alerts if known else [])),
        ]
    for k, v in rows:
        print(f"{k:9}: {v}" if k else f"  {v}")
    return 0 if running else 1


def open_page(a):
    page = a.page.strip().removeprefix("#").strip("/")
    if not re.fullmatch(r"[a-z]{1,30}(/[a-z0-9-]{1,60}){0,3}", page) or page.split("/")[0] not in PAGES:
        die(both(f"halaman '{a.page}' tidak ada. Pilihan: {', '.join(PAGES)}", f"there is no page '{a.page}'. Choose from: {', '.join(PAGES)}"), 2)
    url = panel_url(page)
    print(url)
    rc = sh(["/usr/bin/open", url]).returncode
    return rc


def restart(_a):
    if not AGENT.exists():
        die(both(f"panel belum terpasang; jalankan ./install.sh di {REPO}", f"the panel is not installed; run ./install.sh in {REPO}"))
    if updatecheck.fetch_version(HEALTH):  # a panel that is down has no jobs to cut off
        wait = {**ENV, "DEPLOY_WAIT": str(JOBS_WAIT)}
        say = both("menunggu pekerjaan panel selesai (paling lama 10 menit)", "waiting for the jobs of the panel to finish (10 minutes at most)")
        if subprocess.run(["/bin/bash", str(REPO / "scripts/wait-jobs.sh"), say], env=wait, stdin=subprocess.DEVNULL).returncode:
            die(both("pekerjaan di atas masih berjalan, jadi panel tidak dijalankan ulang. Coba lagi nanti", "the jobs above are still running, so the panel was not restarted. Try again later"))
    r = launchd.reload_job(lambda *a: sh(["/bin/launchctl", *a]), f"gui/{UID}", LABEL, AGENT)
    if r.returncode:
        why = (r.stderr or r.stdout).strip()[-200:]
        die(both(f"launchd tidak mau menjalankan panel ({why}). Login di layar Mac ini, lalu coba lagi", f"launchd did not start the panel ({why}). Log in at the screen of this Mac, then try again"))
    for _ in range(STARTS_IN):
        if v := updatecheck.fetch_version(HEALTH):
            print(both(f"OK: MacPanel {v} berjalan di {panel_url()}", f"OK: MacPanel {v} runs at {panel_url()}"))
            return 0
        launchd._pause(None, 1)
    die(both("panel sudah dijalankan tetapi belum menjawab. Lihat sebabnya: macpanel logs", "the panel was started but does not answer yet. See why: macpanel logs"))


def show_logs(a):
    if not LOG.exists():
        die(both(f"belum ada log di {LOG}", f"there is no log in {LOG} yet"))
    sys.stdout.flush()
    try:
        rc = subprocess.run(["/usr/bin/tail", "-n", str(max(1, a.lines)), *(["-f"] if a.follow else []), str(LOG)]).returncode
    except KeyboardInterrupt:
        rc = 0
    return rc


def show_version(_a):
    print("MacPanel", updatecheck.read_version(REPO))


def short_help(_a):
    rows = [
        ("macpanel", both("versi, keadaan panel, dan masalah yang ada", "version, state of the panel, and the problems there are")),
        ("macpanel open [" + both("halaman", "page") + "]", both("buka panel di browser", "open the panel in the browser")),
        ("macpanel update", both("perbarui MacPanel (--check hanya memeriksa, --yes tanpa bertanya)", "update MacPanel (--check only looks, --yes does not ask)")),
        ("macpanel restart", both("jalankan ulang panel", "restart the panel")),
        ("macpanel logs [-f]", both("log panel", "the panel log")),
        ("macpanel version", both("versi yang terpasang", "the installed version")),
        ("macpanel site list", both("situs; begitu juga db, backup, service, php, worker, dan lainnya", "the sites; and likewise db, backup, service, php, worker and more")),
        ("macpanel --help", both("semua perintah", "every command")),
    ]
    width = max(len(k) for k, _ in rows)
    for k, v in rows:
        print(f"  {k:{width}}  {v}")


def update(a):
    """The exit code, or None when the new version has to be installed."""
    n = selfupdate.news()
    if not n["ok"]:
        die(both("versi baru tidak bisa diperiksa: tidak ada internet, atau MacPanel dipasang tanpa git", "cannot look for a new version: no internet, or MacPanel was installed without git"))
    if not n["behind"]:
        print(both(f"MacPanel {n['version']} sudah versi terbaru", f"MacPanel {n['version']} is the newest version"))
        return 0
    print(both(f"Versi sekarang : {n['version']}\nVersi baru     : {n['latest']}", f"Installed : {n['version']}\nAvailable : {n['latest']}"))
    if a.only_check:
        return 0
    if not a.sure:
        if not sys.stdin.isatty():
            print(both("Tidak dipasang: tambahkan --yes untuk memasang tanpa bertanya", "Not installed: add --yes to install it without a question"), file=sys.stderr)
            return 1
        try:
            answer = input(both("Pasang sekarang? Situs tetap berjalan. [y/T] ", "Install it now? Your sites keep running. [y/N] ")).strip().lower()
        except (EOFError, KeyboardInterrupt):
            answer = ""
            print()
        if answer not in ("y", "ya", "yes"):
            print(both("Tidak ada yang diubah", "Nothing was changed"))
            return 1
    return None


def old_name_ended(args):
    """`lab` called by a person or by a task of theirs: nothing runs. Returns the exit code. Only a word that is a command of ours is repeated: this ends up in the
    log of a task, and what comes after it can be private."""
    name = "macpanel" if os.path.realpath(shutil.which("macpanel") or "") == os.path.realpath(LABBIN) else LABBIN  # another program can have that name
    use = f"{name} {args[0]} ..." if args and args[0] in oldname.COMMANDS.split("|") else name
    print(
        both(
            f"lab: nama ini berhenti di MacPanel 1.13.0, jadi tidak ada yang dijalankan. Pakai macpanel dengan perintah yang sama: {use}",
            f"lab: this name ended in MacPanel 1.13.0, so nothing was run. Use macpanel with the same commands: {use}",
        ),
        file=sys.stderr,
    )
    return 1
