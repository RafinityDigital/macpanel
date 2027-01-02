#!/usr/bin/env python3
"""End-to-end test of MacPanel on a disposable machine: sign in, token, then really create, change and delete through the panel API.

Do NOT run this on a Mac that is in use. The script deletes sites, databases, workers, cron jobs and project folders, so it refuses to run outside a GitHub
runner. `--mock URL` is only for trying out the script itself against a test server.

Every check looks at the real effect (a page opens, a file is added, a process is gone), not only at the API response. The site and the worker named `stays`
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
FINISHED = {"ok", "gagal", "timeout", "terputus", "sebagian"}  # the job states of the API


class Failed(Exception):
    pass


class App(SimpleHTTPRequestHandler):
    """A small app behind a reverse proxy."""

    def log_message(self, format, *args):
        pass


def check(condition, message):
    if not condition:
        raise Failed(message)
    print(f"  ok  {message}", flush=True)


def wait_for(done, message, seconds=30, pause=1.0):
    end = time.monotonic() + seconds
    while not done():
        if time.monotonic() > end:
            raise Failed(f"{message} (waited {seconds} s)")
        time.sleep(pause)
    print(f"  ok  {message}", flush=True)


def steady(done):
    """True once it holds twice with a moment in between. Right after a reload one process of nginx can have the new config while another still answers with the old one."""
    return lambda: done() and (time.sleep(0.3) or done())


def soon(done, message):
    """For what nginx answers after a change: it reports a reload as done a moment before its new processes take over, and until then the old config answers."""
    wait_for(steady(done), message, 10, 0.1)


def totp(secret):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    h = hmac.new(key, struct.pack(">Q", int(time.time()) // 30), hashlib.sha1).digest()
    o = h[-1] & 15
    return f"{(struct.unpack('>I', h[o : o + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


class Machine:
    """All requests go to 127.0.0.1 with the right host name, so they do not depend on the runner's DNS."""

    def __init__(self, tld, mock=None):
        self.tld, self.port, self.ctx = tld, 443, None
        if mock:
            self.port = int(mock.rsplit(":", 1)[1])
        else:
            ca = Path(subprocess.run(["mkcert", "-CAROOT"], capture_output=True, text=True, check=True).stdout.strip()) / "rootCA.pem"
            self.ctx = ssl.create_default_context(cafile=str(ca))

    def request(self, name, method, path, body=None, headers=None):
        host = f"{name}.{self.tld}"
        sock = socket.create_connection(("127.0.0.1", self.port), 200)
        try:
            if self.ctx:
                sock = self.ctx.wrap_socket(sock, server_hostname=host)
            c = http.client.HTTPConnection(host)
            c.sock = sock
            c.request(method, path, body, {"Connection": "close", **(headers or {})})
            r = c.getresponse()
            return r.status, r.headers, r.read().decode(errors="replace")
        finally:
            sock.close()

    def page(self, name):
        """The page content, or '' when the site is not served (nginx refuses unknown names)."""
        try:
            code, _, body = self.request(name, "GET", "/")
        except (OSError, http.client.HTTPException):
            return ""
        return body if code == 200 else ""


class Panel:
    def __init__(self, machine, token=None):
        self.machine, self.token, self.cookie, self.csrf = machine, token, "", ""

    def __call__(self, method, path, body=None, **extra):
        headers = {"Accept": "application/json", "Content-Type": "application/json", "Origin": f"https://panel.{self.machine.tld}"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        if self.cookie:
            headers["Cookie"] = self.cookie
        if self.csrf:
            headers["X-CSRF-Token"] = self.csrf
        headers = {k: v for k, v in {**headers, **extra.get("headers", {})}.items() if v}
        code, h, text = self.machine.request("panel", method, path, None if method == "GET" else json.dumps(body or {}), headers)
        for c in h.get_all("Set-Cookie") or []:
            self.cookie = c.split(";", 1)[0]
        try:
            data = json.loads(text) if text.strip() else {}
        except ValueError:
            data = {"raw": text[:300]}
        if isinstance(data, dict) and data.get("csrf"):
            self.csrf = data["csrf"]
        return code, data

    def must(self, method, path, body=None):
        """An action that must succeed. One that runs in the background (202) is awaited until it finishes, also while it is still queued."""
        code, d = self(method, path, body)
        if code == 202:
            end, job = time.monotonic() + 1500, d["job"]
            while d.get("status") not in FINISHED:
                if time.monotonic() > end:
                    raise Failed(f"{method} {path}: job {job} does not finish")
                time.sleep(1)
                k, latest = self("GET", f"/api/jobs/{job}")
                d = latest if k == 200 else d
        if code not in (200, 202) or d.get("status", "ok") != "ok":
            raise Failed(f"{method} {path}: {code} {json.dumps(d, ensure_ascii=False)[-1500:]}")
        return d

    def refused(self, code, method, path, body, message):
        k, d = self(method, path, body)
        check(k == code, f"{message} ({code})" if k == code else f"{message}: expected {code}, got {k} {str(d)[:200]}")


def sign_in(machine, name, password, secret):
    print("== Sign-in, session and tokens", flush=True)
    guest = Panel(machine)
    check(guest("GET", "/api/sites")[0] == 401, "refused without a session")
    check(Panel(machine)("POST", "/api/auth/login", {"name": name, "password": password + "x"})[0] == 401, "a wrong password is refused")
    p = Panel(machine)
    code, d = p("POST", "/api/auth/login", {"name": name, "password": password})
    check(code == 200 and d.get("need_totp"), "the right password asks for the 2FA code")
    check(p("GET", "/api/sites")[0] == 401, "not signed in before the 2FA code")
    code, d = p("POST", "/api/auth/totp", {"code": totp(secret)})
    check(code == 200 and d.get("ok"), "the 2FA code is accepted (the Keychain key can be read)")
    code, d = p("GET", "/api/me")
    check(code == 200 and d.get("user") == name, "the session belongs to the right account")
    code, _ = p("POST", "/api/me/lang", {"lang": "id"}, headers={"X-CSRF-Token": ""})
    check(code == 403, "refused without the CSRF token")
    new = {"name": "e2e", "scope": "full", "days": 1}
    p.refused(403, "POST", "/api/me/tokens", new, "creating a token needs the password again")
    p.must("POST", "/api/auth/stepup", {"password": password})
    token = {s: p.must("POST", "/api/me/tokens", {**new, "name": "e2e " + s, "scope": s}) for s in ("read", "operate", "full")}
    read, operate, full = (Panel(machine, token[s]["token"]) for s in ("read", "operate", "full"))
    check(read("GET", "/api/sites")[0] == 200, "a read token can read")
    read.refused(403, "POST", "/api/sites", {"name": "x", "target": "3000"}, "a read token cannot change anything")
    operate.refused(403, "POST", "/api/sites/stays/remove", {"confirm": "stays"}, "an operate token cannot delete")
    full.refused(403, "GET", "/api/me/tokens", None, "a token cannot read the list of tokens")
    return p, full, token["full"]["id"]


def folder(name, file, content):
    d = WWW / name
    d.mkdir(parents=True, exist_ok=True)
    (d / file).write_text(content)
    return str(d)


def sites(machine, api, php):
    print("== Sites", flush=True)
    listed = lambda: {s["name"]: s for s in api.must("GET", "/api/sites")["sites"]}  # noqa: E731
    for n in ("shop", "shop-2", "stays"):
        api.must("POST", "/api/sites", {"name": n, "target": folder(n, "index.html", f"{n} {NONCE}")})
        wait_for(lambda n=n: f"{n} {NONCE}" in machine.page(n), f"the static site {n} opens over HTTPS")
    api.must("POST", "/api/sites/shop/disable")
    wait_for(lambda: not machine.page("shop"), "a paused site is not served")
    k, _, body = machine.request("shop", "GET", "/", headers={"Accept": "text/html", "Accept-Language": "en"})
    check(k == 503 and "This site is paused" in body, "it shows a page that says so")
    check(NONCE in machine.page("shop-2"), "pausing shop leaves shop-2 alone")
    check(listed()["shop"]["enabled"] is False, "the list shows shop as paused")
    api.must("POST", "/api/sites/shop/enable")
    wait_for(lambda: NONCE in machine.page("shop"), "a site that is turned on again opens")
    if php:
        api.must("POST", "/api/sites", {"name": "try-php", "target": folder("try-php", "index.php", "<?php echo 'php ', 6 * 7;"), "php": php})
        wait_for(lambda: "php 42" in machine.page("try-php"), f"PHP {php} really runs")
        api.must("POST", "/api/sites/try-php/remove", {"confirm": "try-php"})
    backend = ThreadingHTTPServer(("127.0.0.1", 0), partial(App, directory=str(WWW / "shop")))
    threading.Thread(target=backend.serve_forever, daemon=True).start()
    api.must("POST", "/api/sites", {"name": "proxied", "target": str(backend.server_address[1])})
    wait_for(lambda: NONCE in machine.page("proxied"), "the reverse proxy forwards to the port of the app")
    api.must("POST", "/api/sites/proxied/remove", {"confirm": "proxied"})
    backend.shutdown()
    api.refused(400, "POST", "/api/sites/shop/remove", {"confirm": "shop-2"}, "deleting with the wrong name typed is refused")
    api.refused(400, "POST", "/api/sites/panel/remove", {"confirm": "panel"}, "the site of the panel cannot be deleted")
    api.must("POST", "/api/sites/shop/remove", {"confirm": "shop"})
    wait_for(lambda: not machine.page("shop"), "a deleted site is not served")
    present = listed()
    check("shop" not in present and {"shop-2", "stays"} <= set(present), "only shop is gone from the list")
    check(NONCE in machine.page("shop-2"), "shop-2 still opens")
    check((WWW / "shop/index.html").exists(), "the project folder is not deleted")
    api.must("POST", "/api/sites/shop-2/remove", {"confirm": "shop-2"})


def install_parts(api, engines):
    """The install buttons of the panel. A missing part is really downloaded; one that is already there must keep running with its data."""
    print("== Install from the panel, and installation health", flush=True)
    plan = lambda part: api.must("GET", f"/api/setup/plan/{part}?lang=en")  # noqa: E731
    if engines:
        api.must("POST", f"/api/db/{engines[0]}/install", {"lang": "en"})
        api.must("POST", "/api/db", {"name": "earlier", "engine": engines[0]})
    for part in (*engines, "redis", "mise"):
        api.must("POST", f"/api/setup/{part}/install" if part in ("redis", "mise") else f"/api/db/{part}/install", {"lang": "en"})
        check(plan(part)["ready"], f"{part} is installed and answers after installing it from the panel")
    if engines:
        check("earlier" in api.must("GET", "/api/db")["databases"][engines[0]], "installing again does not touch existing databases")
        api.must("POST", f"/api/db/{engines[0]}/earlier/drop", {"confirm": "earlier"})
    rows = {r["id"]: r for r in api.must("GET", "/api/setup/check?fresh=1&lang=en")["checks"]}
    failing = [r["what"] for r in rows.values() if r["level"] == "must" and not r["ok"]]
    check(not failing, f"installation health: nothing the panel needs is failing {failing or ''}".rstrip())
    check(all(rows[p]["ok"] for p in (*engines, "redis", "mise", "database")), "installation health sees every installed part")
    api.must("POST", "/api/setup/card", {"hidden": True})
    check(api.must("GET", "/api/setup/check?card=1&lang=en")["hidden"] is True, "the closed Start here card stays closed")


def databases(api, engines):
    for eng in engines:
        print(f"== Database {eng}", flush=True)
        present = lambda: set(api.must("GET", "/api/db")["databases"][eng])  # noqa: E731, B023
        for n in ("shop", "shop_2"):
            api.must("POST", "/api/db", {"name": n, "engine": eng})
        check({"shop", "shop_2"} <= present(), "the new databases are in the list")
        k, _ = api("POST", "/api/db", {"name": "shop", "engine": eng})
        check(k == 422, "creating a name that exists is refused")
        api.must("POST", f"/api/db/{eng}/shop/dump")
        check(api.must("GET", f"/api/db/{eng}/shop/dumps").get("dumps"), "the dump is saved")
        api.refused(400, "POST", f"/api/db/{eng}/shop/drop", {"confirm": "shop_2"}, "deleting with the wrong name typed is refused")
        api.must("POST", f"/api/db/{eng}/shop/drop", {"confirm": "shop"})
        check("shop" not in present() and "shop_2" in present(), "only shop is deleted, shop_2 stays")
        api.must("POST", f"/api/db/{eng}/shop_2/drop", {"confirm": "shop_2"})


def lines(f):
    return len(f.read_text().splitlines()) if f.exists() else 0


def tasks(api):
    print("== Workers and cron", flush=True)
    d = Path(folder("tasks", "read.txt", "test"))
    ticking = lambda n: {"name": n, "type": "shell", "dir": str(d), "script": f"while :; do date >> {n}.log; sleep 1; done"}  # noqa: E731
    for n in ("work", "work-2", "stays"):
        api.must("POST", "/api/tasks/worker", ticking(n))
        wait_for(lambda n=n: lines(d / f"{n}.log") >= 2, f"the worker {n} runs")
    one = lambda n: next((t for t in api.must("GET", "/api/tasks/worker")["tasks"] if t["name"] == n), None)  # noqa: E731
    old = one("work")["pid"]
    check(old.isdigit(), "the list shows the PID of a worker")
    os.kill(int(old), 9)
    wait_for(lambda: one("work")["pid"] not in (old, "-", ""), "launchd starts a worker that died again", 60)
    api.refused(400, "POST", "/api/tasks/worker/work/remove", {"confirm": "work-2"}, "deleting with the wrong name typed is refused")
    api.must("POST", "/api/tasks/worker/work/remove", {"confirm": "work"})
    time.sleep(3)
    stopped, other = lines(d / "work.log"), lines(d / "work-2.log")
    time.sleep(4)
    check(lines(d / "work.log") == stopped, "a deleted worker really stops")
    check(lines(d / "work-2.log") > other and one("work") is None, "work-2 keeps running, work is gone from the list")
    api.must("POST", "/api/tasks/worker/work-2/remove", {"confirm": "work-2"})
    api.must("POST", "/api/tasks/job", {"name": "every-minute", "type": "shell", "dir": str(d), "script": "date >> cron.log", "every": "1m"})
    wait_for(lambda: lines(d / "cron.log") >= 1, "a cron job for every minute really runs", 150, 2)
    runs = lambda n: api.must("GET", f"/api/tasks/job/{n}/runs")["tasks"][0]["runs"]  # noqa: E731
    wait_for(lambda: any(r["state"] == "ok" for r in runs("every-minute")), "its history shows the run")
    api.must("POST", "/api/tasks/job", {"name": "failing", "type": "shell", "dir": str(d), "script": "echo reason-of-failure; exit 3", "every": "1m"})
    wait_for(lambda: any(r["state"] == "failed" and "reason-of-failure" in r["output"] for r in runs("failing")), "the history shows why a cron job failed", 150, 2)
    api.must("POST", "/api/tasks/job/failing/remove", {"confirm": "failing"})
    api.must("POST", "/api/tasks/job/every-minute/remove", {"confirm": "every-minute"})
    api.refused(400, "POST", "/api/tasks/worker", {**ticking("outside"), "dir": "/etc"}, "a folder outside wwwroot is refused")


def firewall(machine, session, api, password):
    print("== Statistics and the WAF", flush=True)
    seen = lambda: {(h["site"], h["rule"], h["verdict"]) for h in api.must("GET", "/api/waf?days=1")["recent"]}  # noqa: E731
    waf = api.must("GET", "/api/waf")
    check(waf["on"] is True and all(s["covered"] for s in waf["sites"]), "the installation has set up the WAF, and it covers every site")
    before = api.must("GET", "/api/sites/stays/traffic?days=1")["requests"]
    code = lambda path: machine.request("stays", "GET", path, headers={"User-Agent": "e2e"})[0]  # noqa: E731
    check(code("/.env") != 403 or ("stays", "secret", "block") not in seen(), "a suspicious request is only logged at first")
    wait_for(lambda: ("stays", "secret", "log") in seen(), "it is in the list of the WAF")
    api.must("POST", "/api/sites/stays/waf", {"mode": "block"})
    wait_for(lambda: code("/?q=1+union+select+2") == 403, "the same kind of request is refused in block mode")
    check(NONCE in machine.page("stays"), "an ordinary visit still works")
    check(("stays", "sqli", "block") in seen(), "the refused request is in the list")
    check(api.must("GET", "/api/sites/stays/traffic?days=1")["requests"] > before, "the visits are counted")
    api.refused(400, "POST", "/api/waf/ip", {"action": "block", "ip": "127.0.0.1"}, "this Mac itself cannot be blocked")
    api.must("POST", "/api/waf/ip", {"action": "block", "ip": "203.0.113.0/24", "note": "e2e"})
    check(api.must("GET", "/api/waf")["ips"][0]["ip"] == "203.0.113.0/24", "an address is on the list")
    api.must("POST", "/api/waf/ip", {"action": "remove", "ip": "203.0.113.0/24"})
    d = api.must("GET", "/api/traffic?days=1")
    check(d["views"] > 0 and any(s["site"] == "stays" and s["views"] > 0 for s in d["sites"]), "the page views of all sites are counted")
    check(any(r["path"] == "/.env" for r in d["recent"]) and not any("?" in r["path"] for r in d["recent"]), "the latest requests are listed, without what follows a question mark")
    api.must("POST", "/api/waf/rule", {"action": "add", "kind": "path", "value": "/closed", "sites": ["stays"]})
    wait_for(lambda: code("/CLOSED/x") == 403, "a closed page is refused, whatever its capitals")
    api.must("POST", "/api/waf/rule", {"action": "add", "kind": "ua", "value": "E2E"})
    wait_for(lambda: code("/") == 403, "a blocked browser is refused")
    waf = api.must("GET", "/api/waf?days=1")
    check(all(b["stopped"] > 0 for b in waf["blocks"]) and waf["series"][-1]["stopped"] > 0, "every entry says what it refused, and the chart has it")
    # A visitor of a public site: the tunnel is on this Mac and names the real address.
    visit = lambda path: machine.request("stays", "GET", path, headers={"Accept": "text/html", "Accept-Language": "en", "X-Forwarded-For": "203.0.113.9"})  # noqa: E731
    k, _, body = visit("/closed")
    number = body.split("Request number</dt><dd>")[1][:8]
    check(k == 403 and "You cannot open this page" in body and "MacPanel" not in body, "a refused visitor gets a page with a number, and no word about the panel")
    row = api.must("GET", f"/api/waf/request?id={number}")["row"]
    check(row["ip"] == "203.0.113.9" and row["path"] == "/closed" and row["rule"] == "path", "the number leads to the reason")
    for kind, value, where in (("path", "/closed", ["stays"]), ("ua", "e2e", [])):
        api.must("POST", "/api/waf/rule", {"action": "remove", "kind": kind, "value": value, "sites": where})
    wait_for(lambda: code("/closed") != 403, "and is open again")
    api.must("POST", "/api/sites/stays/maintenance", {"on": True, "note": "Back at <10>"})
    wait_for(lambda: visit("/")[0] == 503 and "Back at &lt;10&gt;" in visit("/")[2], "visitors see the maintenance page with its text")
    check(NONCE in machine.page("stays"), "the owner still opens the site")
    api.must("POST", "/api/sites/stays/pages", {"code": "404", "html": "<h1>gone: {site} $host</h1>"})
    api.must("POST", "/api/sites/stays/maintenance", {"on": False, "note": ""})
    wait_for(lambda: visit("/nothing-here")[2] == f"<h1>gone: stays.{machine.tld} $host</h1>", "a page of the owner is used as it is")
    api.must("POST", "/api/sites/stays/pages", {"code": "404", "html": ""})
    wait_for(lambda: "This page does not exist" in visit("/nothing-here")[2], "and the built-in one is back")
    api.refused(403, "POST", "/api/traffic/clear", {"site": "stays"}, "a token cannot delete visits")
    session.must("POST", "/api/auth/stepup", {"password": password})
    session.must("POST", "/api/traffic/storage", {"keep": 90, "raw": 14})
    check(session.must("GET", "/api/traffic/storage")["keep"] == 90, "the logs are kept longer")
    tried = session.must("POST", "/api/sites/stays/waf/test")
    check(tried["ok"] and tried["checks"] and {c["result"] for c in tried["checks"]} == {"stopped"}, f"the examples of attacks are all stopped ({tried['checks']})")
    session.must("POST", "/api/traffic/clear", {"site": "stays"})
    check(api.must("GET", "/api/sites/stays/traffic?days=1")["requests"] == 0, "the visits of one site are deleted")
    check(NONCE in machine.page("stays"), "and the site still answers")
    wait_for(lambda: api.must("GET", "/api/sites/stays/traffic?days=1")["requests"] > 0, "new visits are counted from the start")


# The few commands of Laravel's artisan that a deploy uses, on a real database.
ARTISAN = """<?php
$e = parse_ini_file(__DIR__ . '/.env', false, INI_SCANNER_RAW);
if ($argv[1] === 'migrate:status') { echo "2026_x ... Pending\\n"; exit; }
$p = new PDO("mysql:host=127.0.0.1;port={$e['DB_PORT']};dbname={$e['DB_DATABASE']}", $e['DB_USERNAME'], trim($e['DB_PASSWORD'], '"'));
if ($argv[1] === 'seed') { $p->exec('CREATE TABLE before_deploy(x INT)'); $p->exec('INSERT INTO before_deploy VALUES (42)'); }
if ($argv[1] === 'migrate') { $p->exec('DROP TABLE before_deploy'); $p->exec('CREATE TABLE after_deploy(x INT)'); }
if ($argv[1] === 'tables') { echo implode(',', $p->query('SHOW TABLES')->fetchAll(PDO::FETCH_COLUMN)); }
"""


def deploys(machine, api, php, eng):
    print("== Deploy, and going back", flush=True)
    up, d = WWW.parent / "e2e-upstream", WWW / "deployed"
    git = lambda cwd, *x: subprocess.run(["git", "-c", "user.name=e2e", "-c", "user.email=e2e@example.invalid", *x], cwd=cwd, check=True, capture_output=True)  # noqa: E731

    def push(body):
        (up / "public/index.php").write_text(f"<?php {body}")
        git(up, "add", "-A")
        git(up, "commit", "-q", "-m", body[:20])

    (up / "public").mkdir(parents=True)
    git(up, "init", "-q", "-b", "main")
    (up / ".gitignore").write_text(".env\n")
    (up / "artisan").write_text(ARTISAN)
    push(f"echo 'one {NONCE}';")
    git(WWW, "clone", "-q", str(up), str(d))
    api.must("POST", "/api/sites", {"name": "deployed", "target": str(d / "public"), "php": php})
    wait_for(lambda: f"one {NONCE}" in machine.page("deployed"), "the first version is served")
    run = lambda *steps: api.must("POST", "/api/sites/deployed/deploy", {"steps": list(steps)})  # noqa: E731
    history = lambda: api.must("GET", "/api/sites/deployed/deploy/history")["runs"]  # noqa: E731
    push("http_response_code(500); echo 'broken';")
    try:
        run("git_pull", "fpm_restart")
    except Failed as e:
        check("HTTP 500" in str(e), "a deploy that breaks the site fails")
    else:
        raise Failed("a deploy that breaks the site was called a success")
    wait_for(lambda: f"one {NONCE}" in machine.page("deployed"), "and the previous version is served again")
    check(history()[0]["status"] == "undone", "the history says that it was put back")
    push(f"echo 'three {NONCE}';")
    tables = lambda: subprocess.run([f"/opt/homebrew/opt/php@{php}/bin/php", "artisan", "tables"], cwd=d, capture_output=True, text=True, check=True).stdout  # noqa: E731
    if eng:
        (d / ".env").write_text("APP_NAME=e2e\n")
        api.must("POST", "/api/db", {"name": "deployed", "engine": eng, "env": str(d / ".env")})
        subprocess.run([f"/opt/homebrew/opt/php@{php}/bin/php", "artisan", "seed"], cwd=d, check=True)
        check(tables() == "before_deploy", "the project uses its database")
    run("git_pull", *(["artisan_migrate"] if eng else []), "fpm_restart")
    wait_for(lambda: f"three {NONCE}" in machine.page("deployed"), "a good deploy is served")
    last = history()[0]
    check(last["can"] and bool(last["db"]) == bool(eng), "it can be taken back, and the database was copied")
    api.must("POST", "/api/sites/deployed/deploy/rollback", {"id": last["id"], "what": "code"})
    wait_for(lambda: f"one {NONCE}" in machine.page("deployed"), "undoing a deploy serves the version of before")
    if eng:
        check(tables() == "after_deploy", "the database stays as it is")
        api.must("POST", "/api/sites/deployed/deploy/rollback", {"id": last["id"], "what": "database"})
        check(tables() == "before_deploy", "until its copy is restored as well")
        api.must("POST", f"/api/db/{eng}/deployed/drop", {"confirm": "deployed"})
    api.must("POST", "/api/sites/deployed/remove", {"confirm": "deployed"})
    shutil.rmtree(up)


APP_ENV = "GREETING=\nSESSION_SECRET=\nDATABASE_URL=postgres://user:pass@localhost:5432/app\n"
# Small apps as somebody could have them already. Each says its greeting and the name of its database, both from .env.
APPS = {
    "node": {
        "package.json": '{"name": "own-node", "private": true, "scripts": {"start": "node server.js"}}\n',
        "server.js": """const db = process.env.DATABASE_URL.split("?")[0].split("/").pop();
require("http").createServer((q, s) => s.end(`node one ${process.env.GREETING} db=${db}`)).listen(process.env.PORT, process.env.HOST);
""",
    },
    "go": {
        "go.mod": "module example.invalid/own\n\ngo 1.21\n",
        "main.go": """package main

import (
	"fmt"
	"net/http"
	"os"
	"strings"
)

func main() {
	url, _, _ := strings.Cut(os.Getenv("DATABASE_URL"), "?")
	http.HandleFunc("/", func(w http.ResponseWriter, _ *http.Request) {
		fmt.Fprintf(w, "go one %s db=%s", os.Getenv("GREETING"), url[strings.LastIndex(url, "/")+1:])
	})
	panic(http.ListenAndServe(os.Getenv("HOST")+":"+os.Getenv("PORT"), nil))
}
""",
    },
    "python": {
        "requirements.txt": "fastapi\nuvicorn\n",
        "main.py": """import os

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse

app = FastAPI()


@app.get("/", response_class=PlainTextResponse)
def front():
    return f"python one {os.environ['GREETING']} db={os.environ['DATABASE_URL'].split('?')[0].split('/')[-1]}"
""",
    },
}


def apps(machine, api, eng):
    """Projects that exist already become a site with their own process, from what the panel finds in the folder."""
    print("== Install apps that exist already", flush=True)
    names = lambda: {s["name"] for s in api.must("GET", "/api/sites")["sites"]}  # noqa: E731
    workers = lambda: {t["name"] for t in api.must("GET", "/api/tasks/worker")["tasks"]}  # noqa: E731
    git = lambda cwd, *x: subprocess.run(["git", "-c", "user.name=e2e", "-c", "user.email=e2e@example.invalid", *x], cwd=cwd, check=True, capture_output=True)  # noqa: E731
    up, secret = WWW.parent / "e2e-app", f"hidden-{NONCE}"

    def install(n):
        found = api.must("GET", f"/api/sites/app?folder={n}")
        want = {k: found[k] for k in ("kind", "runtime", "build", "run")}
        return found, api.must("POST", "/api/sites/app", {**want, "name": n, "folder": n, "env": {"GREETING": f"hello {NONCE}", "SESSION_SECRET": secret}, "db": eng})

    for kind, files in APPS.items():
        n = f"own-{kind}"
        up.mkdir()
        git(up, "init", "-q", "-b", "main")
        for f, text in {**files, ".env.example": APP_ENV, ".gitignore": ".env\nnode_modules\n.venv\n__pycache__\n"}.items():
            (up / f).write_text(text)
        git(up, "add", "-A")
        git(up, "commit", "-q", "-m", "one")
        git(WWW, "clone", "-q", str(up), n)
        found, job = install(n)
        check(found["ok"] and found["kind"] == kind, f"{n}: the panel sees what it is")
        says = f"hello {NONCE} db={f'own_{kind}' if eng else 'app'}"
        wait_for(lambda: f"{kind} one {says}" in machine.page(n), f"{n} runs with its settings", 60)  # noqa: B023
        env = WWW / n / ".env"
        check(env.stat().st_mode & 0o777 == 0o600 and secret in env.read_text(), f"{n}: its .env is there, only for this account")
        check(secret not in json.dumps(job), f"{n}: the job does not show what was typed")
        code = next(f for f in files if f.startswith(("server", "main")))
        (up / code).write_text(files[code].replace(f"{kind} one", f"{kind} two"))
        git(up, "commit", "-qam", "two")
        steps = [s["id"] for s in api.must("GET", f"/api/sites/{n}/deploy")["steps"] if s["on"]]
        api.must("POST", f"/api/sites/{n}/deploy", {"steps": steps})
        wait_for(lambda: f"{kind} two {says}" in machine.page(n), f"{n}: a deploy with the ticked steps serves the new version", 60)  # noqa: B023
        shutil.rmtree(up)
    folder("own-broken", "package.json", APPS["node"]["package.json"])
    folder("own-broken", "server.js", "console.log(process.env.SESSION_SECRET); process.exit(3);\n")
    folder("own-broken", ".env.example", APP_ENV)
    try:
        install("own-broken")
    except Failed as e:
        check(secret not in str(e), "an app that stops by itself fails, without showing its secret")
    else:
        raise Failed("an app that stops by itself was called a success")
    check("own-broken" not in names() | workers() and (WWW / "own-broken/server.js").exists(), "nothing of it is left but the code")
    for kind in APPS:
        api.must("POST", f"/api/sites/own-{kind}/remove", {"confirm": f"own-{kind}"})
        if eng:
            api.must("POST", f"/api/db/{eng}/own_{kind}/drop", {"confirm": f"own_{kind}"})
    check(not {f"own-{k}" for k in APPS} & (names() | workers()), "deleting the sites also stops the apps")


def roles(machine, session, password):
    print("== Roles", flush=True)
    first, second = "e2e-first-" + NONCE, "e2e-second-" + NONCE
    settings, view = "/api/sites/stays/settings", ["view"]
    session.must("POST", "/api/auth/stepup", {"password": password})
    there = {r["seed"]: r for r in session.must("GET", "/api/roles")["roles"] if r["seed"]}
    check(set(there) == {"manager", "deploy"} and all(r["on"] and not r["users"] for r in there.values()), "the two example roles are there, and nobody has one")
    made = session.must("POST", "/api/roles", {"name": "Watcher", "desc": "", "rights": view})["id"]
    session.refused(409, "POST", "/api/roles", {"name": "watcher", "desc": "", "rights": view}, "a second role with that name")
    session.must("POST", "/api/accounts", {"name": "helper", "role": made, "sites": ["stays"], "dbs": [], "password": first})
    p = Panel(machine)
    p.must("POST", "/api/auth/login", {"name": "helper", "password": first})
    p.refused(403, "GET", settings, None, "a new account has to change its password first")
    p.must("POST", "/api/auth/stepup", {"password": first})
    p.must("POST", "/api/me/password", {"current": first, "new": second})

    def enter():
        p.must("POST", "/api/auth/login", {"name": "helper", "password": second})
        p.must("POST", "/api/auth/stepup", {"password": second})

    enter()
    check([s["name"] for s in p.must("GET", "/api/sites")["sites"]] == ["stays"], "the account sees only the site that was chosen for it")
    p.must("GET", settings)
    for method, path in (("GET", "/api/sites/stays/env"), ("GET", "/api/sites/stays/config"), ("POST", "/api/sites/stays/deploy"), ("GET", "/api/db")):
        p.refused(403, method, path, {}, f"a role that may only look: {method} {path}")
    p.refused(403, "GET", "/api/sites/panel/settings", None, "not the panel")
    for path in ("/api/accounts", "/api/roles"):
        p.refused(403, "GET", path, None, f"not {path}")
    p.refused(403, "POST", "/api/tasks/job", {}, "and no cron jobs")

    session.must("POST", f"/api/roles/{made}", {"name": "Watcher", "desc": "", "rights": ["view", "env"]})
    p.refused(401, "GET", "/api/sites", None, "other rights end the sessions of the role")
    enter()
    p.must("GET", "/api/sites/stays/env")
    session.must("POST", f"/api/roles/{made}/disable")
    p.refused(401, "GET", "/api/sites", None, "so does turning the role off")
    p.refused(401, "POST", "/api/auth/login", {"name": "helper", "password": second}, "and nobody signs in with it")
    session.must("POST", f"/api/roles/{made}/enable")
    enter()
    p.must("GET", settings)
    session.refused(409, "POST", f"/api/roles/{made}/remove", {"confirm": "Watcher"}, "a role that is in use is not deleted")
    session.must("POST", "/api/accounts/helper/remove", {"confirm": "helper"})
    check(p("GET", "/api/sites")[0] == 401, "a removed account is signed out")
    session.must("POST", f"/api/roles/{made}/remove", {"confirm": "Watcher"})
    check(made not in {r["id"] for r in session.must("GET", "/api/roles")["roles"]}, "after that the role can be deleted")


def care(session, api, password, php):
    """Holes in packages, support dates, names in .env, and the weekly summary. lodash 4.17.15 has published holes that 4.17.21 closes."""
    print("== Packages, support dates, .env and the weekly summary", flush=True)
    d = Path(folder("care", "index.html", f"care {NONCE}"))
    url = "https://registry.npmjs.org/lodash/-/lodash-4.17.15.tgz"
    lock = {"name": "care", "lockfileVersion": 3, "packages": {"": {"dependencies": {"lodash": "4.17.15"}}, "node_modules/lodash": {"version": "4.17.15", "resolved": url}}}
    (d / "package-lock.json").write_text(json.dumps(lock))
    (d / ".env.example").write_text("APP_NAME=\nMAIL_HOST=x\n")
    (d / ".env").write_text(f"APP_NAME={NONCE}\n")
    api.must("POST", "/api/sites", {"name": "care", "target": str(d)})
    keys = session.must("GET", "/api/sites/care/env/keys")
    check(keys["missing"] == ["MAIL_HOST"] and NONCE not in json.dumps(keys), "a missing setting is named, and no value is shown")
    found = next(p for p in session.must("GET", "/api/pkgs/audit?fresh=1")["projects"] if p["path"].endswith("/care"))
    npm = found["checks"][0]
    if "belum terpasang" in npm["error"]:
        print("  --  npm is not installed here, so its packages were not checked", flush=True)
    else:
        check(not npm["error"] and [r["name"] for r in npm["rows"]] == ["lodash"], f"the holes in an old package are found ({npm['error'] or npm['rows'][0]['n']})")
    session.must("POST", "/api/pkgs/audit/mute", {"path": found["path"], "on": True})
    check(next(p for p in session.must("GET", "/api/pkgs/audit")["projects"] if p["path"] == found["path"])["muted"], "its reminder can be turned off")
    rows = session.must("GET", "/api/support")["rows"]
    check(not php or any(r["kind"] == "php" and r["cycle"] == php and r["eol"] for r in rows), "the support dates know the installed PHP")
    session.must("POST", "/api/auth/stepup", {"password": password})
    week = session.must("GET", "/api/notify/weekly?preview=1")
    check(not week["on"] and week["body"].count("\n") >= 2 and "push." not in week["body"], "the weekly summary can be read before it is turned on")
    session.refused(400, "POST", "/api/notify/weekly/send", {}, "and is not sent without a channel")
    session.must("POST", "/api/sites/care/remove", {"confirm": "care"})
    shutil.rmtree(d)


def guarded(session, port):
    """What stands between a visitor from the internet and an open site: the password, the automatic blocking and the maintenance page of the emergency mode."""

    def visit(path="/", ip="203.0.113.50", login=""):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            c.request("GET", path, headers={"CF-Connecting-IP": ip, "X-Forwarded-Proto": "https", **({"Authorization": "Basic " + base64.b64encode(login.encode()).decode()} if login else {})})
            r = c.getresponse()
            return r.status, r.read().decode(errors="replace")
        finally:
            c.close()

    at_home = lambda: NONCE in session.machine.page("shown")  # noqa: E731
    secret = secrets.token_hex(8)
    session.refused(422, "POST", "/api/sites/shown/public/auth", {"on": True}, "a password at the public address needs somebody who knows one")
    session.must("POST", "/api/sites/shown/auth/users", {"user": "guest", "password": secret})
    session.must("POST", "/api/sites/shown/public/auth", {"on": True})
    wait_for(lambda: visit()[0] == 401, "the public address asks for a password")
    check(NONCE in visit(login=f"guest:{secret}")[1] and at_home(), "it opens with the password, and the address in the home network does not ask")
    session.must("POST", "/api/sites/shown/public/auth", {"on": False})
    wait_for(steady(lambda: visit()[0] == 200), "without it everybody gets in again")

    banned = lambda: [b["ip"] for b in session.must("GET", "/api/waf")["auto"]["bans"]]  # noqa: E731
    for i in range(25):
        visit(f"/shop{i}/.env")
    wait_for(lambda: banned() == ["203.0.113.50"], "whoever keeps attacking is blocked without anybody doing something", 60)
    soon(lambda: visit()[0] == 403 and visit(ip="203.0.113.51")[0] == 200 and at_home(), "that address gets nothing any more, the others do")
    session.must("POST", "/api/waf/auto/release", {"ip": "203.0.113.50", "then": ""})
    wait_for(lambda: visit()[0] == 200 and not banned(), "a mistake can be undone")
    kinds = lambda: sorted(e["kind"] for e in session.must("GET", "/api/waf/events?days=1")["events"] if e["ip"] == "203.0.113.50")  # noqa: E731
    soon(lambda: kinds() == ["block", "release"], "the history has both")

    session.must("POST", "/api/public/emergency", {"level": "maint"})
    soon(lambda: visit()[0] == 503 and at_home(), "in the emergency mode visitors get the maintenance page, the home network the site")
    session.must("POST", "/api/public/emergency", {"level": "off"})
    wait_for(steady(lambda: visit()[0] == 200), "and it is over at once")


def forms(session, port):
    """What visitors send in forms: noted from the moment the site is open, refused once the owner chooses that, and whoever tries one thing after the other is blocked.

    What looks like an attack here are the samples of `macpanel waf test`, which do nothing anywhere."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "cli"))
    from labcli import waf

    tries = [waf.SAMPLES[k][0] for k in ("sqli", "xss", "traversal", "code")]

    def ask(method, path, ip, body=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            head = {"Host": "shown.example.com", "CF-Connecting-IP": ip, "X-Forwarded-Proto": "https"}
            c.request(method, path, body, head | ({"Content-Type": "application/x-www-form-urlencoded"} if body else {}))
            return c.getresponse().status
        finally:
            c.close()

    send = lambda text, ip="203.0.113.60": ask("POST", "/", ip, f"message={text}")  # noqa: E731

    state = lambda: session.must("GET", "/api/sites/shown/waf/body")  # noqa: E731
    # Only of this form: `guarded` opens the site by its IP address, which is on the list as well.
    seen = lambda: [g for g in state()["found"] if (g["page"], g["field"]) == ("/", "message")]  # noqa: E731
    first = state()
    check(first["running"] and first["site"]["mode"] == "log" and first["site"]["public"], "the program that looks at forms runs as soon as a site is open, and only notes")
    check(send("hello") == 405 and send(tries[0]) == 405, "every request reaches the site, which is a page without forms")
    wait_for(lambda: [(g["kind"], g["result"], g["n"]) for g in seen()] == [("sqli", "would", 1)], "what looks like an attack is on the list, and the other request is not")
    session.must("POST", "/api/sites/shown/waf/body", {"mode": "block"})
    soon(lambda: send(tries[0]) == 403 and send("hello") == 405, "then it is refused, and nothing else is")

    rules = seen()[0]["rules"]
    entry = [{"rule": r, "page": "/", "field": "message"} for r in rules]
    for x in entry:
        session.must("POST", "/api/sites/shown/waf/body/allow", x)
    soon(lambda: send(tries[0]) == 405 and send(tries[1]) == 403, "what the owner allows passes, the rest does not")
    for x in entry:
        session.must("POST", "/api/sites/shown/waf/body/revoke", x)
    soon(lambda: send(tries[0]) == 403, "and it is refused again without the permission")

    uid = f"gui/{os.getuid()}/com.macminiops.inspect"
    subprocess.run(["launchctl", "kill", "SIGKILL", uid], check=True)
    check(send("hello") == 405, "the site stays open while the program is gone")
    wait_for(lambda: send(tries[0]) == 403, "and the program comes back by itself", 60)

    bans = lambda: [b["ip"] for b in session.must("GET", "/api/waf")["auto"]["bans"]]  # noqa: E731
    session.must("POST", "/api/sites/shown/waf/body", {"mode": "log"})
    session.must("POST", "/api/waf/auto", {"limit": 10})
    for i in range(6):
        ask("GET", f"/old{i}/.env", "203.0.113.61")
    for t in tries:
        send(t, "203.0.113.61")
    wait_for(lambda: "203.0.113.61" in bans(), "what somebody tries in a form counts for the automatic blocking, also while it is only noted", 60)
    history = lambda: [e for e in session.must("GET", "/api/waf/events?days=1")["events"] if e["ip"] == "203.0.113.61"]  # noqa: E731
    soon(history, "the history has it as well, once nginx has loaded the list")
    [ban] = history()
    fields = [s.get("field") for s in ban["signs"] if s["what"] == "form"]
    check(ban["n"] == 10 and fields == ["message"] * 4, f"without the four forms it would not have been enough, and the history names the field ({ban['n']}, {fields})")
    soon(lambda: send("hello", "203.0.113.61") == 403 and send("hello", "203.0.113.62") == 405, "that address gets nothing any more, the others do")
    session.must("POST", "/api/waf/auto/release", {"ip": "203.0.113.61", "then": ""})
    wait_for(lambda: send("hello", "203.0.113.61") == 405, "a mistake can be undone")
    session.must("POST", "/api/waf/auto", {"limit": 20})


def attacked(session, port):
    """A site under attack: a browser has to pass a check first, and the addresses on a list of known bad ones get nothing."""

    def ask(path="/", ip="203.0.113.70", cookie="", body=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            head = {"Accept": "text/html", "CF-Connecting-IP": ip, "X-Forwarded-Proto": "https", **({"Cookie": cookie} if cookie else {})}
            c.request("POST" if body else "GET", path, body, head)
            r = c.getresponse()
            return r.status, r.headers, r.read().decode(errors="replace")
        finally:
            c.close()

    def solve(ip="203.0.113.70"):
        """What the script of the check page does."""
        q = json.loads(ask("/.macpanel/check", ip)[2])
        n = 0
        while int.from_bytes(hashlib.sha256(f"{q['c']}:{n}".encode()).digest()[:4], "big") >> (32 - q["b"]):
            n += 1
        code, head, _ = ask("/.macpanel/check", ip, body=json.dumps({"c": q["c"], "n": n}))
        cookies = "; ".join(x.split(";")[0] for x in head.get_all("Set-Cookie") or [])
        check(code == 200 and "mp_pass=" in cookies, f"the right answer is worth a pass ({code})")
        return cookies

    held = lambda *a: (r := ask(*a))[0] == 503 and r[1]["X-MacPanel-Check"] == "1"  # noqa: E731
    state = lambda: session.must("GET", "/api/sites/shown/attack")  # noqa: E731
    check(ask()[0] == 200 and not state()["on"], "before that everybody sees the site")
    session.must("POST", "/api/sites/shown/attack/free", {"pages": ["/open"]})
    session.must("POST", "/api/sites/shown/attack", {"on": True, "for": "1h"})
    now = state()
    check(now["on"] and now["page"] and not now["down"] and now["free"] == ["/open"] and 3000 < now["until"] - time.time() <= 3600, f"it is on for an hour ({now})")
    wait_for(steady(held), "a browser without a pass gets the check page")
    check(ask("/open/hook")[0] == 404 and NONCE in session.machine.page("shown"), "an excluded address and the home network get the site")
    cookies = solve()
    check(NONCE in ask(cookie=cookies)[2] and held("/", "203.0.113.71", cookies), "with a pass the site opens, and for another visitor that pass is worth nothing")
    check(state()["passed"] == 1, "the panel counts who passed")
    subprocess.run(["launchctl", "kill", "SIGKILL", f"gui/{os.getuid()}/com.macminiops.inspect"], check=True)
    check(NONCE in ask(cookie=cookies)[2], "who has a pass notices nothing while the program is gone")
    wait_for(lambda: ask("/.macpanel/check")[0] == 200 and held(), "and the program comes back by itself", 90)
    solve("203.0.113.72")
    session.must("POST", "/api/sites/shown/attack", {"on": False})
    wait_for(steady(lambda: NONCE in ask()[2]), "turned off, everybody sees the site again")
    session.must("POST", "/api/sites/shown/attack/free", {"pages": []})

    code, r = session("POST", "/api/waf/lists", {"on": True, "sources": ["spamhaus"]})
    check(code == 202, f"the download runs in the background ({code} {str(r)[-300:]})")
    job = r["job"]
    while r.get("status") not in FINISHED:
        time.sleep(1)
        r = session("GET", f"/api/jobs/{job}")[1]
    lists = session.must("GET", "/api/waf/lists")
    if not lists["on"]:  # the source can refuse the address of a runner
        print(f"  --  the list could not be downloaded, so it was not tested: {r.get('output', '')[-200:]}", flush=True)
        return
    kept = (WWW.parent / "server/nginx/guard/lists/spamhaus.txt").read_text().splitlines()
    bad = next(x for x in kept if x[:1].isdigit() and ":" not in x).split("/")[0]
    check(lists["sources"][0]["count"] > 1000 and lists["sources"][0]["credit"], "the list is there, with the name of its source")
    wait_for(steady(lambda: ask("/", bad)[0] == 403), "an address on it gets nothing")
    check(ask()[0] == 200 and NONCE in session.machine.page("shown"), "everybody else does")
    session.must("POST", "/api/waf/ip", {"action": "allow", "ip": bad})
    wait_for(lambda: ask("/", bad)[0] == 200, "what the owner allows passes")
    session.must("POST", "/api/waf/lists", {"on": False})
    other = str(int(bad.split(".")[0])) + "." + ".".join(bad.split(".")[1:3]) + ".9"
    wait_for(lambda: ask("/", other)[0] == 200, "turned off, nobody is refused for it")
    session.must("POST", "/api/waf/ip", {"action": "remove", "ip": bad})


def public(session, api, password):
    """A real Cloudflare tunnel: its time limit changes without a new address, and without a limit it comes back after a restart of the Mac."""
    print("== Public access", flush=True)
    if not session.machine.ctx:  # --mock
        return
    subprocess.run(["brew", "install", "-q", "cloudflared"], check=True)
    d = folder("shown", "index.html", f"shown {NONCE}")
    api.must("POST", "/api/sites", {"name": "shown", "target": d})
    session.must("POST", "/api/auth/stepup", {"password": password})
    Path(d, "backup.sql").write_text("-- made up")
    found = {x["id"]: (x["level"], x["detail"]) for x in session.must("GET", "/api/sites/shown/public/check")["items"]}
    check(found["files"] == ("bad", "backup.sql") and found["waf"] == ("warn", "log"), "the check before opening names the forgotten file and the WAF that only logs")
    Path(d, "backup.sql").unlink()
    code, r = session("POST", "/api/sites/shown/public/on", {"ttl_min": 60, "ack": True})
    if "tidak mendapat alamat publik" in json.dumps(r, ensure_ascii=False):
        print("  --  Cloudflare gave no address, so the tunnel was not tested", flush=True)
    else:
        check(code == 200 and r.get("status", "ok") == "ok", f"the site is open ({code} {str(r)[-300:] if code != 200 else ''})")
        now = lambda: session.must("GET", "/api/sites/shown/public")["tunnel"]
        first = now()
        check(first["url"] and first["adjustable"] and not first["forever"], "it has an address and a time limit")
        state = Path.home() / ".config/macminiops/public/shown.json"
        port = json.loads(state.read_text())["port"]
        page = subprocess.run(["curl", "-fsS", f"http://127.0.0.1:{port}/"], capture_output=True, text=True).stdout
        check(NONCE in page, "its listener shows the site")
        session.must("POST", "/api/sites/shown/public/time", {"ttl_min": 480})
        check(now()["url"] == first["url"] and now()["seconds_left"] > 7 * 3600, "more time, same address")
        session.must("POST", "/api/sites/shown/public/time", {"forever": True})
        check(now()["url"] == first["url"] and now()["forever"], "no time limit, same address")
        guarded(session, port)
        forms(session, port)
        attacked(session, port)
        # What a restart of the Mac does: the job gets a signal and is gone, the files stay.
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/com.macminiops.public.shown"], check=False)
        wait_for(lambda: not now()["active"], "the tunnel is gone, the site is still on the list")
        state.write_text(json.dumps({**json.loads(state.read_text()), "started": int(time.time()) - 3600}))
        subprocess.run(["macpanel", "public", "resume"], check=True)
        wait_for(lambda: now()["url"] not in ("", first["url"]), "it is back with a new address", 120)
        second = now()["url"]
        session.must("POST", "/api/public/emergency", {"level": "cut"})
        check(not now()["active"] and session.must("GET", "/api/public/emergency")["level"] == "cut", "the emergency mode cuts the tunnel")
        subprocess.run(["macpanel", "public", "resume"], check=False)
        check(not now()["active"], "and nothing brings it back while it is on")
        check(NONCE in session.machine.page("shown"), "the address in the home network still works")
        session.must("POST", "/api/public/emergency", {"level": "off"})
        wait_for(lambda: now()["url"] not in ("", second), "afterwards it comes back by itself", 120)
        session.must("POST", "/api/sites/shown/public/off")
        check(now() is None and not state.exists(), "closed for good")
        gone = subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/com.macminiops.inspect"], capture_output=True, check=False).returncode != 0
        check(gone, "and the program that looks at forms has stopped with it")
    session.must("POST", "/api/sites/shown/remove", {"confirm": "shown"})
    shutil.rmtree(d)
    subprocess.run(["brew", "uninstall", "-q", "cloudflared"], check=True)


PROBE = """<?php
$can = [];
foreach (['private' => '%s/letter.txt', 'own' => __DIR__ . '/../files/photo.txt'] as $k => $f) $can[$k] = @file_get_contents($f) !== false;
echo json_encode(['site' => getenv('MACPANEL_SITE') ?: ''] + $can);
"""


def isolated(machine, session, api, password, php):
    """A PHP site in a box of its own: what its code can still read, what nginx serves of its folder, and that saving its settings leaves it there. The site stays
    for the uninstall steps in e2e.yml."""
    print("== Isolated site", flush=True)
    if not php or not machine.ctx:  # --mock
        return
    private = Path.home() / "e2e-private"
    private.mkdir()
    (private / "letter.txt").write_text(f"private {NONCE}")
    d = Path(folder("boxed/public", "index.php", PROBE % private))
    folder("boxed/files", "photo.txt", f"photo {NONCE}")
    (d / "out").symlink_to(private)
    (d / "files").symlink_to("../files")
    api.must("POST", "/api/sites", {"name": "boxed", "target": str(d), "php": php})

    def says():
        try:
            return json.loads(machine.page("boxed"))
        except ValueError:
            return {}

    state = lambda: session.must("GET", "/api/sites/boxed/isolate")  # noqa: E731
    served = lambda path, text: f"{text} {NONCE}" in machine.request("boxed", "GET", path)[2]  # noqa: E731
    wait_for(lambda: says() == {"site": "", "private": True, "own": True}, "the code of an ordinary site can read every file of this account")
    check(served("/out/letter.txt", "private") and served("/files/photo.txt", "photo"), "and nginx follows every link in its folder")
    session.must("POST", "/api/auth/stepup", {"password": password})
    session.must("POST", "/api/sites/boxed/isolate/on")
    inside = {"site": "boxed", "private": False, "own": True}
    held = lambda: says() == inside and not served("/out/letter.txt", "private") and served("/files/photo.txt", "photo")  # noqa: E731
    check(held() and state()["state"] == "on", "isolated: only its own folder, for its code and for nginx")
    wait_for(lambda: any(r["what"].endswith("e2e-private/letter.txt") for r in (state()["denied"] or {"rows": []})["rows"]), "the panel names the file that was refused", 90, 3)

    model = session.must("GET", "/api/sites/boxed/settings")["model"]
    session.must("POST", "/api/sites/boxed/settings", {**model, "max_body_mb": 77})
    wait_for(held, "saving its settings in the panel leaves it isolated")
    session.must("POST", "/api/sites/boxed/isolate/allow", {"kind": "read", "what": str(private)})
    check(says()["private"] and not served("/out/letter.txt", "private"), "a folder that was allowed can be read by its code, and is still not served")
    session.must("POST", "/api/sites/boxed/isolate/revoke", {"kind": "read", "what": str(private)})
    check(held(), "and is closed again")
    session.refused(400, "POST", "/api/sites/boxed/isolate/allow", {"kind": "read", "what": "../e2e-private"}, "a path that is not whole is refused")
    try:
        session.must("POST", "/api/sites/boxed/isolate/allow", {"kind": "read", "what": str(Path.home() / ".config/macminiops")})
        never = False
    except Failed as e:
        never = "tidak pernah bisa diizinkan" in str(e)
    check(never and held(), "the secrets of the panel can never be allowed")
    session.must("POST", "/api/sites/boxed/isolate/off")
    check(says() == {"site": "", "private": True, "own": True} and state()["state"] == "off", "turned off, it runs as before")
    session.must("POST", "/api/sites/boxed/isolate/on")
    check(held(), "and it can be isolated again")


def extra_folder(session, api, password):
    """A folder outside MacPanel with a repository that was never sent anywhere."""
    d = Path.home() / "e2e work"
    d.mkdir()
    (d / "note.txt").write_text(NONCE)
    git = ["git", "-C", str(d), "-c", "user.name=e2e", "-c", "user.email=e2e@example.com"]
    for c in (["init", "-q"], ["add", "."], ["commit", "-q", "-m", "one"]):
        subprocess.run([*git, *c], check=True)
    session.must("POST", "/api/auth/stepup", {"password": password})
    session.must("POST", "/api/backups/folders", {"path": d.name, "action": "add"})
    check([f["path"] for f in api.must("GET", "/api/backups/folders")["folders"]] == [d.name], "the extra folder is in the list")
    api.refused(400, "POST", "/api/backups/folders", {"path": "../x", "action": "add"}, "a path that leads out of the home folder is refused")
    shown = {f["name"]: f["why"] for f in session.must("GET", "/api/backups/folders/browse")["folders"]}
    check(shown.get(d.name) and "Library" not in shown, "the picker shows why it cannot be added twice, and hides Library")
    repo = {r["path"]: r for r in api.must("GET", "/api/repos?fresh=1")["repos"]}.get(f"~/{d.name}")
    check(repo and repo["commits"] == 1 and not repo["remote"], "its commit is reported as existing only on this Mac")
    rows = {r["name"]: r for r in session.must("GET", "/api/sys/folder?path=~")["rows"]}
    check(rows.get(d.name, {}).get("files", 0) > 1, "the space in the home folder is listed")
    return d


def drill(session, api, made, extra, eng):
    """The restore test on a real backup: it proves the backup and leaves nothing behind."""
    check("folders.tar.gz" in made["files"], "the extra folder has its own archive")
    found = api.must("GET", f"/api/backups/ls?name={made['name']}&part=folders&prefix=")
    check([e["name"] for e in found["entries"]] == [extra.name], "the extra folder can be browsed in the backup")
    session.must("POST", "/api/restore/drill", {"name": made["name"]})
    last = api.must("GET", "/api/restore/drill")["last"]
    parts = {p["id"]: p for p in last["parts"]}
    check(last["ok"] and last["backup"] == made["name"], "the restore test passed")
    check({"files", "sites", "folders", "config", "panel"} <= set(parts), "every part of the backup was tested")
    if eng:
        check(parts[eng]["n"] >= 1 and not parts[eng].get("skip"), f"the {eng} dump was loaded into a server of its own")
    check(not list((WWW.parent / "backup/.work").glob("drill-*")), "no work files are left")
    session.must("POST", "/api/backups/folders", {"path": extra.name, "action": "remove"})
    shutil.rmtree(extra)


def restore(machine, session, api, password, eng, key):
    print("== Back up, delete, then restore from the panel", flush=True)
    d = Path(folder("restored", "index.html", f"restored {NONCE}"))
    (d / ".env").write_text("NOTE=test\n")
    api.must("POST", "/api/sites", {"name": "restored", "target": str(d)})
    api.must("POST", "/api/tasks/job", {"name": "restored", "type": "shell", "dir": str(d), "script": "date >> cron.log", "every": "1h"})
    if eng:
        api.must("POST", "/api/db", {"name": "restored", "engine": eng, "env": str(d / ".env")})
    env = (d / ".env").read_text()
    extra = extra_folder(session, api, password)
    old = {b["name"] for b in api.must("GET", "/api/backups")["backups"]}
    api.must("POST", "/api/backups/run")
    new = [b for b in api.must("GET", "/api/backups")["backups"] if b["name"] not in old]
    check(len(new) == 1 and new[0]["size"] > 0, "the new backup is in the list and is not empty")
    drill(session, api, new[0], extra, eng)
    api.must("POST", "/api/tasks/job/restored/remove", {"confirm": "restored"})
    api.must("POST", "/api/sites/restored/remove", {"confirm": "restored"})
    if eng:
        api.must("POST", f"/api/db/{eng}/restored/drop", {"confirm": "restored"})
    shutil.rmtree(d)
    check(not machine.page("restored"), "the site, database, cron job and folder are gone")
    body = {"loc": new[0]["loc"], "name": new[0]["name"], "key": key, "sites": ["restored"], "tasks": ["com.lab.job.restored"]}
    if eng:
        body["dbs"] = [f"{eng}:restored"]
    api.refused(403, "POST", "/api/restore/run", body, "a token cannot restore")
    session.must("POST", "/api/auth/stepup", {"password": password})
    session.must("POST", "/api/restore/run", body)
    wait_for(lambda: f"restored {NONCE}" in machine.page("restored"), "the restored site opens again")
    check((d / ".env").exists() and (d / ".env").read_text() == env, ".env is back exactly as it was")
    if eng:
        check("restored" in api.must("GET", "/api/db")["databases"][eng], "the database is back")
    cron = {t["name"]: t["status"] for t in api.must("GET", "/api/tasks/job")["tasks"]}
    check(cron.get("restored") == "nonaktif", "the cron job is back and turned off")
    api.must("POST", "/api/tasks/job/restored/enable")
    cron = {t["name"]: t["status"] for t in api.must("GET", "/api/tasks/job")["tasks"]}
    check(cron.get("restored") == "terjadwal", "the cron job can be turned on again")
    api.must("POST", "/api/tasks/job/restored/remove", {"confirm": "restored"})
    api.must("POST", "/api/sites/restored/remove", {"confirm": "restored"})


def sign_out(machine, session, api, token_id):
    print("== Take access away", flush=True)
    session.must("POST", "/api/me/tokens/revoke", {"id": token_id})
    check(api("GET", "/api/sites")[0] == 401, "a revoked token stops working at once")
    session.must("POST", "/api/auth/logout")
    check(session("GET", "/api/me")[0] == 401, "the session is dead after signing out")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--account-file", required=True, help="file with the output of `panel user add` (contains the 2FA key)")
    ap.add_argument("--password-file", required=True, help="file with the password of that account")
    ap.add_argument("--age-key-file", help="age-keygen file that opens the .env files in the backup")
    ap.add_argument("--db", default="", help="the installed database engines, separated by commas")
    ap.add_argument("--php", default="", help="the installed PHP version")
    ap.add_argument("--tld", default="lab")
    ap.add_argument("--mock", metavar="URL", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.mock:
        if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]+", a.mock) or a.mock.endswith(":9100"):
            sys.exit("--mock accepts only a test server on 127.0.0.1, not a real panel")
    elif os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        sys.exit("refused: this script deletes sites and databases. It may only run on a disposable GitHub runner.")
    account = Path(a.account_file).read_text()
    name = re.search(r"^User dibuat: (\S+)", account, re.M)
    secret = re.search(r"secret=([A-Z2-7]+)", account)
    if not name or not secret:
        sys.exit(f"{a.account_file}: not the output of `panel user add`")
    password = Path(a.password_file).read_text().strip()
    engines = [x for x in a.db.split(",") if x]
    machine = Machine(a.tld, a.mock)
    try:
        session, api, token_id = sign_in(machine, name[1], password, secret[1])
        sites(machine, api, a.php)
        install_parts(api, engines)
        databases(api, engines)
        tasks(api)
        firewall(machine, session, api, password)
        if a.php:
            deploys(machine, api, a.php, "mariadb" if "mariadb" in engines else "")
        apps(machine, api, engines[0] if engines else "")
        roles(machine, session, password)
        care(session, api, password, a.php)
        public(session, api, password)
        isolated(machine, session, api, password, a.php)
        restore(machine, session, api, password, engines[0] if engines else "", Path(a.age_key_file).read_text() if a.age_key_file else "")
        sign_out(machine, session, api, token_id)
    except Failed as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
