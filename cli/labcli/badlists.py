"""Known bad addresses (`macpanel waf lists`): networks that somebody else publishes because attacks come from there. They are downloaded once a day and compared by nginx
on this Mac. No address of a visitor is sent anywhere; all that a source sees is the address of this Mac while it downloads.

What comes in is not trusted. One line that is not an address, a range that is far too wide, or a list that is suddenly short, and the whole download is refused: the
list of before goes on. What touches a network that is never blocked (waf.OWN) is left out.

In guard/lists/:
  <source>.txt   what a source gave, one network per line, under its copyright and its date
  all.conf       the same of all sources together, for `geo` in http.conf. `geo` knows no patterns, so http.conf names this file only when it is there
  status.json    when each source was asked and what came of it. This one stays when the lists are switched off: a source may be asked once an hour, also after that

Stands below waf.py, which puts http_lines() in http.conf. The commands are in waflists.py.
"""

import contextlib
import ipaddress
import json
import re
import secrets
import time
from types import SimpleNamespace

from labcli import subfetch

FOLDER, ALL, RECORDS = "lists", "all.conf", "status.json"
AGENT = "MacPanel"
LEAST, MOST = 100, 50_000  # entries of one source
WIDEST = {4: 8, 6: 19}  # bits. A wider range would shut out a part of the internet
NETWORK = re.compile(r"[0-9a-fA-F:.]{2,45}(?:/[0-9]{1,3})?")
HOUR, DAY = 3600, 86400  # a source may be asked once an hour (the terms of Spamhaus), and once a day is enough
STALE, GONE = 2 * DAY, 7 * DAY  # since the last download that worked: the panel warns, and the list is let go, because its addresses have other owners by now
EMPTY = {"tried": 0, "got": 0, "fetched": 0, "issued": 0, "count": 0, "credit": "", "error": ""}
# Why a download cannot be used.
LIST_WHY = {
    "dns": "alamat servernya tidak ditemukan. Periksa internet dan DNS Mac ini",
    "address": "nama servernya mengarah ke jaringan lokal. Periksa DNS dan aplikasi proxy di Mac ini",
    "connect": "servernya tidak bisa dihubungi, atau unduhannya terputus",
    "timeout": "servernya tidak menjawab sampai batas waktu",
    "tls": "sertifikat servernya tidak bisa dipercaya",
    "redirect": "servernya mengalihkan ke alamat yang tidak bisa dipakai",
    "status": "servernya menjawab HTTP {code}",
    "size": "isinya terlalu besar",
    "form": "isinya bukan daftar alamat",
    "cut": "isinya tidak lengkap",
    "few": "isinya terlalu sedikit untuk dipercaya",
    "wide": "isinya memuat rentang yang terlalu lebar untuk diblokir",
    "half": "jumlah alamatnya tiba-tiba turun lebih dari separuh",
    "nginx": "nginx menolak, pengaturan lama dikembalikan: {code}",
    "wait": "daftarnya baru saja diunduh, dan hanya boleh sekali dalam satu jam. Coba lagi sesudah pukul {code}",
}
SILENT = ("dns", "address", "connect", "timeout", "tls")  # nothing came from the source, so it may be asked again at once


class Unusable(Exception):
    """args: the code in LIST_WHY, what belongs in its text, and whether something came from the source."""

    def __init__(self, code, value="", reached=None):
        super().__init__(code, value, code not in SILENT if reached is None else reached)

    def text(self):
        return LIST_WHY[self.args[0]].format(code=self.args[1])


# ---------------------------------------------------------------- what comes in


def network(text):
    if type(text) is str and NETWORK.fullmatch(text):
        with contextlib.suppress(ValueError):
            return ipaddress.ip_network(text)
    raise Unusable("form")


def drop(text):
    """(networks, when it was made, copyright) of Spamhaus DROP: one JSON object per line, and a last one about the list. That one tells when lines are missing."""
    try:
        rows = [json.loads(x) for x in text.split("\n") if x.strip()]
    except (ValueError, RecursionError):
        raise Unusable("form") from None
    if not rows or not all(isinstance(x, dict) for x in rows):
        raise Unusable("form")
    *nets, about = rows
    if about.get("type") != "metadata" or type(about.get("records")) is not int or about["records"] != len(nets):
        raise Unusable("cut")
    at = about.get("timestamp")
    return [network(x.get("cidr")) for x in nets], at if type(at) is int and 0 < at < 10**11 else 0, plain(about.get("copyright"))


def addresses(text):
    """The same of CINS Army: one address of IPv4 per line and nothing else, so there is no date and no copyright in it."""
    nets = [network(x.strip()) for x in text.split("\n") if x.strip()]
    if any(n.version != 4 or n.prefixlen != 32 for n in nets):
        raise Unusable("form")
    return nets, 0, ""


SOURCES = {
    "spamhaus": SimpleNamespace(
        title="Spamhaus DROP", urls=("https://www.spamhaus.org/drop/drop_v4.json", "https://www.spamhaus.org/drop/drop_v6.json"), read=drop, about="https://www.spamhaus.org/drop/terms/"
    ),
    "cins": SimpleNamespace(title="CINS Army", urls=("https://cinsscore.com/list/ci-badguys.txt",), read=addresses, about="https://cinsscore.com/"),
}


def plain(v, longest=200):
    """Words of somebody else on one line, which also fit in a comment of nginx."""
    return " ".join("".join(c if c.isprintable() else " " for c in v).split())[:longest] if isinstance(v, str) else ""


def outside(nets, own):
    """Without what touches a network that is never blocked, every one once, in order."""
    return sorted({n for n in nets if not any(n.version == p.version and n.overlaps(p) for p in own)}, key=lambda n: (n.version, n))


def download(source, own, before=0):
    """(networks, when the list was made, copyright). before: how many there are now. Unusable with the reason."""
    s, nets, made, said, came = SOURCES[source], [], [], "", False
    for url in s.urls:
        try:
            text, _ = subfetch.fetch(url, agent=AGENT)
        except subfetch.FetchError as e:
            code = e.args[0] if e.args[0] in LIST_WHY else "redirect"  # the addresses above are right, so a wrong one came from the server
            raise Unusable(code, *e.args[1:], reached=came or code not in SILENT) from None
        came = True
        got, at, words = s.read(text)
        nets += got
        made.append(at)
        said = said or words
    if not LEAST <= len(nets) <= MOST:
        raise Unusable("few" if len(nets) < LEAST else "size")
    if any(n.prefixlen < WIDEST[n.version] for n in nets):
        raise Unusable("wide")
    good = outside(nets, own)
    if len(good) < LEAST:
        raise Unusable("few")
    if len(good) * 2 < before:
        raise Unusable("half")
    return good, min(made), said


# ---------------------------------------------------------------- what is kept


def stored(source, nets, issued, credit):
    """The text of <source>.txt. The terms of Spamhaus ask for its date and its copyright next to the list."""
    s = SOURCES[source]
    date = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(issued)) if issued else ""
    return "\n".join([f"# {s.title}", *(f"# {x}" for x in (credit, date, s.about) if x), *map(str, nets), ""])


def rows(folder, source):
    """What is there of a source; nothing when a part of the file cannot be read, so that it is downloaded again."""
    try:
        return [network(x) for x in (folder / f"{source}.txt").read_text().split("\n") if x and not x.startswith("#")]
    except (OSError, ValueError, Unusable):
        return []


def together(parts, said, own):
    """(text of all.conf, how many networks it has). parts: {source: networks}, said: {source: copyright}. Addresses that are in more than one list, and ranges inside other ranges, are there once: nginx warns about them otherwise."""
    every = outside((n for nets in parts.values() for n in nets), own)
    nets = [n for v in (4, 6) for n in ipaddress.collapse_addresses(n for n in every if n.version == v)]
    head = ["# Written by `macpanel waf lists`; changes made here are lost.", *(f"# {SOURCES[k].title} {said[k]}".rstrip() for k in parts)]
    return "\n".join([*head, *(f"{n} 1;" for n in nets), ""]), len(nets)


def records(folder):
    """{shift: minutes that this Mac comes later than others, sources: {source: EMPTY with what is known}}. Like every file here it may have been edited."""
    try:
        d = json.loads((folder / RECORDS).read_text())
    except (OSError, ValueError, RecursionError):
        d = {}
    dicts = lambda v: v if isinstance(v, dict) else {}
    d, out = dicts(d), {}
    for k in SOURCES:
        x = dicts(dicts(d.get("sources")).get(k))
        number = lambda v: v if type(v) is int and 0 <= v < 10**11 else 0
        out[k] = {n: plain(x.get(n), 400) if isinstance(v, str) else number(x.get(n)) for n, v in EMPTY.items()}
    shift = d.get("shift")
    return {"shift": shift if type(shift) is int and 0 <= shift < 60 else secrets.randbelow(60), "sources": out}


# ---------------------------------------------------------------- when


def lately(now, at, seconds):
    """Whether that was less than this long ago. A time in the future comes from a clock that was wrong, and says nothing."""
    return at > 0 and 0 <= now - at < seconds


def when(record, there, shift):
    """When a source is asked again by itself. there: its list is in use."""
    if there and record["fetched"] and not record["error"]:
        return record["fetched"] + DAY + shift * 60
    return record["tried"] + HOUR if record["tried"] else 0


def due(now, at):
    return not now < at <= now + 2 * DAY  # further away than that: the clock was wrong


# ---------------------------------------------------------------- what nginx gets


def http_lines(lists, folder, there):
    """$mp_list: 1 for an address that is in one of the lists and is not the home. there: whether all.conf is, or is about to be."""
    on = bool(lists and lists["on"] and there)
    return [
        "geo $mp_client $mp_bad {",
        "    default 0;",
        *([f"    include {folder / ALL};"] if on else []),
        "}",
        "geo $mp_client $mp_home {",
        "    default 0;",
        *(f"    {ip} 1;" for ip in (lists["home"] if on else ())),
        "}",
        'map "$mp_bad|$mp_home" $mp_list { default 0; "1|0" 1; }',
    ]
