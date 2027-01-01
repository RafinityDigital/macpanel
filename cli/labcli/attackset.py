"""A public site under attack (`macpanel public attack`): what the owner can choose, and the nginx code for it.

nginx shows a page to every browser that has no pass (attackpage.py). Its script gets a question at pass.sock of `panel inspect` (formbox.py runs it), and the right answer
is worth a pass: a cookie that nginx checks by itself, for this site, this address of a visitor, and six hours. Everything else waits in front of the site, before its
password and its app, and only at the public address. Each visitor is slowed down as well. Without the program nobody could get a pass, so then only the limits are left.

Two places:
  public/public-<site>.conf  the block of the site (public.py) has these lines only while it is under attack. The first one, MARK, says since when and until when: that
                             is what counts, and guard.json follows it. So the mode goes with the block when the address is closed.
  public/attack.conf         what those lines name. Next to the blocks, because whoever loads them loads this as well, and no version of MacPanel that does not know it
                             touches it: nginx refuses everything when a block that such a version leaves behind names something that is gone. It holds the keys.
nginx ends the mode by itself when its time is up; `macpanel public attack _tidy` takes the lines away later.

Knows attackpage.py, formset.py and pages.py only: public.py and waf.py both stand above it.
"""

import hashlib
import hmac
import re
from urllib.parse import unquote

from labcli import attackpage, formset
from labcli.pages import esc

LENGTHS = {"1h": 3600, "6h": 21600, "24h": 86400, "manual": 0}
MAX_FREE = 50
PAGE = re.compile(r"/[\w.~@:+=&!%()\[\]/-]{1,199}")
FILE = "attack.conf"
SOCK = "pass.sock"
HOLD = 473  # no site has a page of its own for this one, as it can have for 418
MARK = re.compile(r"^    # `macpanel public attack`: since (\d{1,11}) until (\d{1,11}), (page|limits)$", re.M)
SAMPLE = 50  # one line in the log for so many requests that were held: a flood must not fill the disk
LONGEST = 200  # of the name of a browser in such a line
ZONES = {"pass": (20, 100), "free": (5, 20), "ask": (5, 20), "down": (5, 40)}  # requests per second and visitor, and how many more at once


# ---------------------------------------------------------------- what the owner chooses


def decoded(page):
    """What nginx makes of an address."""
    return re.sub(r"/{2,}", "/", unquote(page))


def excluded(page):
    """One address where nobody is checked, written one way. ValueError with the reason when it cannot be used."""
    if type(page) is not str or not PAGE.fullmatch(page) and page.strip("/"):
        raise ValueError("alamat yang dikecualikan: diawali /, paling banyak 200 huruf, tanpa spasi, koma, atau tanda ? # *")
    page = re.sub(r"/{2,}", "/", page).rstrip("/")
    real = decoded(page)
    if not real.strip("/"):
        raise ValueError("alamat / mencakup seluruh situs, jadi tidak bisa dikecualikan")
    if not real.isprintable() or "\ufffd" in real or {".", ".."} & {*real.split("/")}:
        raise ValueError("alamat yang dikecualikan tidak boleh memuat /./, /../, atau kode yang tidak bisa dibaca")
    return page


def several(pages):
    """The list as it is kept: without doubles. ValueError as above, or when it is too long."""
    out = [*dict.fromkeys(map(excluded, pages))]
    if len(out) > MAX_FREE:
        raise ValueError(f"paling banyak {MAX_FREE} alamat yang dikecualikan")
    return out


def read(v, wrong):
    """This part of guard.json, which somebody may have edited. What cannot be used is left out and told in wrong: one address too few is checked, never one too many free."""
    moment = lambda x: x if type(x) is int and 0 <= x < 10**11 else wrong.append(x) or 0
    if not isinstance(v, dict):
        wrong.append(v)
        v = {}
    sites, out = v.get("sites", {}), {}
    if not isinstance(sites, dict):
        wrong.append(sites)
        sites = {}
    for name, x in sites.items():
        if not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?", name) or not isinstance(x, dict) or not isinstance(x.get("free", []), list):
            wrong.append(name)
            continue
        free = []
        for page in x.get("free", []):
            try:
                free = several([*free, page])
            except ValueError:
                wrong.append(page)
        out[name] = {"since": moment(x.get("since", 0)), "until": moment(x.get("until", 0)), "free": free}
    return {"down": moment(v.get("down", 0)), "sites": out}


def over(mark, now):
    return 0 < mark["until"] <= now


def settled(v, marks):
    """This part of guard.json in line with the blocks. marks: {site: what its block says}. A site that is closed is not under attack any more; its exclusions stay."""
    off = {"since": 0, "until": 0}
    sites = {n: {"free": [], **v["sites"].get(n, {}), **{k: marks.get(n, off)[k] for k in off}} for n in sorted({*v["sites"], *marks})}
    return {"down": v["down"] if marks else 0, "sites": {n: {k: x[k] for k in ("since", "until", "free")} for n, x in sites.items() if x["since"] or x["free"]}}


# ---------------------------------------------------------------- the keys


def key(door, site, since):
    """New each time the mode is switched on, so that no older pass is good any more. door: the key that waf.py keeps (waf.door_key())."""
    return hmac.new(door.encode(), f"attack|{site}|{since}".encode(), hashlib.sha256).hexdigest()


def passes(marks, door, now):
    """What the program has to know: {site: {"key", "since"}}."""
    return {n: {"key": key(door, n, m["since"]), "since": m["since"]} for n, m in marks.items() if m["page"] and not over(m, now)} if door else {}


# ---------------------------------------------------------------- nginx


def host(name):
    return rf"{re.escape(name)}\.public\.invalid"


def quoted(rx):
    """A pattern between double quotes in an nginx file; the same as waf.quoted()."""
    return rx.replace(r"\\", r"\\\\").replace('"', r"\x22")


def table(source, var, rows, default='""'):
    return [f"map {source} ${var} {{", f"    default {default};", *(f'    "{k}" {v};' for k, v in rows), "}"]


def states(var, sites):
    """$var: how it stands with this site now. sites: {site: (until, word)}. nginx looks at the clock itself, so the mode also ends when nothing of MacPanel runs."""
    rows = []
    for n, (until, word) in sorted(sites.items()):
        if until:
            rows.append((rf"~^{host(n)}\|{formset.above(until - 1)[1:-1]}\.", '""'))
        rows.append((rf"~^{host(n)}\|", word))
    return table('"$server_name|$msec"', var, rows)


def seldom(var, state):
    """$var: whether a line goes into a log. One in SAMPLE for what nginx answers itself to a flood: whoever asks too fast, or over http. An app that answers 307 is no flood."""
    return [
        f'split_clients "$request_id" ${var}_some {{ {100 / SAMPLE:g}% 1; * ""; }}',
        *table(f'"${state}|$limit_req_status|$status|$upstream_addr"', var, [(r"~^[a-z]+\|REJECTED\|", f"${var}_some"), (r"~^[a-z]+\|[^|]*\|(?:307|405)\|$", f"${var}_some")], "1"),
    ]


def often(v):
    """For the log of all sites (waf.http_conf): (the value in the place of 1, the lines that it needs). Not out of attack.conf: nginx may have to do without that one."""
    on = {n: (x["until"], "on") for n, x in (v or {"sites": {}})["sites"].items() if x["since"]}
    return ("$mp_often", [*states("mp_rush", on), *seldom("mp_often", "mp_rush")]) if on else ("1", [])


def free_rows(sites):
    """An address and everything below it. What an app could read in another way than nginx does is not free: a back slash, two dots, a second round of %."""
    for n, x in sorted(sites.items()):
        for page in x["free"]:
            yield rf"~(?s)^{host(n)}\|{quoted(re.escape(decoded(page)))}(?:/(?!.*(?:[\\\\%;]|\.\.)).*)?\z", 1


LOG = (
    '{"t":$msec,"h":"$server_name","ip":"$mp_client","m":"$request_method","u":"$mp_uri","s":$status,"b":$body_bytes_sent,"d":$request_time,"a":"$mp_agent","r":"","v":"check",'
    '"l":"","f":"$mp_ref","c":"$mp_cc","p":0,"q":0,"i":"$mp_rid"}'
)


def http_conf(v, marks, door):
    """public/attack.conf. v: this part of guard.json; marks: {site: what its block says}."""
    now = {n: (m["until"], "down" if v["down"] or not m["page"] else "on") for n, m in marks.items()}
    who = '"$server_name $mp_client"'
    zone = lambda k, source: f"limit_req_zone {source} zone=mp_{k}:8m rate={ZONES[k][0]}r/s;"
    return "\n".join(
        [
            "# Written by `macpanel public attack`; changes made here are lost. It holds keys.",
            *states("mp_attack", now),
            *table("$server_name", "mp_pass_key", [(f"~^{host(n)}$", f'"{key(door, n, m["since"])}"') for n, m in sorted(marks.items())]),
            # $secure_link is looked at only while the mode is on: nginx keeps its value for the whole request.
            'map $mp_attack $mp_pass { default ""; on $secure_link; }',
            *table('"$server_name|$uri"', "mp_free", free_rows({n: x for n, x in v["sites"].items() if n in marks})),
            *table('"$mp_attack|$uri"', "mp_ask", [(f"on|{attackpage.CHECK}", 1)]),
            # Maintenance has answered before this. What comes here then is the page of the site itself for it.
            *table('"$mp_attack|$mp_pass|$mp_free|$mp_ask|$mp_down"', "mp_hold", [(r"~^on\|(?!1\|)[^|]*\|\|\|(?!maint$)", 1)]),
            *table('"$http_x_forwarded_proto $http_cf_visitor"', "mp_tls", [(r"~^https |\x22scheme\x22: *\x22https\x22", 1)]),
            *table('"$mp_attack|$mp_free"', "mp_of_pass", [("on|", who)]),
            *table('"$mp_attack|$mp_free"', "mp_of_free", [("on|1", who)]),
            *table("$mp_attack", "mp_of_down", [("down", who)]),
            zone("pass", "$mp_of_pass"),
            zone("free", "$mp_of_free"),
            zone("down", "$mp_of_down"),
            zone("ask", who),
            *seldom("mp_kept", "mp_attack"),
            f'map $http_user_agent $mp_agent {{ default $http_user_agent; "~^(?<mp_ag>.{{{LONGEST}}})." $mp_ag; }}',
            f"log_format macpanel_check escape=json '{LOG}';",
            *attackpage.http_lines(),
            "",
        ]
    )


def limits():
    return "".join(f"    limit_req zone=mp_{k} burst={ZONES[k][1]} nodelay;\n" for k in ("pass", "free", "down"))


def server_lines(name, mark, used, log):
    """For the block of a site, in front of its password. mark: {"since", "until", "page"}; used: the directives of the site; log: where the lines of all sites go."""
    top = f"    # `macpanel public attack`: since {mark['since']} until {mark['until']}, {'page' if mark['page'] else 'limits'}\n{limits()}"
    if "limit_req_log_level" not in used:
        top += "    limit_req_log_level info;\n"  # error.log would get a line for every request that is too much
    if not mark["page"]:
        return top
    alone = ["add_header_inherit off;"] if "add_header_inherit" in used else []  # with `merge` the page would get the policy of the site too, and its script would not run
    page = [
        "default_type text/html;",
        "charset utf-8;",
        f"access_log {log} macpanel_check if=$mp_kept_some;" if log else "access_log off;",
        *alone,
        "add_header Cache-Control no-store always;",
        "add_header Retry-After 30 always;",
        "add_header X-MacPanel-Check 1 always;",
        f'add_header Content-Security-Policy "{esc(attackpage.POLICY)}" always;',
        "return 503 $mp_check_out;",
    ]
    ask = [
        'if ($mp_ask = "") { return 404; }',
        f"limit_req zone=mp_ask burst={ZONES['ask'][1]} nodelay;",
        "client_max_body_size 1k;",
        # What goes wrong here happens to everybody who is checked: neither log may grow with that.
        "access_log off;",
        "error_log /dev/null crit;",
        "auth_basic off;",
        *(["auth_request off;"] if "auth_request" in used else []),
        "mirror off;",
        *alone,
        "add_header Cache-Control no-store always;",
        *formset.program(name, f"{SOCK}:/", "proxy_pass_request_headers off;", "proxy_set_header X-Mp-Https $mp_tls;"),
        "proxy_connect_timeout 2s;",
        "proxy_send_timeout 5s;",
        "proxy_read_timeout 5s;",
        "proxy_cache off;",
        # What the site says about cookies is about its own.
        "proxy_pass_header Set-Cookie;",
        "proxy_cookie_path off;",
        "proxy_cookie_domain off;",
        "proxy_cookie_flags off;",
    ]
    return (
        f"{top}    error_page {HOLD} =503 @mp_check;\n"
        "    secure_link $cookie_mp_pass;\n"
        f'    secure_link_md5 "$secure_link_expires|$mp_client|{name}|$mp_pass_key";\n'
        f"    if ($mp_hold) {{ return {HOLD}; }}\n"
        "    if ($mp_ask) { break; }\n" + formset.block("location @mp_check", page) + formset.block(f"location = {attackpage.CHECK}", ask)  # the rules of the site about addresses are not for this one
    )


def mark_of(text):
    """What a block says: {"since", "until", "page"}, or None when the site is not under attack."""
    m = MARK.search(text)
    return {"since": int(m[1]), "until": int(m[2]), "page": m[3] == "page"} if m else None
