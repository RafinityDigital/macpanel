"""The pages that nginx shows itself: refused, not found, the app does not answer, maintenance, a paused site.

This module only writes nginx code; `macpanel waf` puts it in guard/ together with its own rules, tests it, and loads it. Why the pages are text inside the
configuration and not files: nginx refuses to send a file as the answer to a form (405), and an address that is blocked could not load a second file.

What an app answers itself, such as the 404 page of Laravel, is never replaced: these pages are for errors that nginx makes."""

import html
import re

from labcli.pagefont import WOFF2

CODES = (401, 403, 404, 413, 429, 500, 502, 503, 504)
OWN_CODES = ("403", "404", "502", "503")  # what a site can replace; 502 is also shown for 504
MAX_HTML = 64 * 1024
MAX_NOTE = 300
PIECE = 3400  # nginx reads at most 4096 bytes as one parameter
MAX_PLACES = 100
LISTEN = "listen 80; listen [::]:80; listen 443 ssl; listen [::]:443 ssl;"
URGENT = "# `macpanel public emergency`: maintenance at every public address."
PEEK = "/.macpanel-page/"  # <site>/.macpanel-page/404: the owner looks at a page the way a visitor gets it

CSS = """
:root{color-scheme:light dark;--bg:#e9e8e4;--card:#f6f5f2;--text:#1d1d1b;--soft:#55544f;--line:#cfcdc6;--act:#e8590c;--on:#1d1d1b;--link:#a83e09}
@media(prefers-color-scheme:dark){:root{--bg:#1a1a19;--card:#232322;--text:#ecebe6;--soft:#a9a8a1;--line:#3c3c39;--act:#ff7a1a;--on:#1a0d03;--link:#ff8a3d}}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;min-height:100dvh;display:flex;flex-direction:column;background:var(--bg);color:var(--text);font:400 17px/1.55 "Helvetica Neue",Arial,sans-serif}
main{flex:1;display:flex;flex-direction:column;justify-content:center;align-items:flex-start;gap:16px;padding:48px clamp(24px,11vw,160px)}
h1{margin:0;max-width:18ch;font:600 clamp(30px,4.4vw,46px)/1.12 T,"Helvetica Neue",Arial,sans-serif;letter-spacing:-.03em;text-wrap:balance}
p{margin:0;max-width:52ch;color:var(--soft);overflow-wrap:anywhere;white-space:pre-line}
.b{display:inline-flex;align-items:center;min-height:44px;margin-top:8px;padding:0 18px;border-radius:9px;background:var(--act);color:var(--on);font-weight:600;font-size:16px;text-decoration:none}
.o{max-width:60ch;margin-top:16px;padding:14px 18px;border:1px solid var(--line);border-radius:10px;background:var(--card);font-size:15px}
a{color:var(--link);text-underline-offset:3px}
:focus-visible{outline:2px solid var(--link);outline-offset:3px}
@media(hover:hover){.b:hover{text-decoration:underline}}
footer{padding:18px clamp(24px,11vw,160px);border-top:1px solid var(--line)}
dl{display:flex;flex-wrap:wrap;gap:12px 40px;margin:0}
@media(max-width:640px){dl{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 24px}}
dt{color:var(--soft);font-size:13px}
dd{margin:0;font-size:15px;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
""".replace("\n", "")

HEAD = '<!doctype html><html lang="$mp_lang"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">'
STYLE = f"<style>@font-face{{font-family:T;font-weight:600;src:url(data:font/woff2;base64,{WOFF2})}}{CSS}</style>"

AGAIN = ("", "Muat ulang", "Reload")
HOME = ("/", "Ke halaman depan", "Go to the front page")
LATER = ("Coba lagi beberapa saat lagi.", "Please try again in a moment.")
# code or state: (title id, title en, text id, text en, button or None)
SAY = {
    "401": (
        "Situs ini dikunci",
        "This site is locked",
        "Masukkan nama dan kata sandi dari pemilik situs. Muat ulang untuk mencoba lagi.",
        "Enter the name and password that the owner of the site gave you. Reload to try again.",
        AGAIN,
    ),
    "403": (
        "Anda tidak bisa membuka halaman ini",
        "You cannot open this page",
        "Aksesnya ditutup. Bila ini keliru, hubungi pemilik situs dan sebutkan nomor permintaannya.",
        "Access to it is closed. If this is a mistake, contact the owner of the site and mention the request number.",
        None,
    ),
    "404": ("Halaman ini tidak ada", "This page does not exist", "Alamatnya mungkin salah ketik, atau halamannya sudah dipindah.", "The address may be mistyped, or the page has moved.", HOME),
    "413": ("Berkasnya terlalu besar", "The file is too large", "Kirim berkas yang lebih kecil, atau hubungi pemilik situs.", "Send a smaller file, or contact the owner of the site.", None),
    "429": ("Terlalu banyak permintaan", "Too many requests", "Tunggu sebentar, lalu muat ulang.", "Wait a moment, then reload.", AGAIN),
    "500": ("Ada yang salah di situs ini", "Something is wrong with this site", *LATER, AGAIN),
    "502": ("Situs ini sedang tidak menjawab", "This site is not answering", *LATER, AGAIN),
    "503": ("Situs ini sedang tidak tersedia", "This site is not available", *LATER, AGAIN),
    "504": ("Situs ini terlalu lama menjawab", "This site takes too long to answer", *LATER, AGAIN),
    "maint": ("Situs ini sedang dalam perawatan", "This site is under maintenance", "Silakan kembali beberapa saat lagi.", "Please come back in a while.", AGAIN),
    "paused": ("Situs ini sedang dijeda", "This site is paused", "Pemiliknya mematikan situs ini untuk sementara.", "The owner has switched this site off for now.", None),
    "panel": ("MacPanel sedang dimulai ulang", "MacPanel is restarting", "Halaman ini memuat ulang sendiri.", "This page reloads by itself.", AGAIN),
}
SITE, REASON, LIMITS = "website/$mp_site", "waf", "waf/situs"
OPEN = ("Buka $mp_site di MacPanel", "Open $mp_site in MacPanel")
# Only for devices on the owner's tailnet: (text id, text en, page of the panel, link id, link en).
OWNER = {
    "403": (
        "Tidak ada halaman depan di folder situs ini, atau perangkat ini tidak ada di daftar aksesnya.",
        "The folder of this site has no front page, or this device is not on its access list.",
        SITE,
        *OPEN,
    ),
    "waf": ("WAF menolak permintaan ini.", "The WAF refused this request.", REASON, "Cari nomornya di WAF", "Look up the number in the WAF"),
    "413": ("Batas unggahan diatur di pengaturan situs.", "The upload limit is in the settings of the site.", SITE, *OPEN),
    "429": ("Batas ini diatur di WAF.", "This limit is set in the WAF.", LIMITS, "Buka WAF", "Open the WAF"),
    "500": ("Galat ini dari nginx, bukan dari aplikasi. Lihat log situsnya.", "This error comes from nginx, not from the app. See the log of the site.", SITE + "/log", *OPEN),
    "502": (
        "Nginx berjalan, tetapi aplikasi di belakangnya tidak menjawab. Periksa apakah aplikasinya menyala.",
        "nginx is running, but the app behind it does not answer. Check whether the app is on.",
        SITE,
        *OPEN,
    ),
    "504": ("Nginx berjalan, tetapi aplikasi di belakangnya tidak selesai menjawab.", "nginx is running, but the app behind it did not finish its answer.", SITE, *OPEN),
    "paused": ("Aktifkan lagi dari MacPanel.", "Resume it in MacPanel.", SITE, *OPEN),
}
OWNER["panel"] = (
    "Perangkat ini tidak ada di daftar perangkat yang boleh membuka MacPanel. Tambahkan dari perangkat yang sudah terdaftar.",
    "This device is not on the list of devices that may open MacPanel. Add it from a device that is on the list.",
    "",
    "",
    "",
)
OWNER_ONLY = ("Hanya terlihat dari perangkat Tailscale Anda.", "Only your Tailscale devices see this.")
LAN = (
    "Situs ini hanya bisa dibuka lewat Tailscale. Nyalakan Tailscale di perangkat ini, lalu muat ulang.",
    "This site can only be opened through Tailscale. Turn on Tailscale on this device, then reload.",
)
FACTS = (("Situs", "Site", "$mp_host"), ("Kode", "Code", "$status"), ("Nomor permintaan", "Request number", "$mp_rid"), ("Waktu", "Time", "$mp_when"))
PLACE = {"{site}": "$mp_host", "{code}": "$status", "{request}": "$mp_rid"}  # what an owner can use in a page of their own


def esc(text):
    """Text between double quotes in an nginx file."""
    return text.replace("\\", "\\\\").replace('"', '\\"')


class Conf:
    """Lines of nginx code. Free text goes in through text(): `geo` keeps it as it is, while `map` would take a dollar sign for a variable."""

    def __init__(self, word="mp_t"):
        self.lines, self.n, self.word = [], 0, word

    def text(self, s):
        """Stores the text in pieces that nginx accepts; returns the variables that put it together again."""
        out, piece = "", ""

        def flush():
            nonlocal out, piece
            if piece:
                # `ranges`: without it nginx prepares a table of addresses for every piece, 80 MB for the pages of 20 sites.
                self.lines.append(f'geo ${self.word}{self.n} {{ ranges; default "{esc(piece)}"; }}')
                out += f"${{{self.word}{self.n}}}"
                self.n += 1
                piece = ""

        size = 0
        for c in s:
            k = len(esc(c).encode())
            if size + k > PIECE:
                flush()
                size = 0
            piece += c
            size += k
        flush()
        return out

    def map(self, source, var, default, rows=()):
        """rows: (key, value); the values may hold variables."""
        self.lines += [f'map "{source}" ${var} {{', f'    default "{default}";', *(f'    "{k}" "{v}";' for k, v in rows), "}"]


def say(key, lang):
    """Title, heading, text and button of one page."""
    t, p, button = SAY[key][lang], html.escape(SAY[key][2 + lang]), SAY[key][4]
    if key == "maint":
        p = "\0"  # replaced by the note of the owner
    head = '<meta http-equiv="refresh" content="5">' if key == "panel" else ""
    b = f'<a class="b" href="{button[0]}">{button[1 + lang]}</a>' if button else ""
    return f"<title>{t}</title>{head}</head><body><main><h1>{t}</h1><p>{p}</p>{b}"


def owner(key, lang):
    text, to, link = OWNER[key][lang], OWNER[key][2], OWNER[key][3 + lang]
    a = f' <a href="https://$mp_panel/#/{to}">{link}</a>' if to else ""
    return f'<p class="o">{text}{a}<br>{OWNER_ONLY[lang]}</p>'


def own_html(text):
    """A page of the owner as it is stored. ValueError with the reason when it cannot be used."""
    text = str(text or "").replace("\r\n", "\n").strip()
    if len(text.encode()) > MAX_HTML:
        raise ValueError(f"halaman terlalu besar (maksimal {MAX_HTML // 1024} KB); taruh gambar di alamat lain")
    if "<" not in text or re.search(r"[\x00-\x08\x0b-\x1f]", text):
        raise ValueError("isinya bukan HTML")
    if sum(map(text.count, PLACE)) > MAX_PLACES:
        raise ValueError(f"penanda dipakai terlalu sering (maksimal {MAX_PLACES})")
    return text


def notice(text):
    """What visitors read during maintenance: plain text, a few lines."""
    return re.sub(r"[^\S\n]+", " ", re.sub(r"[\x00-\x09\x0b-\x1f\x7f]", " ", str(text or ""))).strip()[:MAX_NOTE]


def own_page(c, text):
    """A page of the owner, with its placeholders filled in."""
    return "".join(PLACE.get(x) or c.text(x) for x in re.split("(" + "|".join(map(re.escape, PLACE)) + ")", text) if x)


def http_lines(names, groups, sites, paused, urgent=False):
    """Maps for all pages. names(*sites) gives the pattern for $server_name, groups(sites) a list of them for many sites; sites: {name: {"maint": bool, "note": str, "html": {code: text}}}; paused: names;
    urgent: every public address is in maintenance, also of a site that is opened later (`macpanel public emergency`)."""
    c = Conf()
    c.lines.append("# The pages that nginx shows itself.")
    c.map("$http_accept_language", "mp_lang", "en", [(r"~*^(?:id|ms|jv|su)\b", "id")])
    c.map("$http_accept", "mp_want", "", [("~*text/html", "1")])
    # The second block of a public site gets the number of the first one, so that the page, the log and what was found in a form have the same (formset.py).
    c.map("$mp_inside|$http_x_mp_id|$request_id", "mp_rid", "", [(r"~^1\|(?<mp_i8>[0-9a-f]{8})", "$mp_i8"), (r"~\|(?<mp_r8>[0-9a-f]{8})[0-9a-f]*$", "$mp_r8")])
    c.map("$time_iso8601", "mp_when", "", [(r"~^(?<mp_d>[0-9-]{10})T(?<mp_h>[0-9]{2}:[0-9]{2})", "$mp_d $mp_h")])
    c.map("$host", "mp_host", "", [("~^(?<mp_hn>[a-z0-9.-]{1,120})$", "$mp_hn")])
    c.map("$server_name", "mp_site", "", [(r"~^(?<mp_sn>[a-z0-9-]+)\.", "$mp_sn")])
    c.map("$server_name", "mp_panel", "", [(r"~^[a-z0-9-]+\.(?<mp_sx>.+)$", "panel.$mp_sx")])  # follows a change of the domain suffix by itself
    near = [
        ("127.0.0.1", "own"),
        ("::1", "own"),
        ("100.64.0.0/10", "own"),
        ("fd7a:115c:a1e0::/48", "own"),
        ("10.0.0.0/8", "lan"),
        ("172.16.0.0/12", "lan"),
        ("192.168.0.0/16", "lan"),
        ("fe80::/10", "lan"),
    ]
    c.lines += ["geo $mp_client $mp_near {", '    default "";', *(f"    {net} {who};" for net, who in near), "}"]
    # The listener of `macpanel public` is for visitors: nobody is an owner there, whatever address a request claims to have.
    inside = r"(?![^|]*\.public\.invalid\|)[^|]*\|"
    c.map("$mp_near|$server_name|$uri", "mp_peek", "", [(rf"~^own\|{inside}{re.escape(PEEK)}(?<mp_pk>{'|'.join(OWN_CODES)}|maint)$", "$mp_pk")])
    c.map("$mp_peek|$mp_near|$server_name|", "mp_aud", "", [(rf"~^\|own\|{inside}$", "own"), (rf"~^\|lan\|{inside}$", "lan")])

    down = [n for n, s in sites.items() if s.get("maint")]
    pick = lambda which, value: [(rf"~^[^|]*\|{g}", value) for g in groups(which)]
    every = [(r"~^[^|]*\|[^|]*\.public\.invalid$", "maint")] if urgent else []
    c.lines += [URGENT] if urgent else []
    c.map("$mp_peek|$server_name", "mp_down", "", [(r"~^maint\|", "maint"), *every, *pick(paused, "paused"), *pick(down, "maint"), (r"~\|panel\.", "panel")])
    # nginx goes through the server block again when `error_page` names a page of the site itself. $status is 000 only before that, and without `volatile` the
    # first answer would be kept: the page of the site would be refused as well. The WAF has no such exception on purpose: `error_page 403 /index.php` would
    # let a blocked visitor into the app.
    c.lines += ['map "$status|$mp_down|$mp_aud" $mp_maint { volatile; default ""; "~^0+\\|maint\\|(?:lan)?$" 1; }']  # the owner can go on working on the site
    c.lines += ['map "$status|$mp_peek" $mp_look { volatile; default ""; "~^0+\\|(?<mp_lk>[0-9]+)$" $mp_lk; }']
    c.map("$mp_down", "mp_retry", "", [("maint", "600")])
    notes = [(n, c.text(html.escape(s["note"]))) for n, s in sites.items() if s.get("note")]
    c.map("$mp_lang", "mp_note0", SAY["maint"][3], [("id", SAY["maint"][2])])
    c.map("$server_name", "mp_note", "$mp_note0", [(f"~^{names(n)}", v) for n, v in notes])

    top = c.text(STYLE)
    head = esc(HEAD)
    foot = lambda lang, rows: "</main><footer><dl>" + "".join(f"<div><dt>{f[lang]}</dt><dd>{f[2]}</dd></div>" for f in rows) + "</dl></footer></body></html>"
    c.map("$mp_lang", "mp_facts", foot(1, FACTS), [("id", foot(0, FACTS))])
    # Who opens a paused site is not in the log, so a number on that page could not be looked up. Somebody who is refused there gets the page that every other
    # site gives, with a number: a difference would tell an outsider that the site is paused.
    bare = [f for f in FACTS if f[2] != "$mp_rid"]
    c.map("$mp_down|$mp_lang", "mp_facts503", "$mp_facts", [("paused|id", foot(0, bare)), ("paused|en", foot(1, bare))])
    c.map("$mp_down", "mp_line503", "Request: $mp_rid\\n", [("paused", "")])

    for code in map(str, CODES):
        # What to say depends on the state of the site as well: "maint|id".
        states = {"503": ("maint", "paused"), "502": ("panel",), "504": ("panel",)}.get(code, ())
        texts = lambda key: [esc(say(key, lang)).replace("\0", "$mp_note") for lang in (0, 1)]
        rows = [(f"{s}|{name}", texts(s)[lang]) for s in states for lang, name in ((0, "id"), (1, "en"))]
        i, e = texts(code)
        c.map("$mp_down|$mp_lang", f"mp_say{code}", e, [*rows, (r"~\|id$", i)])
        rows = []
        for lang, name in ((0, "id"), (1, "en")):
            if code == "403":
                rows += [
                    (f"own|{name}|panel|", esc(owner("panel", lang))),
                    (rf"~^own\|{name}\|[^|]*\|.", esc(owner("waf", lang))),
                    (rf"~^lan\|{name}\|", esc(f'<p class="o">{LAN[lang]}</p>')),
                ]
            if code == "503":
                rows.append((f"own|{name}|paused|", esc(owner("paused", lang))))
            elif code in OWNER:  # not for the panel: while it restarts, a link to it leads nowhere
                rows.append((f"own|{name}||", esc(owner(code, lang))))
                rows.append((f"own|{name}|maint|", esc(owner(code, lang))))
        if rows:
            c.map("$mp_aud|$mp_lang|$mp_down|$mp_verdict", f"mp_own{code}", "", rows)
        mine = f"$mp_own{code}" if rows else ""
        kept = "502" if code == "504" else code
        own = [(n, s["html"][kept]) for n, s in sites.items() if (s.get("html") or {}).get(kept)]
        facts, line = ("$mp_facts503", "$mp_line503") if code == "503" else ("$mp_facts", "Request: $mp_rid\\n")
        # A paused site says that it is paused, also when it has a page of its own for maintenance.
        c.map("$mp_down|$server_name", f"mp_page{code}", f"{head}{top}$mp_say{code}{mine}{facts}", [(rf"~^(?!paused\|)[^|]*\|{names(n)}", own_page(c, t)) for n, t in own])
        c.map("$mp_want", f"mp_out{code}", f"{code}\\n{line}", [("1", f"$mp_page{code}")])
    return c.lines


def server_lines(version=()):
    """Inside every server block. `return` runs before the access list, so the page also reaches a visitor who is refused. version: of nginx."""
    # The headers that the site itself adds, such as those for CORS, would be missing on these pages. An older nginx does not know the word and would refuse it.
    merge = " add_header_inherit merge;" if version >= (1, 29, 3) else ""
    out = ["if ($mp_maint) { return 503; }", *(f'if ($mp_look = "{c}") {{ return {c}; }}' for c in OWN_CODES)]
    out += [f"error_page {c} @mp{c};" for c in CODES]
    for c in CODES:
        retry = " add_header Retry-After $mp_retry always;" if c == 503 else ""
        out.append(f"location @mp{c} {{ default_type text/html; charset utf-8;{merge} add_header Cache-Control no-store always;{retry} return {c} $mp_out{c}; }}")
    return out


def paused_servers(items):
    """A page for each paused site instead of an error of the browser. items: (names, access lines with the guard, certificate, key).

    The empty variable in front of the certificate makes nginx read the file when somebody opens the site: one that is gone then concerns this page only.
    Without it nginx would refuse its whole configuration."""
    out = ['geo $mp_none { default ""; }'] if items else []
    for server_name, access, pem, key in items:
        out += [
            "server {",
            f"    {LISTEN}",
            "    http2 on;",
            f"    server_name {server_name};",
            *(f"    {a}" for a in access),
            f"    ssl_certificate $mp_none{pem};",
            f"    ssl_certificate_key $mp_none{key};",
            "    location / { try_files /.macpanel-paused =503; }",  # not `return`: that would answer before the access list
            "}",
        ]
    return out
