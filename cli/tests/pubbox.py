"""A Cloudflare on loopback for the tests of `macpanel public domain|fixed|hook`: its API, a cloudflared of a few lines, and a launchd that starts real processes.

Nothing here reaches the internet, launchd, nginx, or the home folder. The texts of cloudflared are those of its source (cmd/cloudflared/tunnel, cfapi).
Every made-up secret is put together from repeated words while the test runs, so that no scanner takes it for a real one.
"""

import base64
import contextlib
import http.server
import json
import os
import signal
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from types import SimpleNamespace

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from labcli import public as _public  # noqa: E402

REAL = {"jobs": _public.jobs, "processes": _public.processes}  # before a test replaces them

ZONE, ACCOUNT, OTHER_ZONE = "ab" * 16, "cd" * 16, "ef" * 16
TOKEN = "tok" + "contoh" * 4
SECRET = base64.b64encode(b"rahasia" * 5).decode()
SITE = """server {
    listen 443 ssl;
    server_name %s.lab;
    include /srv/www/snippets/tailnet_only.conf;
    ssl_certificate /srv/certs/x.pem;
    location / { proxy_pass http://127.0.0.1:%d; }
}
"""

FLARED = r"""
import http.server, json, os, signal, socketserver, sys, threading, time, urllib.error, urllib.request, base64, re
ROOT = os.path.dirname(os.path.abspath(sys.argv[0]))
args = sys.argv[1:]
def ctl(k, d=None):
    try: return json.load(open(ROOT + "/ctl.json")).get(k, d)
    except (OSError, ValueError): return d
def note(**kw):
    with open(ROOT + "/calls.jsonl", "a") as f: f.write(json.dumps({"at": time.time(), "pid": os.getpid(), **kw}) + "\n")
def say(s): print("2026-01-01T00:00:00Z " + s, file=sys.stderr, flush=True)
def opt(k): return args[args.index(k) + 1] if k in args else None
note(argv=args, home=os.environ.get("HOME"), path=os.environ.get("PATH"))
def cert():
    t = open(opt("--origincert")).read()
    return json.loads(base64.b64decode("".join(re.search(r"TOKEN-----(.*?)-----END", t, re.S)[1].split())))
def call(method, path, body):
    c = cert()
    r = urllib.request.Request(open(ROOT + "/api.url").read() + path % {"z": c["zoneID"], "a": c["accountID"]}, data=json.dumps(body).encode(), method=method, headers={"Authorization": "Bearer " + c["apiToken"]})
    try: return json.load(urllib.request.urlopen(r, timeout=10))["result"]
    except urllib.error.HTTPError as e:
        if e.code in (401, 403): return "unauthorized"
        d = json.load(e)["errors"][0]
        return "code: %s, reason: %s" % (d["code"], d["message"])
if "login" in args:
    if ctl("login") == "mute": time.sleep(60)
    print("Please open the following URL and log in with your Cloudflare account:\n\nhttps://dash.cloudflare.com/argotunnel?aud=&callback=https%3A%2F%2Flogin.cloudflareaccess.org%2F" + "kunci" * 9 + "%3D\n\nLeave cloudflared running to download the cert automatically.", file=sys.stderr, flush=True)
    while not os.path.exists(ROOT + "/approve"):
        if ctl("login") == "giveup":
            say("ERR Failed to write the certificate. error=\"Failed to fetch resource\"")
            sys.exit(1)
        time.sleep(0.05)
    d = os.environ["HOME"] + "/.cloudflared"
    os.makedirs(d, exist_ok=True)
    open(d + "/cert.pem", "w").write(open(ROOT + "/approve").read())
    os.remove(ROOT + "/approve")
    say("INF You have successfully logged in.")
elif "create" in args:
    r = call("POST", "/accounts/%(a)s/cfd_tunnel", {"name": args[-1]})
    if isinstance(r, str):
        print("failed to create tunnel: Create Tunnel API call failed: " + r, file=sys.stderr); sys.exit(1)
    f = opt("--credentials-file")
    json.dump({"AccountTag": cert()["accountID"], "TunnelSecret": ctl("secret"), "TunnelID": r["id"], "Endpoint": ""}, open(f, "w"))
    os.chmod(f, 0o400)
    print("Tunnel credentials written to %s.\n\nCreated tunnel %s with id %s" % (f, args[-1], r["id"]))
elif "route" in args:
    tid, name = args[-2:]
    r = call("PUT", "/zones/%(z)s/tunnels/" + tid + "/routes", {"type": "dns", "user_hostname": name, "overwrite_existing": False})
    if isinstance(r, str):
        print("Failed to add route: " + r, file=sys.stderr); sys.exit(1)
    if ctl("route") == "silent": sys.exit(0)
    say("INF " + {"new": "Added CNAME %s which will route to this tunnel", "unchanged": "%s is already configured to route to your tunnel"}[r["cname"]] % r["name"] + " tunnelID=" + tid)
elif "validate" in args:
    c = json.load(open(opt("--config")))
    if ctl("invalid") and ctl("invalid") in json.dumps(c):
        print("Validation failed: The last ingress rule must match all URLs", file=sys.stderr); sys.exit(1)
    print("OK")
elif "--url" in args:
    port = opt("--url").rsplit(":", 1)[1]
    note(temp=port)
    if ctl("deaf"): signal.signal(signal.SIGTERM, signal.SIG_IGN)
    else:
        def end(*a):
            note(temp_stop=port); os._exit(0)
        signal.signal(signal.SIGTERM, end)
    n = sum(1 for ln in open(ROOT + "/calls.jsonl") if '"temp": ' in ln)
    say("INF |  https://run-%d.trycloudflare.com  |" % n)
    if not ctl("unconnected"): say("INF Registered tunnel connection connIndex=0")
    while True: time.sleep(0.05)
elif args[-1] == "run":
    c = json.load(open(opt("--config")))
    hosts = [r.get("hostname") for r in c["ingress"]]
    note(run=hosts)
    say("INF Starting tunnel tunnelID=" + c["tunnel"])
    assert json.load(open(c["credentials-file"]))["TunnelID"] == c["tunnel"]
    if ctl("dies") and ctl("dies") in hosts:
        say("ERR Couldn't start tunnel error=\"unexpected\""); sys.exit(1)
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            n = 0 if ctl("offline") else 4
            self.send_response(200 if n else 503); self.end_headers()
            self.wfile.write(json.dumps({"status": 200, "readyConnections": n}).encode())
        def log_message(self, *a): pass
    s = socketserver.TCPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    say("INF Starting metrics server on 127.0.0.1:%d/metrics" % s.server_address[1])
    if ctl("denied"): say("ERR Register tunnel error from server side error=\"Unauthorized: Invalid tunnel secret\" connIndex=0")
    def end(*a):
        note(stop=hosts); os._exit(0)
    signal.signal(signal.SIGTERM, signal.SIG_IGN if ctl("deaf") else end)
    while True: time.sleep(0.05)
"""


def cert(zone=ZONE, token=TOKEN):
    raw = base64.b64encode(json.dumps({"zoneID": zone, "accountID": ACCOUNT, "apiToken": token}).encode()).decode()
    return "-----BEGIN ARGO TUNNEL TOKEN-----\n" + "\n".join(raw[i : i + 64] for i in range(0, len(raw), 64)) + "\n-----END ARGO TUNNEL TOKEN-----\n"


class Api:
    """The API of Cloudflare as far as it is used. deny: what this token may not do (zone, read, delete, all); down = nobody answers properly."""

    def __init__(self):
        self.zones = {ZONE: "contoh.com", OTHER_ZONE: "lain.com"}
        self.records, self.tunnels, self.calls = [], {}, []
        self.deny, self.down, self.count = set(), False, 0
        self.dns = "known"  # what the public DNS says about a temporary address: known, unknown, or nothing at all
        api = self

        class H(http.server.BaseHTTPRequestHandler):
            def answer(self):
                if self.path.startswith("/dns-query?"):
                    api.calls.append(f"DNS {urllib.parse.parse_qs(self.path.split('?')[1])['name'][0]}")
                    self.send_response(200 if api.dns else 500)
                    self.end_headers()
                    row = [{"name": "x", "type": 1, "TTL": 60, "data": "203.0.113.9"}]
                    self.wfile.write(json.dumps({"Status": 0, "Answer": row} if api.dns == "known" else {"Status": 3}).encode())
                    return
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n)) if n else {}
                code, result, err = api.handle(self.command, self.path, body, self.headers.get("Authorization"))
                out = json.dumps({"success": code == 200, "errors": [err] if err else [], "result": result}).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            do_GET = do_POST = do_PUT = do_DELETE = answer

            def log_message(self, *a):
                pass

        class S(socketserver.ThreadingMixIn, socketserver.TCPServer):
            daemon_threads = allow_reuse_address = True

        self.server = S(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def add(self, name, type="A", content="203.0.113.7", zone=ZONE):
        self.count += 1
        self.records.append({"id": f"{self.count:032x}", "zone": zone, "name": name, "type": type, "content": content})
        return self.records[-1]

    def names(self):
        return sorted(r["name"] for r in self.records)

    def handle(self, method, path, body, auth):
        u = urllib.parse.urlsplit(path)
        q = dict(urllib.parse.parse_qsl(u.query))
        p = u.path.strip("/").split("/")
        self.calls.append(f"{method} {u.path}")
        no = (403, None, {"code": 10000, "message": "Authentication error"})
        if self.down:
            return 502, None, {"code": 1, "message": "bad gateway"}
        if "all" in self.deny or auth != f"Bearer {TOKEN}":
            return no
        if p[0] == "accounts":
            if method == "POST":
                if "create" in self.deny:
                    return no
                if "broken" in self.deny:
                    return 500, None, {"code": 1, "message": "internal error " + TOKEN}
                tid = f"{len(self.tunnels) + 1:08d}-0000-4000-8000-{0:012d}"
                self.tunnels[tid] = body["name"]
                return 200, {"id": tid, "name": body["name"], "token": "x"}, None
            if p[-1] not in self.tunnels:
                return 404, None, {"code": 1003, "message": "not found"}
            if "delete" in self.deny:
                return no
            del self.tunnels[p[-1]]
            return 200, {}, None
        zone = p[1]
        if len(p) == 2:
            return no if "zone" in self.deny else (200, {"id": zone, "name": self.zones[zone]}, None)
        if p[2] == "tunnels":
            if "route" in self.deny:
                return no
            name = body["user_hostname"]
            name += "" if name.endswith(self.zones[zone]) else "." + self.zones[zone]
            mine = f"{p[3]}.cfargotunnel.com"
            there = [r for r in self.records if r["name"] == name]
            if any(r["content"] == mine for r in there):
                return 200, {"cname": "unchanged", "name": name}, None
            if there:
                return 400, None, {"code": 1003, "message": "An A, AAAA, or CNAME record with that host already exists."}
            self.add(name, "CNAME", mine, zone)
            return 200, {"cname": "new", "name": name}, None
        if method == "GET":
            if "read" in self.deny:
                return no
            want = {k.removesuffix(".exact"): v for k, v in q.items() if k.endswith(".exact")}
            return 200, [r for r in self.records if r["zone"] == zone and all(r[k] == v for k, v in want.items())], None
        if "delete" in self.deny:
            return no
        self.records = [r for r in self.records if r["id"] != p[3]]
        return 200, {"id": p[3]}, None


# ---------------------------------------------------------------- launchd


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def lc(root, *a):
    """launchctl with files: a registered job = <label>.pid. The job is started through a process that ends at once, so nobody has to collect it."""
    done = lambda rc, out="", err="": subprocess.CompletedProcess(a, rc, out, err)
    d = Path(root) / "launchd"
    with (d / "calls").open("a") as f:
        f.write(" ".join(a) + "\n")
    if a[0] == "bootstrap":
        import plistlib

        job = plistlib.loads(Path(a[2]).read_bytes())
        if (d / f"refuse-{job['Label']}").exists():
            return done(5, "", "Bootstrap failed: 5: Input/output error")
        cmd = [sys.executable, __file__, str(root), *job["ProgramArguments"][2:]]
        code = "import subprocess,sys; print(subprocess.Popen(sys.argv[2:], stdin=subprocess.DEVNULL, stdout=open(sys.argv[1], 'a'), stderr=subprocess.STDOUT, start_new_session=True).pid)"
        r = subprocess.run([sys.executable, "-c", code, job["StandardOutPath"], *cmd], capture_output=True, text=True)
        new = d / f"{job['Label']}.new"
        new.write_text(r.stdout.strip())
        new.replace(d / f"{job['Label']}.pid")  # in one step: another process may be reading it
        return done(0)
    if a[0] == "list":
        rows = [(int(f.read_text()), f.stem) for f in sorted(d.glob("*.pid"))]
        return done(0, "PID\tStatus\tLabel\n" + "".join(f"{pid if alive(pid) else '-'}\t0\t{label}\n" for pid, label in rows))
    f = d / f"{a[1].split('/')[-1]}.pid"
    if not f.exists():
        return done(113, "", "Could not find service")
    pid = int(f.read_text())
    if a[0] == "bootout":
        if (d / f"stuck-{f.stem}").exists():  # launchd that does not let go of a job
            return done(5, "", "Boot-out failed: 5: Input/output error")
        f.unlink()
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGTERM)
        for _ in range(200):
            if not alive(pid):
                break
            time.sleep(0.05)
        return done(0)
    slow = d / f"slow-{a[1].split('/')[-1]}"  # holds how many seconds launchd needs before the process is there
    if slow.exists() and time.time() < f.stat().st_mtime + float(slow.read_text()):
        return done(0, "\tstate = spawn scheduled\n")
    return done(0, f"\tstate = {'running' if alive(pid) else 'not running'}\n")


def wire(root, put=setattr):
    """Point the modules to the folders below root; used by the test and by every process that the fake launchd starts."""
    from labcli import nameservers, nginx, waf
    from labcli import public as P
    from labcli import publicdomain as D
    from labcli import publictunnel as T

    root = Path(root)
    pub = root / "home/.config/macminiops/public"
    for k, v in {"DIR": pub / "domain", "CLOUDFLARED": str(root / "cloudflared"), "API": (root / "api.url").read_text(), "API_S": 5, "LINK_S": 8, "WAIT_S": 40}.items():
        put(D, k, v)
    put(D, "lc", lambda *a: lc(root, *a))
    for k, v in {"AGENTS": root / "agents", "SWITCH_S": 1.5, "SETTLE_S": 12, "TICK": 0.05, "RETRY": (0.2,), "DENIED_S": 0.3}.items():
        put(T, k, v)
    put(nginx, "NGINX_CONF", root / "nginx.conf")  # not there, unless a test makes one
    for k, v in {"NG": root, "DIR": root / "nginx/guard", "STATE": root / "nginx/guard/guard.json"}.items():
        put(waf, k, v)
    put(P, "isolation", lambda act, name, *how: 0)  # test_isolate.py
    put(P, "SETTINGS", waf.STATE)
    put(D, "SETTINGS", waf.STATE)
    put(D, "DOH", ((root / "api.url").read_text() + "/dns-query",))
    put(D, "DOH_S", 2)
    put(waf, "LOG", str(root / "sites.log"))

    def ran(cmd, **k):
        if cmd[0] == "/bin/launchctl":
            return lc(root, *cmd[1:])
        if cmd[0] == "/bin/ps":  # only what belongs to this box: a test must never find, and then stop, a tunnel of this Mac
            r = subprocess.run(cmd, capture_output=True, text=True)
            return subprocess.CompletedProcess(cmd, 0, "".join(ln + "\n" for ln in r.stdout.splitlines() if f"{root}/" in ln or f" {root} " in ln), "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def reload():
        f = root / "nginx.err"
        return f.read_text() if f.exists() else ""

    put(P, "AUTH_DIR", root / "nginx/auth")
    marks = {"loaded": lambda n: (root / f"temp-{n}").exists(), "registered": lambda n: (root / f"temp-{n}").exists(), "stop_job": lambda n: (root / f"temp-{n}").unlink(missing_ok=True)}
    if (root / "temporary").exists():  # the temporary tunnels have a job of their own as well
        marks = {"HURRY": 5, "GONE": 2, "FELLED": 30, "GRACE": 0}  # FELLED: a busy runner on GitHub needed more than the 3 seconds of a Mac
    for k, v in {
        "PUBLIC_DIR": pub,
        "CONF_DIR": root / "nginx/public",
        "SITES": root / "sites",
        "CLOUDFLARED": str(root / "cloudflared"),
        "sh": ran,
        "ensure_include": lambda: None,
        "reload_nginx": reload,
        **REAL,
        **marks,
    }.items():
        put(P, k, v)
    put(nameservers, "look_up", lambda d: tuple(json.loads((root / "ns.json").read_text())))


class Box:
    def __init__(self, tmp, put, temporary=False):
        self.root = Path(tmp) / "box"
        for d in ("launchd", "sites", "nginx/public", "home"):
            (self.root / d).mkdir(parents=True)
        if temporary:
            (self.root / "temporary").touch()
        self.api = Api()
        (self.root / "api.url").write_text(self.api.url)
        self.ctl(secret=SECRET)
        self.ns("cloudflare", "ada.ns.cloudflare.com", "bob.ns.cloudflare.com")
        f = self.root / "cloudflared"
        f.write_text(f"#!{sys.executable}\n{FLARED}")
        f.chmod(0o755)
        for i, n in enumerate(("toko", "blog", "api")):
            self.site(n, 3000 + i)
        wire(self.root, put)
        from labcli import public, publicdomain, publictunnel

        self.P, self.D, self.T = public, publicdomain, publictunnel
        self.out = ""

    def site(self, name, port):
        (self.root / f"sites/{name}.conf").write_text(SITE % (name, port))

    def ns(self, state, *names):
        (self.root / "ns.json").write_text(json.dumps([state, list(names)]))

    def ctl(self, **kw):
        f = self.root / "ctl.json"
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps({**(json.loads(f.read_text()) if f.exists() else {}), **kw}))
        os.replace(tmp, f)

    def lab(self, capsys, *argv):
        """Run `macpanel public ...`; returns (exit code, output)."""
        from labcli import cli

        rc = 0
        try:
            rc = cli.HANDLERS["public"](cli.build_parser().parse_args(["public", *argv])) or 0
        except SystemExit as e:
            rc = e.code
        c = capsys.readouterr()
        self.out += c.out + c.err
        return rc, c.out + c.err

    def approve(self, **kw):
        tmp = self.root / "approve.tmp"
        tmp.write_text(cert(**kw))
        os.replace(tmp, self.root / "approve")

    def calls(self, key="argv"):
        f = self.root / "calls.jsonl"
        return [d[key] for d in map(json.loads, f.read_text().splitlines()) if key in d] if f.exists() else []

    def events(self):
        """What the cloudflareds did, in order: ("run"|"stop", hosts)."""
        f = self.root / "calls.jsonl"
        return [(k, d[k]) for d in map(json.loads, f.read_text().splitlines()) for k in ("run", "stop") if k in d]

    def info(self):
        return self.P.domain_info()

    def until(self, f, secs=10):
        end = time.time() + secs
        while time.time() < end:
            if f():
                return True
            time.sleep(0.05)
        return False

    def connect(self, capsys):
        """A domain with a tunnel, the way the owner gets there."""
        assert self.lab(capsys, "domain", "set", "contoh.com")[0] == 0
        assert self.lab(capsys, "domain", "login")[0] == 0
        self.approve()
        assert self.until(lambda: self.info()["state"] == "ready" and self.info()["tunnel"]["connected"]), (self.info(), self.logs())

    def logs(self):
        return "".join(p.read_text(errors="replace") for p in self.D.DIR.glob("*.log")) if self.D.DIR.exists() else ""

    def ingress(self):
        return [(r.get("hostname"), r.get("path"), r["service"]) for r in json.loads(self.T.text())["ingress"]]

    def close(self):
        for f in (self.root / "launchd").glob("*.pid"):
            lc(self.root, "bootout", f"gui/0/{f.stem}")
        ps = subprocess.run(["/bin/ps", "-axo", "pid=,args="], capture_output=True, text=True).stdout
        for line in ps.splitlines():  # also one that a test lost sight of; its folder is in the command
            pid, _, args = line.strip().partition(" ")
            if f"{self.root}/" in args or args.endswith(str(self.root)) or f" {self.root} " in args:
                with contextlib.suppress(OSError):
                    os.kill(int(pid), signal.SIGKILL)
        self.api.server.shutdown()
        self.api.server.server_close()


if __name__ == "__main__":
    wire(sys.argv[1])
    _public.public(SimpleNamespace(act=sys.argv[2], **dict(zip(("name", "port"), sys.argv[3:]))))
