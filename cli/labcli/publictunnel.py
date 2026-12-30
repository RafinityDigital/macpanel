"""The one Cloudflare Tunnel that serves every fixed address: its list of addresses, its launchd job, and the process that keeps cloudflared going.

cloudflared reads its list only when it starts. So for a new list the process below starts a second cloudflared next to the first, which is told to stop as soon
as the second is connected: Cloudflare accepts several connectors for one tunnel, and the other sites stay reachable. A list that cloudflared refuses never
replaces the one that works.

While `macpanel public emergency cut` is in force nothing here starts a tunnel: not a command, not launchd after a restart of the Mac, and not a process that was
already on its way.
"""

import hashlib
import http.client
import json
import os
import re
import select
import signal
import subprocess
import sys
import time
from pathlib import Path

from labcli import launchd
from labcli import publicdomain as D
from labcli.core import HOME, UID

LABEL = "com.macminiops.public-domain"
AGENTS = HOME / "Library/LaunchAgents"  # not next to the state: launchd itself has to start it after a restart of the Mac
HOOK_PORT = 9101
HOOK_PATH = "^/hook/[a-z0-9-]+$"
METRICS_RE = re.compile(r"Starting metrics server on (127\.0\.0\.1|\[::1\]):(\d+)")
DENIED_RE = re.compile(r"Register tunnel error.*Unauthorized|Unauthorized: (Invalid tunnel secret|Tunnel not found|Failed to get tunnel)")
SWITCH_S = 20  # a new cloudflared that runs this long without a connection takes over as well: the list was accepted, so it is the network
SETTLE_S = 45
DENIED_S = 60  # Cloudflare needs a moment to know a new tunnel, and says "Unauthorized" until then
DRAIN_S = 40  # an old cloudflared that still has not stopped by then is killed
RETRY = (2, 5, 15, 30, 60, 120)
STEADY = 600
TICK = 0.5


def ready(at):
    """How many connections cloudflared has to Cloudflare, from its own status page; None = cannot be read."""
    if not at:
        return None
    c = http.client.HTTPConnection(at[0].strip("[]"), int(at[1]), timeout=3)
    try:
        c.request("GET", "/ready")
        n = json.loads(c.getresponse().read(4096)).get("readyConnections")
        return n if isinstance(n, int) else None
    except (OSError, ValueError, AttributeError, http.client.HTTPException):
        return None
    finally:
        c.close()


# ---------------------------------------------------------------- the list


def render(tunnel, routes):
    """config.yml as JSON, which is also YAML. routes: [(host name, port, path or None)]; whatever is not in it gets 404."""
    rules = [{"hostname": h, **({"path": path} if path else {}), "service": f"http://127.0.0.1:{int(port)}"} for h, port, path in routes]
    conf = {"tunnel": tunnel, "credentials-file": str(D.DIR / "tunnel.json"), "ingress": [*rules, {"service": "http_status:404"}]}
    return json.dumps(conf, indent=1) + "\n"


def text():
    try:
        return (D.DIR / "config.yml").read_text()
    except (OSError, ValueError):
        return ""


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()[:16] if s else ""


def validate(path):
    """The reason when cloudflared does not accept the list, otherwise ""."""
    cmd = [D.CLOUDFLARED, "tunnel", "--config", str(path), "ingress", "validate"]
    try:
        r = subprocess.run(cmd, env=D.child_env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return "cloudflared tidak bisa dijalankan"
    return (D.clean(r.stdout + r.stderr) or f"kode {r.returncode}") if r.returncode else ""


# ---------------------------------------------------------------- the job


def plist():
    return AGENTS / f"{LABEL}.plist"


def start():
    """Make sure the job is there. "" or the reason why it is not."""
    if D.cut():
        return D.CUT
    log = D.folder() / "tunnel.log"
    log.touch(mode=0o600)  # launchd would make it readable for everybody
    log.chmod(0o600)
    want = D.job(LABEL, "_tunnel", "tunnel.log", KeepAlive=True)
    same = plist().exists() and plist().read_bytes() == want
    if same and not D.lc("print", f"gui/{UID}/{LABEL}").returncode:
        return ""
    if not same:
        AGENTS.mkdir(parents=True, exist_ok=True)
        tmp = plist().with_suffix(".tmp")
        tmp.write_bytes(want)
        os.chmod(tmp, 0o600)
        os.replace(tmp, plist())
    D.folder()
    (D.DIR / "run.json").unlink(missing_ok=True)  # from the process before this one
    r = launchd.reload_job(D.lc, f"gui/{UID}", LABEL, plist())
    return ((r.stderr or r.stdout).strip()[-200:] or f"kode {r.returncode}") if r.returncode else ""


def stop():
    plist().unlink(missing_ok=True)  # first: whatever happens to the job, launchd does not start it again after a restart of the Mac
    D.stop(LABEL)
    (D.DIR / "run.json").unlink(missing_ok=True)


def settle(sha):
    """Wait until the tunnel serves this list and no other."""
    end = time.time() + SETTLE_S
    while time.time() < end:
        now = D.get("run.json") or {}
        if now.get("sha") == sha:
            return ""
        if now.get("failed") == sha:
            return str(now.get("why") or "") or "cloudflared berhenti"
        time.sleep(0.1)
    return "cloudflared tidak menyala"


def apply(routes, closing=False):
    """Serve exactly these routes. "" or the reason why not; then the old list is in use again. With closing=True that is no option, because an address that was
    closed may not stay open: the tunnel is then started again with only the new list, and stays off when even that does not work."""
    new, old = render(D.load()["tunnel"], routes), text()
    if D.cut():  # the list is ready for when the addresses open again
        stop()
        D.put("config.yml", new)
        return ""
    if not Path(D.CLOUDFLARED).exists():
        if not closing:
            return "Cloudflare Tunnel belum terpasang (macpanel app install cloudflared)"
        stop()  # a process can still run after its program was removed
        D.put("config.yml", new)
        return ""
    D.put("config.new.yml", new)
    why = validate(D.DIR / "config.new.yml")
    if why and not closing:
        (D.DIR / "config.new.yml").unlink(missing_ok=True)
        return why
    os.replace(D.DIR / "config.new.yml", D.DIR / "config.yml")
    why = why or start() or settle(digest(new))
    if not why:
        return ""
    if closing:
        stop()
        return start()
    if old:
        D.put("config.yml", old)
        end = time.time() + 5  # until the process has seen it: the same list may be tried again at once, and must not find this failure
        while time.time() < end and (D.get("run.json") or {}).get("failed") == digest(new):
            time.sleep(0.05)
    else:
        (D.DIR / "config.yml").unlink(missing_ok=True)
        stop()
    return why


def state():
    """{running, connected, sha}: whether the process is there, whether Cloudflare is connected (None = cannot be read), and which list is served."""
    if not D.running(LABEL):
        return {"running": False, "connected": False, "sha": ""}
    now = D.get("run.json") or {}
    at = now.get("at")
    ok = isinstance(at, list) and len(at) == 2 and at[0] in ("127.0.0.1", "[::1]") and type(at[1]) is int
    n = ready(at) if ok else None
    return {"running": True, "connected": None if n is None else n > 0, "sha": str(now.get("sha") or "")}


# ---------------------------------------------------------------- the process (`macpanel public _tunnel`, run by launchd)


class Child:
    """One cloudflared, with the list as it was when it started."""

    def __init__(self, sha):
        self.sha, self.began, self.told = sha, time.time(), 0.0
        self.at, self.links, self.denied = None, None, 0.0
        self.buf, self.last = b"", []
        cmd = [D.CLOUDFLARED, "tunnel", "--config", str(D.DIR / "config.yml"), "--no-autoupdate", "--metrics", "127.0.0.1:0", "run"]
        env = D.child_env("/opt/homebrew/bin:/usr/bin:/bin")
        self.p = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        assert self.p.stdout is not None
        self.fd = self.p.stdout.fileno()
        os.set_blocking(self.fd, False)

    def read(self):
        try:
            chunk = os.read(self.fd, 65536)
        except BlockingIOError:
            return
        *lines, self.buf = (self.buf + chunk).split(b"\n")
        for line in (ln.decode(errors="replace") for ln in lines):
            if m := METRICS_RE.search(line):
                self.at = [m[1], int(m[2])]
            if DENIED_RE.search(line):
                self.denied = self.denied or time.time()
            self.last = [*self.last[-14:], line]

    def look(self):
        self.links = ready(self.at)
        if self.links:
            self.denied = 0.0
        return self.links

    def why(self):
        bad = [ln for ln in self.last if re.search(r"\b(ERR|FTL)\b|error|failed", ln)]
        return D.clean(" ".join(bad or self.last[-3:])) or f"kode {self.p.returncode}"

    def ended(self):
        return self.p.poll() is not None

    def tell_stop(self):
        self.told = time.time()
        self.p.terminate()


def retire():
    """The job takes itself away: with KeepAlive launchd would start it again and again."""
    plist().unlink(missing_ok=True)
    D.lc("bootout", f"gui/{UID}/{LABEL}")


def serve():
    if not text() or D.cut():  # nothing to serve, such as after the settings were deleted by hand, or not allowed to
        retire()
        return
    cur = new = None
    old = []  # told to stop; they finish the requests that are still busy
    failed = why = shown = asked = ""
    tries, again, looked = 0, 0.0, 0.0

    def wait_before_next():
        nonlocal tries, again
        again = time.time() + RETRY[min(tries, len(RETRY) - 1)]
        tries += 1

    def end_all():
        kids = [c for c in (cur, new, *old) if c]
        for c in kids:
            if not c.ended():
                c.p.terminate()
        for c in kids:
            D.finish(c.p)

    def bye(*_):
        end_all()
        sys.exit(0)

    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    while True:
        if D.told_to_stop():  # also without launchd, should that not answer
            end_all()
            retire()
            return
        want = digest(text())
        if new and new.sha != want:  # the list was changed or put back while this one was still starting
            new.tell_stop()
            old, new = [*old, new], None
        if want != asked:  # someone is waiting for this list: not after the pause of an earlier failure
            asked, tries, again, failed, why = want, 0, 0.0, "", ""
        if want and not new and time.time() >= again and (not cur or (cur.sha != want and failed != want)):
            try:
                new = Child(want)
            except OSError:  # the app was removed; it may come back
                failed, why = want, "cloudflared tidak bisa dijalankan"
                wait_before_next()
        live = {c.fd: c for c in (cur, new, *old) if c and not c.ended()}
        for fd in select.select(list(live), [], [], TICK)[0]:
            live[fd].read()
        for c in list(old):
            if c.ended():
                old.remove(c)
            elif time.time() - c.told > DRAIN_S:
                c.p.kill()
        if cur and cur.ended():
            cur.read()
            print(f"cloudflared berhenti: {cur.why()}", flush=True)
            tries = 0 if time.time() - cur.began > STEADY else tries
            cur = None
            wait_before_next()
        if new and new.ended():
            new.read()
            failed, why = new.sha, new.why()
            print(f"cloudflared berhenti: {why}", flush=True)
            if not cur:  # nothing else to serve: keep trying, for instance until the network is there after a restart of the Mac
                wait_before_next()
            new = None
        elif new and (new.look() or time.time() - new.began > SWITCH_S):
            if cur:
                cur.tell_stop()
                old.append(cur)
            cur, new, failed, why = new, None, "", ""
        if cur and time.time() - looked > 10:
            looked = time.time()
            if cur.look() and D.load()["trouble"] == "tunnel":
                D.update(trouble="")
            elif cur.denied and not cur.links and time.time() - cur.denied > DENIED_S:
                D.update(trouble="tunnel", note="")
        c = cur or new
        now = json.dumps({"sha": cur.sha if cur else "", "at": c.at if c else None, "failed": failed, "why": why})
        if now != shown and D.DIR.is_dir():
            D.put("run.json", now)
            shown = now
