"""Public access and a site config that changes: the public listener is a COPY of the site's server block, so it has to change along or be closed.
The real public.py module runs in the sandbox (sitebox.py); launchctl is blocked, so a tunnel job always reads as "not registered"."""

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
    """The state after `macpanel public on`: the listener in nginx/public and the state, without a real tunnel."""
    text = (box.sites / f"{name}.conf").read_text()
    (box.ops / f"nginx/public/public-{name}.conf").write_text(public.build_conf(name, port, text).replace(public.GUARD_SERVER, f"include {box.ops}/nginx/guard/server[.]conf;"))
    d = box.home / ".config/macminiops/public"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.json").write_text(json.dumps({"port": port, "ttl_min": 120, "started": 1, "expires": 9999999999, "url": "https://a-b.trycloudflare.com"}))
    return box.ops / f"nginx/public/public-{name}.conf"


def test_saved_protection_also_applies_to_the_public_address(box):
    """A basic password turned on while the site was public used to apply only to the .lab address; the public address stayed without a password."""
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
    """A site name may have up to 40 characters; `macpanel public` and `macpanel deploy` used to stop at 30 with "invalid site name"."""
    n = "a" * 39 + "b"
    box.ok("site", "add", n, "3000")
    pub = open_public(box, n)
    box.ok("public", "off", n)
    assert not pub.exists()
    out = box.bad("deploy", "info", n)
    assert "tidak punya root" in out


def test_status_json_survives_the_panel_secret_filter():
    """The panel's runner masks runs of 40+ characters. A tunnel subdomain (four words) can be longer: its address vanished and the UI waited forever."""
    import re

    url = "https://representative-considerations-governmental-x.trycloudflare.com"
    rows = [{"site": "a" * 40, "url": url}, {"site": "toko", "url": "https://a-b.trycloudflare.com"}]
    text = public.dump(rows)
    assert re.sub(r"[A-Za-z0-9_\-]{40,}", "[disamarkan]", text) == text and json.loads(text) == rows
