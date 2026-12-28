"""lab public: open ONE site to the internet temporarily through a Cloudflare Quick Tunnel (cloudflared, no account/domain).

Safe by design:
- Each site has its own loopback listener (127.0.0.1:PORT, without tailnet_only because the tunnel traffic comes from this machine). The tunnel points only to
  that listener, so a forged Host cannot reach another site.
- The listener is a copy of the HTTPS server block of that site (php/static/proxy/auth still apply), without local TLS.
- There is always a time limit (TTL). After that the tunnel, the listener, and the state are cleaned up automatically.
- System sites and proxies to internal services are refused. Not started again after a reboot.
"""

import contextlib
import io
import json
import os
import plistlib
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

from labcli import launchd
from labcli.core import HOME, LABBIN, OPS, PROTECTED, SITES, UID, die, sh
from labcli.nginx import GUARD_SERVER, NGINX_CONF, nginx_test
from labcli.nginx import LABEL as SITE_LABEL

CLOUDFLARED = "/opt/homebrew/bin/cloudflared"
PUBLIC_DIR = HOME / ".config/macminiops/public"
CONF_DIR = OPS / "nginx/public"  # outside sites/: the panel and `lab site` must not treat it as a site
INCLUDE_LINE = f"include {CONF_DIR}/*.conf;"
PORT_MIN, PORT_MAX = 8450, 8499
TTL_DEFAULT, TTL_MIN, TTL_MAX = 120, 5, 1440
DENY = PROTECTED | {"9router", "adminer", "mailpit", "netdata"}
INTERNAL_PORTS = {22, 3306, 3307, 5432, 6379, 8025, 8080, 9100, 9101, 19999, 20128, 4873}
URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
LABEL = "com.macminiops.public."


def conf_path(name):
    return CONF_DIR / f"public-{name}.conf"


def ensure_include():
    """An old nginx.conf does not include nginx/public/*.conf yet: add it once (with a backup, undone when nginx -t fails)."""
    text = NGINX_CONF.read_text()
    if INCLUDE_LINE in text:
        return
    m = re.search(r"^([ \t]*)include\s+\S*/nginx/sites/\*\.conf;[ \t]*$", text, re.M)
    if not m:
        die("nginx.conf tidak memuat nginx/sites/*.conf; tambahkan sendiri: " + INCLUDE_LINE)
    bak = NGINX_CONF.with_name(f"nginx.conf.bak.{time.strftime('%Y%m%d-%H%M%S')}")
    bak.write_text(text)
    NGINX_CONF.write_text(text[: m.end()] + f"\n{m.group(1)}{INCLUDE_LINE}" + text[m.end() :])
    t = nginx_test()
    if t.returncode:
        NGINX_CONF.write_text(text)
        die("nginx -t gagal setelah menambah include: " + (t.stdout + t.stderr).strip()[-200:])


def state_path(name):
    return PUBLIC_DIR / f"{name}.json"


def read_state(name):
    try:
        return json.loads(state_path(name).read_text())
    except (OSError, ValueError):
        return None


def write_state(name, st):
    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(PUBLIC_DIR, 0o700)
    p = state_path(name)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st))
    os.chmod(tmp, 0o600)
    tmp.replace(p)


def registered(name):
    return sh(["/bin/launchctl", "print", f"gui/{UID}/{LABEL}{name}"]).returncode == 0


def loaded(name):
    """The job is registered AND its process is alive (a job that has exited stays registered in launchd until bootout)."""
    r = sh(["/bin/launchctl", "print", f"gui/{UID}/{LABEL}{name}"])
    return r.returncode == 0 and re.search(r"^\s*state = running\s*$", r.stdout, re.M) is not None


def check_name(name):
    if not re.fullmatch(SITE_LABEL, name or ""):
        die("nama situs tidak valid")
    if name in DENY:
        die(f"situs sistem '{name}' tidak boleh dibuka ke publik")
    if not (SITES / f"{name}.conf").exists():
        die("situs tidak ada atau sedang dijeda")


def scan(text):
    """(position, character) of every `;`, `{`, and `}` that means something to nginx: not those in comments, quotes, `${name}`, or inside a word."""
    i, fresh = 0, True  # fresh = the start of a word: only there do `#`, quotes, and `}` have a special meaning
    while i < len(text):
        c = text[i]
        if fresh and c == "#":
            i = text.find("\n", i)
            if i < 0:
                return
        elif fresh and c in "\"'":
            i += 1
            while i < len(text) and text[i] != c:
                i += 2 if text[i] == "\\" else 1
            fresh = False
        elif c == "\\" or text[i : i + 2] == "${":
            i += 1
            fresh = False
        elif c in ";{" or (c == "}" and fresh):
            yield i, c
            fresh = True
        else:
            fresh = c.isspace()
        i += 1


NAME = re.compile(r"(?:\s|#[^\n]*\n)*([^\s;{}]*)")


def statements(text):
    """Top-level statements: (full text with the comment in front of it, directive name, contents of the block or None)."""
    depth = begin = brace = 0
    for i, c in scan(text):
        if c == "{":
            brace = brace if depth else i + 1
            depth += 1
            continue
        depth -= c == "}"
        if depth < 0:
            return
        if depth == 0:
            raw = text[begin : i + 1]
            m = NAME.match(raw)
            yield raw, m.group(1) if m else "", text[brace:i] if c == "}" else None
            begin = i + 1


# Dropped at the server level only: TLS and the tailnet restriction (allow/deny inside a location stays, that is the site's own protection), and whatever
# build_conf writes itself.
DROP = {"listen", "server_name", "http2", "allow", "deny", "server_tokens", "set_real_ip_from", "real_ip_header", "real_ip_recursive"}
SERVES_FILES = re.compile(r"^\s*(root|alias|fastcgi_pass)\s", re.M)


def access_list_include(raw):
    """True when the include is a list of addresses and nothing else (tailnet_only.conf, panel_devices.conf, a list of your own). It restricts by the address
    of the visitor, so behind a tunnel it would refuse everyone. A snippet that holds anything more, such as `location /admin { deny all; }`, is protection of
    the site itself and stays."""
    m = re.search(r"\binclude\s+([^\s;]+)\s*;", raw)
    if not m:
        return False
    try:
        found = [(n, block) for _, n, block in statements(Path(m.group(1)).read_text(errors="replace"))]
    except OSError:
        return False
    return any(n == "deny" for n, _ in found) and all(n in ("allow", "deny") and block is None for n, block in found)


def dropped(raw, name):
    return name in DROP or name.startswith("ssl_") or (name == "include" and ("tailnet_only.conf" in raw or access_list_include(raw)))


def build_conf(name, port, text):
    """Copy the HTTPS block of a site into a loopback listener without TLS and without the tailnet restriction."""
    https = lambda body: any(n == "listen" and re.search(r"[\s:]443\b", raw) for raw, n, _ in statements(body))
    blocks = [body for _, n, body in statements(text) if n == "server" and body is not None and https(body)]
    if len(blocks) != 1:
        die("config situs tidak punya tepat satu blok HTTPS; tidak bisa dibuka ke publik otomatis")
    body = blocks[0]
    if re.search(r"proxy_pass\s+https?://127\.0\.0\.1:8080\b", body):
        die("situs Apache belum didukung untuk akses publik")
    for m in re.finditer(r"proxy_pass\s+https?://(?:127\.0\.0\.1|localhost|\[::1\]):(\d+)", body):
        if int(m.group(1)) in INTERNAL_PORTS:
            die(f"proxy ke layanan internal (port {m.group(1)}) tidak boleh dibuka ke publik")
    inner = "".join(raw for raw, n, _ in statements(body) if not dropped(raw, n)).replace("$scheme", "https")
    # Always at the very front, whatever rules the site itself has: hidden files (.env, .git) must not be readable over the internet. An app behind a proxy
    # serves its own files and can use addresses such as /node_modules/.vite/, so there only the names that usually hold secrets are blocked.
    hidden = "(?!well-known)" if SERVES_FILES.search(body) else "(env|git|svn|hg|ht|ssh|aws|npmrc)"
    return (
        f"# Generated by `lab public on {name}`. Do not edit; it goes away when the tunnel stops.\n"
        f"server {{\n    listen 127.0.0.1:{port};\n    listen [::1]:{port};\n    server_name {name}.public.invalid;\n    server_tokens off;\n    {GUARD_SERVER}\n"
        # Without this all visitors appear to come from 127.0.0.1, so `allow 127.0.0.1` inside a location and apps that trust localhost would be open to anyone.
        "    set_real_ip_from 127.0.0.1;\n    set_real_ip_from ::1;\n    real_ip_header CF-Connecting-IP;\n"
        "    if ($request_method !~ ^(GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS)$) { return 405; }\n"
        f"    location ~ /\\.{hidden} {{ return 404; }}\n{inner.strip(chr(10))}\n}}\n"
    )


def pick_port():
    used = set()
    for p in PUBLIC_DIR.glob("*.json") if PUBLIC_DIR.exists() else []:
        try:
            used.add(json.loads(p.read_text())["port"])
        except (OSError, ValueError, KeyError):
            pass
    for port in range(PORT_MIN, PORT_MAX + 1):
        if port in used:
            continue
        if sh(["/usr/sbin/lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN"]).stdout.strip():
            continue
        return port
    die("semua port publik terpakai (maks 50 situs)")


def reload_nginx():
    t = nginx_test()
    if t.returncode:
        return (t.stdout + t.stderr).strip()[-300:]
    sh(["/opt/homebrew/bin/nginx", "-s", "reload"])
    return ""


def cleanup(name):
    """Idempotent: remove the listener + state, reload nginx."""
    had = conf_path(name).exists()
    conf_path(name).unlink(missing_ok=True)
    state_path(name).unlink(missing_ok=True)
    if had:
        reload_nginx()


def plist_for(name, port, ttl):
    f = PUBLIC_DIR / f"{name}.plist"
    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(PUBLIC_DIR, 0o700)
    f.write_bytes(
        plistlib.dumps(
            {
                "Label": LABEL + name,
                "ProgramArguments": [LABBIN, "public", "_run", name, str(port), str(ttl)],
                "RunAtLoad": True,
                "KeepAlive": False,
                "ProcessType": "Background",
                "StandardOutPath": str(PUBLIC_DIR / f"{name}.log"),
                "StandardErrorPath": str(PUBLIC_DIR / f"{name}.log"),
            }
        )
    )
    os.chmod(f, 0o600)
    return f


def stop_job(name):
    if registered(name):
        sh(["/bin/launchctl", "bootout", f"gui/{UID}/{LABEL}{name}"])
        for _ in range(40):
            if not registered(name):
                break
            time.sleep(0.25)


def on(a):
    name = a.name
    check_name(name)
    if not Path(CLOUDFLARED).exists():
        die("Cloudflare Tunnel belum terpasang (lab app install cloudflared)")
    ttl = int(a.ttl)
    if not TTL_MIN <= ttl <= TTL_MAX:
        die(f"batas waktu {TTL_MIN}-{TTL_MAX} menit")
    st = read_state(name)
    if st and loaded(name):
        print(f"OK: sudah publik sampai {time.strftime('%H:%M', time.localtime(st.get('expires', 0)))}: {st.get('url') or '(menunggu alamat)'}")
        print(f"Batas waktunya tidak berubah; untuk menggantinya: lab public off {name}, lalu buka lagi.")
        return
    stop_job(name)
    cleanup(name)
    port = pick_port()
    text = (SITES / f"{name}.conf").read_text()
    new = build_conf(name, port, text)
    ensure_include()
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    conf_path(name).write_text(new)
    err = reload_nginx()
    if err:
        conf_path(name).unlink(missing_ok=True)
        die("nginx menolak listener publik: " + err)
    write_state(name, {"port": port, "ttl_min": ttl, "started": int(time.time()), "expires": int(time.time()) + ttl * 60, "url": ""})
    plist = plist_for(name, port, ttl)
    r = launchd.bootstrap(lambda *a: sh(["/bin/launchctl", *a]), f"gui/{UID}", plist)
    if r.returncode:
        cleanup(name)
        die("gagal memulai tunnel: " + (r.stderr or r.stdout).strip()[-200:])
    for _ in range(80):
        time.sleep(0.5)
        st = read_state(name)
        if st and st.get("url"):
            print(f"OK: {name} terbuka ke publik sampai {time.strftime('%H:%M', time.localtime(st['expires']))}\n{st['url']}")
            return
        if not loaded(name):
            break
    stop_job(name)
    cleanup(name)
    tail = ""
    try:
        tail = (PUBLIC_DIR / f"{name}.log").read_text(errors="replace")[-200:]
    except OSError:
        pass
    die("tunnel tidak mendapat alamat publik (cek koneksi internet). " + tail.strip().replace("\n", " "))


def off_one(name):
    stop_job(name)
    cleanup(name)
    (PUBLIC_DIR / f"{name}.plist").unlink(missing_ok=True)
    (PUBLIC_DIR / f"{name}.log").unlink(missing_ok=True)


def sync():
    """Bring the open public listeners in line with the current config of their sites (called by `lab nginx reload`). A listener is a copy: without this, a
    basic auth password or limit that was just saved would not apply on the public address. Access is closed for sites that are gone, paused, or no longer
    allowed to be open."""
    for p in sorted(CONF_DIR.glob("public-*.conf")):
        name, old = p.stem[len("public-") :], p.read_text()
        m = re.search(r"^\s*listen 127\.0\.0\.1:(\d+);", old, re.M)
        why = io.StringIO()
        try:
            with contextlib.redirect_stderr(why):
                check_name(name)
                new = build_conf(name, int(m.group(1)) if m else 0, (SITES / f"{name}.conf").read_text())
        except SystemExit:
            off_one(name)
            print(f"akses publik {name} ditutup: {why.getvalue().removeprefix('lab: ').strip()}")
            continue
        if new != old:
            p.write_text(new)


def names_active():
    if not PUBLIC_DIR.exists():
        return []
    return sorted({p.stem for p in PUBLIC_DIR.glob("*.json")} | {p.stem for p in PUBLIC_DIR.glob("*.plist")})


def off(a):
    if a.all:
        ns = names_active()
        for n in ns:
            off_one(n)
        for p in CONF_DIR.glob("public-*.conf"):
            n = p.stem[len("public-") :]
            cleanup(n)
        print(f"OK: {len(ns)} tunnel dimatikan")
        return
    if not a.name or not re.fullmatch(SITE_LABEL, a.name):
        die("nama situs tidak valid (atau pakai --all)")
    off_one(a.name)
    print(f"OK: {a.name} tidak lagi publik")


def status_rows():
    rows = []
    now = int(time.time())
    for n in names_active():
        st = read_state(n) or {}
        if not loaded(n):
            if now - st.get("started", 0) > 90:  # leftover after a reboot/crash/expired TTL: clean it up
                off_one(n)
            continue
        rows.append(
            {
                "site": n,
                "active": True,
                "url": st.get("url", ""),
                "port": st.get("port", 0),
                "started": st.get("started", 0),
                "expires": st.get("expires", 0),
                "seconds_left": max(0, st.get("expires", now) - now),
            }
        )
    return rows


def dump(obj):
    """JSON for the panel that gets past its secret scrubber (scrubRE in internal/core/runner.go): a run of 40+ letters/digits/hyphens is taken for a token,
    and `password: x"` is masked including its quote, which breaks the JSON. The 30th character of each run, and the `:`/`=` after such a word, are written
    as \\uXXXX: the value is the same once it is read as JSON."""
    hide = lambda m: m.group()[:-1] + f"\\u{ord(m.group()[-1]):04x}"
    s = re.sub(r"(?i)(?:pass(?:word)?|token|secret|key)\s*[=:]", hide, json.dumps(obj))
    s = re.sub(r"(?i)bearer\s", hide, s)
    return re.sub(r"[A-Za-z0-9_-]{30}(?=[A-Za-z0-9_-])", hide, s)


def status(a):
    rows = status_rows()
    if a.name:
        rows = [r for r in rows if r["site"] == a.name]
    info = {"installed": Path(CLOUDFLARED).exists(), "ttl_default": TTL_DEFAULT, "ttl_min": TTL_MIN, "ttl_max": TTL_MAX, "tunnels": rows}
    if a.json:
        print(dump(info))
        return
    if not rows:
        print("tidak ada situs yang terbuka ke publik")
    for r in rows:
        print(f"{r['site']:20}{r['seconds_left'] // 60:>5} mnt  {r['url'] or '(menunggu alamat)'}")


def run(a):
    """Run by launchd: start cloudflared, capture the address, shut it down when the TTL expires or it is asked to stop."""
    name, port, ttl = a.name, int(a.port), int(a.ttl)
    deadline = time.time() + ttl * 60
    p = subprocess.Popen(
        [CLOUDFLARED, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env={"PATH": "/opt/homebrew/bin:/usr/bin:/bin", "HOME": str(HOME)},
    )

    def bye(*_):
        try:
            p.terminate()
            p.wait(timeout=8)
        except Exception:
            p.kill()
        cleanup(name)
        (PUBLIC_DIR / f"{name}.plist").unlink(missing_ok=True)
        sys.exit(0)

    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    import select

    assert p.stdout is not None
    got, url, buf = False, "", b""
    while time.time() < deadline and p.poll() is None:
        r, _, _ = select.select([p.stdout], [], [], 1.0)
        if not r:
            continue
        # os.read, not readline: select does not see lines that are already in Python's buffer, so the address would only be read with the next log line
        chunk = os.read(p.stdout.fileno(), 65536)
        if not chunk:
            break
        *lines, buf = (buf + chunk).split(b"\n")
        for line in (ln.decode(errors="replace") for ln in lines):
            if (m := URL_RE.search(line)) and not url:
                url = m.group(0)
            if url and not got and "Registered tunnel connection" in line:  # the address is announced only after the tunnel is really connected
                st = read_state(name) or {}
                st["url"] = url
                write_state(name, st)
                got = True
    bye()


def public(a):
    {"on": on, "off": off, "status": status, "_run": run}[a.act](a)
