"""PHP matrix per site: a site is moved between PHP 8.2/8.3/8.4/8.5/8.6 and "default" (without FPM), through the real CLI dispatch.

Purpose: the PHP version of a site is recorded in one place only, the FPM socket in its nginx config (php-fpm-dev-X.Y.sock). Many commands read that place
(php status, deploy info/run, laravel detect, php remove, Apache). Every pair (from version -> to version) is run, and all readers must follow the new
version without a crash. The real rewrite of the nginx config is done by addsite.sh / the Go panel (outside the Python CLI); here the config is rewritten in
the same shape. brew, nginx, httpd and launchctl are never run; all folders are in tmp_path.
"""

import json
import types

import pytest
from labcli import apache, clean, cli, deploy, laravel, php, phpenv, services, site, worker
from labcli import phpdefault as pd

VERS = ["8.2", "8.3", "8.4", "8.5", "8.6"]
LATEST = "8.6"  # the `php` formula holds the newest series; the other series are php@X.Y
OPTS = [*VERS, None]  # None = a site without PHP (default: static files, without FPM)
IDS = [v or "default" for v in OPTS]
FPM = "/opt/homebrew/var/run/php-fpm-dev-{}.sock"


def formula(v):
    return "php" if v == LATEST else f"php@{v}"


def site_conf(root, v):
    """The config shape that addsite.sh writes (a Laravel site with --php, or a static one without --php)."""
    if v is None:
        loc = f"root {root};\n    index index.html;\n    location / {{ try_files $uri $uri/ =404; }}"
    else:
        loc = (
            f"root {root}/public;\n    index index.php index.html;\n    location / {{ try_files $uri $uri/ /index.php?$query_string; }}\n"
            f"    location ~ ^/index\\.php(/|$) {{\n        fastcgi_pass unix:{FPM.format(v)};\n        include /opt/homebrew/etc/nginx/fastcgi_params;\n    }}"
        )
    return f"server {{\n    listen 443 ssl;\n    server_name app.lab;\n    {loc}\n}}\n"


class Rec:
    def __init__(self):
        self.calls = []

    def sh(self, cmd, check=False, **kw):
        self.calls.append(list(cmd))
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    def stream(self, cmd, cwd=None, env=None, stdin=None):
        self.calls.append(list(cmd))
        return 0

    def run(self, cmd, **kw):  # fake subprocess.run for httpd -t
        self.calls.append(list(cmd))
        return types.SimpleNamespace(returncode=0, stdout="Syntax OK", stderr="")


@pytest.fixture
def env(monkeypatch, tmp_path):
    rec = Rec()
    root = tmp_path / "MacPanel"
    ops = root / "server"
    sites = ops / "nginx/sites"
    sites.mkdir(parents=True)
    www = root / "wwwroot"
    proj = (www / "app").resolve()
    (proj / "public").mkdir(parents=True)
    (proj / "artisan").write_text("<?php\n")
    (proj / "composer.json").write_text(json.dumps({"require": {"laravel/framework": "^12.0"}}))
    opt = tmp_path / "opt"
    for v in VERS:
        (opt / formula(v) / "bin").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cli, "PHPS", VERS)  # the parser reads the --php choices at build_parser
    monkeypatch.setattr(site, "stream", rec.stream)
    monkeypatch.setattr(site, "OPS", ops)
    monkeypatch.setattr(worker, "AGENTS", tmp_path / "agents")  # `php remove` reads workers and crons: not those of this machine
    monkeypatch.setattr(worker, "DISABLED", tmp_path / "disabled")
    for k, v in dict(SITES=sites, SHIM_DIR=ops / "shims", DEFAULT_FILE=tmp_path / "cfg/php-default", ZSHRC=tmp_path / ".zshrc", HOME=tmp_path, ROOT=root, PHPS=VERS).items():
        monkeypatch.setattr(pd, k, v)
    monkeypatch.setattr(pd, "php_home", lambda v: opt / formula(v))
    monkeypatch.setattr(pd, "brew_linked", lambda: LATEST)
    for k, v in dict(SITES=sites, ROOT=root, APPS_DIR=www, stream=rec.stream, sh=rec.sh, COMPOSER=str(tmp_path / "tidak-ada-composer")).items():
        monkeypatch.setattr(deploy, k, v)
    monkeypatch.setattr(phpenv, "formula", formula)
    monkeypatch.setattr(phpenv, "sh", rec.sh)
    monkeypatch.setattr(services, "sh", rec.sh)  # `brew services list`: whether its FPM was stopped with Stop
    monkeypatch.setattr(phpenv, "sock_ok", lambda v: True)
    monkeypatch.setattr(phpenv.time, "sleep", lambda s: None)
    for k, v in dict(SITES=sites, WWW=www, AGENTS=tmp_path / "agents").items():
        monkeypatch.setattr(laravel, k, v)
    hb = tmp_path / "homebrew"
    for k, v in dict(HTTPD=__file__, BREW_PREFIX=str(hb), APACHE_DIR=ops / "apache", SITES=ops / "apache/sites", CONF=ops / "apache/httpd.conf", subprocess=types.SimpleNamespace(run=rec.run)).items():
        monkeypatch.setattr(apache, k, v)
    for k, v in dict(OPS=ops, PHPS=VERS, formula=formula, sh=rec.sh, stream=rec.stream).items():
        monkeypatch.setattr(php, k, v)
    monkeypatch.setattr(php.time, "sleep", lambda s: None)
    return types.SimpleNamespace(rec=rec, sites=sites, proj=proj, ops=ops, hb=hb, parser=cli.build_parser(), tmp=tmp_path)


def lab(env, *argv):
    a = env.parser.parse_args([str(x) for x in argv])
    return cli.HANDLERS[a.mod](a)


def lab_ok(env, capsys, *argv):
    """Run a command that must succeed; die() here is a test failure (with its message)."""
    try:
        lab(env, *argv)
    except SystemExit as e:
        if e.code:
            pytest.fail(f"lab {' '.join(map(str, argv))}: die({capsys.readouterr().err.strip()}) code={e.code}")
    return capsys.readouterr().out


def lab_die(env, capsys, *argv):
    with pytest.raises(SystemExit) as e:
        lab(env, *argv)
    assert e.value.code
    return capsys.readouterr().err


def check_readers(env, capsys, v):
    """All readers of the site's version must see version v (None = without PHP)."""
    env.rec.calls.clear()
    st = json.loads(lab_ok(env, capsys, "php", "status", "--json"))
    assert [(s["site"], s["version"]) for s in st["sites"]] == [("app", v)], st["sites"]

    info = json.loads(lab_ok(env, capsys, "deploy", "info", "app"))
    assert info["php"] == v and info["dir"] == str(env.proj)
    steps = {s["id"] for s in info["steps"]}
    assert ("fpm_restart" in steps) == bool(v) and ("artisan_migrate" in steps) == bool(v)

    if v:
        out = lab_ok(env, capsys, "deploy", "run", "app", "fpm_restart,artisan_migrate")
        assert "FPM dimulai ulang" in out and "OK: deploy selesai" in out
        assert ["/opt/homebrew/bin/brew", "services", "restart", formula(v)] in env.rec.calls, "the restarted FPM must be the one of the site's version"
        assert [f"/opt/homebrew/opt/{formula(v)}/bin/php", "artisan", "migrate", "--force"] in env.rec.calls, "artisan must use the PHP version of the site"
    else:  # a site without FPM: PHP steps are refused on purpose with a message
        assert "langkah 'fpm_restart' tidak tersedia" in lab_die(env, capsys, "deploy", "run", "app", "fpm_restart")

    det = json.loads(lab_ok(env, capsys, "laravel", "detect"))["projects"]
    assert [(p["site"], p["php"]) for p in det] == ([("app", v)] if v else []), det
    assert clean.used_php_versions(env.ops / "nginx") == ({v} if v else set())


@pytest.mark.parametrize("dst", OPTS, ids=IDS)
@pytest.mark.parametrize("src", OPTS, ids=IDS)
def test_switching_site_php_version_every_pair(env, capsys, src, dst):
    lab_ok(env, capsys, "site", "add", "app", env.proj, *(["--php", src] if src else []))
    assert env.rec.calls[-1] == [str(env.ops / "scripts/addsite.sh"), "app", str(env.proj), *(["--php", src] if src else [])]
    conf = env.sites / "app.conf"
    conf.write_text(site_conf(env.proj, src))
    check_readers(env, capsys, src)

    conf.write_text(site_conf(env.proj, dst))  # moving to another version: the nginx config is rewritten with the new FPM socket
    if dst:
        assert f"fastcgi_pass unix:{phpenv.sock(dst)};" in conf.read_text(), "the socket in the nginx config must match the socket of the FPM pool"
    check_readers(env, capsys, dst)

    if dst:  # a version that a site uses must not be removed
        assert "masih dipakai: app\n" in lab_die(env, capsys, "php", "remove", dst)
    if src and src != dst:  # the old version is free now
        env.rec.calls.clear()
        lab_ok(env, capsys, "php", "remove", src)
        assert ["/opt/homebrew/bin/brew", "uninstall", formula(src)] in env.rec.calls


@pytest.mark.parametrize("v", OPTS, ids=IDS)
@pytest.mark.parametrize("flags", [[], ["--wordpress"], ["--apache"]], ids=["nginx", "wordpress", "apache"])
def test_site_add_passes_php_choice_to_addsite(env, capsys, v, flags):
    lab_ok(env, capsys, "site", "add", "app", env.proj, *(["--php", v] if v else []), *flags)
    assert env.rec.calls[-1] == [str(env.ops / "scripts/addsite.sh"), "app", str(env.proj), *(["--php", v] if v else []), *flags]


@pytest.mark.parametrize("v", OPTS, ids=IDS)
def test_apache_vhost_uses_fpm_socket_of_chosen_version(env, capsys, v):
    """addsite.sh --apache calls `macpanel apache site-add ... --php V`; every known series (8.6 included) must be accepted."""
    lab_ok(env, capsys, "apache", "site-add", "app", "app.lab", env.proj / "public", *(["--php", v] if v else []))
    text = (env.ops / "apache/sites/app.conf").read_text()
    if v:
        assert f'SetHandler "proxy:unix:{env.hb}/var/run/php-fpm-dev-{v}.sock|fcgi://localhost"' in text
    else:
        assert "FilesMatch" not in text
    assert any(c[1:2] == ["-t"] for c in env.rec.calls), "the Apache config must be tested (fake httpd -t)"


@pytest.mark.parametrize("v", VERS)
def test_fpm_pool_listens_on_the_socket_nginx_points_to(tmp_path, v):
    f = tmp_path / "dev.conf"
    assert php.write_pool(f, v) is True
    assert f"listen = {phpenv.sock(v)}\n" in f.read_text() and str(phpenv.sock(v)) == FPM.format(v)
    assert php.write_pool(f, v) is False, "a valid pool should not be rewritten"


@pytest.mark.parametrize("v", VERS)
def test_cli_default_every_version(env, capsys, v):
    lab_ok(env, capsys, "php", "default", v)
    assert pd.DEFAULT_FILE.read_text() == v + "\n"
    assert lab_ok(env, capsys, "php", "default").strip() == v
    assert json.loads(lab_ok(env, capsys, "php", "status", "--json"))["default"] == v


def test_unknown_version_rejected_by_parser_and_php_remove(env, capsys):
    with pytest.raises(SystemExit):
        lab(env, "site", "add", "app", env.proj, "--php", "7.4")
    assert "invalid choice" in capsys.readouterr().err
    assert "versi didukung" in lab_die(env, capsys, "php", "remove", "7.4")
