"""The contents of forms at the public address of a site (`macpanel waf body`): what the owner can choose, and the nginx code that asks about a request.

`panel inspect` looks at the contents (formbox.py runs it). nginx reaches it at two sockets: log.sock gets a copy of a request and nobody waits for the answer;
ask.sock says yes or no. It never sees what the site answers. Where it is dead, hangs, or the contents are too large, the request goes to the site as if this did not exist:
a site stays open whatever happens here.

A site that blocks has two server blocks (public.py). The first has the port that cloudflared knows, refuses and asks; the second holds the site itself and only takes
requests that carry a key of the first. Headers named X-Mp-* belong to nginx: it writes over what a visitor sends, and takes them away before the app gets the request.

Knows no other module: public.py and waf.py both stand above it.
"""

import re
from pathlib import Path

MODES = ("log", "block", "off")
LIMIT = 131072  # bytes that are looked at; a larger request passes, and is noted
MAX_ALLOWED = 200
RUN = Path("/opt/homebrew/var/run/macpanel-inspect")  # a socket path has room for 104 bytes, so not in the folder of the panel
SOCKETS = ("log.sock", "ask.sock", "status.sock")
LOOK = "/.macpanel-form"  # the address of the copy, only for nginx itself
FIELD = re.compile(r"[A-Za-z0-9_.\[\]-]{1,60}")
STAR = re.compile(r"(?<![^.\[])\*(?![^.\]])")  # for every number, as in json.rows.*.text and rows[*][text]
PAGE = re.compile(r"/[A-Za-z0-9._~!$&()+,=:@%/-]{0,199}\*?")
RULES = (range(200_000, 200_100), range(911_000, 949_000))  # as in internal/inspect/config.go: it refuses all its settings for one other number
KEY = re.compile(r'geo \$mp_key \{ ranges; default "([0-9a-f]{32})"; \}')


# ---------------------------------------------------------------- what the owner allows


def allowed(x):
    """One exception, written one way: {rule, page, field}. ValueError with the reason when it cannot be used. rule 0 = this page is not looked at at all."""
    rule, page, field = x["rule"], x["page"], x["field"]
    if type(rule) is not int or type(page) is not str or type(field) is not str:
        raise ValueError("bentuk")
    page = re.sub(r"\*\*\*.*", "*", page)  # a key in an address is noted as ***, and is another one for every visitor
    if not PAGE.fullmatch(page):
        raise ValueError("alamat halaman diawali /, tanpa tanda tanya, dan * hanya boleh di akhir, misalnya /tulisan/simpan atau /hook/*")
    if rule and not any(rule in r for r in RULES):
        raise ValueError("nomor aturan tidak dikenal. Pakai nomor yang ada di temuan, misalnya 941100")
    if field and not FIELD.fullmatch(STAR.sub("0", field)):
        raise ValueError("nama kolom tidak valid. Pakai nama yang ada di temuan, misalnya isi")
    if field and not rule:
        raise ValueError("sebutkan --rule bila memakai --field")
    if page == "/*" and not rule:
        raise ValueError("itu mematikan pemeriksaan untuk seluruh situs. Pakai: macpanel waf body set SITUS off")
    return {"rule": rule, "page": page, "field": field}


def usable(rows):
    """The exceptions of a file that somebody may have edited: a wrong one is left out, so that more is looked at, not less."""
    out = []
    for x in rows if isinstance(rows, list) else []:
        try:
            x = allowed(x)
        except (ValueError, TypeError, KeyError):
            continue
        if x not in out:
            out.append(x)
    return out[:MAX_ALLOWED]


# ---------------------------------------------------------------- nginx


def above(n):
    """Pattern for a number larger than n. Zeros in front count for nothing: with them somebody could make a small request look large."""
    s = str(n)
    same_length = [f"{s[:i]}[{int(c) + 1}-9][0-9]{{{len(s) - i - 1}}}" for i, c in enumerate(s) if c != "9"]
    return f"^0*(?:[1-9][0-9]{{{len(s)},}}|{'|'.join(same_length)})$"


def http_lines(key):
    """What the public blocks name. In guard/logs.conf, which an older version of MacPanel leaves alone: nginx refuses its whole configuration when a block that such a
    version leaves behind names something that is gone."""
    return [
        "# For the public addresses whose forms are looked at (`macpanel waf body`).",
        f'map $content_length $mp_big {{ default ""; "~{above(LIMIT)}" 1; }}',
        'map $http_upgrade $mp_upgrade { default upgrade; "" ""; }',
        'map $http_host $mp_asked { default $http_host; "" $host; }',
        f'geo $mp_key {{ ranges; default "{key}"; }}',
        f'map $http_x_mp_key $mp_inside {{ default ""; "~^{key}$" 1; }}',
    ]


def block(head, lines):
    return f"    {head} {{\n" + "".join(f"        {x}\n" for x in lines) + "    }\n"


def program(name, sock, *more):
    """The lines of a location that hands the request to the program."""
    return [
        f"proxy_pass http://unix:{RUN}/{sock};",
        "proxy_http_version 1.1;",
        "proxy_set_header Host $mp_asked;",
        'proxy_set_header Connection "";',
        'proxy_set_header Upgrade "";',
        f"proxy_set_header X-Mp-Site {name};",
        "proxy_set_header X-Mp-Id $request_id;",
        "proxy_set_header X-Mp-Ip $mp_client;",
        *more,
    ]


def copy(name, *more):
    """A copy for log.sock. The address of the visitor has to be named: this location has one of its own."""
    return program(name, "log.sock:$request_uri", *(f"proxy_{x}_timeout 200ms;" for x in ("connect", "send", "read")), *more)


# The size that was announced, and no contents: the program only notes that they were not looked at.
SIZE_ONLY = ("proxy_pass_request_body off;", "proxy_set_header Content-Length $content_length;")


def watching(name):
    """Added to a public block: the visitor gets his answer from the site, and the program gets a copy."""
    return (
        f"    mirror {LOOK};\n"
        + block(f"location = {LOOK}", ["internal;", "if ($mp_big) { return 418; }", "error_page 418 = @mp_big;", *copy(name)])
        + block("location @mp_big", copy(name, *SIZE_ONLY))
    )


def deciding(name, inside, codes):
    """The end of the first block of a site that blocks. inside: the port of the second one; codes: the errors that have a page of MacPanel."""
    site = [
        "access_log off;",  # the second block writes the line, by the rules of the site
        f"proxy_pass http://127.0.0.1:{inside};",
        "proxy_http_version 1.1;",
        "proxy_set_header Host $mp_asked;",
        "proxy_set_header Upgrade $http_upgrade;",
        "proxy_set_header Connection $mp_upgrade;",
        "proxy_set_header X-Mp-Key $mp_key;",
        "proxy_set_header X-Mp-Id $request_id;",
        # Everything passes as it comes: the limits, the timeouts and the pages of the site hold in the second block, and must not hold twice.
        "proxy_request_buffering off;",
        "proxy_buffering off;",
        "proxy_buffer_size 128k;",
        "proxy_buffers 4 128k;",
        "proxy_read_timeout 1d;",
        "proxy_send_timeout 1d;",
        "proxy_redirect off;",
        "proxy_intercept_errors off;",
        "proxy_ignore_headers X-Accel-Redirect X-Accel-Expires X-Accel-Limit-Rate X-Accel-Buffering X-Accel-Charset;",
        "gzip off;",
        'add_header X-Mp-Id "";',  # sends nothing, and keeps away what nginx.conf adds to every answer: the second block has done that
    ]
    ask = [
        "if ($mp_big) { return 418; }",
        "recursive_error_pages on;",  # what goes wrong after this gets its own page
        "error_page 418 = @mp_big;",
        "error_page 502 504 = @mp_site;",  # dead, or too slow
        *(f"error_page {c} @mp{c};" for c in codes if c not in (502, 504)),
        *program(name, "ask.sock", "proxy_intercept_errors on;", "proxy_connect_timeout 1s;", "proxy_send_timeout 2s;", "proxy_read_timeout 2s;"),
    ]
    return (
        block("location /", ask)
        + block("location @mp_site", site)
        + block("location @mp_big", [*site, "mirror_request_body off;", f"mirror {LOOK};"])
        + block(f"location = {LOOK}", ["internal;", *copy(name, *SIZE_ONLY)])
    )


def used_by(text):
    """What an open listener does with the contents of forms: off, log or block."""
    return "block" if f"{RUN}/ask.sock" in text else "log" if f"{RUN}/log.sock" in text else "off"
