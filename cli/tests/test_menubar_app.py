"""The menu bar app (menubar/): its rules, its menu in both languages, and how it talks to the panel. Everything runs without a window, an icon, launchctl or the
notifications of macOS. Needs swiftc from the Command Line Tools."""

import contextlib
import fcntl
import http.server
import json
import os
import plistlib
import re
import shutil
import socket
import socketserver
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BAR = ROOT / "menubar"
SAMPLE = (BAR / "Tests/summary.json").read_bytes()

pytestmark = [
    pytest.mark.macos,
    pytest.mark.skipif(subprocess.run(["/usr/bin/which", "swiftc"], capture_output=True).returncode != 0, reason="swiftc is missing (xcode-select --install)"),
]


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    """MacPanel.app and the test program, built once for all workers of pytest-xdist."""
    base = tmp_path_factory.getbasetemp()
    out = (base.parent if os.environ.get("PYTEST_XDIST_WORKER") else base) / "menubar"
    out.mkdir(exist_ok=True)
    with open(out / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not (out / "tests").exists():
            subprocess.run(["bash", str(ROOT / "scripts/build-menubar.sh"), str(out)], check=True, env={**os.environ, "MACPANEL_VERSION": "v1.10.0"})
            pure = [str(p) for p in sorted((BAR / "Sources").glob("*.swift")) if p.name not in ("main.swift", "App.swift")]
            target = ["-swift-version", "5", "-target", "arm64-apple-macosx13.0"]
            subprocess.run(["xcrun", "swiftc", *target, "-o", str(out / "tests"), *pure, str(BAR / "Tests/main.swift")], check=True)
    return out


def test_the_rules_of_the_app(built):
    r = subprocess.run([built / "tests", BAR / "Tests/summary.json"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_bundle_is_what_the_package_check_expects(built):
    app = built / "MacPanel.app"
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    assert info["CFBundleIdentifier"] == "com.macminiops.menubar"
    assert info["LSUIElement"] is True
    assert info["LSMinimumSystemVersion"] == "13.0"
    assert (info["MacPanelVersion"], info["CFBundleShortVersionString"]) == ("v1.10.0", "1.10.0")
    prog = app / "Contents/MacOS/MacPanel"
    assert subprocess.run(["/usr/bin/lipo", "-archs", prog], capture_output=True, text=True).stdout.split() == ["arm64"]
    assert subprocess.run(["/usr/bin/codesign", "--verify", "--strict", app]).returncode == 0
    assert "Signature=adhoc" in subprocess.run(["/usr/bin/codesign", "-dv", app], capture_output=True, text=True).stderr
    linked = subprocess.run(["/usr/bin/otool", "-L", prog], capture_output=True, text=True).stdout.splitlines()[1:]
    assert all(x.strip().startswith(("/System/Library/", "/usr/lib/")) for x in linked), linked
    icon = app / "Contents/Resources" / f"{info['CFBundleIconFile']}.icns"
    assert icon.read_bytes()[:4] == b"icns" and icon.stat().st_size > 5000, "without it a notification has the empty icon of macOS"
    allowed = re.search(r"^APP='(.+)'$", (ROOT / "scripts/fetch-package.sh").read_text(), re.M)[1]
    names = [str(p.relative_to(built)) + "/" * p.is_dir() for p in [app, *app.rglob("*")]]
    assert [n for n in names if not re.fullmatch(allowed, n)] == [], "fetch-package.sh refuses the whole package because of these"


def dump(built, lang, tmp_path):
    f = tmp_path / f"{lang}.json"
    r = subprocess.run([built / "MacPanel.app/Contents/MacOS/MacPanel", "--dump-menu", f, "--lang", lang], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(f.read_text())["menus"]


def lines(menu):
    return [r["text"] + (f" = {r['value']}" if "value" in r else "") if r["kind"] != "line" else "-" for r in menu["rows"]]


def test_the_three_menus_of_the_design(built, tmp_path):
    id_, en = dump(built, "id", tmp_path), dump(built, "en", tmp_path)
    always = ["-", "Pemberitahuan di Mac ini", "Buka saat login", "Bahasa", "-", "Keluar"]
    assert lines(id_["normal"]) == [
        *["Semua berjalan normal", "-", "Buka MacPanel", "Website", "Pembaruan = 1.10.1 tersedia", "-"],
        *["Memori = 62%", "Disk internal = 41%", "Backup terakhir = hari ini 02.30", *always],
    ]
    assert lines(id_["attention"]) == [
        *["2 hal perlu diperhatikan", "-", "MariaDB tidak berjalan", "Backup terjadwal terlambat", "-"],
        *["Buka MacPanel", "Website", "Pembaruan", "-", "Memori = 62%", "Disk internal = 41%", *always],
    ]
    assert lines(id_["down"]) == ["MacPanel tidak menjawab", "-", "Jalankan ulang MacPanel", "Lihat log panel", "Panduan pemecahan masalah", *always]
    assert [id_[k]["badge"] for k in ("normal", "attention", "down")] == ["", "2", "!"]
    assert id_["normal"]["rows"][0]["detail"] == "Dicek 1 menit lalu"
    assert id_["down"]["rows"][0]["detail"] == "Sejak 16.14. Situs Anda mungkin tetap berjalan."
    assert lines(en["normal"])[:5] == ["Everything is running normally", "-", "Open MacPanel", "Websites", "Updates = 1.10.1 available"]
    assert en["down"]["label"] == "MacPanel: MacPanel is not responding"
    assert set(id_) == set(en)


def words(rows):
    for r in rows:
        yield from (r[k] for k in ("text", "detail", "value") if k in r)
        yield from words(r.get("rows", []))


def test_no_language_is_left_in_the_other_one(built, tmp_path):
    id_, en = dump(built, "id", tmp_path), dump(built, "en", tmp_path)
    same = {w for k in id_ for w in words(id_[k]["rows"])} & {w for k in en for w in words(en[k]["rows"])}
    names = {"", "toko", "api", "blog", "kasir", "docker", "arsip", "baru", "x", "y", "x.example.com/", "62%", "41%", "Indonesia", "English"}
    assert {w for w in same if not w.startswith("site-")} <= names


def test_wrong_arguments_open_nothing(built, tmp_path):
    for args in (["--dump-menu"], ["--dump-menu", tmp_path / "x", "--lang", "fr"], ["--help"]):
        r = subprocess.run([built / "MacPanel.app/Contents/MacOS/MacPanel", *args], capture_output=True, text=True, timeout=30)
        assert (r.returncode, r.stderr[:6]) == (2, "usage:")


@contextlib.contextmanager
def unix_panel(home, answer):
    """A panel on the socket of this home folder: `answer` gets the connection."""
    f = Path(home, ".config/macminiops/menubar.sock")
    f.parent.mkdir(parents=True, exist_ok=True)

    class H(socketserver.BaseRequestHandler):
        def handle(self):
            self.request.recv(4096)
            with contextlib.suppress(OSError):
                answer(self.request)

    with socketserver.ThreadingUnixStreamServer(str(f), H) as s:
        s.daemon_threads = True
        threading.Thread(target=s.serve_forever, daemon=True).start()
        try:
            yield
        finally:
            s.shutdown()
            f.unlink()


@contextlib.contextmanager
def healthz(version):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"status": "ok", **({"version": version} if self.headers["Host"].startswith("127.0.0.1:") else {})}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), H) as s:
        threading.Thread(target=s.serve_forever, daemon=True).start()
        try:
            yield s.server_address[1]
        finally:
            s.shutdown()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def home():
    d = tempfile.mkdtemp(prefix="mb", dir="/tmp")  # the path of a Unix socket is 104 characters at most
    yield d
    shutil.rmtree(d)


def look(built, home, port):
    r = subprocess.run([built / "tests", "--look", home, str(port)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    said, time = r.stdout.splitlines()
    assert time == "in time", said
    return said


def http_answer(body, status="200 OK"):
    return lambda c: c.sendall(f"HTTP/1.0 {status}\r\nContent-Type: application/json\r\n\r\n".encode() + body)


def test_what_the_app_makes_of_each_panel(built, home):
    dead = free_port()
    assert look(built, home, dead) == "silent"
    with healthz("v1.9.1") as port:
        assert look(built, home, port) == "old"
    with healthz("v1.10.0") as port:  # it runs, but its socket could not be opened
        assert look(built, home, port) == "unreadable"
    with unix_panel(home, http_answer(SAMPLE)):
        assert look(built, home, dead) == "summary v1.10.0 1"
    with unix_panel(home, http_answer(b'{"api":1}')):
        assert look(built, home, dead) == "unreadable"
    with unix_panel(home, http_answer(b"no", "500 Internal Server Error")):
        assert look(built, home, dead) == "unreadable"
    with unix_panel(home, lambda c: threading.Event().wait(8)):  # hangs
        assert look(built, home, dead) == "silent"
    with unix_panel(home, lambda c: [c.sendall(b"x" * 65536) for _ in range(40)]):  # never ends
        assert look(built, home, dead) == "silent"
