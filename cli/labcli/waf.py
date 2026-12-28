"""lab waf: request log, statistics source, IP list, request rules and rate limits for every site, in plain nginx.

Two generated files in server/nginx/guard/:
  http.conf    maps, zones and the log format; loaded by nginx.conf in front of the sites
  server.conf  loaded inside every site through snippets/tailnet_only.conf (and by the copy of a site that `lab public` opens)
Sites load it that way without a change. Only a site that has its own access list instead of that snippet, or none, gets one line in its configuration, so that
every site is covered. The settings are in guard/guard.json. The patterns look at the address and
the browser name only, never at what is sent in a form: this stops scanners and careless attacks, it does not make an unsafe app safe."""

import contextlib
import fcntl
import ipaddress
import json
import os
import re
import time

from labcli import nginx, undo
from labcli.core import OPS, die
from labcli.public import statements

NG = OPS / "nginx"
DIR = nginx.GUARD
STATE = DIR / "guard.json"
LOG = "/opt/homebrew/var/log/nginx/macpanel-sites.log"
SITE_RE = re.compile(nginx.LABEL)
MODES = ("log", "block", "off")
RATES = (2, 5, 10, 20, 50)  # requests per second and visitor; nginx needs one zone for each
MAX_IPS = 1000
# The panel is never covered: a rule or a blocked address must not lock its owner out.
UNTOUCHED = ("panel",)

W = r"(?:\s|\+|%20|%09|%0a|/\*[^*]*\*/)"  # a space in an address
# (id, what is looked at, pattern). The id is stored with every hit and has a text in the UI (waf.rule.<id>).
RULES = [
    ("scanner", "$http_user_agent", r"sqlmap|nikto|nuclei|masscan|zgrab|wpscan|acunetix|nessus|dirbuster|gobuster|feroxbuster|\bffuf\b|wfuzz|nmap scripting|openvas"),
    ("secret", "$request_uri", r"(?:/|%2f)\.(?:env|git|svn|hg|aws|ssh|htpasswd|npmrc|docker)(?:[/?._-]|%2f|$)|/(?:id_rsa|wp-config\.php[._~])"),
    ("traversal", "$request_uri", r"(?:\.|%2e|%252e){2}(?:/|\\|%2f|%5c|%252f)|(?:/|%2f)etc(?:/|%2f)(?:passwd|shadow)"),
    ("sqli", "$request_uri", rf"union{W}+(?:all{W}+)?select|(?:\x27|%27|\x22|%22){W}*(?:or|and){W}+[^&]{{1,40}}(?:=|%3d|like)|(?:sleep|benchmark|pg_sleep)(?:\(|%28)[0-9]|information_schema"),
    ("xss", "$request_uri", r"(?:<|%3c)(?:/|%2f)?script|(?:<|%3c)[a-z]+[^&]{0,80}on(?:error|load|click|mouseover)(?:=|%3d)|[?&][^&]*(?:=|%3d)javascript(?::|%3a)"),
    ("code", "$request_uri", rf"(?:php|phar|expect)(?::|%3a)(?://|%2f%2f)|(?:\$|%24)(?:\{{|%7b)jndi(?::|%3a)|allow_url_include|eval-stdin\.php|(?:;|%3b|\||%7c|`|%60){W}*(?:wget|curl|bash|nc){W}"),
]
LOGIN = r"^POST\|[^?]*/(?:login|log-in|signin|sign-in|masuk|wp-login\.php)/?(?:\?|$)"


def load():
    try:
        d = json.loads(STATE.read_text())
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    sites = {k: v for k, v in (d.get("sites") or {}).items() if SITE_RE.fullmatch(k) and isinstance(v, dict)}
    clean = {k: {"mode": v.get("mode") if v.get("mode") in MODES else "log", "rate": v.get("rate") if v.get("rate") in RATES else 0, "login": v.get("login") is True} for k, v in sites.items()}
    ips = []
    for x in d.get("ips") or []:
        with contextlib.suppress(ValueError, TypeError, AttributeError, KeyError):
            ips.append({"ip": address(x["ip"]), "act": "allow" if x.get("act") == "allow" else "deny", "note": note(x.get("note")), "at": int(x.get("at") or 0)})
    return {"sites": clean, "ips": ips}


def site(state, name):
    return state["sites"].get(name, {"mode": "log", "rate": 0, "login": False})


def note(s):
    return re.sub(r"[^\w .,:()/@+-]", "", str(s or ""))[:80]


def address(s):
    """One address or a range, written the one way that nginx and the list use. ValueError when it is none."""
    n = ipaddress.ip_network(str(s).strip(), strict=False)
    if n.version == 6 and n.prefixlen == 128 and n.network_address.ipv4_mapped:
        n = ipaddress.ip_network(n.network_address.ipv4_mapped)
    return str(n.network_address) if n.prefixlen == n.max_prefixlen else str(n)


def refused(ip):
    """Why this address may not be blocked, or ""."""
    n = ipaddress.ip_network(ip)
    if n.prefixlen < (8 if n.version == 4 else 16):
        return "rentang ini terlalu besar untuk diblokir"
    if any(n.version == p.version and n.overlaps(p) for p in map(ipaddress.ip_network, ("127.0.0.0/8", "::1/128"))):
        return "alamat Mac ini sendiri tidak bisa diblokir"
    return ""


def names(*sites):
    """Pattern for $server_name of these sites. That is always the first name in the site's configuration, <site>.<suffix>, whatever name was asked for; so a
    change of the domain suffix needs nothing here."""
    return f"(?:{'|'.join(sorted(map(re.escape, sites)))})\\."


def http_conf(state):
    pick = lambda f: [n for n, s in state["sites"].items() if f(s) and n not in UNTOUCHED]
    out = [
        "# Written by `lab waf`; changes made here are lost. Settings: guard.json.",
        # Behind a tunnel or Tailscale Funnel everyone seems to come from this Mac; the last address in X-Forwarded-For was added by the tunnel itself.
        'map "$remote_addr|$http_x_forwarded_for" $mp_client {',
        "    default $remote_addr;",
        r'    "~^(?:127\.0\.0\.1|::1)\|(?:.*[,\s])?(?<mp_last>[0-9a-fA-F.:]+)$" $mp_last;',
        "}",
        "geo $mp_client $mp_ip {",
        "    default none;",
        *(f"    {x['ip']} {x['act']};" for x in state["ips"]),
        "}",
        "map $server_name $mp_mode {",
        "    default log;",
        f'    "~^{names(*UNTOUCHED)}" off;',
        *(f'    "~^{names(*n)}" {m};' for m in ("block", "off") if (n := pick(lambda s, m=m: s["mode"] == m))),
        "}",
    ]
    # A map looks at one thing, so the rules are a chain: each one falls back on the answer of the rule before it, and the last one holds the result.
    before = '""'
    for i, (rid, var, rx) in enumerate(RULES):
        out += [f"map {var} $mp_r{i} {{", f"    default {before};", f'    "~*{quoted(rx)}" {rid};', "}"]
        before = f"$mp_r{i}"
    out += [
        'map "$mp_mode|$mp_ip|$mp_r%d" $mp_verdict {' % (len(RULES) - 1),
        '    default "";',
        r'    "~^off\|" "";',
        r'    "~\|allow\|" "";',
        r'    "~\|deny\|" ip;',
        r'    "~^block\|none\|." block;',
        r'    "~^log\|none\|." log;',
        "}",
        'map $mp_verdict $mp_stop { default ""; ip 1; block 1; }',
        # Port 80 only sends people on to https, and the panel looks at every site twice a minute: neither is a visit.
        'map "$mp_mode|$server_port|$http_user_agent" $mp_log { default 1; "~^off\\|" 0; "~^[a-z]+\\|80\\|" 0; "~\\|panel-probe$" 0; }',
    ]
    real = r"\|(?!127\.0\.0\.1$|::1$).+$"  # what runs on this Mac is never slowed down
    for r in RATES:
        n = pick(lambda s, r=r: s["rate"] == r and s["mode"] != "off")
        on = [f'    "~^(?:none){real[:2]}{names(*n)}[^|]*{real}" "$server_name $mp_client";'] if n else []
        out += [f'map "$mp_ip|$server_name|$mp_client" $mp_k{r} {{', '    default "";', *on, "}", f"limit_req_zone $mp_k{r} zone=mp_{r}:2m rate={r}r/s;"]
    n = pick(lambda s: s["login"] and s["mode"] != "off")
    out += ['map "$request_method|$request_uri" $mp_login {', "    default 0;", f'    "~*{quoted(LOGIN)}" 1;', "}"]
    on = [f'    "~^1\\|none\\|{names(*n)}[^|]*{real}" "$server_name $mp_client";'] if n else []
    out += ['map "$mp_login|$mp_ip|$server_name|$mp_client" $mp_kl {', '    default "";', *on, "}", "limit_req_zone $mp_kl zone=mp_login:2m rate=10r/m;"]
    fields = '{"t":$msec,"h":"$server_name","ip":"$mp_client","m":"$request_method","u":"$request_uri","s":$status,"b":$body_bytes_sent,"d":$request_time,"a":"$http_user_agent","r":"$mp_r%d","v":"$mp_verdict","l":"$limit_req_status"}'
    out += ["log_format macpanel escape=json '" + fields % (len(RULES) - 1) + "';", ""]
    return "\n".join(out)


def quoted(rx):
    """A pattern inside double quotes in an nginx file: nginx itself turns two backslashes into one there, and a double quote would end it."""
    return rx.replace(r"\\", r"\\\\").replace('"', r"\x22")


def server_conf():
    return "\n".join(
        [
            "# Written by `lab waf`; changes made here are lost.",
            f"access_log {LOG} macpanel if=$mp_log;",
            "if ($mp_stop) { return 403; }",
            "limit_req_status 429;",
            *(f"limit_req zone=mp_{r} burst={r * 4} nodelay;" for r in RATES),
            "limit_req zone=mp_login burst=5 nodelay;",
            "",
        ]
    )


INCLUDE_HTTP = f"include {DIR}/http[.]conf;"
INCLUDE_SERVER = nginx.GUARD_SERVER
# Word for word as in the repo's nginx/ files: install.sh replaces a file with a newer one only when it equals a released version.
NOTE_HTTP = "# Log format, maps and limits for all sites, written by `lab waf`. The brackets make it a pattern, so it may be absent."
NOTE_SERVER = "# The log for the statistics, blocked addresses and request rules (`lab waf`)."


def guarded(body):
    """Whether this server block loads the guard: itself, or through a file that it includes."""
    for raw, name, _ in statements(body):
        m = re.search(r"\binclude\s+([^\s;]+)\s*;", raw) if name == "include" else None
        if not m:
            continue
        if INCLUDE_SERVER in raw or m[1] == str(NG / "snippets/tailnet_only.conf"):  # that one gets its line in apply()
            return True
        with contextlib.suppress(OSError):
            if INCLUDE_SERVER in open(m[1]).read():
                return True
    return False


def serves(body):
    """A block that answers visitors. One on port 80 that only sends them on to https is no visit."""
    found = list(statements(body))
    ports = [m[1] for raw, n, _ in found if n == "listen" and (m := re.search(r"\blisten\s+(?:\S*:)?(\d+)[\s;]", raw))]
    return bool(ports) and (any(p != "80" for p in ports) or all(n != "return" for _, n, _ in found))


def with_guard(text):
    """The configuration of a site with the guard in every block that lacks it; the same text when nothing is missing."""
    out, end = "", 0
    for raw, name, body in statements(text):
        end += len(raw)
        if name == "server" and body is not None and serves(body) and not guarded(body):
            at = len(raw) - 1 - len(body)
            raw = f"{raw[:at]}\n    {NOTE_SERVER}\n    {INCLUDE_SERVER}{raw[at:]}"
        out += raw
    return out + text[end:]


def site_files():
    """Every site except the panel, also the paused ones: they must be covered when they come back."""
    return [p for p in sorted((NG / "sites").glob("*.conf*")) if p.name.endswith((".conf", ".conf.disabled")) and p.name.split(".conf")[0] not in UNTOUCHED]


def uncovered():
    """{file: what it should be} for the sites that the WAF does not see."""
    out = {}
    for p in site_files():
        with contextlib.suppress(OSError, UnicodeDecodeError):
            text = p.read_text()
            if (new := with_guard(text)) != text:
                out[p] = new
    return out


def write(path, text):
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text)
    tmp.replace(path)


@contextlib.contextmanager
def locked():
    DIR.mkdir(parents=True, exist_ok=True)
    with (DIR / ".lock").open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def apply(state):
    """Write everything, let nginx check it, and load it. "" when done; otherwise the reason, and every file is what it was before."""
    main, snip = nginx.NGINX_CONF, NG / "snippets/tailnet_only.conf"
    text = main.read_text()
    new = {DIR / "http.conf": http_conf(state), DIR / "server.conf": server_conf(), STATE: json.dumps(state, indent=1)}
    if INCLUDE_HTTP not in text:
        m = re.search(r"^([ \t]*)include\s+\S*/nginx/sites/\*\.conf;", text, re.M)
        if not m:
            return f"nginx.conf tidak memuat nginx/sites/*.conf; tambahkan sendiri di atasnya: {INCLUDE_HTTP}"
        new[main] = text[: m.start()] + f"{m[1]}{NOTE_HTTP}\n{m[1]}{INCLUDE_HTTP}\n" + text[m.start() :]
    if snip.exists() and INCLUDE_SERVER not in (s := snip.read_text()):
        new[snip] = s.rstrip("\n") + f"\n{NOTE_SERVER}\n{INCLUDE_SERVER}\n"
    late = uncovered()
    new |= late
    old = {f: f.read_bytes() if f.exists() else None for f in new}
    if all(old[f] == t.encode() for f, t in new.items()):
        return ""

    def back():
        for f, b in old.items():
            f.unlink(missing_ok=True) if b is None else write(f, b.decode())

    now = time.strftime("%Y%m%d-%H%M%S")
    if main in new:
        main.with_name(f"nginx.conf.bak.{now}").write_bytes(old[main])
    for f in late:  # next to nginx.conf: everything in sites/ that ends in .conf is loaded
        (NG / f"{f.name}.bak-{now}").write_bytes(old[f])
    with undo.on_failure(back, "dibatalkan; pengaturan nginx dikembalikan"):
        for f, t in new.items():
            write(f, t)
        r = nginx.nginx_test()
        why = (r.stdout + r.stderr).strip()[-300:] if r.returncode else nginx.reload_error()
    if why:
        back()
        if not r.returncode:
            nginx.reload_error()
    return why


def install():
    """`lab setup upgrade` and a first install: switch the log on, with the rules only watching. Without nginx there is nothing to do."""
    if not nginx.NGINX_CONF.exists():
        return ""
    with locked():
        try:
            return apply(load())
        except OSError as e:
            return "" if (e.filename or "").endswith("/nginx") else str(e)


def change(f):
    with locked():
        s = load()
        f(s)
        why = apply(s)
    if why:
        die(f"nginx menolak, pengaturan lama dikembalikan: {why}")


def set_site(a):
    if not SITE_RE.fullmatch(a.name or "") or not any((NG / f"sites/{a.name}.conf{x}").exists() for x in ("", ".disabled")):
        die(f"situs '{a.name}' tidak ada")
    if a.name in UNTOUCHED:
        die("panel tidak dijaga WAF, supaya Anda tidak terkunci di luar")

    def f(s):
        v = dict(site(s, a.name))
        if a.mode:
            v["mode"] = a.mode
        if a.rate is not None:
            v["rate"] = a.rate
        if a.login:
            v["login"] = a.login == "on"
        s["sites"][a.name] = v

    change(f)
    print(f"OK: WAF situs '{a.name}' diatur")


def set_ip(a):
    try:
        ip = address(a.ip)
    except ValueError:
        die("alamat IP tidak valid (contoh: 203.0.113.7 atau 203.0.113.0/24)")
    if a.what == "block" and (why := refused(ip)):
        die(why)

    def f(s):
        rest = [x for x in s["ips"] if x["ip"] != ip]
        if a.what == "remove":
            if len(rest) == len(s["ips"]):
                die(f"{ip} tidak ada di daftar")
        elif len(rest) >= MAX_IPS:
            die(f"daftar IP penuh (maksimal {MAX_IPS})")
        else:
            rest.append({"ip": ip, "act": "allow" if a.what == "allow" else "deny", "note": note(a.note), "at": int(time.time())})
        s["ips"] = rest

    change(f)
    if a.what == "block":
        print(f"OK: {ip} diblokir")
    elif a.what == "allow":
        print(f"OK: {ip} selalu diizinkan")
    else:
        print(f"OK: {ip} dikeluarkan dari daftar")


def forget(name):
    """The site is gone: a new site with this name starts clean."""
    if name in load()["sites"]:
        with locked():
            s = load()
            s["sites"].pop(name, None)
            apply(s)


def status(as_json):
    s = load()
    have = sorted({p.name.split(".conf")[0] for p in site_files()})
    late = {p.name.split(".conf")[0] for p in uncovered()}
    on = (DIR / "server.conf").exists() and nginx.NGINX_CONF.exists() and INCLUDE_HTTP in nginx.NGINX_CONF.read_text()
    d = {"on": on, "log": LOG, "rates": list(RATES), "sites": [{"name": n, **site(s, n), "covered": n not in late} for n in have], "ips": s["ips"]}
    if as_json:
        print(json.dumps(d))
        return
    print("WAF: " + ("on" if on else "off (lab waf install)"))
    for x in d["sites"]:
        print(f"{x['name']:40} {x['mode']:6} {str(x['rate']) + '/dtk' if x['rate'] else '-':8} {'login' if x['login'] else '-':6}{'' if x['covered'] else ' belum dijaga: lab waf install'}".rstrip())
    for x in d["ips"]:
        print(f"{x['act']:6} {x['ip']}  {x['note']}".rstrip())


def waf_cmd(a):
    if a.act == "status":
        return status(a.json)
    if a.act == "install":
        why = install()
        if why:
            die(f"nginx menolak, pengaturan lama dikembalikan: {why}")
        print("OK: WAF terpasang")
        return None
    return set_site(a) if a.act == "site" else set_ip(a)


if os.environ.get("MACPANEL_NGINX_LOG"):  # tests with a real nginx in a sandbox
    LOG = os.environ["MACPANEL_NGINX_LOG"]
