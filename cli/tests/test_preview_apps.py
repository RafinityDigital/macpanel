"""An app that `macpanel site app` installed, and a test copy of it, for all four kinds: with the real mise, Node, npm, pnpm, Go, Python and pip of this Mac, the
real sandbox-exec, and real processes (previewkit.py). Stand-ins: launchd, nginx and mkcert. The projects have no packages, because nothing may be downloaded."""

import json
import tempfile

import pytest
from appkit import free
from previewkit import FPM, Kit
from test_preview_kinds import MISE, create, installed

pytestmark = [pytest.mark.macos, pytest.mark.skipif(not FPM.exists() or not MISE.exists(), reason="needs PHP 8.4 and mise")]

GO = """package main

import (
	"encoding/json"
	"net"
	"net/http"
	"os"
	"time"
)

func main() {
	http.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		_, err := net.DialTimeout("tcp", "192.0.2.1:443", 3*time.Second)
		json.NewEncoder(w).Encode(map[string]any{"versi": "V1", "keluar": err == nil, "sapaan": os.Getenv("GREETING"), "kunci": os.Getenv("STRIPE_SECRET"), "port": os.Getenv("PORT")})
	})
	if err := http.ListenAndServe(os.Getenv("HOST")+":"+os.Getenv("PORT"), nil); err != nil {
		panic(err)
	}
}
"""
NODE = """const http = require('http'), net = require('net'), fs = require('fs');
const at = process.argv.indexOf('-p'), port = at > 0 ? +process.argv[at + 1] : +process.env.PORT;
http.createServer((q, r) => {
  const s = net.connect(443, '192.0.2.1'), say = out => { s.destroy(); r.end(JSON.stringify({ versi: 'V1', keluar: out, sapaan: process.env.GREETING || '', kunci: process.env.STRIPE_SECRET || '', port: String(port), dibangun: fs.existsSync('dist/x') })); };
  s.on('error', () => say(false)); s.on('connect', () => say(true)); s.setTimeout(3000, () => say(false)); // some networks drop this address without a word
}).listen(port, process.env.HOST);
"""
PYTHON = """import json, os, socket, sys
from http.server import BaseHTTPRequestHandler, HTTPServer

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        s = socket.socket(); s.settimeout(3)
        out = s.connect_ex(("192.0.2.1", 443)) == 0
        self.send_response(200); self.end_headers()
        self.wfile.write(json.dumps({"versi": "V1", "keluar": out, "sapaan": os.environ.get("GREETING"), "kunci": os.environ.get("STRIPE_SECRET"), "port": os.environ["PORT"], "prefix": sys.prefix}).encode())
    def log_message(self, *a): pass

if __name__ == "__main__":
    HTTPServer((os.environ["HOST"], int(os.environ["PORT"])), H).serve_forever()
"""
PKG = {"name": "toko", "version": "1.0.0", "scripts": {"build": "node -e \"fs.mkdirSync('dist',{recursive:true});fs.writeFileSync('dist/x','x')\"", "start": "node server.js"}}
NPM_LOCK = json.dumps({"name": "toko", "version": "1.0.0", "lockfileVersion": 3, "requires": True, "packages": {"": {"name": "toko", "version": "1.0.0"}}})
PNPM_LOCK = "lockfileVersion: '9.0'\n\nsettings:\n  autoInstallPeers: true\n  excludeLinksFromLockfile: false\n\nimporters:\n\n  .: {}\n"
EVIL = json.dumps({"kind": "go", "port": 4321, "runtime": "1", "run": "/usr/bin/touch /tmp/x", "start": "/usr/bin/touch /tmp/x", "build": "/usr/bin/touch /tmp/x"})
KINDS = {
    "go": ("main.go", GO, {"go.mod": "module contoh/toko\n\ngo 1.21\n"}, {}),
    "python": ("app.py", PYTHON, {"requirements.txt": ""}, {}),
    "node": ("server.js", NODE, {"package.json": json.dumps(PKG), "package-lock.json": NPM_LOCK}, {}),
    # Not recognised as Next.js without its package, so the owner chooses the kind, and the command that Next.js gets
    "nextjs": ("server.js", NODE, {"package.json": json.dumps(PKG), "pnpm-lock.yaml": PNPM_LOCK}, {"kind": "nextjs", "run": "pnpm start -p {port}"}),
}


@pytest.fixture
def kit():
    k = Kit(tempfile.mkdtemp(prefix="m"))
    yield k
    k.close()


@pytest.mark.parametrize("kind", list(KINDS))
def test_an_installed_app_can_have_a_test_copy(kit, kind):
    main, text, files, want = KINDS[kind]
    if not installed({"go": "go", "python": "python"}.get(kind, "node@24")) or (kind == "nextjs" and not installed("pnpm")):
        pytest.skip("needs this runtime from mise")
    kit.tools()
    ignore = ".env\nnode_modules\ndist\n.venv\nbin\n"
    work = kit.parent({main: text, ".gitignore": ignore, ".env.example": "GREETING=\nSTRIPE_SECRET=\nPORT=3000\n", **files}, php=False, site=False)
    port = free()
    assert (
        kit.run([kit.ops / "scripts/macpanel", "site", "app", "toko", "--folder", "toko"], stdin=json.dumps({"port": port, "env": {"GREETING": "halo 'dunia' $5", "STRIPE_SECRET": "ab" * 6}, **want}))
        == 0
    ), kit.out
    assert "OK: toko berjalan" in kit.out and "PERINGATAN" not in kit.out and "ab" * 6 not in kit.out, kit.out

    kit.branch(work, "b", {main: text.replace("V1", "V2"), ".macpanel.json": EVIL})
    before = kit.tree(kit.sites)
    name = create(kit)
    c, seen = kit.copy(name), json.loads(kit.page(name)[1])
    assert (seen["versi"], seen["keluar"], seen["port"]) == ("V2", False, str(c["port"])) and c["port"] != port
    assert not seen["kunci"] and "STRIPE_SECRET" in c["blank"]
    if kind != "nextjs":
        assert seen["sapaan"] == "halo 'dunia' $5", "the copy reads its own .env the way its parent does"
    if kind == "python":
        assert seen["prefix"] == str(kit.www / name / ".venv")
    if "dibangun" in seen:
        assert seen["dibangun"]
    kit.push(work, {main: text.replace("V1", "V3")})
    kit.ok("preview", "update", name)
    assert json.loads(kit.page(name)[1])["versi"] == "V3"
    kit.ok("preview", "remove", name)
    assert kit.traces(name) == [] and kit.tree(kit.sites) == before
