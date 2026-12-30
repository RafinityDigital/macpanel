"""macpanel waf: request log, statistics source, IP list, request rules and rate limits for every site, in plain nginx.

Two generated files in server/nginx/guard/:
  http.conf    maps, zones and the log format; loaded by nginx.conf in front of the sites
  server.conf  loaded inside every site through snippets/tailnet_only.conf (and by the copy of a site that `macpanel public` opens)
Sites load it that way without a change. Only a site that has its own access list instead of that snippet, or none, gets one line in its configuration, so that
every site is covered. The settings are in guard/guard.json.
The same two files carry the pages that nginx shows itself (pages.py), and guard.json also keeps what `macpanel public https`, `auth` and `emergency` were set to. The patterns look at the address and
the browser name only, never at what is sent in a form: this stops scanners and careless attacks, it does not make an unsafe app safe.

What the owner blocks (addresses, browser names, pages, countries) holds for all sites or for the ones that were chosen, whatever the mode of a site is: the
mode is about the rules only. What was decided for one site goes before what was decided for all of them."""

import contextlib
import fcntl
import hashlib
import ipaddress
import json
import os
import re
import shutil
import time
from urllib.parse import unquote

from labcli import nginx, pages, public, publicdomain, undo
from labcli.core import OPS, die
from labcli.public import access_list_include, included, statements
from labcli.publicdomain import Problem

NG = OPS / "nginx"
DIR = nginx.GUARD
STATE = DIR / "guard.json"
LOG = "/opt/homebrew/var/log/nginx/macpanel-sites.log"
SITE_RE = re.compile(nginx.LABEL)
MODES = ("log", "block", "off")  # of the rules; a site where nothing at all is looked at (the panel, a paused site) is "out" in the generated file
RATES = (2, 5, 10, 20, 50)  # requests per second and visitor; nginx needs one zone for each
MAX_IPS = 1000
COPY_RE = re.compile(r"guard\.json\.rusak-[0-9-]+")  # a settings file that could not be read
KINDS = ("ua", "path", "country")  # what can be blocked besides addresses
MAX_BLOCKS = 200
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
    s, _ = read()
    told = s["damaged"]
    return s | {"damaged": damaged() or (told if COPY_RE.fullmatch(told) and (DIR / told).exists() else "")}


def read():
    """(the settings, whether the file holds something that cannot be used). The file is not trusted: what is wrong becomes empty, and everything next to it stays. An
    entry without a usable address, value, decision or list of sites goes as a whole: it must not block more than was asked for."""
    wrong = []

    def want(v, kind):
        """The value when it is of this kind, otherwise an empty one. A part that is absent never gets here: older versions did not write every part."""
        if type(v) is kind and not (kind is str and re.search(r"[\ud800-\udfff]", v)):  # half a character, which cannot be written to a file
            return v
        wrong.append(v)
        return kind()

    def one_of(v, allowed):
        """The value when it is allowed, otherwise the first one."""
        if type(v) is type(allowed[0]) and v in allowed:
            return v
        wrong.append(v)
        return allowed[0]

    def usable(rows, f):
        for x in rows:
            try:
                yield f(x)
            except (ValueError, TypeError, KeyError):
                wrong.append(x)

    def text(x, k):
        if type(x[k]) is not str:
            raise ValueError(k)
        return x[k]

    def act(x, *allowed):
        if "act" in x and text(x, "act") not in allowed:
            raise ValueError("act")
        return x.get("act", "deny")

    def about(x):
        """Where an entry holds (no names = all sites), its note and its date. ValueError when none of its sites has a usable name: it must not turn into one for all."""
        sites, at = x.get("sites", []), want(x.get("at", 0), int)
        if type(sites) is not list:
            raise ValueError("sites")
        names_ = sorted({n for n in sites if isinstance(n, str) and SITE_RE.fullmatch(n)})
        if any(n not in names_ for n in sites):
            wrong.append(sites)
        if sites and not names_:
            raise ValueError("sites")
        return {"sites": names_, "note": note(want(x.get("note", ""), str)), "at": at if 0 <= at < 10**11 else 0}

    def own_page(code, html):
        if code not in pages.OWN_CODES or type(html) is not str:
            raise ValueError(code)
        return code, pages.own_html(html)

    def by_site(part):
        for k, v in want(d.get(part, {}), dict).items():
            if SITE_RE.fullmatch(k) and isinstance(v, dict):
                yield k, v
            else:
                wrong.append(k)

    gone = False
    try:
        d = want(json.loads(STATE.read_text()), dict)
    except OSError:
        d, gone = {}, True
    except (ValueError, RecursionError) as e:
        d = {}
        wrong.append(e)
    s = {
        "sites": {k: {"mode": one_of(v.get("mode", "log"), MODES), "rate": one_of(v.get("rate", 0), (0, *RATES)), "login": want(v.get("login", False), bool)} for k, v in by_site("sites")},
        "ips": settled(usable(want(d.get("ips", []), list), lambda x: {"ip": address(text(x, "ip")), "act": act(x, "deny", "allow"), **about(x)})),
        "blocks": settled(usable(want(d.get("blocks", []), list), lambda x: block(text(x, "kind"), text(x, "value"), act(x, "deny", "only") == "only") | about(x))),
        "pages": {
            k: {
                "maint": want(v.get("maint", False), bool),
                "note": pages.notice(want(v.get("note", ""), str)),
                "html": dict(usable(want(v.get("html", {}), dict).items(), lambda x: own_page(*x))),
            }
            for k, v in by_site("pages")
        },
        "public": {k: {"https": one_of(v.get("https", True), (True, False)), "auth": one_of(v.get("auth", False), (True, False))} for k, v in by_site("public")},
        "urgent": publicdomain.stricter(d.get("urgent", publicdomain.OPEN)),
        "damaged": want(d.get("damaged", ""), str),
    }
    if "urgent" in d and publicdomain.valid_level(d["urgent"]) is None:
        wrong.append(d["urgent"])
    if wrong or gone:  # what was lost with the file: an address that asks for a password now goes on asking
        for n in public.asking():
            s["public"].setdefault(n, {"https": True, "auth": True})
    return s, bool(wrong)


def block(kind, value, only=False):
    """One entry of the block list, written one way. ValueError with the reason when it cannot be used."""
    v = str(value or "").strip()
    if not v.isprintable():
        raise ValueError("isinya memuat karakter yang tidak bisa dipakai")
    if kind == "ua":
        if not re.fullmatch(r"[ -~]{3,120}", v):
            raise ValueError("nama browser: 3-120 karakter biasa, misalnya AhrefsBot")
    elif kind == "path":
        if not re.fullmatch(r"/[^?#]{0,199}", v):
            raise ValueError("alamat halaman diawali / dan tanpa tanda tanya, misalnya /admin atau /*.sql")
        v = re.sub(r"/{2,}", "/", v).rstrip("/")
        if not v.strip("*/"):
            raise ValueError("itu akan menutup seluruh situs")
    elif kind == "country":
        v = v.upper()
        if not re.fullmatch(r"[A-Z]{2}|T1", v):
            raise ValueError("kode negara dua huruf, misalnya ID")
    else:
        raise ValueError("jenis blokir: ua, path, atau country")
    act = "only" if only and kind == "country" else "deny"
    return {"id": hashlib.sha256(f"{kind}|{act}|{v.lower()}".encode()).hexdigest()[:12], "kind": kind, "act": act, "value": v}


def settled(entries):
    """The list with one decision per site for the same address, browser, page or country: the last one. An entry for all sites and those for chosen sites stand
    next to each other; the ones for chosen sites that say the same become one."""
    out = {}
    for new in entries:
        key = (new.get("kind"), (new.get("value") or new["ip"]).lower())
        chosen, rows = {*new["sites"]}, []
        for x in out.pop(key, []):
            if bool(x["sites"]) != bool(chosen):
                rows.append(x)
            elif x["sites"] and x["act"] == new["act"]:
                new = new | {"sites": sorted({*x["sites"], *new["sites"]}), "note": new["note"] or x["note"]}
            elif left := [n for n in x["sites"] if n not in chosen]:
                rows.append(x | {"sites": left})
        out[key] = [*rows, new]
    return [x for rows in out.values() for x in rows]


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


def groups(sites):
    """names() for many sites, in parts: nginx reads at most 4096 bytes as one parameter."""
    every = sorted(sites)
    return [names(*every[i : i + 40]) for i in range(0, len(every), 40)]


def scoped(entries):
    """{site: its own entries}; the ones for all sites are under ""."""
    out = {}
    for x in entries:
        for n in x["sites"] or [""]:
            if n not in UNTOUCHED:
                out.setdefault(n, []).append(x)
    return out


def ip_maps(ips):
    """$mp_ip: deny, allow or none. What was set for the site itself goes before the list for all sites; inside a list the narrowest range decides."""
    lists = scoped(ips)
    geo = lambda var, rows: [f"geo $mp_client {var} {{", "    default none;", *(f"    {x['ip']} {x['act']};" for x in rows), "}"]
    out = geo("$mp_ipall", lists.pop("", []))
    own = sorted(lists)
    for i, n in enumerate(own):
        out += geo(f"$mp_ip{i}", lists[n])
    out += ["map $server_name $mp_ipown {", "    default none;", *(f'    "~^{names(n)}" $mp_ip{i};' for i, n in enumerate(own)), "}"]
    return [*out, "map $mp_ipown $mp_ip { default $mp_ipown; none $mp_ipall; }"]


def block_maps(blocks):
    """$mp_b: country, path, ua, or nothing."""
    of = lambda kind, act="deny": [x for x in blocks if x["kind"] == kind and x["act"] == act]
    where = lambda x: [rf"^{g}[^|]*\|" for g in groups(x["sites"])] or [r"^[^|]*\|"]
    out = [
        # Cloudflare names the country and replaces what a visitor claims. Only the listener of `macpanel public` is behind Cloudflare for certain.
        'map "$server_name|$http_cf_ipcountry" $mp_cc { default ""; "~\\.public\\.invalid\\|(?<mp_c2>[A-Z][A-Z0-9])$" $mp_c2; }',
        'map "$server_name|$mp_cc" $mp_bc {',
        '    default "";',
    ]
    # nginx takes the first line that fits, so what was decided for a site itself is written before what holds for all of them.
    refuse = lambda chosen: [f'    "~{w}{x["value"]}$" country;' for x in of("country") if bool(x["sites"]) == chosen for w in where(x)]
    out += refuse(True)
    lists = {n: "|".join(sorted({x["value"] for x in rows})) for n, rows in scoped(of("country", "only")).items()}
    everywhere = lists.pop("", "")
    for n, own in sorted(lists.items()):  # a site with a list of its own goes by that one
        out.append(f'    "~^{names(n)}[^|]*\\|(?!(?:{own})$)." country;')
    out += [f'    "~^{g}" "";' for g in groups(lists)]
    out += refuse(False)
    if everywhere:
        out.append(f'    "~^[^|]*\\|(?!(?:{everywhere})$)." country;')
    # $uri is the address as nginx resolves it: decoded, without // and /../. Files on a Mac are found in capitals too, and /index.php/admin is /admin for Laravel.
    page = lambda v: ".*".join(re.escape(decoded(p)) for p in v.split("*"))
    out += ["}", 'map "$server_name|$uri" $mp_bp {', "    default $mp_bc;"]
    out += [f'    "~*(?s){quoted(w)}(?:/index\\.php)?{quoted(page(x["value"]))}(?:/|$)" path;' for x in of("path") for w in where(x)]
    out += ["}", 'map "$server_name|$http_user_agent" $mp_b {', "    default $mp_bp;"]
    out += [f'    "~*{quoted(w)}.*{quoted(re.escape(x["value"]))}" ua;' for x in of("ua") for w in where(x)]
    return [*out, "}"]


def decoded(page):
    """/a%20b, as a browser shows and copies it, is /a b for nginx. The same in plain() of internal/traffic/visitors.go."""
    s = unquote(page)
    return s if s.isprintable() and "\ufffd" not in s else page


def http_conf(state, paused=None):
    """paused: {site: (names, access lines, certificate, key)}."""
    paused = paused or {}
    pick = lambda f: [n for n, s in state["sites"].items() if f(s) and n not in UNTOUCHED]
    out = [
        "# Written by `macpanel waf`; changes made here are lost. Settings: guard.json.",
        # Behind a tunnel or Tailscale Funnel everyone seems to come from this Mac; the last address in X-Forwarded-For was added by the tunnel itself.
        'map "$remote_addr|$http_x_forwarded_for" $mp_client {',
        "    default $remote_addr;",
        r'    "~^(?:127\.0\.0\.1|::1)\|(?:.*[,\s])?(?<mp_last>[0-9a-fA-F.:]+)$" $mp_last;',
        "}",
        *ip_maps(state["ips"]),
        *block_maps(state["blocks"]),
        "map $server_name $mp_mode {",
        "    default log;",
        *(f'    "~^{g}" out;' for g in groups([*UNTOUCHED, *paused])),  # someone who sees that a site is paused is no visit
        *(f'    "~^{g}" {m};' for m in ("block", "off") for g in groups(pick(lambda s, m=m: s["mode"] == m))),
        "}",
    ]
    # A map looks at one thing, so the rules are a chain: each one falls back on the answer of the rule before it, and the last one holds the result.
    before = '""'
    for i, (rid, var, rx) in enumerate(RULES):
        out += [f"map {var} $mp_r{i} {{", f"    default {before};", f'    "~*{quoted(rx)}" {rid};', "}"]
        before = f"$mp_r{i}"
    out += [
        'map "$mp_mode|$mp_ip|$mp_b|$mp_r%d" $mp_verdict {' % (len(RULES) - 1),
        '    default "";',
        r'    "~^out\|" "";',
        r'    "~\|allow\|" "";',
        r'    "~\|deny\|" ip;',
        r'    "~\|none\|(?<mp_kind>country|path|ua)\|" $mp_kind;',
        r'    "~^block\|none\|\|." block;',
        r'    "~^log\|none\|\|." log;',
        "}",
        'map $mp_verdict $mp_stop { default 1; "" ""; log ""; }',
        # For the statistics: the site that a visitor came from, without the page there, and whether a page was sent (not a picture or a script).
        'map $http_referer $mp_from { default ""; "~*^https?://(?<mp_rh>[a-z0-9.-]{1,100})(?:[:/?#]|$)" $mp_rh; }',
        'map "$host|$mp_from" $mp_ref { default $mp_from; "~*^([^|]+)\\|\\1$" ""; }',
        # Inertia sends the next page as JSON; its partial reloads are no new page.
        'map "$sent_http_content_type|$sent_http_x_inertia|$http_x_inertia_partial_component" $mp_html { default 0; "~*^text/html" 1; "~*\\|true\\|$" 1; }',
        # Port 80 only sends people on to https, the panel looks at every site twice a minute, and the owner looks at an error page: none of them is a visit.
        'map "$mp_peek|$mp_mode|$server_port|$http_user_agent" $mp_log { default 1; "~^[^|]" 0; "~^\\|out\\|" 0; "~^\\|[a-z]+\\|80\\|" 0; "~\\|panel-probe$" 0; }',
        *pages.http_lines(names, groups, state.get("pages") or {}, list(paused), bool((state.get("urgent") or {}).get("level"))),
    ]
    real = r"\|(?!127\.0\.0\.1$|::1$).+$"  # what runs on this Mac is never slowed down
    for r in RATES:
        on = [f'    "~^none\\|{g}[^|]*{real}" "$server_name $mp_client";' for g in groups(pick(lambda s, r=r: s["rate"] == r and s["mode"] != "off"))]
        out += [f'map "$mp_ip|$server_name|$mp_client" $mp_k{r} {{', '    default "";', *on, "}", f"limit_req_zone $mp_k{r} zone=mp_{r}:2m rate={r}r/s;"]
    out += ['map "$request_method|$request_uri" $mp_login {', "    default 0;", f'    "~*{quoted(LOGIN)}" 1;', "}"]
    on = [f'    "~^1\\|none\\|{g}[^|]*{real}" "$server_name $mp_client";' for g in groups(pick(lambda s: s["login"] and s["mode"] != "off"))]
    out += ['map "$mp_login|$mp_ip|$server_name|$mp_client" $mp_kl {', '    default "";', *on, "}", "limit_req_zone $mp_kl zone=mp_login:2m rate=10r/m;"]
    fields = '{"t":$msec,"h":"$server_name","ip":"$mp_client","m":"$request_method","u":"$request_uri","s":$status,"b":$body_bytes_sent,"d":$request_time,"a":"$http_user_agent","r":"$mp_r%d","v":"$mp_verdict","l":"$limit_req_status","f":"$mp_ref","c":"$mp_cc","p":$mp_html,"i":"$mp_rid"}'
    out += ["log_format macpanel escape=json '" + fields % (len(RULES) - 1) + "';", *pages.paused_servers(paused.values()), ""]
    return "\n".join(out)


def quoted(rx):
    """A pattern inside double quotes in an nginx file: nginx itself turns two backslashes into one there, and a double quote would end it."""
    return rx.replace(r"\\", r"\\\\").replace('"', r"\x22")


def server_conf():
    return "\n".join(
        [
            "# Written by `macpanel waf`; changes made here are lost.",
            f"access_log {LOG} macpanel if=$mp_log;",
            "if ($mp_stop) { return 403; }",
            "limit_req_status 429;",
            *(f"limit_req zone=mp_{r} burst={r * 4} nodelay;" for r in RATES),
            "limit_req zone=mp_login burst=5 nodelay;",
            *pages.server_lines(nginx.version()),
            "",
        ]
    )


INCLUDE_HTTP = f"include {DIR}/http[.]conf;"
INCLUDE_SERVER = nginx.GUARD_SERVER
# Word for word as in the repo's nginx/ files: install.sh replaces a file with a newer one only when it equals a released version.
NOTE_HTTP = "# Log format, maps and limits for all sites, written by `lab waf`. The brackets make it a pattern, so it may be absent."
NOTE_SERVER = "# The log for the statistics, blocked addresses and request rules (`lab waf`)."


LISTS = ("snippets/tailnet_only.conf", "snippets/panel_devices.conf")  # the access lists of the panel; apply() puts the guard in them


def guarded(body):
    """Whether this server block loads the guard: itself, or through a file that it includes."""
    lists = [os.path.realpath(NG / x) for x in LISTS]
    for raw, name, _ in statements(body):
        if name != "include":
            continue
        if INCLUDE_SERVER in raw:
            return True
        for path in included(raw, NG):
            if path in lists:
                return True
            with contextlib.suppress(OSError, UnicodeDecodeError):
                if INCLUDE_SERVER in open(path).read():
                    return True
    return False


def serves(body):
    """A block that answers visitors. One on port 80 that only sends them on to https is no visit."""
    found = list(statements(body))
    ports = [m[1] for raw, n, _ in found if n == "listen" and (m := re.search(r"\blisten\s+(?:\S*:)?(\d+)[\s;]", raw))]
    return bool(ports) and (any(p != "80" for p in ports) or all(n != "return" for _, n, _ in found))


def with_guard(text):
    """The configuration of a site with the guard once in every block; the same text when nothing has to change. nginx refuses a block that loads it twice:
    that happens to a site that got a line of its own while its access list did not bring the guard yet."""
    out, end = "", 0
    for raw, name, body in statements(text):
        end += len(raw)
        if name == "server" and body is not None:
            at, rest = len(raw) - 1 - len(body), "".join(r for r, n, _ in statements(body) if not (n == "include" and INCLUDE_SERVER in r))
            if serves(body) and not guarded(body):
                raw = f"{raw[:at]}\n    {NOTE_SERVER}\n    {INCLUDE_SERVER}{raw[at:]}"
            elif INCLUDE_SERVER in body and guarded(rest):
                raw = raw[:at] + re.sub(rf"[ \t]*(?:{re.escape(NOTE_SERVER)}|{re.escape(INCLUDE_SERVER)})[ \t]*\n?", "", body) + "}"
        out += raw
    return out + text[end:]


def own_first(text):
    """An `error_page` of the site itself goes in front of the guard: nginx uses the first one for a code, and the site's own page has to win."""
    out, end = "", 0
    for raw, name, body in statements(text):
        end += len(raw)
        if name == "server" and body is not None:
            parts, seen, late = [r for r, _, _ in statements(body)], False, []
            for r, n, _ in statements(body):
                if n == "error_page" and seen:
                    late.append(r)
                seen = seen or (n == "include" and guarded(r))
            if late:
                at = len(raw) - 1 - len(body)
                raw = raw[:at] + "".join(late) + "".join(r for r in parts if r not in late) + body[sum(map(len, parts)) :] + "}"
        out += raw
    return out + text[end:]


def paused_sites():
    """{site: (names, access lines, certificate, key)} for the sites whose configuration nginx does not read."""
    out = {}
    for p in site_files():
        name = p.name.split(".conf")[0]
        if not p.name.endswith(".disabled") or p.with_name(f"{name}.conf").exists():
            continue
        with contextlib.suppress(OSError, UnicodeDecodeError):
            for _, kind, body in statements(p.read_text()):
                found = list(statements(body)) if kind == "server" and body is not None else []
                one = lambda d, found=found: next((m[1] for raw, n, _ in found if n == d and (m := re.search(rf"\b{d}\s+(/[^\s;$\"']+)\s*;", raw))), "")
                hosts = [h for raw, n, _ in found if n == "server_name" for h in re.sub(r"#.*", "", raw).split("server_name", 1)[1].rstrip("; \n").split()]
                pem, key = one("ssl_certificate"), one("ssl_certificate_key")
                if pem and key and hosts and all(re.fullmatch(r"[a-zA-Z0-9.*-]+", h) for h in hosts):
                    access = [
                        " ".join(re.sub(r"#.*", "", raw).split())
                        for raw, n, _ in found
                        if n in ("allow", "deny") or (n == "include" and INCLUDE_SERVER not in raw and (access_list_include(raw, NG) or guarded(raw)))
                    ]
                    if not guarded("\n".join(access)):
                        access.append(INCLUDE_SERVER)
                    out[name] = (" ".join(hosts), access, pem, key)
                    break
    return out


def site_files():
    """Every site except the panel, also the paused ones: they must be covered when they come back."""
    return [p for p in sorted((NG / "sites").glob("*.conf*")) if p.name.endswith((".conf", ".conf.disabled")) and p.name.split(".conf")[0] not in UNTOUCHED]


def uncovered(fix=with_guard):
    """{file: what it should be} for the sites that the WAF does not see."""
    out = {}
    for p in site_files():
        with contextlib.suppress(OSError, UnicodeDecodeError):
            text = p.read_text()
            if (new := fix(text)) != text:
                out[p] = new
    return out


@contextlib.contextmanager
def locked():
    DIR.mkdir(parents=True, exist_ok=True)
    with (DIR / ".lock").open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def apply(state, always=False):
    """Write everything, let nginx check it, and load it. "" when done; otherwise the reason, and every file is what it was before. always: load it as well
    when nothing here changed, for a caller that changed something else."""
    main = nginx.NGINX_CONF
    text = main.read_text()
    new = {DIR / "http.conf": http_conf(state, paused_sites()), DIR / "server.conf": server_conf(), STATE: json.dumps(state, indent=1)}
    if INCLUDE_HTTP not in text:
        m = re.search(r"^([ \t]*)include\s+\S*/nginx/sites/\*\.conf;", text, re.M)
        if not m:
            return f"nginx.conf tidak memuat nginx/sites/*.conf; tambahkan sendiri di atasnya: {INCLUDE_HTTP}"
        new[main] = text[: m.start()] + f"{m[1]}{NOTE_HTTP}\n{m[1]}{INCLUDE_HTTP}\n" + text[m.start() :]
    for snip in (NG / x for x in LISTS):
        if snip.exists() and INCLUDE_SERVER not in (s := snip.read_text()):
            new[snip] = s.rstrip("\n") + f"\n{NOTE_SERVER}\n{INCLUDE_SERVER}\n"
    late = uncovered(lambda text: own_first(with_guard(text)))
    new |= late
    old = {f: f.read_bytes() if f.exists() else None for f in new}
    if all(old[f] == t.encode() for f, t in new.items()):
        return nginx.reload_error() if always else ""

    # Nothing is replaced before everything is written, and going back only renames: a full disk can stop this halfway, and has no room to write the old text.
    staged, kept = ({f: f.with_name(f".{f.name}.{x}") for f in new} for x in ("tmp", "lama"))

    def tidy():
        for f in (*staged.values(), *kept.values()):
            f.unlink(missing_ok=True)

    def back():
        for f, b in old.items():
            if b is None:
                f.unlink(missing_ok=True)
            elif kept[f].exists():
                kept[f].replace(f)

    now = time.strftime("%Y%m%d-%H%M%S")
    keep_damaged()
    if main in new:
        main.with_name(f"nginx.conf.bak.{now}").write_bytes(old[main])
    for f in late:  # next to nginx.conf: everything in sites/ that ends in .conf is loaded
        (NG / f"{f.name}.bak-{now}").write_bytes(old[f])
    tidy()
    try:
        with undo.on_failure(back, "dibatalkan; pengaturan nginx dikembalikan"):
            for f, t in new.items():
                with staged[f].open("w") as w:
                    w.write(t)
                    w.flush()
                    os.fsync(w.fileno())  # a power cut must not leave an empty file under the real name
            for f in new:
                if old[f] is not None:
                    try:
                        os.link(f, kept[f])
                    except OSError:  # a disk without hard links
                        shutil.copy2(f, kept[f])
                staged[f].replace(f)
            r = nginx.nginx_test()
            why = (r.stdout + r.stderr).strip()[-300:] if r.returncode else nginx.reload_error()
        if why:
            back()
            if not r.returncode:
                nginx.reload_error()
    finally:
        tidy()
    return why


def damaged():
    """guard.json holds something that read() cannot use, so the next change would lose it. Returns the name for a copy of it, with the time of the file, or ""."""
    with contextlib.suppress(OSError):
        if read()[1]:
            return time.strftime("guard.json.rusak-%Y%m%d-%H%M%S", time.localtime(STATE.stat().st_mtime))
    return ""


def keep_damaged():
    """Under its own name only when it is whole: half a copy on a full disk would pass for one, and the next change replaces the original."""
    if (name := damaged()) and not (DIR / name).exists():
        part = DIR / f".{name}.{os.getpid()}"
        try:
            shutil.copy2(STATE, part)
            part.replace(DIR / name)
        finally:
            part.unlink(missing_ok=True)


def refilled(s):
    """The owner fills the list again, so the warning about the damaged file has done its work. No copy yet means that this very change found the damage: status()
    makes one when it shows the warning, and without that nobody would hear of it."""
    if (DIR / s["damaged"]).exists():
        s["damaged"] = ""


def install(always=False):
    """`macpanel setup upgrade` and a first install: switch the log on, with the rules only watching. Without nginx there is nothing to do."""
    if not nginx.NGINX_CONF.exists():
        return ""
    with locked():
        try:
            return apply(load(), always)
        except OSError as e:
            return "" if (e.filename or "").endswith("/nginx") else str(e)


def refresh():
    """After a site was paused or switched on: loads that change and the page of the site in one step, so that nobody meets the moment in between, when neither
    is there. None when nginx.conf does not load the guard: such a configuration of one's own has no pages, and the caller reloads nginx itself."""
    try:
        return install(always=True) if INCLUDE_HTTP in nginx.NGINX_CONF.read_text() else None
    except OSError:
        return None


def change(f):
    with locked():
        s = load()
        f(s)
        why = apply(s)
    if why:
        die(f"nginx menolak, pengaturan lama dikembalikan: {why}")


def known(name):
    """A site that the WAF covers, or an end with the reason."""
    if not SITE_RE.fullmatch(name or "") or not any((NG / f"sites/{name}.conf{x}").exists() for x in ("", ".disabled")):
        die(f"situs '{name}' tidak ada")
    if name in UNTOUCHED:
        die("panel tidak dijaga WAF, supaya Anda tidak terkunci di luar")
    return name


def set_site(a):
    known(a.name)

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


def entry(a):
    """A site that is gone can still be named in the list, and has to come off it."""
    return {"sites": sorted({n if a.what == "remove" else known(n) for n in a.site or []}), "note": note(a.note), "at": int(time.time())}


def without(entries, kind, value, sites):
    """The list without this one: what holds for these sites by name, or without names the entry for all sites. Never another one in its place: that would open a
    site that nobody asked about."""
    found = [x for x in entries if (x.get("kind"), (x.get("value") or x["ip"]).lower()) == (kind, value.lower())]
    hit = [x for x in found if ({*sites} & {*x["sites"]} if sites else not x["sites"])]
    if found and not hit and not sites:
        die(f"{value} hanya ada di daftar untuk situs tertentu; sebutkan situsnya: {', '.join(sorted({n for x in found for n in x['sites']}))}")
    if not hit:
        die(f"{value} tidak ada di daftar")
    out = []
    for x in entries:
        if x not in hit:
            out.append(x)
        elif left := [n for n in x["sites"] if n not in sites]:
            out.append(x | {"sites": left})
    return out


def set_ip(a):
    try:
        ip = address(a.ip)
    except ValueError:
        die("alamat IP tidak valid (contoh: 203.0.113.7 atau 203.0.113.0/24)")
    if a.what == "block" and (why := refused(ip)):
        die(why)
    new = {"ip": ip, "act": "allow" if a.what == "allow" else "deny", **entry(a)}

    def f(s):
        if a.what == "remove":
            s["ips"] = without(s["ips"], None, ip, new["sites"])
            return
        s["ips"] = settled([*s["ips"], new])
        if len(s["ips"]) > MAX_IPS:
            die(f"daftar IP penuh (maksimal {MAX_IPS})")
        refilled(s)

    change(f)
    if a.what == "block":
        print(f"OK: {ip} diblokir")
    elif a.what == "allow":
        print(f"OK: {ip} selalu diizinkan")
    else:
        print(f"OK: {ip} dikeluarkan dari daftar")


def set_rule(a):
    try:
        new = block(a.kind, a.value, a.only)
    except ValueError as e:
        die(str(e))
    new |= entry(a)

    def f(s):
        if a.what == "remove":
            s["blocks"] = without(s["blocks"], new["kind"], new["value"], new["sites"])
            return
        s["blocks"] = settled([*s["blocks"], new])
        if len(s["blocks"]) > MAX_BLOCKS:
            die(f"daftar blokir penuh (maksimal {MAX_BLOCKS})")
        refilled(s)

    change(f)
    if a.what == "remove":
        print(f"OK: {new['value']} dikeluarkan dari daftar")
    elif new["act"] == "only":
        print(f"OK: hanya negara yang dipilih yang boleh masuk, termasuk {new['value']}")
    else:
        print(f"OK: {new['value']} diblokir")


def public_https(a):
    """`macpanel public https`: whether visitors over http are sent to https at the public address. Kept with the settings here, so that it outlives the address and goes
    with the site."""
    name, on = a.name, a.value == "on"
    for_public(name)
    if not on and name in public.locked_sites():
        die(f"alamat publik ini meminta kata sandi, jadi selalu memakai https. Matikan dulu kata sandinya: macpanel public auth {name} off")
    choose(name, https=on)
    if on:
        print(f"OK: alamat publik {name} selalu memakai https")
    else:
        print(f"OK: alamat publik {name} juga bisa dibuka lewat http")


def public_auth(a):
    """`macpanel public auth`: whether the public address asks for the password of the site. The other addresses of the site stay as they are."""
    name, on = a.name, a.value == "on"
    for_public(name)
    if on and not public.users(name):
        die("situs ini belum punya pengguna. Tambahkan dulu satu nama dan kata sandi di halaman situsnya")
    choose(name, auth=on)
    if on:
        print(f"OK: alamat publik {name} meminta kata sandi")
    else:
        print(f"OK: alamat publik {name} tidak lagi meminta kata sandi tambahan")


def for_public(name):
    """A site that can have a public address, or an end with the reason."""
    if name in public.DENY:
        die(f"situs sistem '{name}' tidak boleh dibuka ke publik")
    known(name)


def choose(name, **change):
    """Save what was chosen for the public address of a site and bring its open listener in line. Ends with the reason when nginx refuses or another command is changing
    the fixed addresses; everything is what it was before then."""
    try:
        why = _choose(name, change)
    except Problem as e:
        die(str(e))
    if why:
        die(f"nginx menolak, pengaturan lama dikembalikan: {why}")


def _choose(name, change):
    p = public.conf_path(name)
    with public.alone(), locked():
        s = load()
        was = {"https": True, "auth": False} | s["public"].get(name, {})
        now = was | change
        same = now == was
        s["public"][name] = now
        old = p.read_text() if p.exists() else None
        new = public.rebuilt(name, public.listens_on(name), now["https"], now["auth"]) if old is not None else None

        def back():
            if new is not None:
                p.write_text(old)

        with undo.on_failure(back, "dibatalkan; pengaturan nginx dikembalikan"):
            if new is not None:
                p.write_text(new)
            if not same:
                why = apply(s)  # nginx tests and loads the listener along with it
            else:
                why = public.reload_nginx() if new not in (None, old) else ""
        if why:
            back()
        return why


def forget(name):
    """The site is gone: a new site with this name starts clean. An entry for this site alone goes with it; it must not become one for all sites."""
    if not (DIR / "http.conf").exists():
        return
    with locked():
        s = load()
        s["sites"].pop(name, None)
        s["pages"].pop(name, None)
        s["public"].pop(name, None)
        for k in ("ips", "blocks"):
            left = [(x, [n for n in x["sites"] if n != name]) for x in s[k]]
            s[k] = [x | {"sites": n} for x, n in left if n or not x["sites"]]
        apply(s)  # also takes away the page of a site that was paused


def status(as_json):
    s = load()
    with contextlib.suppress(OSError):  # a full disk; the file itself is still there then
        keep_damaged()
    have = sorted({p.name.split(".conf")[0] for p in site_files()})
    late = {p.name.split(".conf")[0] for p in uncovered()}
    on = (DIR / "server.conf").exists() and nginx.NGINX_CONF.exists() and INCLUDE_HTTP in nginx.NGINX_CONF.read_text()
    d = {"on": on, "log": LOG, "rates": list(RATES), "sites": [{"name": n, **site(s, n), "covered": n not in late} for n in have], "ips": s["ips"], "blocks": s["blocks"]}
    d["damaged"] = s["damaged"] and str(DIR / s["damaged"])
    if as_json:
        print(json.dumps(d))
        return
    print("WAF: " + ("on" if on else "off (macpanel waf install)"))
    if d["damaged"]:
        print(f"Pengaturan lama rusak, sebagian atau semuanya tidak terbaca. Periksa daftar blokir dan pengaturan per situs; salinan yang lama: {d['damaged']}")
    for x in d["sites"]:
        print(
            f"{x['name']:40} {x['mode']:6} {str(x['rate']) + '/dtk' if x['rate'] else '-':8} {'login' if x['login'] else '-':6}{'' if x['covered'] else ' belum dijaga: macpanel waf install'}".rstrip()
        )
    for x in d["ips"]:
        print(f"{x['act']:6} {x['ip']}  {','.join(x['sites'])}  {x['note']}".rstrip())
    for x in d["blocks"]:
        print(f"{x['act']:6} {x['kind']}={x['value']}  {','.join(x['sites'])}  {x['note']}".rstrip())


def waf_cmd(a):
    if a.act == "status":
        return status(a.json)
    if a.act == "install":
        why = install()
        if why:
            die(f"nginx menolak, pengaturan lama dikembalikan: {why}")
        print("OK: WAF terpasang")
        return None
    return {"site": set_site, "ip": set_ip, "rule": set_rule}[a.act](a)


if os.environ.get("MACPANEL_NGINX_LOG"):  # tests with a real nginx in a sandbox
    LOG = os.environ["MACPANEL_NGINX_LOG"]
