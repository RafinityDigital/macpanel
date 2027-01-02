"""Test copies of the other kinds of projects: static, WordPress, SQLite, Go, Python and Next.js, with the runtimes that are on this Mac (previewkit.py)."""

import json
import plistlib
import socket
import sqlite3
import subprocess
import tempfile
from pathlib import Path

import pytest
from previewkit import FPM, PHP, Kit

MISE = Path("/opt/homebrew/bin/mise")
pytestmark = [pytest.mark.macos, pytest.mark.skipif(not FPM.exists() or not MISE.exists(), reason="needs PHP 8.4 and mise")]


def installed(tool):
    """The folder of the newest version on this Mac, or None."""
    if not MISE.exists():
        return None
    r = subprocess.run([MISE, "where", tool], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


@pytest.fixture
def kit():
    k = Kit(tempfile.mkdtemp(prefix="m"))
    yield k
    k.close()


def create(k, branch="b", *more, data="empty"):
    k.ok("preview", "create", "toko", "--branch", branch, "--data", data, *more)
    return next(n for n, c in k.record()["copies"].items() if c["branch"] == branch)


def gone(k, name, before):
    k.ok("preview", "remove", name)
    assert k.traces(name) == [] and k.tree(k.www / "toko", k.sites) == before


def test_a_static_site_has_no_process(kit):
    work = kit.parent({"index.html": "satu"}, php=False)
    kit.branch(work, "b", {"index.html": "dua"})
    before = kit.tree(kit.www / "toko", kit.sites)
    name = create(kit)
    assert "PERINGATAN" not in kit.out, "nginx needs a moment before it knows a new address"
    assert kit.page(name) == (200, "dua") and kit.copy(name)["kind"] == "static" and "fastcgi_pass" not in (kit.sites / f"{name}.conf").read_text()
    assert not [x for x in kit.calls() if x.startswith("launchctl bootstrap")]
    assert "situs statis" in kit.bad("preview", "net", name, "--for", "1h")
    kit.push(work, {"index.html": "tiga"})
    kit.ok("preview", "update", name)
    assert kit.page(name) == (200, "tiga")
    gone(kit, name, before)


def test_sqlite_in_the_project_belongs_to_the_site(kit):
    """So an operator of the site may copy it, and one outside the project is refused for everybody."""
    env = "DB_CONNECTION=sqlite\n"
    work = kit.parent({"index.html": "satu", ".gitignore": "database\n.env\n"}, php=False, untracked={".env": env, "database/x": ""})
    with sqlite3.connect(kit.www / "toko/database/database.sqlite") as c:
        c.execute("CREATE TABLE t(n)")
    kit.branch(work, "b", {"index.html": "dua"})
    name = create(kit, "b", "--only-db", "", data="copy")
    kit.ok("preview", "refill", name, "--only-db", "")
    with sqlite3.connect(kit.www / name / "database/database.sqlite") as c:
        assert c.execute("SELECT name FROM sqlite_master").fetchall() == [("t",)]
    kit.ok("preview", "remove", name)
    (kit.tmp / "lain.sqlite").write_bytes((kit.www / "toko/database/database.sqlite").read_bytes())
    (kit.www / "toko/database/tautan.sqlite").symlink_to(kit.tmp / "lain.sqlite")
    for path in (str(kit.tmp / "lain.sqlite"), "../../../lain.sqlite", "database/tautan.sqlite"):
        (kit.www / "toko/.env").write_text(f"{env}DB_DATABASE={path}\n")
        assert "di luar folder proyeknya" in kit.bad("preview", "create", "toko", "--branch", "b", "--data", "copy", "--only-db", "")
    assert kit.record()["copies"] == {}


def test_sqlite_is_copied_and_stays_its_own(kit):
    read = "<?php $p = new PDO('sqlite:' . __DIR__ . '/database/database.sqlite'); $p->exec(\"INSERT INTO t VALUES ('salinan')\"); echo json_encode($p->query('SELECT n FROM t')->fetchAll(PDO::FETCH_COLUMN));"
    work = kit.parent({"index.php": read, ".gitignore": "database\n.env\n"}, untracked={".env": "DB_CONNECTION=sqlite\n", "database/x": ""})
    db = kit.www / "toko/database/database.sqlite"
    with sqlite3.connect(db) as s:
        s.execute("CREATE TABLE t(n)")
        s.execute("INSERT INTO t VALUES ('induk')")
    s.close()
    kit.branch(work, "b", {"a": "1"})
    before = kit.tree(kit.www / "toko", kit.sites)
    name = create(kit, data="copy")
    assert json.loads(kit.page(name)[1])[:2] == ["induk", "salinan"]
    kit.ok("preview", "refill", name)
    kit.cut("previewbox.start", "error")
    kit.bad("preview", "refill", name)
    assert json.loads(kit.page(name)[1])[0] == "induk"
    gone(kit, name, before)


WP = "<?php\ndefine( 'DB_NAME', '' );\ndefine( 'DB_USER', '' );\ndefine( 'DB_PASSWORD', '' );\ndefine( 'DB_HOST', 'localhost' );\n"
SERVER = """import json, os, socket, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
def net(a):
    s = socket.socket(); s.settimeout(3)
    try: s.connect(a); return 'TERSAMBUNG'
    except OSError as e: return e.errno
def read(p):
    try: open(p).read(); return 'baca'
    except OSError as e: return e.errno
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers()
        self.wfile.write(json.dumps({'versi': 'V1', 'net': net(('192.0.2.1', 443)), 'induk': read(os.path.join(os.path.dirname(os.getcwd()), 'toko', 'server.py')), 'kunci': os.environ.get('STRIPE_SECRET', ''), 'port': os.environ['PORT'], 'prefix': sys.prefix}).encode())
    def log_message(self, *a): pass
HTTPServer((os.environ.get('HOST', ''), int(os.environ['PORT'])), H).serve_forever()
"""


def free():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def app(k, kind, files, argv, runtime, **more):
    """A parent of these kinds as `macpanel new` leaves it: .macpanel.json, a worker, and a site that points at its port. Its own process is not started."""
    port = free()
    argv = [x.replace("PORT", str(port)) for x in argv(k.www / "toko")]
    meta = json.dumps({"kind": kind, "port": port, "runtime": runtime, "run": " ".join(argv)})
    work = k.parent(files, port=port, untracked={".macpanel.json": meta, ".env": "STRIPE_SECRET=sk_live_1\n"}, **more)
    f = k.home / "Library/LaunchAgents/com.lab.worker.toko.plist"
    f.parent.mkdir(parents=True, exist_ok=True)
    env = {"PORT": str(port), "HOST": "127.0.0.1", "STRIPE_SECRET": "sk_live_1", "PATH": "/usr/bin:/bin"}
    f.write_bytes(plistlib.dumps({"Label": "com.lab.worker.toko", "ProgramArguments": argv, "WorkingDirectory": str(k.www / "toko"), "EnvironmentVariables": env}))
    return work, port


@pytest.mark.skipif(not installed("python@3.14"), reason="needs Python 3.14 from mise")
def test_a_python_app(kit):
    kit.tools()
    work, port = app(kit, "python", {"server.py": SERVER, "requirements.txt": "", ".gitignore": ".venv\n.env\n.macpanel.json\n"}, lambda d: [f"{d}/.venv/bin/python", "server.py"], "3.14")
    subprocess.run([f"{installed('python@3.14')}/bin/python3", "-m", "venv", kit.www / "toko/.venv"], check=True)
    kit.branch(work, "b", {"server.py": SERVER.replace("V1", "V2")})
    before = kit.tree(kit.www / "toko", kit.sites)
    name = create(kit)
    c, seen = kit.copy(name), json.loads(kit.page(name)[1])
    assert c["kind"] == "python" and c["port"] != port and seen["port"] == str(c["port"]) and f"127.0.0.1:{c['port']}" in (kit.sites / f"{name}.conf").read_text()
    assert (seen["versi"], seen["net"], seen["induk"], seen["kunci"]) == ("V2", 1, 1, "")
    assert seen["prefix"] == str(kit.www / name / ".venv"), "packages are installed into its own environment, not into that of the parent"
    assert "STRIPE_SECRET" in c["blank"]
    kit.push(work, {"server.py": SERVER.replace("os.environ.get('HOST', '')", "''")})
    assert "mendengar di semua jaringan" in kit.bad("preview", "update", name)
    assert json.loads(kit.page(name)[1])["versi"] == "V2" and kit.copy(name)["state"] == "failed"
    gone(kit, name, before)


GO = """package main

import (
	"fmt"
	"net"
	"net/http"
	"os"
	"time"
)

func main() {
	http.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		_, err := net.DialTimeout("tcp", "192.0.2.1:443", 3*time.Second)
		fmt.Fprintf(w, "V1 %v", err)
	})
	if err := http.ListenAndServe("127.0.0.1:"+os.Getenv("PORT"), nil); err != nil {
		panic(err)
	}
}
"""


@pytest.mark.skipif(not installed("go"), reason="needs Go from mise")
def test_a_go_app_is_built_from_its_branch(kit):
    kit.tools()
    version = Path(installed("go")).name
    work, _ = app(kit, "go", {"main.go": GO, "go.mod": "module toko\n\ngo 1.21\n", ".gitignore": "bin\n.env\n.macpanel.json\n"}, lambda d: [f"{d}/bin/app"], version)
    kit.branch(work, "b", {"main.go": GO.replace("V1", "V2")})
    before = kit.tree(kit.www / "toko", kit.sites)
    name = create(kit)
    code, body = kit.page(name)
    assert code == 200 and body.startswith("V2 ") and "operation not permitted" in body
    assert kit.copy(name)["port"]
    gone(kit, name, before)


NODE = """const http = require('http'), net = require('net'), os = require('os');
const at = process.argv.indexOf('-p'), port = +process.argv[at + 1], host = process.argv[process.argv.indexOf('-H') + 1];
http.createServer((q, r) => {
  const s = net.connect(443, '192.0.2.1');
  s.on('error', e => r.end(JSON.stringify({ versi: 'V1', net: e.code, user: os.userInfo().username, kunci: process.env.STRIPE_SECRET || '', built: require('fs').existsSync('dist/x') })));
  s.on('connect', () => r.end('TERSAMBUNG'));
}).listen(port, host);
"""
BUILD = """const fs = require('fs');
fs.mkdirSync('dist', { recursive: true }); fs.writeFileSync('dist/x', 'x');
const p = require('path').resolve('..', 'toko');
for (const [n, f] of [['tulis', () => fs.writeFileSync(p + '/rusak.txt', 'x')], ['baca', () => fs.readFileSync(p + '/.env')]]) { try { f(); console.log('BUILD ' + n + ' BISA'); } catch (e) { console.log('BUILD ' + n + ' ' + e.code); } }
"""


@pytest.mark.skipif(not installed("node@24") or not installed("pnpm"), reason="needs Node 24 and pnpm from mise")
def test_a_next_app_is_built_and_its_build_cannot_touch_the_parent(kit):
    kit.tools()
    pkg = json.dumps({"name": "toko", "version": "1.0.0", "scripts": {"build": "node build.js", "start": "node server.js"}})
    lock = "lockfileVersion: '9.0'\n\nsettings:\n  autoInstallPeers: true\n  excludeLinksFromLockfile: false\n\nimporters:\n\n  .: {}\n"
    files = {"package.json": pkg, "pnpm-lock.yaml": lock, "server.js": NODE, "build.js": BUILD, ".gitignore": "node_modules\ndist\n.env\n.macpanel.json\n"}
    work, _ = app(kit, "nextjs", files, lambda d: [str(MISE), "exec", "node@24", "--", "pnpm", "start", "-p", "PORT", "-H", "127.0.0.1"], "24")
    kit.branch(work, "b", {"server.js": NODE.replace("V1", "V2")})
    before = kit.tree(kit.www / "toko", kit.sites)
    name = create(kit)
    assert "BUILD tulis EPERM" in kit.out and "BUILD baca EPERM" in kit.out, kit.out
    seen = json.loads(kit.page(name)[1])
    assert (seen["versi"], seen["net"], seen["kunci"], seen["built"]) == ("V2", "EPERM", "", True)
    gone(kit, name, before)


def test_php_is_the_version_of_the_parent(kit):
    work = kit.parent({"index.php": "<?php echo PHP_VERSION;"})
    kit.branch(work, "b", {"a": "1"})
    assert kit.page(create(kit))[1].startswith(PHP)
