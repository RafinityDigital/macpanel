"""nginx does not read out through a link what the code in the box of a site cannot read (nginxlinks.py). With the nginx of this Mac, in a folder of the test."""

import os
import signal
import subprocess
import time
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest
from appkit import free
from guardbox import NGINX
from labcli import core, isolaterec, isolaterun, nginxlinks, previewrec, public
from labcli.boxkit import Unproven

real = pytest.mark.skipif(not NGINX, reason="needs nginx")
LARAVEL = """server {
    listen 127.0.0.1:%(port)d;
    server_name toko.lab;
    location ~ /\\.(?!well-known) { return 404; }
    root %(www)s/toko/public;
    index index.php index.html;
    location / { try_files $uri $uri/ /index.php?$query_string; }
    location ~ ^/index\\.php(/|$) { return 200 "aplikasi $request_uri"; }
    location ~ \\.php$ { return 404; }
}
"""


@pytest.fixture
def web(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    www, sites = home / "wwwroot", home / "nginx/sites"
    d = www / "toko"
    for x in (d / "public/build", d / "storage/app/public/sub", sites, home / "nginx/public", home / "pribadi"):
        x.mkdir(parents=True)
    (home / "pribadi/surat.txt").write_text("PRIBADI")
    (d / ".env").write_text("RAHASIA")
    (d / "public/biasa.txt").write_text("biasa")
    for n, text in {"foto.txt": "foto", "x.php": "sumber", ".env": "sumber", "sub/dalam.txt": "dalam"}.items():
        (d / "storage/app/public" / n).write_text(text)
    monkeypatch.setattr(core, "SITES", sites)
    monkeypatch.setattr(core, "APPS_DIR", www)
    monkeypatch.setattr(nginxlinks, "DIR", home / "nginx/links")
    b = SimpleNamespace(home=home, www=www, d=d, port=free(), conf=sites / "toko.conf", proc=None)
    b.conf.write_text(LARAVEL % {"port": b.port, "www": www})
    main = home / "nginx.conf"
    temp = "".join(f"{k}_temp_path {home}/{k};" for k in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))
    main.write_text(
        f"worker_processes 1; daemon off; pid {home}/n.pid; error_log {home}/err.log; events {{ worker_connections 64; }}\nhttp {{ access_log off; {temp} include {sites}/*.conf; include {home}/nginx/public/*.conf; }}\n"
    )

    def load():
        isolaterun.hold_addresses()
        if b.proc:
            b.proc.send_signal(signal.SIGHUP)
            time.sleep(0.5)
            return
        b.proc = subprocess.Popen([NGINX, "-c", str(main), "-e", f"{home}/err.log"], stderr=subprocess.DEVNULL)
        for _ in range(100):
            if get("/biasa.txt") == "biasa":
                return
            time.sleep(0.05)
        raise AssertionError((home / "err.log").read_text())

    def get(path):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{b.port}{path}", timeout=3) as r:
                return r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code
        except OSError:
            return None

    b.load, b.get = load, get
    yield b
    if b.proc:
        b.proc.terminate()
        b.proc.wait()


def isolated(b):
    isolaterec.update("toko", on=True, done=True, dir=str(b.d))


def copy(b):
    previewrec.DIR.mkdir(parents=True, exist_ok=True)
    previewrec.store({**previewrec.fresh(), "copies": {"toko": {"parent": "asal", "branch": "x"}}})


@pytest.fixture(params=[isolated, copy], ids=["isolated", "copy"])
def boxed(web, request, tmp_path, monkeypatch):
    monkeypatch.setattr(previewrec, "DIR", tmp_path / "preview")
    request.param(web)
    return web


# ---------------------------------------------------------------- what visitors get


@real
def test_without_a_box_nothing_changes(web, tmp_path, monkeypatch):
    monkeypatch.setattr(previewrec, "DIR", tmp_path / "preview")
    before = web.conf.read_text()
    os.symlink(web.home / "pribadi", web.d / "public/pribadi")
    web.load()
    assert web.get("/pribadi/surat.txt") == "PRIBADI", "this is why the rest of this file is there"
    assert web.conf.read_text() == before and not nginxlinks.DIR.exists()


@real
def test_a_link_out_of_the_project_leads_nowhere(boxed):
    os.symlink(boxed.home / "pribadi/surat.txt", boxed.d / "public/a.txt")
    os.symlink(boxed.home / "pribadi", boxed.d / "public/build/b")
    boxed.load()
    os.symlink(boxed.home / "pribadi", boxed.d / "public/c")  # made after nginx has loaded its config
    os.symlink(boxed.d / ".env", boxed.d / "public/d.txt")
    assert boxed.get("/biasa.txt") == "biasa"
    for path in ("/a.txt", "/build/b/surat.txt", "/c/surat.txt", "/d.txt"):
        assert boxed.get(path) == f"aplikasi {path}", "the app answers that it is not there"


@real
@pytest.mark.parametrize("how", ["relative", "absolute"])
def test_a_link_to_a_folder_of_the_project_works(boxed, how):
    """`artisan storage:link` makes an absolute one."""
    os.symlink("../storage/app/public" if how == "relative" else boxed.d / "storage/app/public", boxed.d / "public/storage")
    boxed.load()
    assert (boxed.get("/storage/foto.txt"), boxed.get("/storage/sub/dalam.txt")) == ("foto", "dalam")
    assert boxed.get("/storage/tidak-ada?x=1") == "aplikasi /storage/tidak-ada?x=1", "the app has addresses there too"
    assert (boxed.get("/storage/x.php"), boxed.get("/storage/.env")) == (404, 404)


@real
def test_a_folder_that_is_replaced_by_a_link_afterwards(boxed):
    os.symlink("../storage/app/public", boxed.d / "public/storage")
    boxed.load()
    os.symlink(boxed.home / "pribadi", boxed.d / "storage/app/public/keluar")
    os.symlink(boxed.home / "pribadi/surat.txt", boxed.d / "storage/app/public/surat.txt")
    assert "PRIBADI" not in (boxed.get("/storage/keluar/surat.txt"), boxed.get("/storage/surat.txt"))
    for at in ("storage/app/public", "storage", "public"):
        (boxed.d / at).rename(boxed.d / "aside")
        os.symlink(boxed.home / "pribadi", boxed.d / at)
        for again in (False, True):
            if again:
                boxed.load()
            assert all("PRIBADI" not in str(boxed.get(x)) for x in ("/storage/surat.txt", "/surat.txt")), at
        (boxed.d / at).unlink()
        (boxed.d / "aside").rename(boxed.d / at)
    boxed.load()
    assert boxed.get("/storage/foto.txt") == "foto"


@real
def test_a_site_below_a_folder_that_is_a_link_of_the_owner(boxed):
    """~/MacPanel can be on another disk."""
    boxed.www.rename(boxed.home / "disk")
    os.symlink(boxed.home / "disk", boxed.www)
    if isolaterec.of("toko"):
        isolaterec.update("toko", dir=str(boxed.d.resolve()))
    os.symlink("../storage/app/public", boxed.d / "public/storage")
    os.symlink(boxed.home / "pribadi", boxed.d / "public/c")
    boxed.load()
    assert (boxed.get("/biasa.txt"), boxed.get("/storage/foto.txt"), boxed.get("/c/surat.txt")) == ("biasa", "foto", "aplikasi /c/surat.txt")


@real
def test_the_public_address_has_the_same_rules(boxed):
    os.symlink("../storage/app/public", boxed.d / "public/storage")
    os.symlink(boxed.home / "pribadi", boxed.d / "public/c")
    boxed.load()
    port = free()
    text = boxed.conf.read_text().replace(f"listen 127.0.0.1:{boxed.port};", "listen 443 ssl;")
    out = public.build_conf("toko", port, text, https_only=False, password=False).replace("listen [::1]", "# listen [::1]")
    (boxed.home / "nginx/public/public-toko.conf").write_text(out.replace(public.GUARD_SERVER, ""))
    boxed.load()
    boxed.port = port
    assert (boxed.get("/biasa.txt"), boxed.get("/storage/foto.txt"), boxed.get("/c/surat.txt")) == ("biasa", "foto", "aplikasi /c/surat.txt")


# ---------------------------------------------------------------- the config


def rules(b, conf=None):
    return nginxlinks.content(conf or b.conf.read_text(), b.d)[0]


def test_the_line_is_in_every_server_block_once_and_goes_again():
    line = f"    include {nginxlinks.file('toko')};\n"
    for text in ("server {\n    listen 80;\n}\nserver {\n    listen 443 ssl;\n}\n", "server { listen 80; }\n", "# server {\nmap $a $b { x y; }\nserver {\n    listen 80;\n}\n"):
        new = nginxlinks.put(text, "toko", True)
        assert new.count(line) == text.replace("# server", "").count("server {") and nginxlinks.put(new, "toko", True) == new and nginxlinks.has(new)
        assert nginxlinks.put(new, "toko", False).split() == text.split() and not nginxlinks.has(text)
    note = "server {\n    # include /x/nginx/links/toko.conf;\n    root /p;\n}\n"
    assert nginxlinks.put(note, "toko", False) == note, "a line that is turned off stays, and so does the one after it"
    two = "server {\n    listen 80;\n}\nserver {\n    listen 443 ssl;\n}\n"
    assert nginxlinks.put(nginxlinks.put(two, "toko", True), "toko", False) == two


def test_an_address_is_not_opened_past_the_rules_of_the_site(web):
    os.symlink("../storage/app/public", web.d / "public/storage")
    text = web.conf.read_text()
    assert "location ^~ /storage/ {" in rules(web)
    for door in ('auth_basic "x"; ', "deny all; ", "internal; ", "include /x/pintu.conf; "):
        assert "location" not in rules(web, text.replace("location / {", "location / { " + door)), door
    assert "location ^~" in rules(web, text.replace('return 200 "aplikasi', 'include /opt/homebrew/etc/nginx/fastcgi_params; return 200 "aplikasi'))
    own = text.replace("location / {", "location ~ ^/storage/rahasia { return 403; }\n    location / {")
    assert "location /storage/ {" in rules(web, own), "the patterns of the site itself come first"
    assert "location" not in rules(web, text.replace("location / {", "location /storage/ { return 403; }\n    location / {"))


def test_what_is_told_and_what_is_left_out(web):
    p = web.d / "public"
    os.symlink(web.home / "pribadi", p / "keluar")
    os.symlink(web.d, p / "semua")
    os.symlink("../public", p / "putar")
    os.symlink("../storage/app/public", p / "nama aneh;")
    os.symlink("../.git", p / "git")
    (web.d / ".git").mkdir()
    os.symlink("../storage/app/public", p / "node_modules")
    (p / "vendor").mkdir()
    os.symlink("../../storage", p / "vendor/x")
    text, away = nginxlinks.content(web.conf.read_text(), web.d)
    assert text.count("location ^~") == 1 and "/node_modules/ {" in text and away == ["keluar", "semua"]


def test_a_site_without_a_served_folder(web):
    text = rules(web, "server {\n    listen 80;\n    location / { proxy_pass http://127.0.0.1:3000; }\n}\n")
    assert text.endswith(f"disable_symlinks on from={web.d};\n")
    with pytest.raises(Unproven):
        nginxlinks.content("", web.home / "nama; aneh")


def test_a_site_that_left_its_box_gets_its_config_back(boxed):
    before = boxed.conf.read_text()
    isolaterun.hold_addresses()
    assert nginxlinks.has(boxed.conf.read_text()) and nginxlinks.file("toko").exists()
    if isolaterec.of("toko"):
        isolaterec.update("toko", on=False)
    else:
        previewrec.store(previewrec.fresh())
    isolaterun.hold_addresses()
    assert boxed.conf.read_text() == before and not nginxlinks.file("toko").exists()


def test_a_record_that_cannot_be_read_changes_nothing(boxed):
    isolaterun.hold_addresses()
    was = boxed.conf.read_text()
    for f in (isolaterec.file(), previewrec.file()):
        kept = f.read_text() if f.exists() else None
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("{")
        isolaterun.hold_addresses()
        assert boxed.conf.read_text() == was and nginxlinks.file("toko").exists()
        f.write_text(kept) if kept is not None else f.unlink()
