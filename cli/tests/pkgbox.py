"""A release page on 127.0.0.1, and packages of MacPanel to put on it: good ones and damaged ones. Used by the tests of fetch-package.sh, get.sh, install.sh and
the update from the panel. The packages hold a script instead of the real panel; .github/workflows/install.yml proves the real one."""

import contextlib
import hashlib
import http.server
import io
import plistlib
import subprocess
import tarfile
import tempfile
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PANEL = """#!/bin/bash
case "$1 ${2:-}" in
  "version "|"start ") echo "MacPanel %s (commit %s, built 2026-12-29 12:00)";;
  "init-key ") touch "$STUB/key"; echo "OK";;
  "user list") echo "ci admin";;
esac
"""


class Page:
    """files: path -> bytes, or a function that gets the request. folder: served as it is, for git."""

    def __init__(self, folder=None):
        self.files, self.asked, page = {}, [], self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?")[0]
                page.asked.append(path)
                body = page.files.get(path)
                if body is None and folder and (Path(folder) / path[1:]).is_file():
                    body = (Path(folder) / path[1:]).read_bytes()
                if callable(body):
                    with contextlib.suppress(OSError):
                        body(self)
                    return
                self.send_response(404 if body is None else 200)
                self.send_header("Content-Length", str(len(body or b"")))
                self.end_headers()
                self.wfile.write(body or b"")

            def log_message(self, *_):
                pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_port
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()

    def put(self, version, data, sums=None):
        name = f"macpanel-{version}-darwin-arm64.tar.gz"
        self.files[f"/{version}/{name}"] = data
        self.files[f"/{version}/SHA256SUMS"] = (f"{hashlib.sha256(data).hexdigest()}  {name}\n" if sums is None else sums).encode()


def cut(data, at):
    """The server dies halfway: it promised more than it sends."""

    def send(h):
        h.send_response(200)
        h.send_header("Content-Length", str(len(data)))
        h.end_headers()
        h.wfile.write(data[:at])
        h.wfile.flush()
        h.connection.close()

    return send


def endless(h):
    """No length, and far more than a package may have. Not really endless: without the limit under test it would fill the disk."""
    h.send_response(200)
    h.end_headers()
    for _ in range(200):
        h.wfile.write(b"\0" * (1 << 20))


def entry(name, data=b"x", mode=0o644, kind=tarfile.REGTYPE, link=""):
    t = tarfile.TarInfo(name)
    t.size, t.mode, t.type, t.linkname = len(data) if kind == tarfile.REGTYPE else 0, mode, kind, link
    return t, data


def menubar(version, ident="com.macminiops.menubar", arch="arm64", spoil=False):
    """The entries of a menu bar app, really signed. Only on a Mac."""
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp) / "MacPanel.app"
        (app / "Contents/MacOS").mkdir(parents=True)
        (app / "Contents/Resources").mkdir()
        (app / "Contents/Resources/AppIcon.icns").write_bytes(b"icns")
        prog = app / "Contents/MacOS/MacPanel"
        subprocess.run(["/usr/bin/xcrun", "clang", "-target", f"{arch}-apple-macosx13.0", "-x", "c", "-", "-o", str(prog)], input=b"int main(void) { return 0; }", check=True)
        (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": ident, "CFBundleExecutable": "MacPanel", "MacPanelVersion": version}))
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(app)], check=True, capture_output=True)
        if spoil:
            (app / "Contents/Info.plist").open("ab").write(b"\n")
        out = []
        for p in [app, *sorted(app.rglob("*"))]:
            name = str(p.relative_to(tmp))
            out.append(entry(name + "/", mode=0o755, kind=tarfile.DIRTYPE) if p.is_dir() else entry(name, p.read_bytes(), 0o755 if p == prog else 0o644))
        return out


def package(version, commit, *extra, panel=None, commit_file=None, without=(), ui="ui/dist"):
    """A package as scripts/package.sh makes it. extra: more entries, see entry()."""
    prog = (panel or PANEL % (version, commit[:7])).encode()
    parts = [
        entry("COMMIT", f"{commit_file or commit}\n".encode()),
        entry("LICENSE"),
        entry("THIRD-PARTY.txt"),
        entry("panel", prog, 0o755),
        entry("fwhelper", prog, 0o755),
        entry("ui/", mode=0o755, kind=tarfile.DIRTYPE),
        entry("ui/dist/", mode=0o755, kind=tarfile.DIRTYPE),
        entry("ui/dist/index.html", f"ui {version}\n".encode()),
        entry("ui/dist/assets/index-B70tvk_2.css"),
        *extra,
    ]
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz", format=tarfile.USTAR_FORMAT) as t:
        for info, data in parts:
            if info.name not in without:
                t.addfile(info, io.BytesIO(data) if info.isreg() else None)
    return out.getvalue()
