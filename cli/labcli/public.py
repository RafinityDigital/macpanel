"""macpanel public: open a site to the internet, at a temporary address (Cloudflare Quick Tunnel: no account, no domain) or at a fixed one below the domain of the
owner (publicdomain.py: domain, login, DNS; publictunnel.py: the one tunnel for all fixed addresses). A site has one of the two at a time.

Safe by design:
- Each site has its own loopback listener (127.0.0.1:PORT, without tailnet_only because the tunnel traffic comes from this machine). The tunnel points only to
  that listener, so a forged Host cannot reach another site.
- The listener is a copy of the HTTPS server block of that site (php/static/proxy/auth still apply), without local TLS.
- There is a time limit (TTL), unless the user asks for none. After the limit the tunnel, the listener, and the state are cleaned up automatically. The tunnel
  process reads the limit from the state every second, so it can be changed without a new tunnel, and the address stays.
- A tunnel with a limit is not started again after a reboot. One without a limit is, by `macpanel public resume` (the panel calls it), and gets a new address.
- System sites and proxies to internal services are refused.
- A fixed address has no limit and comes back by itself after a reboot. It uses the same kind of listener, so everything above applies to it too.
- A visitor over http is sent to https before the site, or the password in front of it, is reached. `macpanel public https` turns that off for one site.
- `macpanel public auth` asks for the password of the site at its public address only. Whatever is damaged or missing keeps it closed.
- Cloudflare often announces a new temporary address only minutes after the tunnel is connected. The time limit starts when the address can be opened.
- `macpanel public emergency` (emergency.py) closes everything at once. While that is `cut`, nothing here starts a tunnel.
- What visitors send in forms is looked at (formset.py), only noted until the owner chooses to refuse as well. Without that program the site is open all the same.
"""

import contextlib
import fcntl
import glob
import io
import json
import os
import plistlib
import re
import select
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

from labcli import attackset, core, formbox, formset, isolaterec, launchd, pages, previewrec, siteroots
from labcli import publicdomain as D
from labcli import publictunnel as T
from labcli.core import HOME, LABBIN, OPS, PROG, PROTECTED, SITES, UID, die, sh, stream
from labcli.nginx import GUARD, GUARD_SERVER, NGINX_CONF, nginx_test
from labcli.nginx import LABEL as SITE_LABEL
from labcli.publictunnel import METRICS_RE, ready
from labcli.undo import hold_signals, stoppable

CLOUDFLARED = "/opt/homebrew/bin/cloudflared"
PUBLIC_DIR = HOME / ".config/macminiops/public"
SETTINGS = GUARD / "guard.json"  # written by waf.py
AUTH_DIR = OPS / "nginx/auth"  # the users of each site; written by the panel
CONF_DIR = OPS / "nginx/public"  # outside sites/: the panel and `macpanel site` must not treat it as a site
INCLUDE_LINE = f"include {CONF_DIR}/*.conf;"
PORT_MIN, PORT_MAX = 8450, 8499
INSIDE = (50, 100)  # a site that refuses forms has a second listener, at a port so much higher; the other one is for when a program has that port
TTL_DEFAULT, TTL_MIN, TTL_MAX = 120, 5, 1440
DENY = PROTECTED | {"9router", "adminer", "mailpit", "netdata"}
INTERNAL_PORTS = {22, 3306, 3307, 5432, 6379, 8025, 8080, 9100, 9101, 19999, 20128, 4873}
URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
RETRY = (15, 30, 60, 120, 300)  # seconds before a tunnel without a time limit is started again, longer after each failure
STEADY = 600  # a tunnel that lasted this long starts again with the shortest wait
PROBE, DEAD = 60, 5  # every minute; five times in a row without a connection while the internet works = this address does not come back
GRACE = 90  # seconds in which a tunnel may still be starting
HURRY = 20  # seconds that `macpanel public on` waits for an address that can be opened; the tunnel goes on by itself
CONNECT = 180  # a tunnel with a time limit that has no connection after this long ends: the limit has not started yet, so nothing else would end it
WAIT = 30 * 60  # the time limit starts after this long, also when the public DNS still does not know the address
BLIND = 120  # or after this long without anybody to ask
GONE = 20  # launchd kills a job that does not stop by itself after about this long
FELLED = 3  # how long a process that was killed may take to disappear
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
        st = json.loads(state_path(name).read_text())
    except (OSError, ValueError):
        return None
    return st if isinstance(st, dict) else None


def write_state(name, st):
    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(PUBLIC_DIR, 0o700)
    p = state_path(name)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st))
    os.chmod(tmp, 0o600)
    tmp.replace(p)


def forever(st):
    return bool(st) and st.get("expires") == 0


@contextlib.contextmanager
def locked():
    """One writer at a time: the tunnel process writes the address while a command changes the time limit."""
    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
    fd = os.open(PUBLIC_DIR, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def update_state(name, **change):
    """Change the state of an open tunnel. None when it was closed in the meantime: a late write must not bring it back."""
    with locked():
        st = read_state(name)
        if st is not None:
            st.update(change)
            write_state(name, st)
        return st


def latest(ttl):
    """The end of a tunnel whose time limit has not started yet: it starts at the latest after WAIT."""
    return until(ttl) + WAIT if ttl else 0


def held(st):
    """The time limit has not started yet, because the address cannot be opened. A tunnel of an older version does not say so: its limit started at once."""
    return st.get("clock", 1) == 0


def over(name):
    """True when the time is up or the access was closed. The state goes in the same step, so a tunnel that is stopping cannot be extended anymore."""
    with locked():
        st = read_state(name)
        if st and (forever(st) or st.get("expires", 0) > time.time()):
            return False
        state_path(name).unlink(missing_ok=True)
        return True


def registered(name):
    return sh(["/bin/launchctl", "print", f"gui/{UID}/{LABEL}{name}"]).returncode == 0


def loaded(name):
    """The job is registered AND its process is alive (a job that has exited stays registered in launchd until bootout)."""
    r = sh(["/bin/launchctl", "print", f"gui/{UID}/{LABEL}{name}"])
    return r.returncode == 0 and re.search(r"^\s*state = running\s*$", r.stdout, re.M) is not None


def ended(name):
    """over(), or every public address was disconnected in the meantime."""
    return D.told_to_stop() or over(name)


def refuse_cut():
    if D.cut():
        die(D.CUT)


def refuse_unfinished(name):
    """A test copy may be public like any site, but not while it is made or removed: removing one closes its address first, and it has to stay closed."""
    if previewrec.is_copy(name) and (previewrec.get(name) or {}).get("state") in (None, "creating", "removing"):
        die("salinan ini belum selesai dibuat atau sedang dihapus")


def check_name(name):
    if not re.fullmatch(SITE_LABEL, name or ""):
        die("nama situs tidak valid")
    if name in DENY:
        die(f"situs sistem '{name}' tidak boleh dibuka ke publik")
    if not (SITES / f"{name}.conf").exists():
        die("situs tidak ada atau sedang dijeda")
    refuse_unfinished(name)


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


def included(raw, base=None):
    """The files that an `include` loads. It can be a pattern, stand between quotes, or be relative: nginx then starts at the folder of nginx.conf."""
    m = re.search(r"""\binclude\s+("[^"]+"|'[^']+'|[^\s;]+)\s*;""", re.sub(r"(?m)^\s*#.*$", "", raw))
    path = os.path.join(base or NGINX_CONF.parent, m[1].strip("\"'")) if m else ""
    return [os.path.realpath(p) for p in glob.glob(path) or [path]] if path else []


def access_list_include(raw, base=None):
    """True when the include is a list of addresses and nothing else (tailnet_only.conf, panel_devices.conf, a list of your own). It restricts by the address
    of the visitor, so behind a tunnel it would refuse everyone. A snippet that holds anything more, such as `location /admin { deny all; }`, is protection of
    the site itself and stays."""
    try:
        # `macpanel waf` puts its line at the end of the lists of the panel; build_conf writes that one itself.
        found = [(n, block) for f in included(raw, base) for raw, n, block in statements(Path(f).read_text(errors="replace")) if not (n == "include" and GUARD_SERVER in raw)]
    except OSError:
        return False
    return any(n == "deny" for n, _ in found) and all(n in ("allow", "deny") and block is None for n, block in found)


def dropped(raw, name):
    # The guard of `macpanel waf`: build_conf writes that line itself, and nginx refuses the same limit twice.
    return name in DROP or name.startswith("ssl_") or (name == "include" and ("tailnet_only.conf" in raw or GUARD_SERVER in raw or access_list_include(raw)))


SCHEME = re.compile(r"\$(?:scheme\b|\{scheme\})")


def as_https(text, level=0):
    """TLS ends at Cloudflare, so in the listener `$scheme` is always http and an app would write http links. Written as https here; a file that uses it, such as
    snippets/proxy.conf, is copied in for that."""
    out, begin = "", 0
    for i, c in scan(text):
        raw = text[begin : i + 1]
        begin = i + 1
        if c == ";" and level < 5 and (m := NAME.match(raw)) and m.group(1) == "include":
            with contextlib.suppress(OSError):  # a file that cannot be read is for nginx to report
                parts = [Path(f).read_text(errors="replace") for f in included(raw)]
                now = [as_https(t, level + 1) for t in parts]
                raw = raw if now == parts else raw[: m.start(1)] + "\n".join([*now, ""])
        out += raw
    return SCHEME.sub("https", out + text[begin:])


# What the visitor used, in the two headers of Cloudflare, which replaces what a visitor sends itself. Only a plain http counts: when the headers are absent, or
# one of them says https, a redirect could go round in circles. 307 keeps the method, and a browser does not remember it after the switch is turned off.
TO_HTTPS = """    set $public_seen "$http_x_forwarded_proto $http_cf_visitor";
    if ($public_seen ~ '^(http (?!.*"https")| .*"scheme": *"http")') { return 307 https://$host$request_uri; }
"""


def choices():
    """What waf.py keeps for `macpanel public https` and `auth`: {site: {...}}, or None when the file is gone or cannot be used."""
    try:
        part = json.loads(SETTINGS.read_text()).get("public", {})
    except (OSError, ValueError, AttributeError, RecursionError):
        return None
    return part if isinstance(part, dict) else None


def plain_sites():
    """The sites whose public address also answers over http, because their owner turned the redirect off (`macpanel public https`). Whatever cannot be read counts as
    on, and an address that asks for a password always uses https."""
    return {n for n, v in (choices() or {}).items() if isinstance(v, dict) and v.get("https") is False} - locked_sites()


ASKS = "# `macpanel public auth`: this address asks for a password"


def asking():
    """The sites whose open listener asks for a password because of `macpanel public auth`."""
    out = set()
    for p in CONF_DIR.glob("public-*.conf"):
        with contextlib.suppress(OSError):
            if ASKS in p.read_text(errors="replace"):
                out.add(p.stem[len("public-") :])
    return out


def locked_sites():
    """The sites whose public address asks for a password. Where the setting cannot be read the open listener decides, so that damage never takes a password away."""
    kept = choices()
    if kept is None:
        return asking()
    return {n for n, v in kept.items() if (v.get("auth", False) is not False if isinstance(v, dict) else n in asking())}


def auth_file(name):
    return AUTH_DIR / f"{name}.htpasswd"


def users(name):
    """The names that can log in to a site. Without any, nginx refuses everybody."""
    try:
        rows = [ln.split(":", 1) for ln in auth_file(name).read_text(errors="replace").splitlines()]
    except OSError:
        return []
    return [r[0] for r in rows if len(r) == 2 and all(r)]


def own_door(text, base=None, level=0):
    """{directive: value} of the password that a site asks for everywhere, also out of files that it includes. What stands inside a location does not count."""
    out = {}
    for raw, n, _ in statements(text):
        if n in ("auth_basic", "auth_basic_user_file"):
            m = re.search(rf"""\b{n}\s+("[^"]*"|'[^']*'|[^\s;]+)""", re.sub(r"(?m)^\s*#.*$", "", raw))
            out[n] = m[1].strip("\"'") if m else ""
        elif n == "include" and level < 5:
            for f in included(raw, base):
                with contextlib.suppress(OSError):
                    out |= own_door(Path(f).read_text(errors="replace"), base, level + 1)
    return out


# ---------------------------------------------------------------- the contents of forms


def form_choices():
    """{site: {"mode", "allow"}} as waf.py keeps it, or None when the file is gone or cannot be used."""
    try:
        sites = json.loads(SETTINGS.read_text()).get("body", {}).get("sites", {})
    except (OSError, ValueError, AttributeError, RecursionError):
        return None
    return sites if isinstance(sites, dict) else None


def form_now(name):
    """What the open listener does with the contents of forms: off, log or block."""
    try:
        return formset.used_by(conf_path(name).read_text())
    except OSError:
        return "off"


def refusing():
    """The sites whose open listener refuses forms."""
    return {n for p in CONF_DIR.glob("public-*.conf") if form_now(n := p.stem[len("public-") :]) == "block"}


def form_mode(name):
    """What should happen: log until the owner chooses. Damage never takes away that a site refuses."""
    kept = form_choices()
    v = kept.get(name, {}) if kept is not None else None
    if isinstance(v, dict) and v.get("mode", "log") in formset.MODES:
        return v.get("mode", "log")
    return "block" if form_now(name) == "block" else "log"


def form_behind():
    """Open sites whose forms should be looked at while their listener does not do that: it was written at a moment when the program of the panel could not be read, such as
    during an update."""
    names = [p.stem[len("public-") :] for p in sorted(CONF_DIR.glob("public-*.conf"))]
    return [n for n in names if form_now(n) == "off" and form_mode(n) != "off"]


def form_ready():
    """Whether nginx has what the public blocks name, and the panel has the program. Otherwise a listener is what it was before all this."""
    try:
        there = "$mp_big " in (SETTINGS.parent / "logs.conf").read_text() and "/guard/logs[.]conf" in NGINX_CONF.read_text()
    except OSError:
        return False
    return there and formbox.supported()


def form_sites():
    """{site: {"profile", "allow"}} of the open listeners that use the program: its settings."""
    out, kept = {}, form_choices() or {}
    for p in sorted(CONF_DIR.glob("public-*.conf")):
        name = p.stem[len("public-") :]
        if form_now(name) != "off":
            v = kept.get(name)
            out[name] = {"profile": form_profile(name), "allow": formset.usable(v.get("allow") if isinstance(v, dict) else [])}
    return out


def form_profile(name):
    conf = siteroots.conf_of(name) if re.fullmatch(SITE_LABEL, name) else None
    root = siteroots.read(name, conf.read_text(errors="replace"))[0] if conf else None
    return "wordpress" if root and any((root / x).exists() for x in ("wp-includes", "wp/wp-includes")) else "common"


def look_at(again=False):
    """Bring the program in line with the blocks: the forms that it looks at, and the sites under attack whose passes it signs. "" or the reason why it does not work."""
    return formbox.follow(form_sites(), again, pass_sites())


def follow_forms():
    """The same for a change that is about something else. A site stays open when that fails, so it is only told."""
    if why := look_at():
        print(f"PERINGATAN: isi formulir di alamat publik belum diperiksa: {why}" if form_sites() else f"PERINGATAN: halaman pemeriksa belum bisa dilewati pengunjung: {why}")
    return why


# ---------------------------------------------------------------- under attack


def attack_file():
    return CONF_DIR / attackset.FILE


def attacks(new=None):
    """{site: {"since", "until", "page"}} as the blocks say it, also when the time is up. new: {file: text} for what is about to be written."""
    out = {}
    for p in sorted({*CONF_DIR.glob("public-*.conf"), *(f for f in new or {} if f.parent == CONF_DIR and f.name.startswith("public-"))}):
        with contextlib.suppress(OSError):
            if m := attackset.mark_of(new[p] if new and p in new else p.read_text(errors="replace")):
                out[p.stem[len("public-") :]] = m
    return out


def attack_now(name):
    """What the block of this site says, or None when it is not under attack (any more), or when the file is gone that its lines need."""
    with contextlib.suppress(OSError):
        m = attackset.mark_of(conf_path(name).read_text(errors="replace"))
        return m if m and not attackset.over(m, time.time()) and attack_file().exists() else None
    return None


def door_key():
    """The key that waf.py keeps in guard/logs.conf, or "" before it wrote one."""
    with contextlib.suppress(OSError):
        if m := formset.KEY.search((SETTINGS.parent / "logs.conf").read_text()):
            return m[1]
    return ""


def pass_sites():
    return attackset.passes(attacks(), door_key(), time.time())


def sites_log():
    """The file with the lines of all sites, as the guard of waf.py names it."""
    with contextlib.suppress(OSError):
        if m := re.search(r"^access_log (\S+) macpanel ", (SETTINGS.parent / "server.conf").read_text(), re.M):
            return m[1]
    return ""


def limited_too(text):
    """The limits for a site under attack also in every block with limits of its own: nginx forgets those of the server there."""
    out, end = "", 0
    for raw, _, body in statements(text):
        end += len(raw)
        if body is not None:
            mine = attackset.limits() if any(n == "limit_req" for _, n, _ in flat(body)) else ""
            raw = raw[: len(raw) - 1 - len(body)] + limited_too(body) + (f"\n{mine}" if mine else "") + "}"
        out += raw
    return out + text[end:]


def seldom(text):
    """The logs of a site under attack do not get every line of a flood (attackset.seldom)."""
    out, end = "", 0
    for raw, n, body in statements(text):
        end += len(raw)
        if body is not None:
            raw = raw[: len(raw) - 1 - len(body)] + seldom(body) + "}"
        elif n == "access_log":
            lead = NAME.match(raw)
            at = lead.start(1) if lead else 0
            m = re.fullmatch(r"access_log\s+([^\s;]+)((?:\s+[^\s;]+)*)\s*;", raw[at:])
            if m and m[1] != "off" and "if=" not in m[2]:
                raw = f"{raw[:at]}access_log {m[1]}{m[2] or ' combined'} if=$mp_kept;"
        out += raw
    return out + text[end:]


def flat(text, level=0):
    """statements(), with those of an included file in the place of the include."""
    for raw, n, body in statements(text):
        if n != "include" or level > 4:
            yield raw, n, body
            continue
        for f in included(raw):
            with contextlib.suppress(OSError):
                yield from flat(Path(f).read_text(errors="replace"), level + 1)


def every(text, deep=False, level=0):
    """(directive, its text, whether it stands inside a block) of everything in a server block."""
    for raw, n, body in flat(text, level):
        yield n, raw, deep
        if body is not None and level < 5:
            yield from every(body, True, level + 1)


def of_http(directive):
    """What nginx.conf says for all sites."""
    try:
        top = [body for _, n, body in statements(NGINX_CONF.read_text(errors="replace")) if n == "http" and body is not None]
    except OSError:
        return []
    return [raw.strip() for body in top for raw, n, _ in statements(body) if n == directive]


SIZE = re.compile(r"\bclient_max_body_size\s+(\d+)([kKmMgG]?)\s*;")


def largest(text):
    """The upload limit for the first block of a site that has two: the widest one of the site, because the second block still holds every one of them. "" = the site has
    none, so the one of nginx.conf holds for both."""
    size = lambda raw: int(m[1]) * 1024 ** " kmg".index(m[2].lower() or " ") if (m := SIZE.search(raw)) else 0
    found = [(size(raw), deep) for n, raw, deep in every(text) if n == "client_max_body_size"]
    if not found:
        return ""
    if all(deep for _, deep in found):
        found.append((size((of_http("client_max_body_size") or ["client_max_body_size 1m;"])[-1]), False))
    sizes = [n for n, _ in found]
    return f"    client_max_body_size {0 if 0 in sizes else max(sizes)};\n"  # 0 = no limit


# About the connection with the visitor and the logs: the first block needs them as well.
OUTSIDE = re.compile(
    r"client_(?!max_body_size)\w+|keepalive_\w+|lingering_\w+|send_timeout|large_client_header_buffers|ignore_invalid_headers|underscores_in_headers|merge_slashes|access_log|error_log"
)
PASSWORD = {"auth_basic", "auth_basic_user_file"}
# The app does not get to see the headers between the two blocks. nginx drops what a block above says as soon as a block says anything of the kind itself.
UNSEEN = {
    "proxy_set_header": 'proxy_set_header X-Mp-Key ""; proxy_set_header X-Mp-Id "";',
    "grpc_set_header": 'grpc_set_header X-Mp-Key ""; grpc_set_header X-Mp-Id "";',
    **{f"{x}_param": f'{x}_param HTTP_X_MP_KEY "" if_not_empty; {x}_param HTTP_X_MP_ID "" if_not_empty;' for x in ("fastcgi", "uwsgi", "scgi")},
}


def unseen(text, top=True):
    out, end = "", 0
    for raw, _, body in statements(text):
        end += len(raw)
        out += raw if body is None else raw[: len(raw) - 1 - len(body)] + unseen(body, False) + "}"
    here = {n for _, n, _ in flat(text)}
    more = [UNSEEN[n] for n in UNSEEN if n in here]
    if top and "proxy_set_header" not in here:
        more += [*of_http("proxy_set_header"), UNSEEN["proxy_set_header"]]
    return out + text[end:] + "".join(f"\n    {x}" for x in more) + ("\n" if more else "")


def inside_port(name, port):
    """The port of the second block; 0 when other programs have both. One that is in use for this already stays."""
    try:
        m = re.search(r"^\s*listen 127\.0\.0\.1:(\d+);", SECOND.split(conf_path(name).read_text())[1], re.M)
    except (OSError, IndexError):
        m = None
    if m and int(m[1]) - port in INSIDE:
        return int(m[1])
    return next((port + n for n in INSIDE if not sh(["/usr/sbin/lsof", "-nP", f"-iTCP:{port + n}", "-sTCP:LISTEN"]).stdout.strip()), 0)


def no_port(name, port):
    return f"port {port + INSIDE[0]} dan {port + INSIDE[1]} dipakai program lain, jadi isi formulir {name} hanya bisa dicatat, tidak ditolak"


SECOND = re.compile(r"^# The site itself, .*$", re.M)


def door(name, kept):
    """(the statements of the site, the lines that make its public address ask for a password). nginx refuses either directive twice, so only what is missing is added.
    `auth_basic` without a file of users lets everybody in, and so does a variable that can be "off"."""
    have = own_door("".join(raw for raw, _ in kept))
    lines = [ASKS]
    if (realm := have.get("auth_basic", "off")) == "off" or "$" in realm:
        kept = [(raw, n) for raw, n in kept if n != "auth_basic"]
        lines.append('auth_basic "Restricted";')
    if "auth_basic_user_file" not in have:
        lines.append(f"auth_basic_user_file {auth_file(name)};")
    return kept, "".join(f"    {x}\n" for x in lines)


REAL_IP = (
    # Without this all visitors appear to come from 127.0.0.1, so `allow 127.0.0.1` inside a location and apps that trust localhost would be open to anyone.
    "    set_real_ip_from 127.0.0.1;\n    set_real_ip_from ::1;\n    real_ip_header CF-Connecting-IP;\n"
)
METHODS = "    if ($request_method !~ ^(GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS)$) { return 405; }\n"


def build_conf(name, port, text, https_only=None, password=None, body=None, hold=None):
    """Copy the HTTPS block of a site into a loopback listener without TLS and without the tailnet restriction. https_only, password, body (off, log or block for the
    contents of forms): None = as it is set for the site. hold: {"since", "until"} while it is under attack, {} = it is not, None = as its block has it now."""
    password = name in locked_sites() if password is None else password
    https_only = password or (name not in plain_sites() if https_only is None else https_only)  # a password is never asked for over http
    https = lambda body: any(n == "listen" and re.search(r"[\s:]443\b", raw) for raw, n, _ in statements(body))
    blocks = [body for _, n, body in statements(text) if n == "server" and body is not None and https(body)]
    if len(blocks) != 1:
        die("config situs tidak punya tepat satu blok HTTPS; tidak bisa dibuka ke publik otomatis")
    site = blocks[0]
    if re.search(r"proxy_pass\s+https?://127\.0\.0\.1:8080\b", site):
        die("situs Apache belum didukung untuk akses publik")
    for m in re.finditer(r"proxy_pass\s+https?://(?:127\.0\.0\.1|localhost|\[::1\]):(\d+)", site):
        if int(m.group(1)) in INTERNAL_PORTS:
            die(f"proxy ke layanan internal (port {m.group(1)}) tidak boleh dibuka ke publik")
    kept = [(raw, n) for raw, n, _ in statements(site) if not dropped(raw, n)]
    kept, ask = door(name, kept) if password else (kept, "")
    own = "".join(raw for raw, n in kept if n == "error_page")  # before the guard: nginx uses the first one, and the site's own page has to win
    # Always at the very front, whatever rules the site itself has: hidden files (.env, .git) must not be readable over the internet. An app behind a proxy
    # serves its own files and can use addresses such as /node_modules/.vite/, so there only the names that usually hold secrets are blocked.
    hidden = "    location ~ /\\.%s { return 404; }\n" % ("(?!well-known)" if SERVES_FILES.search(site) else "(env|git|svn|hg|ht|ssh|aws|npmrc)")
    listen = f"server {{\n    listen 127.0.0.1:{port};\n    listen [::1]:{port};\n    server_name {name}.public.invalid;\n    server_tokens off;"
    # `return` at this level runs before auth_basic, so a password is never asked for over http; after the guard, so what it blocks stays blocked.
    first = f"{REAL_IP}{METHODS}{TO_HTTPS if https_only else ''}"
    body = (form_mode(name) if body is None else body) if form_ready() else "off"
    second = inside_port(name, port) if body == "block" else 0
    if body == "block" and not second:
        print("PERINGATAN: " + no_port(name, port))
        body = "log"
    out = f"# Generated by `macpanel public on {name}`. Do not edit; it goes away when the tunnel stops.\n{listen}"
    hold = attack_now(name) if hold is None else hold
    if hold:  # after the redirect to https and before the password
        # A site with signed links of its own shares one request with the check, and nginx keeps what it found out about the first signature for the second. With two
        # blocks there are two requests.
        page = body == "block" or not any(n.startswith("secure_link") for n, _, _ in every(site))
        used = {n for _, n, _ in flat("".join(raw for raw, _ in kept))} if body != "block" else set()
        used |= {"add_header_inherit"} if of_http("add_header_inherit") else set()
        first += attackset.server_lines(name, {**hold, "page": page}, used, sites_log())
    if body != "block":
        inner = as_https("".join(raw for raw, n in kept if n != "error_page"))
        inner = seldom(limited_too(inner)) if hold else inner
        return f"{out}{own}\n    {GUARD_SERVER}\n{first}{ask}{formset.watching(name) if body == 'log' else ''}{hidden}{inner.strip(chr(10))}\n}}\n"

    whole = "".join(raw for raw, _ in kept)
    before = "".join(f"    {raw.strip()}\n" for raw, n, _ in flat(whole) if OUTSIDE.fullmatch(n))
    before = seldom(before) if hold else before
    asks = {(n, deep) for n, _, deep in every(whole) if n.startswith("auth_") or n == "satisfy"}
    if asks <= {(n, False) for n in PASSWORD}:  # one password for everything: asked for before anybody looks at the request
        before += "".join(f"    {raw.strip()}\n" for raw, n, _ in flat(whole) if n in PASSWORD) + ask
        kept, ask = [(raw, n) for raw, n in kept if n not in PASSWORD], ""
    inner = unseen(as_https("".join(raw for raw, n in kept if n not in ("error_page", "large_client_header_buffers")) + ask))
    return (
        f"{out}\n    {GUARD_SERVER}\n{first}{before}{largest(whole)}{hidden}{formset.deciding(name, second, pages.CODES)}}}\n"
        "# The site itself, only for requests that the block above lets through. It writes the log of those.\n"
        f"server {{\n    listen 127.0.0.1:{second};\n    server_name {name}.public.invalid;\n    server_tokens off;{own}\n"
        f'    if ($mp_inside = "") {{ return 404; }}\n    {GUARD_SERVER.replace("/server[.]conf", "/inside[.]conf")}\n{REAL_IP}'
        # The headers that nginx adds have to fit as well, or a request that fits above would be refused here.
        f"    large_client_header_buffers 8 64k;\n{hidden}{inner.strip(chr(10))}\n}}\n"
    )


LISTENS = re.compile(r"^\s*listen 127\.0\.0\.1:(\d+);", re.M)


def listens_on(name):
    """The port of the listener of a site; 0 when it has none."""
    try:
        m = LISTENS.search(conf_path(name).read_text())
    except OSError:
        return 0
    return int(m.group(1)) if m else 0


def pick_port():
    # Also the ports of listeners without a state yet, and those the fixed tunnel still points to: a site must never appear at the address of another one.
    used = {listens_on(p.stem[len("public-") :]) for p in CONF_DIR.glob("public-*.conf")} | {int(n) for n in re.findall(r"127\.0\.0\.1:(\d+)", T.text())}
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
    if used := form_sites() or pass_sites():
        follow_forms()  # first: nginx finds the sockets then
    sh(["/opt/homebrew/bin/nginx", "-s", "reload"])
    if not used:
        follow_forms()
    return ""


def cleanup(name):
    """Idempotent: remove the listener + state, reload nginx."""
    had = conf_path(name).exists()
    conf_path(name).unlink(missing_ok=True)
    state_path(name).unlink(missing_ok=True)
    if had:
        reload_nginx()


def plist_for(name, port):
    f = PUBLIC_DIR / f"{name}.plist"
    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(PUBLIC_DIR, 0o700)
    f.write_bytes(
        plistlib.dumps(
            {
                "Label": LABEL + name,
                "ProgramArguments": [LABBIN, "public", "_run", name, str(port)],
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


def minutes(v):
    """The time limit from the command line; 0 = none."""
    n = int(v) if re.fullmatch(r"[0-9]{1,5}", str(v)) else -1
    if n and not TTL_MIN <= n <= TTL_MAX:
        die(f"batas waktu {TTL_MIN}-{TTL_MAX} menit, atau 0 untuk tanpa batas")
    return n


def until(ttl):
    return int(time.time()) + ttl * 60 if ttl else 0


def say_open(name, st):
    if held(st) and not forever(st):
        print(f"OK: batas waktu {name} {st['ttl_min']} menit, dihitung sesudah alamatnya bisa dibuka")
    elif forever(st):
        print(f"OK: {name} terbuka ke publik tanpa batas waktu")
    else:
        print(f"OK: {name} terbuka ke publik sampai {time.strftime('%H:%M', time.localtime(st['expires']))}")


def say_waiting(name, st):
    """The tunnel runs, but nobody can open the address yet, or that cannot be known."""
    if not st.get("url"):
        print(f"OK: {name} masih menyambung ke Cloudflare. Alamatnya muncul sendiri begitu tersambung")
    elif st.get("reach") is False:
        print(f"OK: {name} sudah punya alamat, tetapi masih menunggu Cloudflare mengumumkannya. Biasanya sampai 15 menit; jangan dimulai ulang, karena alamatnya berganti")
    else:
        print(f"OK: {name} sudah punya alamat, tetapi DNS umum tidak bisa ditanyai apakah alamat itu sudah bisa dibuka")
    if held(st) and not forever(st):
        print(f"Batas waktu {st['ttl_min']} menit baru berjalan sesudah alamatnya bisa dibuka")
    if st.get("url"):
        print(st["url"])


def tell_urgent():
    if D.emergency()["level"]:
        print("PERINGATAN: mode darurat menyala, jadi pengunjung melihat halaman perawatan")


def start_job(name, port):
    return launchd.bootstrap(lambda *a: sh(["/bin/launchctl", *a]), f"gui/{UID}", plist_for(name, port))


def listen(name, port=0):
    """Make the listener of a site and load it; returns its port. Port 0 = a free one."""
    with locked():  # two commands at once must not choose the same port
        port = port or pick_port()
        new = build_conf(name, port, (SITES / f"{name}.conf").read_text())
        ensure_include()
        CONF_DIR.mkdir(parents=True, exist_ok=True)
        conf_path(name).write_text(new)
    err = reload_nginx()
    if err:
        conf_path(name).unlink(missing_ok=True)
        die("nginx menolak listener publik: " + err)
    return port


def alone():
    """Keeps out a command that opens or closes a fixed address of the same site. Without a tunnel there are none."""
    return D.busy() if D.load()["tunnel"] else contextlib.nullcontext()


def refuse_fixed(name):
    if s := fixed_state(name):
        die(f"situs ini terbuka di alamat tetap {s['url']}. Tutup dulu alamat itu (macpanel public off {name})")


def isolation(act, name, *how):
    """`macpanel isolate`, as a command of its own: isolate.py needs this module."""
    return stream([core.LABBIN, "isolate", act, name, *how])


@contextlib.contextmanager
def isolated(name, wanted):
    """A site gets its closed box before anybody can reach it, and keeps it afterwards. When it cannot be opened after all, a box that was made for this goes again."""
    try:
        was = isolaterec.of(name)
    except isolaterec.Damaged:
        die(isolaterec.DAMAGED)
    if wanted and isolation("on", name, "--if-possible"):
        die("alamat publik tidak dibuka, karena situsnya tidak bisa berjalan terisolasi")
    try:
        yield
    except BaseException:
        if wanted and not was and isolaterec.of(name):
            isolation("off", name)
        raise


def on(a):
    name = a.name
    check_name(name)
    refuse_cut()
    refuse_fixed(name)
    if not Path(CLOUDFLARED).exists():
        die("Cloudflare Tunnel belum terpasang (macpanel app install cloudflared)")
    ttl = minutes(a.ttl)
    st = read_state(name)
    if st and loaded(name):
        if held(st):
            say_waiting(name, st)
        elif forever(st):
            print(f"OK: sudah publik tanpa batas waktu: {st.get('url') or '(menunggu alamat)'}")
        else:
            print(f"OK: sudah publik sampai {time.strftime('%H:%M', time.localtime(st.get('expires', 0)))}: {st.get('url') or '(menunggu alamat)'}")
        print(f"Batas waktunya tidak berubah; untuk menggantinya: macpanel public ttl {name} MENIT")
        return
    with isolated(name, not getattr(a, "no_isolate", False)):
        open_temporary(name, ttl)


def open_temporary(name, ttl):
    with alone():
        refuse_fixed(name)
        stop_job(name)
        cleanup(name)
        port = listen(name)
        write_state(name, {"port": port, "ttl_min": ttl, "started": int(time.time()), "expires": latest(ttl), "clock": 0, "url": "", "reach": None, "wait_since": 0})
        r = start_job(name, port)
        if r.returncode:
            cleanup(name)
            die("gagal memulai tunnel: " + (r.stderr or r.stdout).strip()[-200:])
    for _ in range(HURRY * 2):
        time.sleep(0.5)
        st = read_state(name)
        if st and st.get("url") and not is_fixed(st) and st.get("reach"):
            say_open(name, st)
            print(st["url"])
            tell_urgent()
            return
        if st and st.get("url") and st.get("reach") is None or not loaded(name):  # nobody can be asked, or it ended
            break
    st = read_state(name)
    if st and not is_fixed(st) and loaded(name):  # it goes on by itself
        say_waiting(name, st)
        tell_urgent()
        return
    with alone():
        refuse_fixed(name)
        stop_job(name)
        cleanup(name)
    refuse_cut()
    tail = ""
    try:
        tail = (PUBLIC_DIR / f"{name}.log").read_text(errors="replace")[-200:]
    except OSError:
        pass
    die("tunnel tidak mendapat alamat publik (cek koneksi internet). " + tail.strip().replace("\n", " "))


def retime(a):
    """A new time limit, counted from now or from when the address can be opened, for a tunnel that stays as it is: the address does not change."""
    name, ttl = a.name, minutes(a.minutes)
    if not re.fullmatch(SITE_LABEL, name or ""):
        die("nama situs tidak valid")
    if fixed_state(name):
        die("alamat tetap tidak punya batas waktu")
    st = read_state(name)
    if not st or not loaded(name):
        die("situs ini tidak sedang terbuka ke publik")
    if not st.get("live"):  # started by a version that read its limit only once
        die("tunnel ini dibuka oleh MacPanel versi lama, jadi waktunya tidak bisa diubah; matikan, lalu buka lagi")
    st = update_state(name, ttl_min=ttl, expires=latest(ttl) if held(st) else until(ttl))
    if st is None:
        die("situs ini tidak sedang terbuka ke publik")
    say_open(name, st)


def resume(_):
    """Start the tunnels without a time limit again after a restart of the Mac. One that runs, or was opened just now, is left alone. After `emergency cut` nothing
    is started, and what runs all the same is stopped."""
    disconnected = D.cut()
    if disconnected and (jobs() or T.plist().exists() or registered_fixed()):
        lost, left = halt()
        with contextlib.suppress(OSError):
            note = D.noted() or {"at": 0, "lost": []}
            D.note_level("cut", note["at"] or D.emergency()["at"], {*note["lost"], *lost})
        print(f"PERINGATAN: belum berhenti: {', '.join(left)}" if left else "PERINGATAN: ada tunnel yang menyala selama mode darurat; sudah dihentikan lagi")
    if not Path(CLOUDFLARED).exists():
        return
    with contextlib.suppress(D.Problem):  # another command is busy with the fixed addresses, and leaves them in order itself
        resume_fixed()
    for name in [] if disconnected else names_active():
        st = read_state(name)
        if not st or is_fixed(st) or not forever(st) or time.time() - st.get("started", 0) < GRACE or loaded(name):
            continue
        why = start_again(name, st)
        if why:
            print(f"PERINGATAN: akses publik {name} belum bisa dinyalakan lagi: {why}")
        elif why is not None:
            print(f"OK: akses publik {name} dinyalakan lagi")


def start_again(name, st):
    """A temporary address without a time limit gets a new tunnel. "" or the reason why not; None when the site may not be open anymore, which has been said then."""
    new = rebuilt(name, st.get("port", 0))
    if new is None:
        return None
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    old = conf_path(name).read_text() if conf_path(name).exists() else None
    conf_path(name).write_text(new)
    err = reload_nginx()
    if err:  # perhaps another site: try again next time. When it is this listener, nginx must not refuse every other change as well
        conf_path(name).unlink() if old is None else conf_path(name).write_text(old)
        return err
    stop_job(name)
    r = start_job(name, st["port"])
    return ((r.stderr or r.stdout).strip()[-200:] or f"kode {r.returncode}") if r.returncode else ""


# ---------------------------------------------------------------- everything off and on again, for emergency.py


def jobs():
    """{site: process or 0} of the temporary tunnels that launchd knows, also of one that left no file behind."""
    rows = (ln.split("\t") for ln in sh(["/bin/launchctl", "list"]).stdout.splitlines())
    return {r[2][len(LABEL) :]: int(r[0]) if r[0].isdigit() else 0 for r in rows if len(r) == 3 and r[2].startswith(LABEL)}


def registered_fixed():
    return D.lc("print", f"gui/{UID}/{T.LABEL}").returncode == 0


def processes():
    """{number: (parent, command line)} of everything that runs on this Mac."""
    rows = (ln.split(None, 2) for ln in sh(["/bin/ps", "-axww", "-o", "pid=,ppid=,command="]).stdout.splitlines())
    return {int(r[0]): (int(r[1]), r[2]) for r in rows if len(r) == 3 and r[0].isdigit() and r[1].isdigit()}


def carriers(temporary):
    """{(number, command line): site} of the processes that carry our tunnels: the jobs, what they started, and a cloudflared that outlived its job. Only what is
    certainly ours: this Mac can have a tunnel of its owner. "" = the fixed addresses."""
    now, out = processes(), {}
    mine = {pid: n for n, pid in temporary.items() if pid}
    for n in names_active():
        pid = (read_state(n) or {}).get("pid")
        if type(pid) is int and f" --url http://127.0.0.1:{(read_state(n) or {}).get('port')}" in now.get(pid, (0, ""))[1]:
            mine[pid] = n
    mine |= {pid: "" for pid, (_, cmd) in now.items() if f" --config {D.DIR / 'config.yml'} " in cmd}
    todo = list(mine)
    while todo:
        pid = todo.pop()
        if pid in now:
            out[pid, now[pid][1]] = mine[pid]
            kids = [k for k, (parent, _) in now.items() if parent == pid and k not in mine]
            mine |= dict.fromkeys(kids, mine[pid])
            todo += kids
    return out


def wait_gone(ours, secs):
    """Those of carriers() that still run after so many seconds."""
    end_ = time.time() + secs
    while True:
        now = processes() if ours else {}
        ours = {k: n for k, n in ours.items() if now.get(k[0], (0, ""))[1] == k[1]}
        if not ours or time.time() >= end_:
            return ours
        time.sleep(0.25)


def limited():
    """The sites that are open for some time only."""
    return {n for n in names_active() if (st := read_state(n)) and not is_fixed(st) and not forever(st)}


def halt():
    """Stop every tunnel and look whether it is gone. (the sites whose address had a time limit, which are closed for good; what did not stop)."""
    known = jobs()
    names = {*known, *names_active()}
    fixed_ones = [n for n in names if is_fixed(read_state(n))]
    lost = limited()
    ours = carriers(known)
    T.stop()
    for n in names - {*fixed_ones}:
        stop_job(n)
    left = wait_gone(ours, GONE)
    for pid, _ in left:  # looked at just now: still the same process
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)
    left = wait_gone(left, FELLED)
    stuck = {*left.values()} | {n for n in names - {*fixed_ones} if registered(n)} | ({""} if registered_fixed() else set())
    for n in names - {*fixed_ones}:
        if n in lost:  # its own process has usually done this already
            conf_path(n).unlink(missing_ok=True)
            for ext in ("json", "plist", "log"):
                (PUBLIC_DIR / f"{n}.{ext}").unlink(missing_ok=True)
        else:
            update_state(n, url="", reach=None, wait_since=0)  # that address never works again
    if lost:
        reload_nginx()
    # The fixed addresses share one tunnel: when that goes on, all of them are still open.
    return lost, sorted({n for n in stuck if n} | ({*fixed_ones} or {"webhook"} if "" in stuck else set()))


def come_back():
    """After `emergency cut`: everything without a time limit. ({site: address, "" while it is still connecting}, {site: why it did not come back})."""
    back, failed = {}, {}
    fixed_ones = {n: s["url"] for n, s in fixed_sites().items() if not s["paused"]}
    if D.load()["tunnel"]:
        why = ""
        try:
            with D.busy(wait=30):
                restore_listeners()
                if routes():
                    why = refresh() or T.start() or T.settle(T.digest(T.text()))
        except D.Problem as e:
            why = str(e)
        open_now = {h for h, _, _ in routes()}
        for n, url in fixed_ones.items():
            if why or bare(url) not in open_now:
                failed[n] = why or "nginx tidak bisa membuka alamatnya"
            else:
                back[n] = url
        if D.load()["hook"]:
            (failed if why else back)["webhook"] = why or f"https://{D.HOOK}.{D.load()['domain']}/hook/"
    for n in names_active():
        st = read_state(n)
        if not st or is_fixed(st) or not forever(st):
            continue
        why = start_again(n, st)
        if why:
            failed[n] = why
        elif why is not None:
            back[n] = ""
    for _ in range(HURRY * 2):
        for n in [n for n, url in back.items() if not url]:
            back[n] = (read_state(n) or {}).get("url", "")
        if all(back.values()):
            break
        time.sleep(0.5)
    return back, failed


def off_one(name):
    if is_fixed(read_state(name)):
        close_fixed(name)
        return
    stop_job(name)
    cleanup(name)
    (PUBLIC_DIR / f"{name}.plist").unlink(missing_ok=True)
    (PUBLIC_DIR / f"{name}.log").unlink(missing_ok=True)
    if D.load()["tunnel"] and not in_line():  # the state of a fixed address that was damaged looks like a temporary one: its host name must go as well
        with contextlib.suppress(D.Problem), D.busy(wait=0):
            refresh_closed()
            D.tidy(in_use())


def rebuilt(name, port, https_only=None, password=None, body=None, hold=None):
    """The listener as the config of the site asks for now. None after closing the access, when the site is gone, paused, or not allowed to be open anymore."""
    why = io.StringIO()
    try:
        with contextlib.redirect_stderr(why):
            check_name(name)
            return build_conf(name, port, (SITES / f"{name}.conf").read_text(), https_only, password, body, hold)
    except SystemExit:
        waits = fixed_state(name) and (SITES / f"{name}.conf.disabled").exists()
        try:
            close_fixed(name, pause=True) if waits else off_one(name)
        except D.Problem:  # another command is busy: without its listener the site is closed too, and the rest follows with `macpanel public resume`
            conf_path(name).unlink(missing_ok=True)
        if waits:
            print(f"alamat tetap {name} ditutup selama situsnya dijeda")
        else:
            print(f"akses publik {name} ditutup: {why.getvalue().removeprefix(PROG + ': ').strip()}")
        return None


def sync():
    """Bring the open public listeners in line with the current config of their sites (called by `macpanel nginx reload`). A listener is a copy: without this, a
    basic auth password or limit that was just saved would not apply on the public address. Access is closed for sites that are gone, paused, or no longer
    allowed to be open. Returns {file: its old text} for what changed; nginx still has to load it."""
    changed = {}
    for p in sorted(CONF_DIR.glob("public-*.conf")):
        name, old = p.stem[len("public-") :], p.read_text()
        new = rebuilt(name, listens_on(name))
        if new is not None and new != old:
            p.write_text(new)
            changed[p] = old
    follow_forms()
    return changed


def renew():
    """After an update of MacPanel: the open listeners the way this version writes them. The tunnels keep running, so every address stays. "" or the reason why
    nginx refused; the old listeners are back then."""
    old = sync()
    why = reload_nginx() if old else ""
    if why:
        for p, text in old.items():
            p.write_text(text)
        follow_forms()
    return why


def names_active():
    if not PUBLIC_DIR.exists():
        return []
    return sorted({p.stem for p in PUBLIC_DIR.glob("*.json")} | {p.stem for p in PUBLIC_DIR.glob("*.plist")})


def off(a):
    if a.all:
        ns = names_active()
        for n in ns:
            if not is_fixed(read_state(n)):
                off_one(n)
        close_all_fixed()
        for p in CONF_DIR.glob("public-*.conf"):
            n = p.stem[len("public-") :]
            cleanup(n)
        print(f"OK: {len(ns)} tunnel dimatikan")
        return
    if not a.name or not re.fullmatch(SITE_LABEL, a.name):
        die("nama situs tidak valid (atau pakai --all)")
    if getattr(a, "pause", False) and fixed_state(a.name):
        close_fixed(a.name, pause=True)
        print(f"OK: alamat tetap {a.name} ditutup sampai situsnya diaktifkan lagi")
        return
    off_one(a.name)
    print(f"OK: {a.name} tidak lagi publik")


# ---------------------------------------------------------------- fixed addresses


def is_fixed(st):
    return bool(st) and st.get("kind") == "fixed"


def fixed_state(name):
    """The state of a fixed address, or None when the site has none, or when what is in the file cannot be right."""
    st = read_state(name)
    if not is_fixed(st) or not re.fullmatch(SITE_LABEL, name) or name in DENY:
        return None
    host, port, since = st.get("host"), st.get("port"), st.get("started")
    if not isinstance(host, str) or not D.HOST.fullmatch(host) or host == D.HOOK or type(port) is not int or not PORT_MIN <= port <= PORT_MAX:
        return None
    domain = D.load()["domain"]
    return {**st, "started": since if type(since) is int else 0, "paused": st.get("paused") is True, "url": f"https://{host}.{domain}" if domain else ""}


def fixed_sites():
    return {n: s for n in names_active() if (s := fixed_state(n))}


def bare(url):
    return url.removeprefix("https://")


def routes():
    """(host name, port, path) of everything that is open below the domain. A site counts only with a listener of its own on that port."""
    st = D.load()
    out: list = []
    for name, s in fixed_sites().items():
        full = bare(s["url"])
        if not s["paused"] and listens_on(name) == s["port"] and all(full != h and s["port"] != p for h, p, _ in out):
            out.append((full, s["port"], None))
    return [*out, (f"{D.HOOK}.{st['domain']}", T.HOOK_PORT, T.HOOK_PATH)] if st["hook"] else out


def in_use():
    """The host names whose DNS record has to stay, also those of paused sites."""
    st = D.load()
    return {bare(s["url"]) for s in fixed_sites().values()} | ({f"{D.HOOK}.{st['domain']}"} if st["hook"] else set())


def in_line():
    """The tunnel is told to serve exactly what is open."""
    return T.text() == T.render(D.load()["tunnel"], routes())


def refresh(closing=False):
    """Bring the tunnel in line with what is open. "" or the reason why that did not work."""
    if not D.load()["tunnel"]:
        if closing:  # the settings of the domain were damaged: what is served now cannot be corrected, only stopped
            T.stop()
        return ""
    return "" if in_line() else T.apply(routes(), closing)


def refresh_closed():
    if err := refresh(closing=True):
        print(f"PERINGATAN: tunnel alamat tetap berhenti: {err}")


def close_fixed(name, pause=False):
    """The listener goes first: from then on the site cannot be seen anymore, whatever happens to the rest. A paused site keeps its name and DNS record."""
    with D.busy():
        s = fixed_state(name)
        if pause:
            update_state(name, paused=True)
        had = conf_path(name).exists()
        conf_path(name).unlink(missing_ok=True)
        if not pause:
            state_path(name).unlink(missing_ok=True)
        if had:
            reload_nginx()
        refresh_closed()
        if not pause:
            D.tidy(in_use())
            tell_left([bare(s["url"])] if s else [])


def tell_left(names):
    for n in names:
        if n in D.load()["names"]:
            print(f"PERINGATAN: catatan DNS {n} belum terhapus. Hapus di dasbor Cloudflare")


def close_all_fixed():
    gone = [n for n in names_active() if is_fixed(read_state(n))]
    if not gone and not D.load()["tunnel"] and not T.plist().exists():
        return
    with D.busy():
        st = D.load()
        gone = [n for n in names_active() if is_fixed(read_state(n))]
        for n in gone:
            conf_path(n).unlink(missing_ok=True)
            state_path(n).unlink(missing_ok=True)
        if gone:
            reload_nginx()
        D.update(hook=0)
        T.stop()
        if st["tunnel"]:
            D.put("config.yml", T.render(st["tunnel"], []))
            D.tidy(set())
            tell_left(st["names"])


def open_name(full, change, undo):
    """Point a name to the tunnel, let `change` open what is behind it, and serve it. When a step fails, or the panel stops waiting, everything is as before."""
    had, changed = full in in_use(), False
    with stoppable():
        try:
            D.route(full)
            changed = True
            change()
            if err := refresh() or T.start():
                die("alamat ini gagal dibuka: " + err)
        except BaseException:
            hold_signals()
            if changed:
                undo()
                refresh_closed()
            if not had:
                D.drop(full)
            raise
    D.tidy(in_use())


def fixed(a):
    name, host = a.name, (a.host or "").strip().lower()
    check_name(name)
    if not D.HOST.fullmatch(host):
        die("nama depan tidak valid. Pakai huruf, angka, dan tanda hubung saja, misalnya toko")
    if host == D.HOOK:
        die(f"nama {host} disimpan untuk webhook. Pilih nama lain")
    refuse_cut()
    D.need_ready()
    with isolated(name, not getattr(a, "no_isolate", False) and not fixed_state(name)):
        open_fixed(name, host)


def open_fixed(name, host):
    with D.busy():
        st = D.need_ready()
        other = next((n for n, s in fixed_sites().items() if s["host"] == host and n != name), None)
        if other:
            die(f"nama {host} sudah dipakai situs {other}")
        build_conf(name, PORT_MIN, (SITES / f"{name}.conf").read_text(), body="off")  # a site that may not be public is refused before anything changes
        full = f"{host}.{st['domain']}"
        old = fixed_state(name)
        keep = conf_path(name).read_text() if old and conf_path(name).exists() else None

        def change():
            if not old:
                off_one(name)  # a temporary address
            port = listen(name, old["port"] if old else 0)
            since = old["started"] if old and old["host"] == host else int(time.time())
            write_state(name, {"kind": "fixed", "host": host, "port": port, "ttl_min": 0, "started": since, "expires": 0, "url": f"https://{full}", "paused": False})

        def undo():
            if not old:
                cleanup(name)
                return
            write_state(name, old)
            if keep is not None:
                conf_path(name).write_text(keep)
                reload_nginx()

        open_name(full, change, undo)
        if old and old["host"] != host:
            tell_left([bare(old["url"])])
        print(f"OK: {name} terbuka di alamat tetap https://{full}")
        tell_connected()
        tell_urgent()


def tell_connected():
    if T.state()["connected"] is False:
        print("PERINGATAN: tunnel belum terhubung ke Cloudflare. Alamatnya bekerja begitu internet Mac ini tersambung")


def hook(a):
    if a.value == "on":
        refuse_cut()
    with D.busy():
        if a.value == "off":
            full = f"{D.HOOK}.{D.load()['domain']}"
            D.update(hook=0)
            refresh_closed()
            D.tidy(in_use())
            print("OK: alamat webhook ditutup")
            tell_left([full])
            return
        st = D.need_ready()
        full = f"{D.HOOK}.{st['domain']}"
        open_name(full, lambda: D.update(hook=st["hook"] or int(time.time())), lambda: D.update(hook=st["hook"]))
        print(f"OK: alamat webhook terbuka: https://{full}/hook/")
        tell_connected()


def restore_listeners():
    """Sites with a fixed address that are active again after a pause, and a listener that got lost."""
    for name, s in fixed_sites().items():
        active = (SITES / f"{name}.conf").exists()
        if (s["paused"] and not active and (SITES / f"{name}.conf.disabled").exists()) or (not s["paused"] and active and listens_on(name) == s["port"]):
            continue
        new = rebuilt(name, s["port"])
        if new is None:
            continue
        CONF_DIR.mkdir(parents=True, exist_ok=True)
        conf_path(name).write_text(new)
        if err := reload_nginx():
            conf_path(name).unlink()
            print(f"PERINGATAN: akses publik {name} belum bisa dinyalakan lagi: {err}")
            continue
        update_state(name, paused=False)
        print(f"OK: akses publik {name} dinyalakan lagi")


def resume_fixed():
    """Only what should be open already: the listeners, and the job of the tunnel. A tunnel that runs with the right list is not touched."""
    if not D.load()["tunnel"]:
        return
    with D.busy(wait=5):
        restore_listeners()
        if routes() and (err := refresh() or ("" if D.cut() else T.start())):
            print(f"PERINGATAN: tunnel alamat tetap berhenti: {err}")


def waiting(name):
    """True when the fixed address of a site waits until the site is active again."""
    s = fixed_state(name)
    return bool(s) and s["paused"]


# ---------------------------------------------------------------- the domain


def domain_info():
    st = D.load()
    state, message = D.condition(st)
    tun = T.state() if st["tunnel"] else {"running": False, "connected": False, "sha": ""}
    served = {h for h, _, _ in routes()} if tun["connected"] and tun["sha"] == T.digest(T.text()) else set()
    hosts = [{"site": n, "host": s["host"], "url": s["url"], "since": s["started"], "ready": bare(s["url"]) in served} for n, s in fixed_sites().items()]
    return {
        "installed": Path(D.CLOUDFLARED).exists(),
        "domain": st["domain"],
        "state": state,
        "message": message,
        "nameservers": st["nameservers"],
        "login": D.link() if state in ("login", "broken") else {"url": "", "expires": 0},
        "tunnel": {"running": tun["running"], "connected": tun["connected"]},
        "hook": {"on": bool(st["hook"]), "host": D.HOOK, "url": f"https://{D.HOOK}.{st['domain']}/hook/" if st["domain"] else ""},
        "hosts": hosts if st["domain"] else [],
        "leftover": D.unused(st, in_use()),
    }


def domain_status(a):
    d = domain_info()
    if a.json:
        print(dump(d))
        return
    print(f"domain: {d['domain'] or '(belum diisi)'} ({d['state']}) {d['message']}".rstrip())
    if d["login"]["url"]:
        print(f"login: {d['login']['url']}")
    for h in d["hosts"]:
        print(f"{h['site']:20}{'terhubung' if h['ready'] else 'menunggu':>11}  {h['url']}")
    if d["hook"]["on"]:
        print(f"webhook: {d['hook']['url']}")
    for n in d["leftover"]:
        print(f"catatan DNS yang tersisa: {n}")


def domain_set(a):
    with D.busy():
        d = D.set_domain(a.domain, bool(fixed_sites()) or bool(D.load()["hook"]))
        print(f"OK: domain {d} disimpan. Lanjutkan dengan login: macpanel public domain login")


def domain_login(_):
    url = D.start_login()
    if url:
        print("OK: buka tautan ini di browser mana pun, masuk ke Cloudflare, lalu pilih domainnya (berlaku paling lama 15 menit)")
        print(url)
        return
    with D.busy():
        if not T.state()["running"] and (err := T.apply(routes())):
            die("tunnel gagal menyala: " + err)
        print(f"OK: domain {D.load()['domain']} sudah terhubung ke Cloudflare")


def login_job(_):
    """Run by launchd: wait for the approval, make the tunnel, and start it. How it ended is in the status."""
    note = ""
    try:
        if not D.read_cert() or D.load()["trouble"] == "cert":
            D.approve()
        with D.busy():
            if D.connect():
                move_names()
            if err := T.apply(routes()):
                print("tunnel gagal menyala: " + err)
    except D.Problem as e:
        note = str(e)
    except Exception as e:
        note = f"login gagal: {type(e).__name__}"
    if note:
        D.update(note=note)
        print(note)
    D.end_login()


def move_names():
    """Another tunnel took over: every record has to point to the new one. What cannot be moved is closed, because its address would lead nowhere."""
    st, lost = D.load(), []
    names = {bare(s["url"]): n for n, s in fixed_sites().items()}
    if st["hook"]:
        names[f"{D.HOOK}.{st['domain']}"] = ""
    for full, name in names.items():
        try:
            D.drop(full)
            D.route(full)
        except D.Problem:
            lost.append(full)
            if name:
                conf_path(name).unlink(missing_ok=True)
                state_path(name).unlink(missing_ok=True)
            else:
                D.update(hook=0)
    if lost:
        reload_nginx()
        print(f"alamat ini ditutup karena catatan DNS-nya tidak bisa dipindahkan ke tunnel baru: {', '.join(lost)}")


def domain_remove(a):
    if not a.yes:
        die("semua alamat tetap dan alamat webhook akan ditutup. Tambahkan --yes untuk melanjutkan")
    with D.busy():
        st = D.load()
        if D.condition(st)[0] == "none" and not D.read_cert() and not D.read_tunnel():
            print("OK: tidak ada domain yang terhubung")
            return
        D.stop_login()
        close_all_fixed()
        T.stop()
        try:
            left = D.remove()
        except D.Problem as e:
            die(f"alamat tetap sudah ditutup, tetapi domainnya belum diputus. {e}")
    print("OK: domain diputus dan kredensialnya dihapus")
    for n in left:
        print(f"PERINGATAN: {n} masih ada di Cloudflare. Hapus di dasbor Cloudflare")


def domain(a):
    {"status": domain_status, "set": domain_set, "login": domain_login, "remove": domain_remove}[a.what](a)


def status_rows():
    rows = []
    now = int(time.time())
    fixed_ones = fixed_sites()
    plain, locked_ones = plain_sites(), locked_sites()
    tun = T.state() if fixed_ones else {}
    served = {h for h, _, _ in routes()} if tun.get("running") else set()
    for n in names_active():
        if s := fixed_ones.get(n):
            live = s["url"].removeprefix("https://") in served
            row = {"port": s["port"], "started": s["started"], "expires": 0, "seconds_left": 0, "forever": True, "adjustable": False}
            row |= {"reach": True, "wait_since": 0}  # Cloudflare had the record before the address was given out
            rows.append({"site": n, "active": live, "url": s["url"], **row, "kind": "fixed", "host": s["host"], "https": n not in plain, "auth": n in locked_ones})
            continue
        st = read_state(n) or {}
        live = loaded(n)
        if not live and not forever(st):
            if now - st.get("started", 0) > GRACE:  # leftover after a reboot/crash/expired TTL: clean it up
                off_one(n)
            continue
        url = st.get("url", "") if live else ""
        reach = st.get("reach") if url else None
        rows.append(
            {
                "site": n,
                "active": live,  # False = no time limit, waiting for `macpanel public resume`
                "url": url,
                "reach": reach,  # whether the public DNS knows the address; None = not known, also for a tunnel of an older version
                "wait_since": st.get("wait_since", 0) if reach is False else 0,
                "port": st.get("port", 0),
                "started": st.get("started", 0),
                "expires": st.get("expires", 0),  # the latest moment, while the time limit has not started
                "seconds_left": limit_of(st) * 60 if held(st) else max(0, st.get("expires", now) - now),
                "forever": forever(st),
                "adjustable": live and bool(st.get("live")),
                "kind": "temp",
                "host": "",
                "https": n not in plain,
                "auth": n in locked_ones,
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
    info = {"installed": Path(CLOUDFLARED).exists(), "ttl_default": TTL_DEFAULT, "ttl_min": TTL_MIN, "ttl_max": TTL_MAX, "tunnels": rows, "domain": domain_info()}
    info |= {"plain_http": sorted(plain_sites()), "auth": sorted(locked_sites()), "urgent": D.emergency()}  # also sites that are not open now
    if a.json:
        print(dump(info))
        return
    if info["urgent"]["level"]:
        print("mode darurat: " + ("semua alamat publik diputus" if info["urgent"]["level"] == "cut" else "pengunjung melihat halaman perawatan"))
    if not rows:
        print("tidak ada situs yang terbuka ke publik")
    for r in rows:
        left = "tanpa batas" if r["forever"] else f"{r['seconds_left'] // 60} mnt"
        print(f"{r['site']:20}{left:>11}  {r['url'] or '(menunggu alamat)'}{' (menunggu Cloudflare)' if r['reach'] is False else ''}")


def online():
    try:
        socket.create_connection(("api.trycloudflare.com", 443), timeout=5).close()
        return True
    except OSError:
        return False


def end(p):
    if p is None or p.poll() is not None:
        return
    try:
        p.terminate()
        p.wait(timeout=8)
    except Exception:
        p.kill()


def limit_of(st):
    """The minutes that were asked for; 0 = no limit, or a state that does not say it. That one keeps the end that it has: 0 minutes would mean forever."""
    n = st.get("ttl_min")
    return n if type(n) is int and TTL_MIN <= n <= TTL_MAX and not forever(st) else 0


def connected(name, url):
    """The tunnel has its address. Nobody can open that before the public DNS knows it, so the time limit waits."""
    with locked():
        if st := read_state(name):
            st |= {"url": url, "reach": False, "wait_since": int(time.time())}
            if forever(st) or limit_of(st):
                st |= {"clock": 0, "expires": latest(limit_of(st))}
            write_state(name, st)


def look(name, host, heard):
    """Ask the public DNS once for the address of a tunnel that just got connected, and start the time limit when it can be opened. heard: when there was an answer
    last. Returns (when to ask again, heard), with 0 for heard once the address is known."""
    known, now = D.announced(host), time.time()
    heard = heard if known is None else now
    with locked():
        st = read_state(name)
        if st is None or st.get("url") != f"https://{host}":
            return now, 0
        waited = now - st.get("wait_since", 0)
        st["reach"] = known
        if held(st) and (known or waited >= WAIT or now - heard >= BLIND):
            st["clock"] = int(now)
            if limit_of(st):
                st["expires"] = until(limit_of(st))
        write_state(name, st)
    return now + (5 if waited < 120 else 15 if waited < WAIT else 60), 0 if known else heard


def tunnel(name, port, own):
    """One run of cloudflared: until the time is up, it stops by itself, or its address is dead. own["p"] = the process, for the signal handler."""
    p = own["p"] = subprocess.Popen(
        [CLOUDFLARED, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env={"PATH": "/opt/homebrew/bin:/usr/bin:/bin", "HOME": str(HOME)},
    )
    assert p.stdout is not None
    update_state(name, pid=p.pid)
    got, url, at, buf, silent, seen = False, "", None, b"", 0, time.time()
    began, asked, heard = seen, 0.0, 0.0
    while not ended(name) and p.poll() is None:
        r, _, _ = select.select([p.stdout], [], [], 1.0)
        if r:
            # os.read, not readline: select does not see lines that are already in Python's buffer, so the address would only be read with the next log line
            chunk = os.read(p.stdout.fileno(), 65536)
            if not chunk:
                break
            *lines, buf = (buf + chunk).split(b"\n")
            for line in (ln.decode(errors="replace") for ln in lines):
                if m := METRICS_RE.search(line):
                    at = m.groups()
                if (m := URL_RE.search(line)) and not url:
                    url = m.group(0)
                if url and not got and "Registered tunnel connection" in line:  # the address is announced only after the tunnel is really connected
                    connected(name, url)
                    got, heard = True, time.time()
        if not got and time.time() - began > CONNECT and not forever(read_state(name)):
            print("tidak tersambung ke Cloudflare", flush=True)
            break
        if got and heard and time.time() >= asked:
            asked, heard = look(name, url[len("https://") :], heard)
        if got and time.time() - seen >= PROBE:
            seen = time.time()
            silent = silent + 1 if ready(at) == 0 and online() else 0
            # Cloudflare forgets a Quick Tunnel after a long outage, and cloudflared then keeps knocking forever. With a time limit it stays as it is.
            if silent >= DEAD and forever(read_state(name)):
                break
    end(p)


def run(a):
    """Run by launchd: keep cloudflared going until the time is up. A tunnel with a limit ends with cloudflared; one without starts again."""
    name, port, own = a.name, int(a.port), {"p": None}

    def bye(signum=None, _=None):
        end(own["p"])
        # Asked to stop: by `macpanel public off`, which cleans up itself, or because the Mac shuts down. A tunnel without a limit must be there again after that.
        if signum is None or not forever(read_state(name)):
            cleanup(name)
            (PUBLIC_DIR / f"{name}.plist").unlink(missing_ok=True)
        sys.exit(0)

    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    if D.cut():
        bye(signal.SIGTERM)
    update_state(name, live=True, url="", reach=None, wait_since=0)
    tries = 0
    while not ended(name):
        began = time.time()
        tunnel(name, port, own)
        if D.told_to_stop() or not forever(read_state(name)):
            break
        update_state(name, url="", reach=None, wait_since=0)
        tries = 0 if time.time() - began > STEADY else tries
        again = time.time() + RETRY[min(tries, len(RETRY) - 1)]
        tries += 1
        while time.time() < again and not ended(name):
            time.sleep(1)
    bye(signal.SIGTERM if D.told_to_stop() else None)


ACTS = {"on": on, "off": off, "ttl": retime, "resume": resume, "status": status, "fixed": fixed, "hook": hook, "domain": domain, "_run": run, "_login": login_job}


def public(a):
    if a.act == "_tunnel":
        T.serve()
        return
    try:
        ACTS[a.act](a)
    except D.Problem as e:
        die(str(e))
