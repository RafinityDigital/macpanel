"""Small projects for the tests of `macpanel site app`, one of every kind, each with a server that really runs. What they serve is what they got: the values of
their environment, so a test can ask an app whether it knows its .env.
"""

import http.client
import json
import plistlib
import socket
import sys

PY = sys.executable
# The status is read again on every request, so that a test can let a running app fail.
SERVE = """import http.server, json, os, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
print("mulai", os.environ.get("GREETING", ""), flush=True)


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        code = HERE / "code"
        body = json.dumps(dict(os.environ)).encode()
        self.send_response(int(code.read_text()) if code.exists() else 200)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


port = int(sys.argv[sys.argv.index("-p") + 1]) if "-p" in sys.argv else int(os.environ["PORT"])
http.server.ThreadingHTTPServer((os.environ.get("HOST", ""), port), H).serve_forever()
"""
EXAMPLE = "GREETING=halo\nSESSION_SECRET=\nPORT=3000\n"
NODE = json.dumps({"dependencies": {"express": "4"}, "scripts": {"start": f"{PY} serve.py", "build": "echo dibangun"}})
NEXT = json.dumps({"dependencies": {"next": "15", "react": "19"}, "scripts": {"start": f"{PY} serve.py", "build": "echo dibangun"}})
KINDS = {
    "go": {"go.mod": "module contoh/api\n\ngo 1.22\n", "main.go": "package main\n\nfunc main() { serve() }\n", "serve.py": SERVE},
    "python": {"requirements.txt": "flask==3.0\n", "app.py": SERVE + "# __main__\n"},
    "node": {"package.json": NODE, "package-lock.json": "{}", "serve.py": SERVE},
    "nextjs": {"package.json": NEXT, "pnpm-lock.yaml": "", "serve.py": SERVE},
}


def make(box, name, kind, env=EXAMPLE, **files):
    """A project of this kind in wwwroot. files: more of them, or other contents."""
    d = box.www / name
    for f, text in (KINDS[kind] | ({".env.example": env} if env else {}) | files).items():
        (d / f).parent.mkdir(parents=True, exist_ok=True)
        (d / f).write_text(text)
    return d


def plist(box, name):
    return plistlib.loads((box.home / f"Library/LaunchAgents/com.lab.worker.{name}.plist").read_bytes())


def port(box, name):
    return int(plist(box, name)["EnvironmentVariables"]["PORT"])


def ask(box, name):
    """(status, environment of the app)."""
    c = http.client.HTTPConnection("127.0.0.1", port(box, name), timeout=10)
    c.request("GET", "/")
    r = c.getresponse()
    return r.status, json.loads(r.read())


def free():
    """A port that nobody has right now. The boxes of tests that run at the same time do not know of each other, so none of them may count from 3100."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def install(box, name, folder=None, code=0, **want):
    """`macpanel site app`; what was typed goes through stdin. Returns the output."""
    want.setdefault("port", free())
    got = box.lab("site", "app", name, "--folder", folder or name, stdin=json.dumps(want))
    assert got == code, box.out
    return box.out


def check(box, folder):
    return json.loads(box.ok("site", "app-check", folder, "--json"))
