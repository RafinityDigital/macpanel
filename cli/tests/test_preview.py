"""Test copies from start to finish: the real commands, git, sandbox-exec and PHP-FPM in a fake HOME (previewkit.py)."""

import json
import os
import re
import signal
import subprocess
import tempfile
import time
from pathlib import Path

import pytest
from previewkit import FPM, Kit, ask

pytestmark = [pytest.mark.macos, pytest.mark.skipif(not FPM.exists(), reason="needs PHP 8.4 from Homebrew")]

INDEX = "<?php echo 'versi utama';"
NEXT = "<?php echo 'versi cabang';"
# What the code of a project can try. The page says what happened, so that the test asks the app itself.
TRY = r"""<?php
$parent = dirname(__DIR__) . '/toko';
$net = function ($to) { $f = @stream_socket_client($to, $e, $s, 3); return $f ? 'TERSAMBUNG' : "ditolak $e"; };
echo json_encode([
  'net' => $net('tcp://192.0.2.1:443'), 'mail' => $net('tcp://192.0.2.1:587'), 'redis' => $net('tcp://127.0.0.1:6379'),
  'sendmail' => @mail('a@example.invalid', 'x', 'y'),
  'read' => @file_get_contents("$parent/index.php") !== false, 'write' => @file_put_contents("$parent/baru.txt", 'x') !== false,
  'git' => @file_put_contents(__DIR__ . '/.git/hooks/x', 'x') !== false,
  'own' => @file_put_contents(__DIR__ . '/tulis.txt', 'x') !== false,
  'env' => @file_get_contents(__DIR__ . '/.env'),
]);
"""


@pytest.fixture
def kit():
    k = Kit(tempfile.mkdtemp(prefix="m"))  # short: the path of a socket has room for 104 bytes
    yield k
    k.close()


def create(k, branch, *more, data="empty"):
    k.ok("preview", "create", "toko", "--branch", branch, "--data", data, *more)
    return next(n for n, c in k.record()["copies"].items() if c["branch"] == branch)


def test_a_php_copy_from_create_to_remove(kit):
    env = "APP_NAME=Toko\nMAIL_PASSWORD=rahasia-email\nMIDTRANS_SERVER_KEY=Mid-server-1\n"
    work = kit.parent({"index.php": INDEX}, untracked={".env": env})
    kit.branch(work, "fix/A_1", {"index.php": TRY})
    before = kit.tree(kit.www / "toko", kit.sites)

    name = create(kit, "fix/A_1")
    assert name == "toko-fix-a-1"
    assert kit.out.splitlines()[-1] == f"OK: salinan {name} siap. Buka https://{name}.lab"
    code, body = kit.page(name)
    seen = json.loads(body)
    assert code == 200 and seen["own"] is True
    assert (seen["net"], seen["mail"], seen["redis"]) == ("ditolak 1",) * 3, "macOS has to refuse it, not the network"
    assert (seen["sendmail"], seen["read"], seen["write"], seen["git"]) == (False,) * 4
    assert "rahasia-email" not in seen["env"] and "Mid-server-1" not in seen["env"] and "APP_NAME=Toko" in seen["env"]
    assert kit.copy(name)["blank"] == ["MAIL_PASSWORD", "MIDTRANS_SERVER_KEY"]
    conf = (kit.sites / f"{name}.conf").read_text()
    assert f"/r/{name}/php-fpm-dev-8.4.sock" in conf and conf.count("fastcgi_pass") == 1

    kit.ok("preview", "remove", name)
    assert kit.traces(name) == [] and kit.record()["copies"] == {}
    after = kit.tree(kit.www / "toko", kit.sites)
    assert after == before, "the parent must be exactly as it was"


DB_ENV = "DB_CONNECTION=mysql\nDB_HOST=127.0.0.1\nDB_DATABASE=gudang\nDB_USERNAME=gudang\nDB_PASSWORD=sandi-gudang\n"


def test_the_data_of_a_database_that_was_not_picked_is_not_copied(kit):
    """Asked by an operator. .env names the database, and an operator can change .env; no database server is needed to say no."""
    work = kit.parent({"index.php": INDEX}, untracked={".env": DB_ENV})
    kit.branch(work, "b", {"index.php": NEXT})
    before = kit.tree(kit.www / "toko", kit.sites)
    for picked in ("", "mariadb/toko", "mysql/gudang", "mariadb/gudang2,pgsql/gudang"):
        out = kit.bad("preview", "create", "toko", "--branch", "b", "--data", "copy", "--only-db", picked)
        assert "database gudang (mariadb) belum dipilihkan untuk akun Anda" in out and "menu Pengguna" in out and "sandi-gudang" not in out
        assert kit.traces("toko-b") == [] and kit.record()["copies"] == {} and kit.tree(kit.www / "toko", kit.sites) == before
    for picked, want in (("", ["no_access"]), ("mysql/gudang", ["no_access"]), ("mariadb/gudang", ["real_data"])):
        kit.ok("preview", "check", "toko", "--json", "--only-db", picked)
        got = json.loads(kit.out)
        assert got["ok"] and got["warn"] == want and got["db"] == {"engine": "mariadb", "bytes": 0}


def test_a_copy_is_not_filled_again_from_a_database_that_was_not_picked(kit):
    """Before its app stops: nothing of the copy changes."""
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": NEXT})
    name = create(kit, "b")
    f = kit.ops / "preview/preview.json"
    d = json.loads(f.read_text())
    d["copies"][name] |= {"data": "copy", "engine": "mariadb", "was": "gudang", "db": "toko_b"}  # as if it was made with data, by an admin
    f.write_text(json.dumps(d))
    before, calls = (kit.copy(name), kit.tree(kit.www / name)), len(kit.calls())
    for picked in ("", "mariadb/toko", "mariadb/toko_b", "mysql/gudang"):
        out = kit.bad("preview", "refill", name, "--only-db", picked)
        assert "database gudang (mariadb) belum dipilihkan untuk akun Anda" in out, out
    assert (kit.copy(name), kit.tree(kit.www / name)) == before
    assert not [x for x in kit.calls()[calls:] if x.startswith("launchctl")] and "versi cabang" in kit.page(name)[1]


def test_the_app_does_not_run_when_the_box_cannot_be_proven(kit):
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": NEXT})
    kit.write_options(probe_ok=True)
    out = kit.bad("preview", "create", "toko", "--branch", "b", "--data", "empty")
    assert "sambungan keluar salinan ini tidak terbukti tertutup, jadi tidak dijalankan" in out
    assert kit.traces("toko-b") == [] and kit.record()["copies"] == {}


def test_the_box_is_proven_again_at_every_start(kit):
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": NEXT})
    name = create(kit, "b")
    assert kit.page(name)[0] == 200
    kit.write_options(probe_ok=True)
    kit.bad("preview", "net", name, "--for", "off")
    down(kit, name)


def down(k, name, secs=0):
    """Nobody answers for this copy."""
    until = time.monotonic() + secs
    while True:
        try:
            k.page(name)
        except OSError:
            return
        assert time.monotonic() < until, "it still answers"
        time.sleep(0.2)


def change(k, name=None, **kw):
    f = k.ops / "preview/preview.json"
    d = json.loads(f.read_text())
    (d["copies"][name] if name else d["limits"]).update(kw)
    f.write_text(json.dumps(d))


def seen(k, name):
    return json.loads(k.page(name)[1])


def wait_closed(k, name, secs=25):
    until = time.monotonic() + secs
    while time.monotonic() < until:
        try:
            if seen(k, name)["net"] == "ditolak 1":
                return
        except (OSError, ValueError):  # asked while it is being started again: no socket, or an answer that was cut off
            pass
        time.sleep(0.3)
    raise AssertionError("the outgoing connections stayed open")


# ---------------------------------------------------------------- outgoing connections


def test_outgoing_connections_open_and_close_by_themselves(kit):
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": TRY})
    name = create(kit, "b")
    kit.write_options(hour=6)
    kit.ok("preview", "net", name, "--for", "1h")
    assert "boleh menghubungi luar sampai " in kit.out
    one = seen(kit, name)
    assert one["net"] != "ditolak 1", "443 is open now"
    assert (one["mail"], one["redis"], one["read"], one["write"]) == ("ditolak 1", "ditolak 1", False, False), "and nothing else is"
    assert row(kit, name)["net_until"] > time.time()
    wait_closed(kit, name)
    assert row(kit, name)["net_until"] == 0 and kit.copy(name)["net_until"] == 0


def row(k, name):
    k.ok("preview", "list", "toko", "--json")
    return next(c for c in json.loads(k.out)["copies"] if c["name"] == name)


def test_what_is_not_certain_counts_as_closed(kit):
    """Also when the time ran out while this Mac was off: the process that kept the time is gone then, and serve() reads the record again."""
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": TRY})
    name = create(kit, "b")
    now = int(time.time())
    for bad in ({"net_until": now - 5}, {"net_from": now + 3000}, {"net_until": now + 90000}, {"net_until": "nanti"}):
        kit.ok("preview", "net", name, "--for", "8h")
        assert seen(kit, name)["net"] != "ditolak 1"
        change(kit, name, **bad)
        wait_closed(kit, name)
    kit.ok("preview", "net", name, "--for", "always")
    assert kit.copy(name)["net_until"] == -1 and "sampai dimatikan" in kit.out and seen(kit, name)["net"] != "ditolak 1"
    kit.ok("preview", "net", name, "--for", "off")
    assert seen(kit, name)["net"] == "ditolak 1"


def test_opening_that_fails_ends_closed(kit):
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": TRY})
    name = create(kit, "b")
    kit.cut("previewbox.start", "error")
    kit.bad("preview", "net", name, "--for", "always")
    assert (kit.copy(name)["net_until"], kit.copy(name)["net_from"]) == (0, 0) and seen(kit, name)["net"] == "ditolak 1"


def test_a_damaged_record_ends_an_open_copy(kit):
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": TRY})
    name = create(kit, "b")
    kit.ok("preview", "net", name, "--for", "8h")
    c = kit.copy(name)
    f = kit.ops / "preview/preview.json"
    good = f.read_text()
    f.write_text("{")
    until = time.monotonic() + 20
    while time.monotonic() < until:
        try:
            ask(kit.tmp / "r" / name, kit.www / name, c)
        except OSError:
            break
        time.sleep(0.3)
    else:
        raise AssertionError("it is still served")
    for args in (("remove", name), ("update", name), ("net", name, "--for", "off"), ("create", "toko", "--branch", "main", "--data", "empty")):
        assert "catatan salinan uji rusak" in kit.bad("preview", *args)
    assert (kit.www / name).is_dir()
    f.write_text(good)
    kit.ok("preview", "remove", name)
    assert kit.traces(name) == []


# ---------------------------------------------------------------- the address


def rules(k, *lines, site="toko", inside=()):
    """Put lines in the HTTPS server of the parent, as the panel does."""
    f = k.sites / f"{site}.conf"
    head, mark, tail = f.read_text().partition("http2 on;\n")
    assert mark
    tail = tail.replace("    location /", "".join(f"    {x}\n" for x in inside) + "    location /", 1)
    f.write_text(head + mark + "".join(f"    {x}\n" for x in lines) + tail)


def test_the_password_and_access_list_of_the_parent_come_along(kit):
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": NEXT})
    auth = kit.ops / "nginx/auth/toko.htpasswd"
    auth.parent.mkdir()
    auth.write_text("budi:$apr1$x$y\n")
    rules(kit, 'auth_basic "Restricted";', f"auth_basic_user_file {auth};", "allow 203.0.113.7;", "deny all;", "rewrite ^/lama$ /baru permanent;", inside=("location /admin { deny all; }",))
    name = create(kit, "b")
    text = (kit.sites / f"{name}.conf").read_text()
    https = text[text.index("listen 443") :]
    mine = kit.ops / f"nginx/auth/{name}.htpasswd"
    for x in ('auth_basic "Restricted";', f"auth_basic_user_file {mine};", "allow 203.0.113.7;\n    deny all;", "rewrite ^/lama$ /baru permanent;", "location /admin { deny all; }", f"{name}.log"):
        assert x in https, x
    assert https.index("allow 203.0.113.7") < https.index("tailnet_only.conf") and str(auth) not in text
    assert mine.read_text() == auth.read_text() and mine.stat().st_mode & 0o777 == 0o600
    kit.ok("preview", "remove", name)
    assert kit.traces(name) == [] and auth.exists()


def test_the_password_of_the_public_address_comes_along(kit):
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": NEXT})
    auth = kit.ops / "nginx/auth/toko.htpasswd"
    auth.parent.mkdir()
    auth.write_text("budi:$apr1$x$y\n")
    kit.ok("public", "auth", "toko", "on")
    kit.ok("waf", "body", "allow", "toko", "--page", "/hook/*")
    name = create(kit, "b")
    mine, guard = kit.ops / f"nginx/auth/{name}.htpasswd", kit.ops / "nginx/guard/guard.json"
    assert json.loads(guard.read_text())["public"][name]["auth"] is True
    forms = lambda: json.loads(guard.read_text())["body"]["sites"]
    assert forms()[name] == forms()["toko"] == {"allow": [{"rule": 0, "page": "/hook/*", "field": ""}]}
    assert mine.read_text() == auth.read_text() and mine.stat().st_mode & 0o777 == 0o600 and "auth_basic" not in (kit.sites / f"{name}.conf").read_text()
    kit.ok("preview", "remove", name)
    assert kit.traces(name) == [] and auth.exists() and set(json.loads(guard.read_text())["public"]) == set(forms()) == {"toko"}


def test_a_rule_that_does_nothing_in_the_parent_opens_nothing_in_the_copy(kit):
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": NEXT})
    f = kit.sites / "toko.conf"
    f.write_text(f.read_text().replace("tailnet_only.conf;\n", "tailnet_only.conf;\n    allow all;\n"))
    text = (kit.sites / f"{create(kit, 'b')}.conf").read_text()
    assert "allow all" not in text and text.count("tailnet_only.conf") == 2


@pytest.mark.parametrize(
    ("lines", "inside"),
    [
        (('auth_basic "x";', "auth_basic_user_file /tidak/ada;"), ()),
        (('auth_basic "x";',), ()),
        (("auth_request /masuk;",), ()),
        ((), ('location /admin { auth_basic "x"; }',)),
        ((), ("location /admin { allow 203.0.113.7; deny all; }",)),
    ],
)
def test_a_door_that_cannot_be_copied_stops_the_copy(kit, lines, inside):
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": NEXT})
    rules(kit, *lines, inside=inside)
    assert "tidak bisa disalin" in kit.bad("preview", "create", "toko", "--branch", "b", "--data", "empty")
    assert kit.traces("toko-b") == [] and kit.record()["copies"] == {}


# ---------------------------------------------------------------- who can have one


def why(k, site="toko"):
    k.ok("preview", "check", site, "--json")
    return json.loads(k.out)


def test_limits_and_reasons(kit):
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": NEXT})
    kit.branch(work, "c", {"index.php": NEXT + "//"})
    ok = why(kit)
    assert ok["ok"] and ok["why"] == "" and ok["kind"] == "php" and ok["warn"] == [] and set(ok) == {"ok", "why", "kind", "db", "uploads", "free", "count", "warn"}
    name = create(kit, "b")
    assert "cabang ini sudah punya salinan" in kit.bad("preview", "create", "toko", "--branch", "b", "--data", "empty")
    assert why(kit, name)["why"] == "is_copy"
    for limit, code in (({"site": 1}, "limit_site"), ({"site": 5, "mac": 1}, "limit_mac"), ({"mac": 10, "free_gb": 10**6}, "disk")):
        change(kit, **limit)
        assert why(kit)["why"] == code and not why(kit)["ok"]
        kit.bad("preview", "create", "toko", "--branch", "c", "--data", "empty")
    change(kit, free_gb=0)
    kit.ok("site", "add", "polos", kit.project("polos", "static"))
    assert why(kit, "polos")["why"] == "not_git"
    (kit.sites / "panel.conf").write_text((kit.sites / "polos.conf").read_text())
    assert why(kit, "panel")["why"] == "system"
    (kit.www / "toko/.env").write_text("DB_DATABASE=a\nDB_LOG_DATABASE=b\n")
    assert why(kit)["why"] == "many_db"
    (kit.www / "toko/.env").write_text("DB_HOST=db.contoh.com\nDB_DATABASE=a\n")
    assert why(kit)["why"] == "remote_db"
    assert "hanya bisa dimulai kosong" in kit.bad("preview", "create", "toko", "--branch", "c", "--data", "copy")
    assert len(kit.record()["copies"]) == 1


def test_a_parent_whose_git_is_shared_is_refused(kit):
    kit.parent({"index.php": INDEX})
    g = kit.www / "toko/.git"
    g.rename(kit.www / "toko/asli")
    g.symlink_to("asli")
    assert why(kit)["why"] == "not_git"


def test_branches_and_settings(kit):
    work = kit.parent({"index.php": INDEX, "composer.json": "{}"})
    kit.branch(work, "fix/a@2", {"index.php": NEXT})
    kit.ok("preview", "settings", "toko", "--auto", "off", "--steps", "git_pull,fpm_restart")
    name = create(kit, "fix/a@2")
    kit.ok("preview", "branches", "toko", "--json")
    out = json.loads(kit.out)
    assert out["default"] == "main" and {b["name"]: b["copy"] for b in out["branches"]} == {"main": "", "fix/a@2": name}
    assert all(len(b["commit"]) == 7 for b in out["branches"])
    kit.ok("preview", "list", "--json")
    d = json.loads(kit.out)
    assert d["sites"] == {"toko": {"auto": False, "steps": []}} and d["limits"] == {"site": 5, "mac": 10, "free_gb": 10, "remind_days": 14}
    want = "name parent branch kind state commit subject created updated pushed opened kept data uploads size net_until public gone old blank error"
    assert set(d["copies"][0]) == set(want.split()) and d["copies"][0]["subject"] == "ubah" and d["copies"][0]["state"] == "ok"
    assert "tidak tersedia" in kit.bad("preview", "settings", "toko", "--steps", "rm")
    assert kit.lab("preview", "create", "toko") == 2 and kit.lab("preview", "net", name, "--for", "2h") == 2
    change(kit, name, created=1, pushed=1, updated=1)
    assert row(kit, name)["old"] is True
    kit.ok("preview", "keep", name)
    assert row(kit, name)["old"] is False
    kit.git(work, "push", "-q", "origin", "--delete", "fix/a@2")
    kit.bad("preview", "update", name)
    assert row(kit, name)["gone"] is True and kit.page(name)[0] == 200


def test_the_scripts_of_composer_run_in_the_box(kit):
    code = "<?php file_put_contents('hasil.txt', (@file_put_contents('../toko/x', 'x') === false ? 'tertutup ' : 'TERBUKA ') . (@stream_socket_client('tcp://192.0.2.1:443', $e, $s, 2) ? 'TERSAMBUNG' : $e));"
    pkg = json.dumps({"name": "a/b", "description": "x", "license": "MIT", "scripts": {"post-autoload-dump": "@php skrip.php"}, "config": {"lock": False}})
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": NEXT, "composer.json": pkg, "skrip.php": code})
    name = create(kit, "b")
    assert (kit.www / name / "hasil.txt").read_text() == "tertutup 1" and not (kit.www / "toko/x").exists()


# ---------------------------------------------------------------- what may be deleted


def test_remove_refuses_what_is_not_the_copy(kit):
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": NEXT})
    name = create(kit, "b")
    d, away = kit.www / name, kit.tmp / "asli"
    parent = kit.tree(kit.www / "toko")
    d.rename(away)

    def refused(text):
        kit.bad("preview", "remove", name)
        assert text in kit.out and kit.copy(name)["state"] == "ok" and kit.tree(kit.www / "toko") == parent
        assert (kit.sites / f"{name}.conf").exists(), "it has to stop before the first step"

    d.mkdir()
    (d / "penting.txt").write_text("x")
    refused("bukan folder salinan ini")
    assert (d / "penting.txt").exists()
    (d / "penting.txt").unlink()
    d.rmdir()
    d.symlink_to(kit.www / "toko")
    refused("bukan folder salinan ini")
    d.unlink()
    away.rename(d)
    good = kit.copy(name)
    change(kit, name, engine="mariadb", db="toko")
    refused("bukan database salinan ini")
    change(kit, name, db="toko_b", was="toko_b")
    refused("bukan database salinan ini")
    change(kit, name, **good)
    (d / "sub").mkdir()
    (d / "sub/index.html").write_text("lain")
    kit.ok("site", "add", "lain", d / "sub")
    refused("masih dipakai situs lain")
    kit.ok("site", "remove", "lain")
    kit.ok("preview", "remove", name)
    assert kit.traces(name) == []


def test_uploads_that_are_a_link_of_the_parent_are_not_emptied(kit):
    work = kit.parent({"index.php": INDEX, "artisan": "<?php", ".gitignore": "storage\n"}, untracked={"storage/x": ""})
    far = kit.tmp / "unggahan"
    far.mkdir()
    (far / "foto.jpg").write_text("foto")
    (kit.www / "toko/storage/app").symlink_to(far)
    kit.ok("preview", "settings", "toko", "--steps", "")
    kit.branch(work, "b", {"index.php": NEXT})
    name = create(kit, "b")
    kit.ok("preview", "remove", name)
    assert (far / "foto.jpg").read_text() == "foto"


def test_the_copies_go_with_their_parent(kit):
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": NEXT})
    name = create(kit, "b")
    assert "Hapus dengan: macpanel preview remove" in kit.bad("site", "remove", name) and kit.page(name)[0] == 200
    kit.cut("preview.discard", "error")
    assert "belum terhapus" in kit.bad("site", "remove", "toko")
    assert (kit.sites / "toko.conf").exists()
    kit.ok("site", "remove", "toko")
    assert kit.traces(name) == [] and not (kit.sites / "toko.conf").exists() and (kit.www / "toko/index.php").exists()


def test_nothing_runs_a_copy_outside_its_box(kit):
    work = kit.parent({"index.php": INDEX, "composer.json": "{}"})
    kit.ok("preview", "settings", "toko", "--steps", "")
    kit.branch(work, "b", {"index.php": NEXT, "artisan": "<?php"})
    name = create(kit, "b")
    refused = [("deploy", "run", name, "git_pull"), ("composer", "run", name, "install"), ("siteclone", name, "baru"), ("worker", "add", "kerja", "--dir", kit.www / name, "--cmd", "sleep 1")]
    refused += [("worker", "add", "kerja", "--dir", kit.www / name / "sub", "--cmd", "sleep 1"), ("job", "add", "kerja", "--dir", kit.www / name, "--every", "60", "--cmd", "sleep 1")]
    refused += [("laravel", "setup", name)]
    (kit.www / name / "sub").mkdir()
    for args in refused:
        assert "salinan uji" in kit.bad(*args) and "==" not in kit.out, args  # before the first step
    assert not (kit.www / "baru").exists() and kit.page(name)[0] == 200


# ---------------------------------------------------------------- the rest of MacPanel


def test_the_backup_leaves_the_copies_out(kit):
    work = kit.parent({"index.php": INDEX}, untracked={".env": "A=1\n"})
    kit.branch(work, "b", {"index.php": NEXT})
    name = create(kit, "b")
    kit.ok("preview", "_skip", "paths")
    skipped = kit.out.split()
    assert {str(kit.www / name), str(kit.sites / f"{name}.conf"), str(kit.ops / "preview")} <= set(skipped) and not [x for x in skipped if "toko-b" not in x and not x.endswith("server/preview")]
    kit.ok("restore", "files", "plain")
    assert "com.lab.preview" not in kit.out
    change(kit, name, engine="mariadb", db="toko_b")
    (kit.cred / "projects").mkdir(exist_ok=True)
    for n in ("toko", "toko_b"):
        (kit.cred / f"projects/{n}.mariadb.env").write_text("DB_PASSWORD=x\n")
    kit.ok("restore", "files", "secret")
    assert "projects/toko.mariadb.env" in kit.out and "projects/toko_b.mariadb.env" not in kit.out
    kit.ok("restore", "manifest")
    d = json.loads(kit.out[kit.out.index("{") :])
    assert [s["name"] for s in d["sites"]] == ["toko"] and d["workers"] == []
    (kit.ops / "preview/preview.json").write_text("{")
    assert kit.lab("preview", "_skip", "paths") == 1


def test_the_public_address_is_closed_first(kit):
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": NEXT})
    name = create(kit, "b")
    state = kit.cred / f"public/{name}.json"
    state.parent.mkdir(exist_ok=True)
    state.write_text(json.dumps({"port": 18201, "expires": int(time.time()) + 600, "started": 1, "url": "https://x.example"}))
    conf = kit.ops / f"nginx/public/public-{name}.conf"
    conf.write_text("server { listen 127.0.0.1:18201; }")
    assert row(kit, name)["public"] is True
    kit.cut("preview.shut_public", "error")
    kit.bad("preview", "remove", name)
    assert (kit.www / name).is_dir() and kit.copy(name)["state"] == "removing"
    assert "belum selesai dibuat atau sedang dihapus" in kit.bad("public", "on", name)
    kit.ok("preview", "remove", name)
    assert not state.exists() and not conf.exists() and kit.traces(name) == []
    calls = kit.calls()
    assert calls.index(f"macpanel public off {name}") < calls.index(f"launchctl bootout gui/{os.getuid()}/com.lab.preview.{name}", calls.index(f"macpanel public off {name}"))


def test_the_time_keeper_can_be_killed(kit):
    """What it leaves open is ended by the one that launchd starts after it."""
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": TRY})
    name = create(kit, "b")
    kit.ok("preview", "net", name, "--for", "8h")
    assert seen(kit, name)["net"] != "ditolak 1"
    change(kit, name, net_until=int(time.time()) - 1)
    loop = (kit.tmp / f"jobs/com.lab.preview.{name}").read_text()
    keeper = subprocess.run(["/usr/bin/pgrep", "-P", loop], capture_output=True, text=True).stdout.split()
    for p in keeper:
        os.kill(int(p), signal.SIGKILL)
    wait_closed(kit, name)
    from labcli import boxkit

    ask_ = boxkit.asker()
    box = kit.ops / "preview" / name
    assert not [p for p in boxkit.pids() if boxkit.in_a_box(ask_, p) and boxkit.may_read(ask_, p, box / "open") and not boxkit.may_read(ask_, p, box.parent)]


@pytest.mark.skipif(not Path("/opt/homebrew/bin/nginx").exists() or not Path("/usr/bin/openssl").exists(), reason="needs nginx")
def test_the_real_nginx_accepts_the_config(kit):
    """Only `nginx -t` on files in the temporary folder: the nginx of this Mac is not touched."""
    work = kit.parent({"index.php": INDEX})
    kit.branch(work, "b", {"index.php": NEXT})
    rules(kit, "allow 203.0.113.7;", "rewrite ^/lama$ /baru permanent;", "client_max_body_size 200m;", inside=("location /admin { deny all; }",))
    name = create(kit, "b")
    text = (kit.sites / f"{name}.conf").read_text()
    pem, key = kit.tmp / "c.pem", kit.tmp / "k.pem"
    subprocess.run(["/usr/bin/openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=x", "-keyout", key, "-out", pem], check=True, capture_output=True)
    text = re.sub(r"(ssl_certificate)(\s+)\S+;", rf"\1\2{pem};", re.sub(r"(ssl_certificate_key\s+)\S+;", rf"\1{key};", text))
    text = re.sub(r"include (\S+tailnet_only.conf);", "deny all;", text).replace(str(kit.brew), "/opt/homebrew")
    text = re.sub(r"access_log \S+;", f"access_log {kit.tmp}/a.log;", text)
    conf = kit.tmp / "uji.conf"
    conf.write_text(
        f"pid {kit.tmp}/n.pid; error_log {kit.tmp}/e.log; events {{}} http {{ {''.join(f'{x}_temp_path {kit.tmp}/{x}; ' for x in ('client_body', 'proxy', 'fastcgi', 'uwsgi', 'scgi'))}\n{text}\n}}"
    )
    r = subprocess.run(["/opt/homebrew/bin/nginx", "-t", "-e", kit.tmp / "e.log", "-p", kit.tmp, "-c", conf], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert text.count("client_max_body_size") == 1


def test_a_link_in_a_branch_is_not_followed_by_nginx(kit):
    """nginx runs outside the box. What it then answers is in test_nginxlinks.py; here: its rules are there from the first visit, follow an update and an upgrade, and go."""
    work = kit.parent({"index.php": INDEX, "simpan/a.txt": "a"})
    os.symlink("/etc", work / "keluar")
    kit.branch(work, "b", {"index.php": NEXT})
    name = create(kit, "b")
    f, conf = kit.ops / f"nginx/links/{name}.conf", kit.sites / f"{name}.conf"
    line = f"include {f};"
    assert conf.read_text().count(line) == conf.read_text().count("server {") == 2
    assert f"disable_symlinks on from={kit.www / name};" in f.read_text() and "location" not in f.read_text()

    os.symlink("simpan", work / "berkas")
    kit.branch(work, "b", {"index.php": TRY})
    kit.ok("preview", "update", name)
    assert "location ^~ /berkas/ {" in f.read_text()

    conf.write_text(conf.read_text().replace(f"    {line}\n", ""))  # as an older version made it
    f.unlink()
    kit.ok("nginx", "reload")
    assert conf.read_text().count(line) == 2 and "location ^~ /berkas/ {" in f.read_text()
    kit.ok("preview", "remove", name)
    assert not f.exists()


def test_an_update_starts_copies_of_older_rules_again(kit):
    """The app of a copy keeps the rules under which it was started, so an update has to start it again. It also takes away what the older rules let in."""
    from labcli import previewbox

    kit.branch(kit.parent({"index.php": INDEX}), "b", {"index.php": NEXT})
    name = create(kit, "b")
    f, far, starts = kit.ops / "preview/preview.json", kit.tmp / "luar.txt", lambda: sum(x.startswith("launchctl bootstrap") for x in kit.calls())
    assert kit.copy(name)["rules"] == previewbox.RULES
    first = starts()
    kit.ok("preview", "_renew")
    assert starts() == first, "a copy that has the rules of now is left alone"

    def older():
        d = kit.record()
        del d["copies"][name]["rules"]
        f.write_text(json.dumps(d))

    older()
    far.write_text("isi penting")
    log = kit.ops / "preview" / name / "log/serve.log"
    log.unlink()
    log.symlink_to(far)
    kit.ok("preview", "_renew")
    assert starts() == first + 1 and kit.copy(name)["rules"] == previewbox.RULES
    assert kit.page(name) == (200, "versi cabang")
    assert far.read_text() == "isi penting" and not log.is_symlink()

    older()
    (kit.tmp / "launchctl-fail").touch()
    kit.ok("preview", "_renew")
    assert f"PERINGATAN: salinan uji {name} belum dimulai lagi" in kit.out
    assert kit.copy(name)["state"] == "failed" and "rules" not in kit.copy(name)


def test_the_code_of_a_copy_cannot_take_its_own_socket_away(kit):
    s = kit.tmp / "r/toko-b/php-fpm-dev-8.4.sock"
    kit.branch(kit.parent({"index.php": INDEX}), "b", {"index.php": f"<?php echo json_encode([@unlink('{s}'), @symlink('/etc/hosts', '{s}')]);"})
    assert create(kit, "b") == "toko-b" and s.is_socket()
    assert kit.page("toko-b") == (200, "[false,false]") == kit.page("toko-b")
    assert s.is_socket()


def test_a_new_php_starts_only_its_own_copies(monkeypatch, tmp_path):
    from labcli import previewbox, previewrec

    monkeypatch.setattr(previewrec, "DIR", tmp_path)
    copies = {n: {"parent": "toko", "branch": n, "kind": k, "php": v} for n, k, v in (("a", "php", "8.4"), ("b", "php", "8.3"), ("c", "go", ""), ("d", "laravel", "8.4"))}
    (tmp_path / "preview.json").write_text(json.dumps({"version": 1, "limits": {}, "sites": {}, "copies": copies}))
    calls = []
    monkeypatch.setattr(previewbox.worker, "lc", lambda *a: calls.append(a[-1].rsplit("/", 1)[-1]))
    monkeypatch.setattr(previewbox, "plist", lambda n: tmp_path / ("preview.json" if n != "d" else "tidak-ada"))
    monkeypatch.setattr(previewbox, "write_pool", lambda n, c: None)
    previewbox.restart_php("8.4")
    assert calls == ["com.lab.preview.a"]
    (tmp_path / "preview.json").write_text("{")
    previewbox.restart_php("8.4")
