"""macpanel waf lists: what is taken from a source and what is refused, when it is downloaded, and what a real nginx does with it."""

import fcntl
import http.client
import ipaddress
import json
import os
import re
import ssl
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from guardbox import box  # noqa: F401 - fixture
from guardbox import real as with_nginx
from labcli import badlists, nginx, waf, waflists
from listbox import CINS, CREDIT, EVEN, LISTED, LISTED6, NEIGHBOUR, NEIGHBOUR6, NETS6, V4, V6, blocked, pair, source, spamhaus, tls  # noqa: F401 - fixtures
from test_waf import ip, ng, site, snapshot  # noqa: F401 - fixture

HOUR, DAY = 3600, 86400
pytestmark = tls


def refusal(capsys, f):
    capsys.readouterr()
    with pytest.raises(SystemExit) as e:
        f()
    assert e.value.code == 1
    return capsys.readouterr().err.strip().removeprefix("macpanel: ")


def said(capsys, f):
    capsys.readouterr()
    f()
    return capsys.readouterr().out.strip()


@pytest.fixture
def lists(ng, source, capsys):  # noqa: F811
    """The WAF as `setup` leaves it. x.of(source): what the panel shows about it."""
    waf.install()
    x = source
    x.ng, x.guard = ng, ng.guard
    x.state = lambda: json.loads(said(capsys, lambda: x.run("status")))
    x.of = lambda name="spamhaus": next(r for r in x.state()["sources"] if r["id"] == name)
    x.due = lambda: said(capsys, lambda: x.run("update", due=True))
    x.http = lambda: (ng.guard / "http.conf").read_text()
    return x


def on(x, sources=None):
    x.run("set", on=True, sources=sources)


# ---------------------------------------------------------------- switching it on and off


def test_it_is_off_from_the_start_and_nobody_is_asked(lists):
    assert waf.load()["lists"] == {"on": False, "sources": ["spamhaus"], "home": []} and lists.state()["on"] is False
    assert lists.due() == "OK: daftar alamat jahat sedang mati" and lists.asked == [] and not (lists.guard / "lists").exists()
    assert "lists/all.conf" not in lists.http() and "$mp_list" in lists.http()


def test_switching_it_on_downloads_first_and_blocks_at_once(lists, capsys):
    n, lists.home = lists.ng.reloads, ("192.0.2.1", "")
    assert said(capsys, lambda: on(lists)) == f"OK: daftar alamat jahat menyala, {len(EVEN) + len(NETS6)} alamat dan rentang diblokir"
    assert lists.asked == [("www.spamhaus.org", V4, "MacPanel"), ("www.spamhaus.org", V6, "MacPanel")], "one source, unless the owner chooses the other"
    assert blocked(lists.guard) == [*(f"{a}/32" for a in EVEN), *NETS6] and lists.ng.reloads == n + 1
    assert f"    include {lists.guard}/lists/all.conf;" in lists.http()
    assert lists.of() == {
        "id": "spamhaus", "used": True, "count": 148, "fetched": lists.now, "issued": 1798815404, "stale": False, "dropped": False, "error": "", "tried": lists.now, "credit": CREDIT,
    }  # fmt: skip
    assert lists.of("cins") == {"id": "cins", "used": False, "count": 0, "fetched": 0, "issued": 0, "stale": False, "dropped": False, "error": "", "tried": 0, "credit": ""}
    kept = (lists.guard / "lists/spamhaus.txt").read_text()
    assert CREDIT in kept and "2027-01-01 14:56 UTC" in kept and CREDIT in (lists.guard / "lists/all.conf").read_text(), "the terms of the source"


def test_switching_it_off_takes_everything_away(lists, capsys):
    on(lists, "spamhaus,cins")
    assert said(capsys, lambda: lists.run("set", on=False)) == "OK: daftar alamat jahat dimatikan, dan unduhannya dihapus sesudah satu jam"
    names = lambda: {f.name for f in (lists.guard / "lists").iterdir()}
    assert names() == {".lock", "status.json", "spamhaus.txt", "cins.txt"} and "lists/all.conf" not in lists.http()
    assert waf.load()["lists"] == {"on": False, "sources": ["spamhaus", "cins"], "home": []}, "the choice stays for the next time"
    s = lists.state()
    assert s["next"] == 0 and all((x["count"], x["fetched"], x["credit"], x["tried"]) == (0, 0, "", lists.now) for x in s["sources"])
    n = lists.ng.reloads
    lists.now += HOUR - 1
    lists.due()
    assert len(names()) == 4
    lists.now += 1
    lists.due()
    assert names() == {".lock", "status.json"} and lists.ng.reloads == n


def test_off_and_on_again_does_not_ask_a_source_twice_in_an_hour(lists, capsys):
    """The terms of Spamhaus. The switch has to work all the same, so the download of a moment ago is used."""
    on(lists)
    before = blocked(lists.guard), lists.of()
    lists.run("set", on=False)
    lists.asked.clear()
    lists.now += HOUR - 1
    on(lists)
    assert lists.asked == [] and waf.load()["lists"]["on"] and (blocked(lists.guard), lists.of()) == before
    lists.run("set", on=False)
    lists.now += 1
    on(lists)
    assert waf.load()["lists"]["on"] and len(lists.asked) == 2


def test_the_kept_download_is_not_used_when_somebody_changed_it(lists, capsys):
    on(lists)
    lists.run("set", on=False)
    f = lists.guard / "lists/spamhaus.txt"
    f.write_text("bukan daftar\n")
    at = time.strftime("%H.%M", time.localtime(lists.now + HOUR))
    why = f"tidak dinyalakan: unduhan Spamhaus DROP gagal: daftarnya baru saja diunduh, dan hanya boleh sekali dalam satu jam. Coba lagi sesudah pukul {at}"
    assert refusal(capsys, lambda: on(lists)) == why and not waf.load()["lists"]["on"] and "lists/all.conf" not in lists.http()


@pytest.mark.parametrize(
    "a,why",
    [
        ({}, "sebutkan --on, --off, atau --sources"),
        ({"on": True, "sources": ""}, "pilih sedikitnya satu sumber"),
        ({"sources": " , "}, "pilih sedikitnya satu sumber"),
        ({"on": True, "sources": "spamhaus,lain"}, "sumber 'lain' tidak dikenal. Yang ada: spamhaus, cins"),
    ],
)
def test_a_choice_that_makes_no_sense_is_refused(lists, capsys, a, why):
    old = snapshot(lists.ng.dir)
    assert refusal(capsys, lambda: lists.run("set", **a)).startswith(why) and snapshot(lists.ng.dir) == old and lists.asked == []


def test_sources_can_be_chosen_before_and_while_it_is_on(lists, capsys):
    assert said(capsys, lambda: lists.run("set", sources="cins")).startswith("OK: pilihan sumber disimpan") and lists.asked == []
    on(lists)
    assert [x[1] for x in lists.asked] == [CINS] and len(blocked(lists.guard)) == 128
    lists.run("set", sources="cins, spamhaus")
    assert [x[1] for x in lists.asked] == [CINS, V4, V6], "what is there already is not downloaded again"
    assert len(blocked(lists.guard)) == 128 + 148 and waf.load()["lists"]["sources"] == ["spamhaus", "cins"]
    lists.run("set", sources="spamhaus")
    assert len(blocked(lists.guard)) == 148 and lists.of("cins")["count"] == 0
    lists.run("set", sources="spamhaus,cins")
    assert len(blocked(lists.guard)) == 128 + 148 and len(lists.asked) == 3, "it was there a moment ago"
    lists.run("set", sources="spamhaus")
    lists.now += HOUR
    lists.run("set", sources="spamhaus")
    assert len(blocked(lists.guard)) == 148 and not (lists.guard / "lists/cins.txt").exists()
    assert said(capsys, lambda: on(lists)).startswith("OK: daftar alamat jahat menyala, 148") and len(lists.asked) == 3


def test_what_is_in_two_lists_is_written_once(lists):
    """nginx warns about the same network twice, in its log and at every test."""
    lists.files[V4] = spamhaus(["203.0.113.0/25", *EVEN])
    lists.files[CINS] = "".join(f"{a}\n" for a in [*EVEN, "203.0.113.1", "203.0.113.131", LISTED])
    on(lists, "spamhaus,cins")
    nets = [ipaddress.ip_network(n) for n in blocked(lists.guard)]
    assert nets[0] == ipaddress.ip_network("203.0.113.0/25") and ipaddress.ip_network("203.0.113.130/31") in nets
    assert not any(a != b and a.version == b.version and a.overlaps(b) for a in nets for b in nets) and len(nets) == len(set(nets))


# ---------------------------------------------------------------- what is refused

MANY = [f"198.{a}.{b}.{c}" for a in (51,) for b in range(0, 200) for c in range(256)][:50_001]
BAD = {
    "a line is missing": ({V4: spamhaus(EVEN, records=len(EVEN) + 1)}, "isinya tidak lengkap"),
    "the last line is missing": ({V4: spamhaus(EVEN, records=None)}, "isinya tidak lengkap"),
    "the last line is something else": ({V4: spamhaus(EVEN, type="iklan")}, "isinya tidak lengkap"),
    "the second file is not whole": ({V6: spamhaus(NETS6, records=19)}, "isinya tidak lengkap"),
    "the number is text": ({V4: spamhaus(EVEN, records=str(len(EVEN)))}, "isinya tidak lengkap"),
    "a page": ({V4: "<html>Just a moment</html>"}, "isinya bukan daftar alamat"),
    "nothing": ({V4: ""}, "isinya bukan daftar alamat"),
    "not an address": ({V4: spamhaus([*EVEN, "contoh.com"])}, "isinya bukan daftar alamat"),
    "code of nginx": ({V4: spamhaus([*EVEN, "203.0.113.1 1; } server { "])}, "isinya bukan daftar alamat"),
    "a number for an address": ({V4: spamhaus([*EVEN, 3405803777])}, "isinya bukan daftar alamat"),
    "a range that is none": ({V4: spamhaus([*EVEN, "203.0.113.1/24"])}, "isinya bukan daftar alamat"),
    "other JSON": ({V4: "[" * 100_000}, "isinya bukan daftar alamat"),
    "too few": ({V4: spamhaus(EVEN[:79])}, "isinya terlalu sedikit untuk dipercaya"),
    "too many": ({V4: spamhaus(MANY)}, "isinya terlalu besar"),
    "only our own networks": ({V4: spamhaus([f"10.0.{n}.0/24" for n in range(200)])}, "isinya terlalu sedikit untuk dipercaya"),
    "a wide range": ({V4: spamhaus([*EVEN, "202.0.0.0/7"])}, "isinya memuat rentang yang terlalu lebar untuk diblokir"),
    "everybody": ({V4: spamhaus([*EVEN, "0.0.0.0/0"])}, "isinya memuat rentang yang terlalu lebar untuk diblokir"),
    "a wide range of IPv6": ({V6: spamhaus(["2001:c000::/18"])}, "isinya memuat rentang yang terlalu lebar untuk diblokir"),
}


@pytest.mark.parametrize("files,why", BAD.values(), ids=BAD)
def test_a_download_that_cannot_be_trusted_is_refused_as_a_whole(lists, capsys, files, why):
    good, old, n = dict(lists.files), snapshot(lists.ng.dir), lists.ng.reloads
    lists.files |= files
    assert refusal(capsys, lambda: on(lists)) == f"tidak dinyalakan: unduhan Spamhaus DROP gagal: {why}"
    now = snapshot(lists.ng.dir)
    assert now.pop("guard/lists/status.json") and now == old and lists.ng.reloads == n, "nothing is on"
    assert lists.of()["tried"] == lists.now and lists.of()["error"] == ""
    lists.now += HOUR
    lists.files = good
    on(lists)
    before = blocked(lists.guard)
    lists.now += 2 * DAY + HOUR
    lists.files = good | files
    assert lists.due() == f"OK: daftar alamat jahat yang lama tetap dipakai\nPERINGATAN: unduhan Spamhaus DROP gagal: {why}"
    x = lists.of()
    assert blocked(lists.guard) == before and (x["count"], x["error"], x["stale"], x["fetched"]) == (148, why, True, lists.now - 2 * DAY - HOUR)


@pytest.mark.parametrize("line", ["2001:db8::1", "203.0.113.0/24", "alamat", "203.0.113.7;", "# 203.0.113.7"])
def test_the_other_source_has_one_address_of_ipv4_per_line(lists, capsys, line):
    lists.files[CINS] += f"{line}\n"
    assert refusal(capsys, lambda: on(lists, "cins")) == "tidak dinyalakan: unduhan CINS Army gagal: isinya bukan daftar alamat"


def gone(host):
    raise OSError


TROUBLE = {
    "an error": (lambda x: x.status.update({V6: 503}), "servernya menjawab HTTP 503", True),
    "cut off": (lambda x: x.cut.add(V6), "servernya tidak bisa dihubungi, atau unduhannya terputus", True),
    "down to http": (lambda x: x.moved.update({V4: "http://www.spamhaus.org/x"}), "servernya mengalihkan ke alamat yang tidak bisa dipakai", True),
    "round and round": (lambda x: x.moved.update({V4: V4}), "servernya mengalihkan ke alamat yang tidak bisa dipakai", True),
    "too large": (lambda x: x.files.update({V4: " " * (5 << 20) + "  "}), "isinya terlalu besar", True),
    "no name": (lambda x: setattr(x, "dns", gone), "alamat servernya tidak ditemukan. Periksa internet dan DNS Mac ini", False),
    "a local address": (lambda x: setattr(x, "dns", lambda h: ["198.18.0.7"]), "nama servernya mengarah ke jaringan lokal. Periksa DNS dan aplikasi proxy di Mac ini", False),
    "another certificate": (lambda x: x.patch.setenv("SSL_CERT_FILE", "/etc/hosts"), "sertifikat servernya tidak bisa dipercaya", False),
}


@pytest.mark.parametrize("break_it,why,reached", TROUBLE.values(), ids=TROUBLE)
def test_a_source_that_cannot_be_reached_leaves_it_off(lists, capsys, monkeypatch, break_it, why, reached):
    """Somebody who was offline may try again at once: the source never heard of it."""
    lists.patch = monkeypatch
    good, files, dns = os.environ["SSL_CERT_FILE"], dict(lists.files), lists.dns
    break_it(lists)
    assert refusal(capsys, lambda: on(lists)) == f"tidak dinyalakan: unduhan Spamhaus DROP gagal: {why}" and not waf.load()["lists"]["on"]
    lists.files, lists.dns, lists.status, lists.moved, lists.cut = files, dns, {}, {}, set()
    monkeypatch.setenv("SSL_CERT_FILE", good)
    lists.now += 60
    if reached:
        assert "baru saja diunduh" in refusal(capsys, lambda: on(lists))
    else:
        on(lists)
    assert waf.load()["lists"]["on"] != reached


def test_one_source_of_two_is_enough_to_begin(lists, capsys):
    lists.status[CINS], lists.home = 500, ("192.0.2.1", "")
    out = said(capsys, lambda: on(lists, "spamhaus,cins")).splitlines()
    assert out == ["OK: daftar alamat jahat menyala, 148 alamat dan rentang diblokir", "PERINGATAN: unduhan CINS Army gagal: servernya menjawab HTTP 500"]
    assert waf.load()["lists"]["sources"] == ["spamhaus"], "a source is used from its first download on"
    lists.now += HOUR
    assert refusal(capsys, lambda: lists.run("set", sources="spamhaus,cins")) == "tidak diubah: unduhan CINS Army gagal: servernya menjawab HTTP 500"
    assert waf.load()["lists"] == {"on": True, "sources": ["spamhaus"], "home": ["192.0.2.1"]} and len(blocked(lists.guard)) == 148


def test_our_own_networks_are_never_in_it(lists):
    """Whatever a source says: this Mac, the tailnet and private networks. An entry that only touches one of them goes as a whole."""
    own = ["127.0.0.1/32", "100.64.0.7/32", "100.64.0.0/10", "100.0.0.0/8", "10.1.0.0/16", "192.168.1.5/32", "172.16.0.0/12", "169.254.0.0/16", "0.0.0.0/8", "224.0.0.0/8"]
    own6 = ["fd7a:115c:a1e0::/48", "fe80::/64", "::1/128", "::/32", "ff02::/32"]
    lists.files |= {V4: spamhaus([*own, *EVEN]), V6: spamhaus([*own6, *NETS6]), CINS: "".join(f"{a}\n" for a in [*EVEN, "127.0.0.1", "100.100.1.2", "192.168.1.7"])}
    on(lists, "spamhaus,cins")
    nets = [ipaddress.ip_network(n) for n in blocked(lists.guard)]
    assert len(nets) == 148 and not any(n.version == p.version and n.overlaps(p) for n in nets for p in waf.OWN) and lists.of()["count"] == 148


def test_a_list_that_is_suddenly_short_is_not_believed(lists):
    on(lists, "cins")
    many = lists.files[CINS].splitlines(keepends=True)
    lists.files[CINS] = "".join([*many, *(f"{a}\n" for a in EVEN)])
    lists.now += 2 * DAY
    lists.due()
    assert lists.of("cins")["count"] == 256
    lists.files[CINS] = "".join(many[:127])
    lists.now += 2 * DAY
    assert "turun lebih dari separuh" in lists.due() and len(blocked(lists.guard)) == 256
    lists.files[CINS] = "".join(many)
    lists.now += HOUR
    assert lists.due() == "OK: daftar alamat jahat diperbarui" and lists.of("cins")["count"] == 128 and lists.of("cins")["error"] == ""


def test_words_of_a_source_cannot_become_code_of_nginx(lists):
    lists.files[V4] = spamhaus(EVEN, copyright="(c) Contoh\n0.0.0.0/0 1;\r\n\u2028\x00\x1bx" + "y" * 500, timestamp="kemarin")
    on(lists)
    text = (lists.guard / "lists/all.conf").read_text()
    assert len(blocked(lists.guard)) == 148 and all(re.fullmatch(r"#.*|[0-9a-f.:]+/\d+ 1;|", x) for x in text.split("\n"))
    assert lists.of()["credit"].startswith("(c) Contoh 0.0.0.0/0 1; x") and lists.of()["credit"].isprintable() and len(lists.of()["credit"]) == 200 and lists.of()["issued"] == 0


# ---------------------------------------------------------------- with the rest of the WAF


def test_another_change_leaves_the_lists_alone(lists, monkeypatch):
    on(lists)
    f = lists.guard / "lists/all.conf"
    old = {x.name: (x.stat().st_ino, x.stat().st_mtime_ns) for x in f.parent.iterdir()}
    ip("block", "192.0.2.7")
    site("toko", mode="block")
    with monkeypatch.context() as m:
        m.setattr("sys.stdin", SimpleNamespace(read=lambda n: json.dumps([{"ip": "192.0.2.9", "minutes": 60}])))
        waf.waf_cmd(SimpleNamespace(act="auto", do="ban"))
    assert {x.name: (x.stat().st_ino, x.stat().st_mtime_ns) for x in f.parent.iterdir()} == old and str(f) in lists.http() and "192.0.2.9 1;" in lists.http()


def test_when_nginx_refuses_the_lists_are_as_before(lists, capsys):
    lists.ng.bad = "[emerg] no"
    old = snapshot(lists.ng.dir)
    assert refusal(capsys, lambda: on(lists)) == "nginx menolak, pengaturan lama dikembalikan: [emerg] no"
    now = snapshot(lists.ng.dir)
    assert now.pop("guard/lists/status.json") and now == old and not waf.load()["lists"]["on"]
    lists.ng.bad = ""
    lists.now += HOUR
    on(lists)
    old = {k: v for k, v in snapshot(lists.ng.dir).items() if "status" not in k}
    lists.ng.bad = "[emerg] no"
    lists.files[V4] = spamhaus([*EVEN, "203.0.113.1"])
    lists.now += 2 * DAY
    refusal(capsys, lambda: lists.run("update", due=True))
    assert {k: v for k, v in snapshot(lists.ng.dir).items() if "status" not in k} == old
    x = lists.of()
    assert x["error"].startswith("nginx menolak") and x["fetched"] == lists.now - 2 * DAY and x["tried"] == lists.now and x["count"] == 148
    refusal(capsys, lambda: lists.run("set", on=False))
    assert {k: v for k, v in snapshot(lists.ng.dir).items() if "status" not in k} == old, "nor is anything deleted that nginx still reads"


def test_http_conf_never_names_a_file_that_is_not_there(lists, monkeypatch):
    """A Mac that loses its power in between must still be able to start nginx."""
    real, seen = Path.replace, []
    name = str(lists.guard / "lists/all.conf")

    def replace(self, to):
        real(self, to)
        seen.append(name not in lists.http() or Path(name).exists())
        return to

    remove = Path.unlink

    def unlink(self, missing_ok=False):
        remove(self, missing_ok)
        seen.append(name not in lists.http() or Path(name).exists())

    monkeypatch.setattr(Path, "replace", replace)
    monkeypatch.setattr(Path, "unlink", unlink)
    lists.ng.bad = "[emerg] no"
    with pytest.raises(SystemExit):
        on(lists)
    lists.ng.bad = ""
    lists.now += HOUR
    on(lists)
    lists.run("set", on=False)
    assert all(seen) and len(seen) > 20


def test_a_download_that_changes_nothing_does_not_load_nginx_again(lists):
    """A list is the same on most days, and every reload ends the open connections of the sites."""
    on(lists)
    n = lists.ng.reloads
    lists.files[V4] = spamhaus(EVEN, timestamp=1798900000)
    lists.now += 2 * DAY
    assert lists.due() == "OK: daftar alamat jahat diperbarui" and lists.ng.reloads == n
    x = lists.of()
    assert (x["fetched"], x["issued"]) == (lists.now, 1798815404) and not x["stale"], "the older one of its two files"


@pytest.mark.parametrize("lost", ["all.conf", "spamhaus.txt", "status.json", "http.conf"])
def test_files_that_somebody_deleted_come_back(lists, lost):
    on(lists)
    f = lists.guard / "lists" / lost
    if lost == "http.conf":
        f = lists.guard / lost
        f.write_text(f.read_text().replace(f"    include {lists.guard}/lists/all.conf;\n", ""))
    else:
        f.unlink()
    lists.now += 2 * HOUR
    lists.due()
    assert len(blocked(lists.guard)) == 148 and str(lists.guard / "lists/all.conf") in lists.http() and lists.of()["count"] == 148
    assert (lists.guard / "lists/spamhaus.txt").exists()


def test_a_kept_list_that_was_edited_is_downloaded_again(lists):
    on(lists)
    f = lists.guard / "lists/spamhaus.txt"
    f.write_text(f.read_text() + "0.0.0.0/0 1; }\n")
    (lists.guard / "lists/all.conf").unlink()
    lists.now += 2 * HOUR
    lists.due()
    lists.now += 2 * HOUR
    lists.due()
    assert len(blocked(lists.guard)) == 148 and "0.0.0.0/0" not in f.read_text()


# ---------------------------------------------------------------- when


def asked_again(x, step, most):
    """After how many seconds the panel, which looks every `step`, asks a source again."""
    x.asked.clear()
    began = x.now
    while not x.asked and x.now - began < most:
        x.now += step
        x.due()
    return x.now - began


def test_a_source_is_asked_once_a_day_and_an_hour_after_a_failure(lists):
    on(lists)
    shift = json.loads((lists.guard / "lists/status.json").read_text())["shift"]
    assert 0 <= shift < 60 and lists.state()["next"] == lists.now + DAY + shift * 60
    assert asked_again(lists, 60, 2 * DAY) == DAY + shift * 60, "every Mac at another minute, and this one always at the same"
    assert json.loads((lists.guard / "lists/status.json").read_text())["shift"] == shift
    lists.now += DAY + shift * 60 - 60
    lists.status[V4] = 500
    assert asked_again(lists, 60, 2 * DAY) == 60
    assert lists.state()["next"] == lists.now + HOUR and asked_again(lists, 60, 2 * DAY) == HOUR


def test_every_mac_gets_its_own_minute(tmp_path):
    assert len({badlists.records(tmp_path)["shift"] for _ in range(200)}) > 20


def test_only_the_source_that_failed_is_asked_again(lists):
    on(lists, "spamhaus,cins")
    lists.now += 2 * DAY
    lists.status[CINS] = 404
    lists.asked.clear()
    assert "diperbarui\nPERINGATAN: unduhan CINS Army" in lists.due() and len(lists.asked) == 3
    lists.asked.clear()
    lists.now += HOUR
    lists.status.clear()
    lists.due()
    assert [x[1] for x in lists.asked] == [CINS] and lists.of("cins")["error"] == ""


def test_the_owner_cannot_ask_twice_in_an_hour_either(lists, capsys):
    assert "sedang mati" in refusal(capsys, lambda: lists.run("update"))
    on(lists)
    at = time.strftime("%H.%M", time.localtime(lists.now + HOUR))
    lists.now += HOUR - 1
    lists.asked.clear()
    assert refusal(capsys, lambda: lists.run("update")).endswith(f"hanya boleh diunduh sekali dalam satu jam. Coba lagi sesudah pukul {at}") and lists.asked == []
    lists.now += 1
    assert said(capsys, lambda: lists.run("update")) == "OK: daftar alamat jahat diperbarui, 148 alamat dan rentang diblokir" and len(lists.asked) == 2
    lists.now += HOUR
    lists.status[V4] = 500
    assert refusal(capsys, lambda: lists.run("update")) == "daftar alamat jahat tidak diperbarui: unduhan Spamhaus DROP gagal: servernya menjawab HTTP 500"
    assert len(blocked(lists.guard)) == 148


def test_a_list_that_is_a_week_old_is_let_go_and_comes_back(lists):
    """Its addresses belong to somebody else by now."""
    on(lists, "spamhaus,cins")
    began = lists.now
    lists.status = {V4: 500}
    lists.now = began + 2 * DAY
    lists.due()
    assert lists.of()["stale"] and not lists.of()["dropped"] and not lists.of("cins")["stale"]
    lists.now = began + 7 * DAY - 1
    lists.due()
    assert lists.of()["count"] == 148 and not lists.of()["dropped"]
    lists.now += 1
    lists.asked.clear()
    lists.due()
    x = lists.of()
    assert (x["dropped"], x["stale"], x["count"], x["fetched"]) == (True, True, 0, began) and x["error"] and lists.asked == [], "also between two attempts"
    assert len(blocked(lists.guard)) == 128 and not (lists.guard / "lists/spamhaus.txt").exists() and waf.load()["lists"]["sources"] == ["spamhaus", "cins"]
    lists.status, lists.files[V4] = {}, spamhaus(EVEN[:90])
    lists.now += HOUR
    lists.due()
    x = lists.of()
    assert (x["dropped"], x["stale"], x["error"], x["count"]) == (False, False, "", 110) and len(blocked(lists.guard)) == 128 + 110


def test_the_last_list_can_go_too(lists):
    on(lists)
    lists.dns = gone
    lists.now += 8 * DAY
    lists.due()
    assert blocked(lists.guard) == [] and lists.of()["dropped"] and (lists.guard / "lists/all.conf").exists() and str(lists.guard / "lists/all.conf") in lists.http()


def test_a_clock_that_was_wrong_does_not_stop_the_downloads(lists):
    right = lists.now
    lists.now += 400 * DAY
    on(lists)
    lists.now = right
    lists.asked.clear()
    assert lists.due() == "OK: daftar alamat jahat diperbarui" and lists.asked and lists.of()["fetched"] == right


# ---------------------------------------------------------------- at the same time


def test_the_settings_are_free_while_something_is_downloaded(lists, monkeypatch):
    """A download can take a minute. Nobody waits for it, and switching it off in the meantime counts."""
    on(lists)
    download, done = badlists.download, []

    def meanwhile(*a):
        out = download(*a)
        with (waf.DIR / ".lock").open("w") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)  # raises when somebody would have to wait
        ip("block", "192.0.2.7")
        lists.run("set", on=False)
        done.append(a[0])
        return out

    monkeypatch.setattr(badlists, "download", meanwhile)
    lists.now += 2 * DAY
    lists.due()
    assert done == ["spamhaus"] and not waf.load()["lists"]["on"] and not (lists.guard / "lists/all.conf").exists() and not (lists.guard / "lists/spamhaus.txt").exists()
    assert "192.0.2.7 deny;" in lists.http() and "lists/all.conf" not in lists.http()


def test_two_downloads_never_run_side_by_side(lists, capsys):
    on(lists)
    lists.now += 2 * DAY
    lists.asked.clear()
    with waflists.alone() as free:
        assert free and lists.due() == "OK: daftar alamat jahat sedang diunduh oleh perintah lain"
        for f in (lambda: lists.run("update"), lambda: on(lists, "cins")):
            assert refusal(capsys, f) == "daftar alamat jahat sedang diunduh oleh perintah lain. Coba lagi sebentar lagi"
    assert lists.asked == []


def test_damaged_settings_stay_until_the_owner_changes_something(lists, capsys):
    on(lists)
    waf.STATE.write_text(waf.STATE.read_text().replace('"limit": 20', '"limit": 21'))
    old = snapshot(lists.ng.dir)
    lists.now += 2 * DAY
    lists.asked.clear()
    assert refusal(capsys, lambda: lists.run("update", due=True)).startswith("pengaturan WAF rusak") and snapshot(lists.ng.dir) == old and lists.asked == []


# ---------------------------------------------------------------- the home

HOME, MOVED = LISTED, "203.0.113.20"  # both are in the list


def spared(x):
    at = x.http().index("$mp_home {")
    return re.findall(r"^    (\S+) 1;$", x.http()[at : x.http().index("}", at)], re.M)


def auto(do, **more):
    waf.waf_cmd(SimpleNamespace(**{"act": "auto", "do": do, "on": None, "limit": None, "home": None, **more}))


def test_the_home_is_asked_for_when_it_is_switched_on_and_never_refused(lists):
    auto("set", on=False)
    lists.home = (HOME, "")
    on(lists)
    assert lists.looked == 1 and spared(lists) == [HOME] and waf.load()["lists"]["home"] == [HOME], "also while automatic blocking is off"


def test_the_owner_hears_that_his_home_is_not_known(lists, capsys):
    warning = "PERINGATAN: alamat internet rumah belum diketahui"
    lists.home = ("", "vpn")
    assert said(capsys, lambda: on(lists)).splitlines()[1].startswith(warning)
    assert warning not in said(capsys, lambda: on(lists)), "nothing new is refused"
    lists.run("set", on=False)
    lists.now += HOUR
    auto("set", home="off")
    assert warning not in said(capsys, lambda: on(lists)), "he does not want the exception"


def test_a_home_that_moves_is_let_in_at_its_new_address(lists, capsys):
    auto("set", on=False)
    lists.home = (HOME, "")
    on(lists)
    n = lists.ng.reloads
    lists.home = (MOVED, "")
    lists.now += 700
    assert said(capsys, lambda: auto("look")) == f"OK: alamat internet rumah {MOVED}"
    assert spared(lists) == [MOVED] and lists.ng.reloads == n + 1 and len(blocked(lists.guard)) == 148
    auto("look")
    assert lists.ng.reloads == n + 1, "nothing new to load"


@pytest.mark.parametrize("says", [("", "vpn"), ("", "offline")])
def test_the_last_address_counts_until_there_is_another_one(lists, says):
    """A VPN on this Mac does not give the phones at home another address."""
    lists.home = (HOME, "")
    on(lists)
    lists.home = says
    for _ in range(3):
        lists.now += DAY + HOUR
        lists.due()
    site("toko", mode="block")
    assert lists.looked > 1 and spared(lists) == [HOME] and waf.home_now(waf.load(), lists.now)["ip"] == ""


def test_who_was_refused_by_a_list_could_be_the_home(lists):
    """Cloudflare is not asked on a schedule: only when a list refused somebody after the last time."""
    log = Path(waf.LOG)
    lists.home = (HOME, "")
    on(lists)
    lists.home = (MOVED, "")
    line = lambda ago, **x: json.dumps({"t": lists.now - ago + 0.5, "h": "toko.public.invalid", "ip": MOVED, "a": "x", "v": "list", **x}, separators=(",", ":")) + "\n"
    nothing = [
        lambda: "",
        lambda: line(5, v="auto"),
        lambda: line(5, v="", a='"v":"list"'),
        lambda: line(5, ip=LISTED6),
        lambda: line(DAY),
        lambda: 'rusak "v":"list"\n{"v":"list"}\n',
    ]
    for text in nothing:
        lists.now += 1800
        log.write_text(text())
        lists.due()
        assert lists.looked == 1 and spared(lists) == [HOME], text()
    lists.now += 1800
    log.write_text(line(5) + line(4, ip=LISTED6) + line(3, v=""))
    lists.due()
    assert lists.looked == 2 and spared(lists) == [MOVED]
    lists.now += 60
    log.write_text(line(5))
    lists.due()
    assert lists.looked == 2, "the answer is fresh"


def test_the_networks_of_this_mac_itself_are_spared_too(lists, monkeypatch):
    """Every device at home has an IPv6 address from the /64 of this Mac. It knows that one without asking."""
    here = [ipaddress.ip_network(n) for n in ("127.0.0.1", "fe80::/64", "100.64.0.9", "192.168.1.0/32", "2001:db8:7:1::/64")]
    monkeypatch.setattr(waf, "here", lambda: here)
    on(lists)
    assert spared(lists) == ["2001:db8:7:1::/64"]
    n = lists.ng.reloads
    here[-1] = ipaddress.ip_network("2001:db8:8:1::/64")
    lists.now += 1800
    lists.due()
    assert spared(lists) == ["2001:db8:8:1::/64"] and lists.ng.reloads == n + 1
    del here[-1]
    lists.now += 1800
    lists.due()
    assert spared(lists) == ["2001:db8:8:1::/64"] and lists.ng.reloads == n + 1, "Wi-Fi was off for a moment"


def test_an_owner_who_does_not_want_an_exception_gets_none(lists):
    lists.home = (HOME, "")
    on(lists)
    auto("set", home="off")
    assert spared(lists) == [] and not any(f'"{HOME}"' in x or f"    {HOME} 1;" in x for x in snapshot(lists.ng.dir).values()), "and the address is deleted"
    lists.now += 2 * DAY
    lists.looked = 0
    lists.due()
    assert lists.looked == 0 and spared(lists) == []
    auto("set", home="on")
    auto("look")
    assert spared(lists) == [HOME]
    lists.run("set", on=False)
    assert waf.load()["lists"]["home"] == []


# ---------------------------------------------------------------- a backup


def test_a_restore_brings_the_choice_and_not_the_lists(lists):
    old = json.dumps({"lists": {"on": True, "sources": ["cins", "lain"], "home": [HOME]}})
    for text in (
        None,
        "",
        "[]",
        "{}",
        '{"lists": 5}',
        json.dumps({"lists": {"on": False, "sources": ["cins"]}}),
        json.dumps({"lists": {"on": True, "sources": []}}),
        json.dumps({"lists": {"on": 1, "sources": ["cins"]}}),
    ):
        assert waflists.before(text) is False
    n = lists.ng.reloads
    assert waflists.before(old) is True and waflists.before(old) is False and lists.asked == [] and lists.ng.reloads == n
    assert waf.load()["lists"] == {"on": True, "sources": ["cins"], "home": []} and lists.of("cins")["count"] == 0 and not lists.of("cins")["dropped"]
    ip("block", "192.0.2.7")
    assert "lists/all.conf" not in lists.http(), "nginx does not wait for a file that is not there"
    assert lists.due() == "OK: daftar alamat jahat diperbarui" and len(blocked(lists.guard)) == 128


def test_what_was_chosen_on_this_mac_goes_before_a_backup(lists):
    on(lists)
    lists.run("set", on=False)
    assert waflists.before(json.dumps({"lists": {"on": True, "sources": ["cins"]}})) is False and not waf.load()["lists"]["on"]


# ---------------------------------------------------------------- a real nginx


def lab(box, **headers):  # noqa: F811
    c = http.client.HTTPSConnection("127.0.0.1", box.tls, timeout=5, context=ssl._create_unverified_context())
    try:
        c.request("GET", "/", headers={"Host": "toko.lab", "User-Agent": "Mozilla/5.0", **headers})
        return c.getresponse().status
    finally:
        c.close()


@pytest.fixture
def shop(box, source, monkeypatch):  # noqa: F811
    """A public site behind a real nginx. time.time() stays as it is there."""
    box.add("toko")
    box.add("blog")
    box.answers["*"] = (200, "text/html", b"toko")
    box.start()
    box.source = source
    return box


def gets(shop, *who, **more):
    return [shop.visit(ip=x, **more)[0] for x in who]


@with_nginx
def test_nginx_refuses_who_is_on_a_list_and_nobody_else(shop):
    who = (LISTED, NEIGHBOUR, LISTED6, NEIGHBOUR6, f"::ffff:{LISTED}", "198.51.100.8")
    assert gets(shop, *who) == [200] * 6
    on(shop.source)
    assert gets(shop, *who) == [403, 200, 403, 200, 403, 200]
    assert [x["v"] for x in shop.lines()[-6:]] == ["list", "", "list", "", "list", ""], "the log says why"
    on(shop.source, "spamhaus,cins")
    assert gets(shop, *who) == [403, 200, 403, 200, 403, 403]
    for mode in ("off", "block"):
        site("toko", mode=mode)
        assert gets(shop, *who) == [403, 200, 403, 200, 403, 403], "whatever the mode of the rules is"
    shop.source.run("set", on=False)
    assert gets(shop, *who) == [200] * 6
    assert "duplicate" not in (shop.tmp / "err.log").read_text()


@with_nginx
def test_two_lists_with_the_same_addresses(shop):
    shop.source.files |= {V4: spamhaus(["203.0.113.0/25", *EVEN]), CINS: "".join(f"{a}\n" for a in [*EVEN, "203.0.113.1", "203.0.113.131"])}
    on(shop.source, "spamhaus,cins")
    assert gets(shop, "203.0.113.1", "203.0.113.3", "203.0.113.131", "203.0.113.130", "203.0.113.133") == [403, 403, 403, 403, 200]
    t = nginx.nginx_test()
    assert t.returncode == 0 and "warn" not in t.stderr and "duplicate" not in (shop.tmp / "err.log").read_text()
    shop.source.run("set", sources="cins")
    assert gets(shop, "203.0.113.1", "203.0.113.3") == [403, 200]


@with_nginx
def test_what_the_owner_decided_goes_first(shop, monkeypatch, capsys):
    on(shop.source)
    ip("allow", LISTED)
    ip("allow", LISTED6, at=["toko"])
    assert gets(shop, LISTED, LISTED6, "203.0.113.10") == [200, 200, 403] and gets(shop, LISTED, LISTED6, name="blog") == [200, 403]
    ip("block", "203.0.113.10")
    with monkeypatch.context() as m:
        m.setattr("sys.stdin", SimpleNamespace(read=lambda n: json.dumps([{"ip": "203.0.113.12", "minutes": 60}])))
        auto("ban")
    assert gets(shop, "203.0.113.10", "203.0.113.12", "203.0.113.14") == [403, 403, 403]
    assert [x["v"] for x in shop.lines()[-3:]] == ["ip", "auto", "list"]
    ip("remove", LISTED)
    assert gets(shop, LISTED) == [403]


@with_nginx
def test_the_home_and_the_tailnet_always_get_in(shop):
    x = shop.source
    auto("set", on=False)
    x.files[CINS] = "".join(f"{a}\n" for a in [*EVEN, "127.0.0.1", "100.64.0.7", "192.168.1.5"])
    x.home = (HOME, "")
    on(x, "spamhaus,cins")
    assert gets(shop, HOME, MOVED) == [200, 403]
    x.home = (MOVED, "")
    x.now += 700
    auto("look")
    assert gets(shop, HOME, MOVED) == [403, 200]
    x.home = ("", "vpn")
    x.now += 2 * DAY
    x.run("update", due=True)
    assert gets(shop, HOME, MOVED) == [403, 200]
    assert lab(shop) == 200 and [lab(shop, **{"X-Forwarded-For": a}) for a in ("100.64.0.7", "192.168.1.5", LISTED)] == [200, 200, 403]
    assert gets(shop, "") == [200], "a program on this Mac"


@with_nginx
def test_a_change_of_something_else_keeps_who_is_refused(shop):
    on(shop.source)
    ip("block", "192.0.2.7")
    assert waf.install() == "" and gets(shop, LISTED, NEIGHBOUR, "192.0.2.7") == [403, 200, 403]


# ---------------------------------------------------------------- the command


def test_the_command_ends_with_its_exit_code(tmp_path):
    """Through the program itself, in a home without anything."""
    env = {"HOME": str(tmp_path), "MACPANEL_HOME": str(tmp_path / "MacPanel"), "PATH": "/usr/bin:/bin", "MACPANEL_LANG": "id"}
    run = lambda *a: subprocess.run([sys.executable, str(Path(__file__).parents[1] / "macpanel"), "waf", "lists", *a], capture_output=True, text=True, env=env)
    r = run("status", "--json")
    d = json.loads(r.stdout)
    assert r.returncode == 0 and d["on"] is False and d["next"] == 0 and [x["id"] for x in d["sources"]] == ["spamhaus", "cins"]
    assert run("update", "--due").stdout == "OK: daftar alamat jahat sedang mati\n" and not (tmp_path / "MacPanel").exists()
    for a, why in ((("set",), "sebutkan --on"), (("set", "--on", "--sources", ""), "pilih sedikitnya satu"), (("update",), "sedang mati")):
        r = run(*a)
        assert r.returncode == 1 and why in r.stderr, r


def test_the_list_for_the_terminal(lists, capsys):
    on(lists)
    out = said(capsys, lambda: lists.run("status", json=False)).splitlines()
    assert out[0] == "daftar alamat jahat: menyala" and out[1].startswith("Spamhaus DROP  dipakai     148 ") and out[1].endswith(CREDIT) and out[3].startswith("berikutnya ")
