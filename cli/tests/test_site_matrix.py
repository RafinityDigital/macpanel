"""End-to-end matrix of sites: every action (add, list, pause, enable, certificate, remove) on every kind of site (reverse proxy, static, PHP/Laravel,
WordPress, Apache, Apache + PHP) through the real `macpanel site`: site.py, nginx.py, apache.py and addsite.sh really run in the sandbox (see sitebox.py).
nginx, mkcert, httpd and pgrep are fakes.

What is guarded: the exit code, nothing left behind after a failure or a removal (config, certificate, vhost), rollback when `nginx -t` or a reload fails,
repeated actions, name validation, and that actions on `api` do not touch `api-2`.
"""

import os
import signal
from pathlib import Path

import pytest
from sitebox import Box

pytestmark = pytest.mark.macos

KINDS = ["proxy", "statis", "php", "wordpress", "apache", "apache-php"]


@pytest.fixture
def box(tmp_path):
    return Box(tmp_path)


def add_args(box, kind, name="toko"):
    """The arguments of `macpanel site add` for one kind of site."""
    if kind == "proxy":
        return [name, "3000"]
    d = box.project(name, "php" if kind == "php" else "wp")
    return [name, d, *{"statis": [], "php": ["--php", "8.4"], "wordpress": ["--php", "8.4", "--wordpress"], "apache": ["--apache"], "apache-php": ["--php", "8.4", "--apache"]}[kind]]


def conf(box, name="toko"):
    return (box.sites / f"{name}.conf").read_text()


# ---------------------------------------------------------------- contract with the panel


def neutral(box, kind):
    """The config that addsite.sh writes, with all machine paths replaced by markers."""
    text = conf(box) + ("=== vhost\n" + (box.vhosts / "toko.conf").read_text() if kind.startswith("apache") else "")
    for path, mark in ((box.certs, "{CERTS}"), (box.ops / "nginx", "{NGINX}"), (box.www / "toko", "{PROJECT}"), (box.brew, "{BREW}")):
        text = text.replace(str(path), mark)
    return text


@pytest.mark.parametrize("kind", KINDS)
def test_config_matches_the_sample_the_panel_is_tested_with(box, kind):
    """The files golden/sites/*.conf are also read by a Go test (internal/server/site_kinds_test.go): the panel's settings form must recognize exactly the
    shape that addsite.sh writes. After changing the template on purpose: MACPANEL_UPDATE_GOLDEN=1, then run that Go test."""
    box.ok("site", "add", *add_args(box, kind))
    f = Path(__file__).parent / "golden/sites" / f"{kind}.conf"
    if os.environ.get("MACPANEL_UPDATE_GOLDEN"):
        f.parent.mkdir(exist_ok=True)
        f.write_text(neutral(box, kind))
    assert neutral(box, kind) == f.read_text()


# ---------------------------------------------------------------- add


@pytest.mark.parametrize("kind", KINDS)
def test_add_writes_config_certificate_and_reloads(box, kind):
    out = box.ok("site", "add", *add_args(box, kind))
    assert "https://toko.lab" in out
    c = conf(box)
    assert c.count("server_name toko.lab;") == 2 and c.count("snippets/tailnet_only.conf;") == 2, "both server blocks must be limited to the tailnet"
    assert f"ssl_certificate     {box.certs}/toko.lab.pem;" in c
    assert (box.certs / "toko.lab.pem").read_text().strip() == "cert:toko.lab"
    assert oct((box.certs / "toko.lab-key.pem").stat().st_mode & 0o777) == "0o600"
    want = {
        "proxy": "proxy_pass http://127.0.0.1:3000;",
        "statis": "try_files $uri $uri/ =404;",
        "php": "location ~ ^/index\\.php(/|$) {",
        "wordpress": "try_files $uri $uri/ /index.php?$args;",
        "apache": "proxy_pass http://127.0.0.1:8080;",
        "apache-php": "proxy_pass http://127.0.0.1:8080;",
    }[kind]
    assert want in c
    assert ("php-fpm-dev-8.4.sock" in c) == (kind in ("php", "wordpress")), "the FPM socket is in the nginx config only for PHP sites without Apache"
    vhost = box.vhosts / "toko.conf"
    assert vhost.exists() == kind.startswith("apache")
    if kind.startswith("apache"):
        v = vhost.read_text()
        assert "ServerName toko.lab" in v and f'DocumentRoot "{box.www}/toko"' in v and "AllowOverride All" in v
        assert ("php-fpm-dev-8.4.sock" in v) == (kind == "apache-php")
    calls = box.calls()
    t, r = max(i for i, c in enumerate(calls) if c.startswith("nginx -t")), max(i for i, c in enumerate(calls) if c == "nginx -s reload")
    assert t < r, "nginx must be tested before it is reloaded"


@pytest.mark.parametrize("kind", KINDS)
def test_add_twice_is_refused_and_changes_nothing(box, kind):
    args = add_args(box, kind)
    box.ok("site", "add", *args)
    before = box.tree()
    assert "sudah ada" in box.bad("site", "add", *args)
    assert box.tree() == before


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("fail", ["nginx-t-fail", "mkcert-fail", "reload-fail"])
def test_failed_add_leaves_nothing_and_can_be_retried(box, kind, fail):
    args = add_args(box, kind)
    before = box.tree(box.sites, box.certs, box.vhosts)
    box.flag(fail)
    box.bad("site", "add", *args)
    assert box.tree(box.sites, box.certs, box.vhosts) == before, f"sisa setelah gagal ({fail}):\n{box.out}"
    box.flag(fail, False)
    box.ok("site", "add", *args)  # the next attempt must not be blocked by leftovers


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP], ids=["TERM", "INT", "HUP"])
def test_add_stopped_halfway_leaves_nothing(box, sig):
    """A timeout, Ctrl+C, or a closed terminal window: stopped halfway = nothing left behind."""
    args = add_args(box, "apache-php")
    before = box.tree(box.sites, box.certs, box.vhosts)
    box.flag("mkcert-slow")
    p = box.start("site", "add", *args)
    box.wait_call("mkcert-slow")
    assert (box.vhosts / "toko.conf").exists(), "something must already be written when it is stopped"
    os.killpg(p.pid, sig)
    p.communicate(timeout=30)
    assert p.returncode != 0 and box.tree(box.sites, box.certs, box.vhosts) == before
    box.flag("mkcert-slow", False)
    box.ok("site", "add", *args)


def test_add_refuses_a_name_that_is_already_an_extra_domain_of_another_site(box):
    """nginx only warns about a "conflicting server name" and ignores the second block: a new site used to be created "successfully" but never opened."""
    box.ok("site", "add", "utama", "3000")
    f = box.sites / "utama.conf"
    f.write_text(f.read_text().replace("server_name utama.lab;", "server_name utama.lab blog.lab blog-2.lab;"))
    out = box.bad("site", "add", "blog", "3001")
    assert "domain tambahan situs utama" in out and not (box.sites / "blog.conf").exists()
    box.ok("site", "add", "blo", "3001")  # only exactly the same name
    box.ok("site", "disable", "utama")
    assert "domain tambahan situs utama" in box.bad("site", "add", "blog-2", "3002"), "a paused site must keep its name"


@pytest.mark.parametrize("kind", [k for k in KINDS if k != "proxy"])
def test_hidden_files_are_never_served(box, kind):
    """Static and Apache sites used to serve /.env and /.git/config when the site root was the project folder."""
    box.ok("site", "add", *add_args(box, kind))
    assert conf(box).count("location ~ /\\.(?!well-known) { return 404; }") == 1


def test_add_apache_rolls_back_when_httpd_rejects(box):
    before = box.tree(box.sites, box.certs, box.vhosts)
    box.flag("httpd-t-fail")
    out = box.bad("site", "add", *add_args(box, "apache-php"))
    assert "Apache" in out
    assert box.tree(box.sites, box.certs, box.vhosts) == before


def test_add_php_refused_when_fpm_is_not_running(box):
    box.fpm("8.4", up=False)
    out = box.bad("site", "add", *add_args(box, "php"))
    assert "FPM 8.4 belum jalan" in out and not list(box.sites.iterdir()) and not list(box.certs.iterdir())


@pytest.mark.parametrize("args", [["toko", "3000", "--apache"], ["toko", "3000", "--php", "8.4"]])
def test_port_target_refused_for_folder_kinds(box, args):
    assert "butuh direktori" in box.bad("site", "add", *args)
    assert not list(box.sites.iterdir()) and not list(box.certs.iterdir())


def test_missing_folder_is_reported_plainly(box):
    out = box.bad("site", "add", "toko", box.www / "tidak-ada")
    assert "tidak ada" in out and not list(box.sites.iterdir()) and not list(box.certs.iterdir())


def test_folder_with_unsafe_characters_is_refused_before_anything_is_written(box):
    """A path with a space or ';' goes unquoted into the `root ...;` directive: it used to end as an nginx error, or as an extra directive."""
    ok = box.www / "toko-ünï_1.0+x,y@z"
    ok.mkdir()
    box.ok("site", "add", "toko0", ok)  # letters outside ASCII and normal punctuation are still allowed
    box.ok("site", "remove", "toko0")
    box.calls(clear=True)
    for name in ("a b", "a; autoindex on", "a{b", "a}b", 'a"b', "a'b", "a\\b", "a$b", "a#b", "a\nb"):
        d = box.www / name
        d.mkdir()
        out = box.bad("site", "add", "toko", d)
        assert "karakter" in out, out
        assert not list(box.sites.iterdir()) and not list(box.certs.iterdir())
        assert not [c for c in box.calls(clear=True) if c.startswith(("mkcert", "nginx"))], "must be refused before mkcert and nginx"


# ---------------------------------------------------------------- names


BAD_NAMES = ["Toko", "toko_1", "-toko", "toko-", "a" * 41, "../x", "x/y", "toko.lab", "toko\n", " toko", "toko;id", "$(id)"]


@pytest.mark.parametrize("name", BAD_NAMES)
def test_bad_names_are_refused_by_every_action(box, name):
    box.ok("site", "add", "toko", "3000")
    before = box.tree()
    for act in (["add", name, "3001"], ["remove", name], ["enable", name], ["disable", name], ["cert", name]):
        out = box.bad("site", *act)
        assert "nama" in out or (name.startswith("-") and "usage:" in out), (act, out)  # argparse refuses "-x" as an option
    assert box.tree() == before


def test_longest_valid_name_works_everywhere(box):
    n = "a" * 40
    box.ok("site", "add", n, "3000")
    box.ok("site", "disable", n)
    box.ok("site", "enable", n)
    box.ok("site", "cert", n)
    box.ok("site", "remove", n)
    assert not list(box.sites.iterdir()) and not list(box.certs.iterdir())


def test_remove_cannot_escape_the_sites_folder(box):
    """`macpanel site remove ../../x` used to delete <nginx>/sites/../../x.conf: the name was not checked before rm."""
    victim = box.ops / "korban.conf"
    victim.write_text("jangan dihapus")
    box.bad("site", "remove", "../korban")
    assert victim.exists()
    box.run(["/bin/bash", box.ops / "scripts/addsite.sh", "--remove", "../korban"])
    assert victim.exists(), "addsite.sh --remove must check the name too"


# ---------------------------------------------------------------- pause and enable


@pytest.mark.parametrize("kind", KINDS)
def test_pause_and_resume_round_trip(box, kind):
    args = add_args(box, kind)
    box.ok("site", "add", *args)
    text = conf(box)
    assert "dijeda" in box.ok("site", "disable", "toko")
    assert not (box.sites / "toko.conf").exists() and (box.sites / "toko.conf.disabled").read_text() == text
    assert "toko.lab (dijeda)" in box.ok("site", "list")
    assert "sudah nonaktif" in box.bad("site", "disable", "toko")
    assert "dijeda" in box.bad("site", "add", *args), "a new site must not use the name of a paused one"
    assert (box.certs / "toko.lab.pem").exists(), "pausing must not delete the certificate"
    assert "diaktifkan" in box.ok("site", "enable", "toko")
    assert conf(box) == text and not (box.sites / "toko.conf.disabled").exists()
    assert "sudah aktif" in box.bad("site", "enable", "toko")
    assert "toko.lab\n" in box.ok("site", "list")


@pytest.mark.parametrize("act", ["disable", "enable"])
@pytest.mark.parametrize("fail", ["nginx-t-fail", "reload-fail"])
def test_pause_or_resume_is_undone_when_nginx_refuses(box, act, fail):
    box.ok("site", "add", "toko", "3000")
    if act == "enable":
        box.ok("site", "disable", "toko")
    before = box.tree()
    box.flag(fail)
    assert "dikembalikan" in box.bad("site", act, "toko")
    assert box.tree() == before


def test_every_action_works_while_nginx_is_stopped(box):
    """An nginx that is down is no reason to cancel: that is exactly when the site or certificate that keeps it from starting has to be repaired."""
    box.flag("nginx-up", False)
    box.flag("reload-fail")
    assert "nginx belum jalan" in box.ok("site", "add", "toko", "3000")
    box.ok("site", "disable", "toko")
    box.ok("site", "enable", "toko")
    for f in box.certs.iterdir():
        f.unlink()
    box.ok("site", "cert", "toko")
    box.ok("site", "remove", "toko")
    assert "nginx -s reload" not in box.calls()


def test_list_shows_every_site_once(box):
    assert box.ok("site", "list") == ""
    for n in ("toko", "api"):
        box.ok("site", "add", n, "3000")
    box.ok("site", "disable", "api")
    (box.sites / "toko.conf.bak.20260101").write_text("")
    assert box.ok("site", "list").splitlines() == ["api.lab (dijeda)", "toko.lab"]


def test_pause_unknown_or_system_site(box):
    assert "tidak ada" in box.bad("site", "disable", "hantu")
    assert "tidak ada" in box.bad("site", "enable", "hantu")
    box.ok("site", "add", "panel", "9100")
    assert "situs sistem" in box.bad("site", "disable", "panel")
    assert (box.sites / "panel.conf").exists()


# ---------------------------------------------------------------- certificates


@pytest.mark.parametrize("kind", KINDS)
def test_certificate_renewal_keeps_site_and_covers_extra_names(box, kind):
    box.ok("site", "add", *add_args(box, kind))
    text = conf(box)
    box.calls(clear=True)
    assert "diperbarui" in box.ok("site", "cert", "toko", "www.lab", "toko2.lab")
    assert (box.certs / "toko.lab.pem").read_text().strip() == "cert:toko.lab www.lab toko2.lab"
    assert conf(box) == text
    assert [c for c in box.calls() if c.startswith("nginx")][-1] == "nginx -s reload"
    for alias in ("www.test", "WWW.lab", "*.lab", "a b.lab", "x.y.lab"):
        assert "domain tambahan tidak valid" in box.bad("site", "cert", "toko", alias)
    assert "tidak ada" in box.bad("site", "cert", "hantu")


def test_certificate_renewal_keeps_every_name_the_site_serves(box):
    """The new certificate used to contain only the names given in the command: the wildcard (*.toko.lab) and extra domains of a site edited by hand vanished
    from the certificate, so those addresses gave a TLS error after the "Reissue certificate" button was pressed."""
    box.run(["/bin/bash", box.ops / "scripts/addsite.sh", "toko", "3000", "--wildcard"])
    assert (box.certs / "toko.lab.pem").read_text().strip() == "cert:toko.lab *.toko.lab"
    f = box.sites / "toko.conf"
    f.write_text(f.read_text().replace("server_name toko.lab *.toko.lab;", "server_name toko.lab *.toko.lab www.lab toko.example.com;"))
    box.ok("site", "cert", "toko")
    assert (box.certs / "toko.lab.pem").read_text().strip() == "cert:toko.lab *.toko.lab www.lab", "public names must not be in the local certificate"
    box.ok("site", "cert", "toko", "baru.lab", "www.lab")
    assert (box.certs / "toko.lab.pem").read_text().strip() == "cert:toko.lab *.toko.lab www.lab baru.lab"


def test_certificate_renewal_covers_both_suffixes_during_a_suffix_change(box):
    (box.ops / "tld").write_text("test\n")
    (box.ops / "tld-old").write_text("lab\n")
    box.ok("site", "add", "toko", "3000")
    f = box.sites / "toko.conf"
    f.write_text(f.read_text().replace("server_name toko.test;", "server_name toko.test toko.lab;"))
    box.ok("site", "cert", "toko")
    assert (box.certs / "toko.test.pem").read_text().strip() == "cert:toko.test toko.lab"


@pytest.mark.parametrize("fail", ["mkcert-fail", "nginx-t-fail", "reload-fail"])
def test_failed_renewal_keeps_the_old_certificate_and_says_so(box, fail):
    """Before: a failed `nginx -t` left the new certificate behind, and a failed reload was reported as "OK ... nginx reload"."""
    box.ok("site", "add", "toko", "3000")
    before = box.tree()
    box.flag(fail)
    out = box.bad("site", "cert", "toko", "www.lab")
    assert "gagal" in out and "OK:" not in out
    assert box.tree() == before
    box.flag(fail, False)
    box.ok("site", "cert", "toko", "www.lab")


def test_certificate_of_a_paused_site_can_be_renewed(box):
    """A certificate that is lost or expires while the site is paused: nginx refuses `enable`, and `cert` used to answer "site not found"."""
    box.ok("site", "add", "toko", "3000")
    box.ok("site", "disable", "toko")
    for f in box.certs.iterdir():
        f.unlink()
    assert "dikembalikan" in box.bad("site", "enable", "toko")
    box.ok("site", "cert", "toko")
    box.ok("site", "enable", "toko")


# ---------------------------------------------------------------- hapus


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("paused", [False, True], ids=["enabled", "paused"])
def test_remove_leaves_no_config_certificate_or_vhost(box, kind, paused):
    before = box.tree(box.sites, box.certs, box.vhosts)
    box.ok("site", "add", *add_args(box, kind))
    if paused:
        box.ok("site", "disable", "toko")
    box.calls(clear=True)
    assert "dihapus: toko.lab" in box.ok("site", "remove", "toko")
    assert box.tree(box.sites, box.certs, box.vhosts) == before
    assert "nginx -s reload" in box.calls()
    assert (box.www / "toko").exists() == (kind != "proxy"), "the project folder must never be deleted together with its site"
    box.ok("site", "add", *add_args(box, kind))  # the name can be used again


def test_remove_unknown_site_is_an_error_not_a_silent_success(box):
    """`macpanel site remove <typo>` used to print "dihapus" and exit with 0."""
    out = box.bad("site", "remove", "hantu")
    assert "tidak ada" in out and "dihapus" not in out


def test_remove_says_so_when_another_config_blocks_the_reload(box):
    box.ok("site", "add", "toko", "3000")
    (box.sites / "lain.conf").write_text("RUSAK;\n")
    out = box.bad("site", "remove", "toko")
    assert "BELUM dimuat ulang" in out and "lain.conf" in out, "the reason and its file must be named"
    assert not (box.sites / "toko.conf").exists()


def test_remove_cleans_leftovers_of_a_half_removed_site(box):
    box.ok("site", "add", *add_args(box, "apache-php"))
    (box.sites / "toko.conf").unlink()  # config gone, certificate and Apache vhost left behind
    box.ok("site", "remove", "toko")
    assert not list(box.certs.iterdir()) and not list(box.vhosts.iterdir())


def test_remove_stops_the_worker_of_an_app_project(box):
    box.ok("appinstall", "go", "toko")
    agent = box.home / "Library/LaunchAgents/com.lab.worker.toko.plist"
    assert agent.exists()
    box.ok("site", "remove", "toko")
    assert not agent.exists() and any(c.startswith("launchctl bootout") for c in box.calls())


@pytest.mark.parametrize("act", ["remove", "disable"])
def test_remove_or_pause_closes_public_access_first(box, act):
    """The public listener is a COPY of the site's server block: otherwise a removed or paused site stays reachable from the internet until its time limit."""
    box.ok("site", "add", "toko", "3000")
    box.calls(clear=True)
    box.ok("site", act, "toko")
    calls = box.calls()
    assert "macpanel public off toko" in calls
    assert calls.index("macpanel public off toko") < min(i for i, c in enumerate(calls) if c.startswith("nginx")), "public access closes before the site is touched"


# ---------------------------------------------------------------- name prefixes


def test_actions_on_one_site_never_touch_a_site_whose_name_starts_the_same(box):
    for n, port in (("api", "3000"), ("api-2", "3001"), ("api2", "3002"), ("ap", "3003")):
        box.ok("site", "add", n, port)
    box.ok("site", "add", *add_args(box, "apache-php", "api-3"))
    others = {k: v for k, v in box.tree(box.sites, box.certs, box.vhosts).items() if "/api." not in k}
    assert len(others) == 13, sorted(others)  # 4 situs x (conf + pem + key) + vhost Apache api-3

    def rest():
        return {k: v for k, v in box.tree(box.sites, box.certs, box.vhosts).items() if "/api." not in k}

    box.ok("site", "disable", "api")
    assert rest() == others
    assert box.ok("site", "list").split() == ["ap.lab", "api-2.lab", "api-3.lab", "api.lab", "(dijeda)", "api2.lab"]
    box.ok("site", "enable", "api")
    box.ok("site", "cert", "api")
    assert rest() == others
    box.ok("site", "remove", "api")
    assert rest() == others and not [k for k in box.tree(box.sites, box.certs, box.vhosts) if "/api." in k]
    box.ok("site", "remove", "api-3")
    assert (box.sites / "api-2.conf").exists() and not list(box.vhosts.iterdir())
