"""The logs keep an address without what opens something: passwords, tokens and one-time keys. With a real nginx, because the patterns run there."""

import http.client
import re
import ssl
import subprocess

import pytest
from guardbox import NGINX, PROXY, box, real  # noqa: F401 - fixture
from labcli import nginx, waf

KEY = "a1B2" * 16
KEPT = [
    ("/reset?token=abc123", "/reset?token=***"),
    ("/cari?halaman=2&q=sepatu", "/cari?halaman=2&q=sepatu"),
    ("/cari?keyword=tas&kode=7&postcode=40111&monkey=1", "/cari?keyword=tas&kode=7&postcode=40111&monkey=1"),
    ("/x?a=1&access_token=RAHASIA&b=2", "/x?a=1&access_token=***&b=2"),
    ("/x?password=satu&api_key=dua&code=tiga&z=9", "/x?password=***&api_key=***&code=***&z=9"),
    ("/x?user[password]=RAHASIA&user%5Bpin%5D=1234", "/x?user[password]=***&user%5Bpin%5D=***"),
    ("/x?TOKEN=RAHASIA", "/x?TOKEN=***"),
    ("/x?token=***RAHASIA", "/x?token=***"),
    ("/x?token=a&token=b&token=c&token=d&token=e&n=1", "/x?***"),
    (f"/reset-password/{KEY}?email=x%40contoh.com", "/reset-password/***?email=x%40contoh.com"),
    (f"/email/verify/7/{'0a' * 20}?expires=99&signature={KEY}", "/email/verify/7/***?expires=99&signature=***"),
    ("/undangan/invitation/pernikahan-budi-dan-ani", "/undangan/invitation/pernikahan-budi-dan-ani"),
    ("/build/assets/app-4ed993c7.js", "/build/assets/app-4ed993c7.js"),
    ("/a%22b?x=%5C&token=q%22r", "/a%22b?x=%5C&token=***"),
]


def visit_site(box, path, **headers):  # noqa: F811
    """At its own address, where its own log is written."""
    c = http.client.HTTPSConnection("127.0.0.1", box.tls, timeout=5, context=ssl._create_unverified_context())
    try:
        c.request("GET", path, headers={"Host": "toko.lab", "User-Agent": "Mozilla/5.0", **headers})
        return c.getresponse().read()
    finally:
        c.close()


@real
def test_the_log_for_the_statistics_keeps_no_secret_and_everything_else(box):  # noqa: F811
    box.add("toko")
    box.start()
    for path, _ in KEPT:
        box.visit(path)
    assert [x["u"] for x in box.lines()] == [want for _, want in KEPT]
    assert box.seen == [path for path, _ in KEPT], "the app itself gets the address as it was"


@real
def test_an_address_that_was_made_long_is_cut_before_anything_looks_at_it(box):  # noqa: F811
    box.add("toko")
    box.start()
    box.visit("/x?" + "token&" * 1300)
    box.visit("/x?token=" + "R" * 5000)
    long, value = (x["u"] for x in box.lines())
    assert len(long) == waf.LONGEST + 3 and long.endswith("...")
    assert value == "/x?token=***"


@real
def test_a_rule_still_sees_what_the_log_hides(box):  # noqa: F811
    box.add("toko")
    box.start()
    box.visit("/x?token=" + waf.SAMPLES["xss"][0])
    (line,) = box.lines()
    assert (line["u"], line["r"], line["v"]) == ("/x?token=***", "xss", "log")


@real
def test_the_log_of_the_site_itself_keeps_no_secret_either(box):  # noqa: F811
    own = f"access_log {box.tmp}/toko.log;"
    box.add("toko", own=own)
    box.start()
    conf = (box.dir / "sites/toko.conf").read_text()
    assert f"access_log {box.tmp}/toko.log {nginx.SITE_LOG};" in conf
    visit_site(box, "/x?a=1&token=RAHASIA", Referer=f"https://toko.lab/reset-password/{KEY}?token=RAHASIA&b=2")
    box.lines()
    line = (box.tmp / "toko.log").read_text().strip()
    assert "RAHASIA" not in line and KEY not in line
    usual = r'127\.0\.0\.1 - - \[[^\]]+\] "GET /x\?a=1&token=\*\*\* HTTP/1\.1" 404 \d+ "https://toko\.lab/reset-password/\*\*\*\?token=\*\*\*&b=2" "Mozilla/5\.0"'
    assert re.fullmatch(usual, line), line


@real
def test_an_older_version_can_write_its_files_again(box):  # noqa: F811
    """Going back to a version that does not know logs.conf: it replaces http.conf and server.conf, and the sites keep naming the format."""
    box.add("toko", own=f"access_log {box.tmp}/toko.log;")
    box.start()
    http_conf = box.dir / "guard/http.conf"
    http_conf.write_text(http_conf.read_text().replace("$mp_uri", "$request_uri"))
    r = subprocess.run([NGINX, "-t", "-c", str(box.dir / "nginx.conf")], capture_output=True, text=True)
    # Other builds of nginx have smaller tables for the names of variables and say so; that is no fault of these files.
    assert r.returncode == 0 and not [x for x in r.stderr.splitlines() if "[warn]" in x and "variables_hash" not in x], r.stderr


def test_only_the_line_of_the_panel_gets_the_format(monkeypatch):
    monkeypatch.setattr(waf, "LOG", "/var/log/nginx/macpanel-sites.log")
    text = "    access_log {};\n"
    for given, want in {
        "/var/log/nginx/sites/toko.log": f"/var/log/nginx/sites/toko.log {nginx.SITE_LOG}",
        "/var/log/nginx/toko-uji.log": f"/var/log/nginx/toko-uji.log {nginx.SITE_LOG}",
        "/var/log/nginx/sites/toko.log combined": None,
        f"/var/log/nginx/sites/toko.log {nginx.SITE_LOG}": None,
        "/srv/log/toko.log": None,
        "off": None,
    }.items():
        assert waf.own_log(text.format(given)) == text.format(want or given)


@pytest.mark.parametrize("before", ["", "    # catatan sendiri\n"])
def test_nginx_conf_loads_the_format_in_front_of_the_sites(before):
    old = f"http {{\n{before}    {waf.NOTE_HTTP}\n    {waf.INCLUDE_HTTP}\n    include /srv/nginx/sites/*.conf;\n}}\n"
    new = waf.with_logs(old)
    assert new == old.replace(f"    {waf.NOTE_HTTP}\n", f"    {waf.NOTE_LOGS}\n    {waf.logs_line()}\n    {waf.NOTE_HTTP}\n")
    assert waf.with_logs(new) == new


def test_a_site_names_the_format_only_when_it_is_defined(tmp_path, monkeypatch):
    monkeypatch.setattr(nginx, "GUARD", tmp_path)
    assert nginx.log_format() == ""
    (tmp_path / "logs.conf").write_text("")
    assert nginx.log_format() == f" {nginx.SITE_LOG}"
