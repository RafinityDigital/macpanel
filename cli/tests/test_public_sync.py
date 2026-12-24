"""Akses publik dan config situs yang berubah: listener publik adalah SALINAN blok server situs, jadi harus ikut berubah atau ditutup.
Modul public.py yang asli berjalan di kotak pasir (sitebox.py); launchctl diblokir, jadi job tunnel selalu terbaca "tidak terdaftar"."""

import json

import pytest
from labcli import public
from sitebox import Box

pytestmark = pytest.mark.macos


@pytest.fixture
def box(tmp_path):
    b = Box(tmp_path)
    b.flag("public-real")
    return b


def open_public(box, name="toko", port=8450):
    """Keadaan sesudah `lab public on`: listener di nginx/public dan state, tanpa tunnel sungguhan."""
    text = (box.sites / f"{name}.conf").read_text()
    (box.ops / f"nginx/public/public-{name}.conf").write_text(public.build_conf(name, port, text))
    d = box.home / ".config/macminiops/public"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.json").write_text(json.dumps({"port": port, "ttl_min": 120, "started": 1, "expires": 9999999999, "url": "https://a-b.trycloudflare.com"}))
    return box.ops / f"nginx/public/public-{name}.conf"


def test_saved_protection_also_applies_to_the_public_address(box):
    """Dulu kata sandi dasar yang dinyalakan selagi situs terbuka ke publik hanya berlaku di alamat .lab; alamat publiknya tetap tanpa kata sandi."""
    box.ok("site", "add", "toko", "3000")
    box.ok("site", "add", "toko-2", "3001")
    pub, other = open_public(box), open_public(box, "toko-2", 8451)
    keep = other.read_text()
    f = box.sites / "toko.conf"
    f.write_text(f.read_text().replace("    location / {", '    auth_basic "Restricted";\n    location / {'))
    assert "auth_basic" not in pub.read_text()
    box.ok("nginx", "reload")
    c = pub.read_text()
    assert 'auth_basic "Restricted";' in c and "listen 127.0.0.1:8450;" in c and "tailnet_only" not in c
    assert other.read_text() == keep
    calls = box.calls()
    assert calls.index([c for c in calls if c.startswith("nginx -t")][-1]) < len(calls) - 1 and calls[-1] == "nginx -s reload"


def test_config_that_may_not_be_public_closes_the_access(box):
    box.ok("site", "add", "toko", "3000")
    pub = open_public(box)
    f = box.sites / "toko.conf"
    f.write_text(f.read_text().replace("127.0.0.1:3000", "127.0.0.1:9100"))
    out = box.ok("nginx", "reload")
    assert "akses publik toko ditutup" in out and "9100" in out
    assert not pub.exists() and not (box.home / ".config/macminiops/public/toko.json").exists()


@pytest.mark.parametrize("act", ["remove", "disable"])
def test_removed_or_paused_site_has_no_public_listener_left(box, act):
    box.ok("site", "add", "toko", "3000")
    box.ok("site", "add", "toko-2", "3001")
    pub, other = open_public(box), open_public(box, "toko-2", 8451)
    box.ok("site", act, "toko")
    assert not pub.exists() and other.exists()


def test_listener_of_a_vanished_site_is_closed_on_reload(box):
    box.ok("site", "add", "toko", "3000")
    pub = open_public(box)
    (box.sites / "toko.conf").unlink()
    assert "akses publik toko ditutup" in box.ok("nginx", "reload")
    assert not pub.exists()


def test_long_site_names_work_like_everywhere_else(box):
    """Situs boleh bernama sampai 40 karakter; `lab public` dan `lab deploy` dulu berhenti di 30 dengan "nama situs tidak valid"."""
    n = "a" * 39 + "b"
    box.ok("site", "add", n, "3000")
    pub = open_public(box, n)
    box.ok("public", "off", n)
    assert not pub.exists()
    out = box.bad("deploy", "info", n)
    assert "tidak punya root" in out


def test_status_json_survives_the_panel_secret_filter():
    """Runner panel menyamarkan deretan 40+ karakter. Subdomain tunnel (empat kata) bisa lebih panjang: alamatnya hilang dan UI menunggu selamanya."""
    import re

    url = "https://representative-considerations-governmental-x.trycloudflare.com"
    rows = [{"site": "a" * 40, "url": url}, {"site": "toko", "url": "https://a-b.trycloudflare.com"}]
    text = public.dump(rows)
    assert re.sub(r"[A-Za-z0-9_\-]{40,}", "[disamarkan]", text) == text and json.loads(text) == rows
