"""What other commands do for an isolated site: opening it to the internet, cloning it, an update of PHP, a release, the backup and the way out."""

import json
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import composer, core, install, isolaterec, launchd, preview, previewbox, public, publiccheck, setup
from labcli import dbcore as DB
from previewkit import FPM, PHP, Kit
from test_public import box, lab  # noqa: F401 - fixture

pytestmark = pytest.mark.macos


def record(**sites):
    for name, s in sites.items():
        isolaterec.update(name, on=True, done=True, **s)


# ---------------------------------------------------------------- opening a site


@pytest.fixture
def isolation(box, monkeypatch):  # noqa: F811
    """`macpanel isolate` that takes notes: what it was asked, and whether the site had a listener at that moment."""
    box.asked, box.code = [], 0

    def run(act, name, *how):
        box.asked.append((act, name, *how, public.conf_path(name).exists()))
        if not box.code and act == "on":
            isolaterec.update(name, on=True, done=True)
        if act == "off":
            isolaterec.update(name, on=False)
        return box.code

    monkeypatch.setattr(public, "isolation", run)
    return box


def test_a_site_is_isolated_before_anybody_can_reach_it(isolation):
    lab("on", ttl="60")
    assert isolation.asked == [("on", "site", "--if-possible", False)] and isolation.started


def test_without_isolation_only_when_that_was_asked(isolation):
    lab("on", ttl="60", no_isolate=True)
    assert isolation.asked == [] and isolation.started


def test_a_site_that_cannot_run_isolated_is_not_opened(isolation, capsys):
    isolation.code = 1
    with pytest.raises(SystemExit):
        lab("on", ttl="60")
    assert "alamat publik tidak dibuka" in capsys.readouterr().err and not isolation.started and not public.conf_path("site").exists()


@pytest.mark.parametrize("before", [False, True])
def test_an_address_that_does_not_open_takes_back_only_the_box_that_it_made(isolation, before):
    if before:
        record(site={})
    isolation.nginx = "gagal sengaja"
    public.reload_nginx = lambda: isolation.nginx
    with pytest.raises(SystemExit):
        lab("on", ttl="60")
    assert [x[0] for x in isolation.asked] == (["on"] if before else ["on", "off"]) and bool(isolaterec.of("site")) is before


def test_closing_the_address_leaves_the_box(isolation):
    lab("on", ttl="60")
    lab("off")
    assert [x[0] for x in isolation.asked] == ["on"] and isolaterec.of("site")


def test_a_damaged_record_opens_nothing(isolation):
    isolaterec.DIR.mkdir(parents=True)
    isolaterec.file().write_text("{")
    with pytest.raises(SystemExit):
        lab("on", ttl="60")
    assert not isolation.started and isolation.asked == []


# ---------------------------------------------------------------- before a site is opened


def test_the_check_tells_about_the_box(monkeypatch):
    why = {"toko": "", "statis": "static", "salinan": "copy", "luar": "foreign"}
    monkeypatch.setattr(publiccheck.isolate, "look", lambda name: (why[name], None, "", None))
    assert [publiccheck.box(n) for n in why] == [("warn", "off"), ("ok", "static"), ("ok", "copy"), ("warn", "foreign")]
    record(toko={})
    assert publiccheck.box("toko") == ("ok", "")
    isolaterec.file().write_text("{")
    assert publiccheck.box("toko") is None, "unknown is not off, and not on"


@pytest.mark.parametrize(
    "env, found",
    [
        ("DB_CONNECTION=mysql\nDB_HOST=127.0.0.1\nDB_PORT=3306\nDB_DATABASE=toko\nDB_USERNAME=root\nDB_PASSWORD=x", ("mariadb", "root")),
        ("DB_CONNECTION=mysql\nDB_HOST=127.0.0.1\nDB_PORT=3307\nDB_DATABASE=toko\nDB_USERNAME=toko", ("mysql", "toko")),
        ("DATABASE_URL=postgres://dev:x%40y@localhost:5432/toko", ("pgsql", "dev")),
        ("DATABASE_URL=root:x@tcp(127.0.0.1:3306)/toko?parseTime=true", ("mariadb", "root")),
        ('DATABASE_URL="host=127.0.0.1 port=5432 user=dev password=x dbname=toko"', ("pgsql", "dev")),
        ("DB_CONNECTION=mysql\nDB_HOST=db.contoh.com\nDB_DATABASE=toko\nDB_USERNAME=root", None),
        ("DB_CONNECTION=sqlite", None),
        ("DB_CONNECTION=mysql\nDB_HOST=127.0.0.1\nDB_PORT=3306\nDB_DATABASE=toko\nDB_USERNAME=\"a' OR '1'='1\"", None),
        ("APP_NAME=x", None),
    ],
)
def test_the_database_user_of_a_project(tmp_path, env, found):
    (tmp_path / ".env").write_text(env + "\n")
    assert publiccheck.account(tmp_path) == found


def test_the_database_user_of_wordpress(tmp_path):
    (tmp_path / "wp-config.php").write_text("<?php\n" + "".join(f"define( '{k}', '{v}' );\n" for k, v in {"DB_NAME": "toko", "DB_USER": "root", "DB_PASSWORD": "x", "DB_HOST": "127.0.0.1"}.items()))
    assert publiccheck.account(tmp_path) == ("mariadb", "root")


@pytest.mark.parametrize(
    "engine, said, code, want", [("mariadb", "2\n", 0, "root"), ("mariadb", "0\n", 0, ""), ("pgsql", "t\n", 0, "dev"), ("pgsql", "f\n", 0, ""), ("pgsql", "", 0, None), ("mariadb", "", 1, None)]
)
def test_an_administrator_of_the_database_is_told(tmp_path, monkeypatch, engine, said, code, want):
    user = "dev" if engine == "pgsql" else "root"
    monkeypatch.setattr(publiccheck, "account", lambda d: (engine, user))
    asked = []
    answer = lambda sql, args=(), **kw: asked.append(sql) or SimpleNamespace(returncode=code, stdout=said, stderr="")
    monkeypatch.setattr(DB, "my_run", answer)
    monkeypatch.setattr(DB, "pg_run", answer)
    assert publiccheck.admin(tmp_path) == want and f"'{user}'" in asked[0]


# ---------------------------------------------------------------- PHP, a release, a backup, the way out


def test_an_update_of_php_starts_only_the_sites_that_use_it(monkeypatch):
    record(toko={"php": "8.4"}, blog={"php": "8.3"}, api={"php": ""})
    isolaterec.update("lama", on=False, php="8.4")
    ran = []
    monkeypatch.setattr(previewbox, "sh", lambda cmd, **kw: ran.append(cmd[1:]))
    previewbox.restart_php("8.4")
    assert ran == [["isolate", "_php", "toko"]]
    isolaterec.file().write_text("{")
    previewbox.restart_php("8.4")
    assert len(ran) == 1, "a damaged record is no reason to stop an update of PHP"


def test_a_release_starts_sites_of_older_rules_again(monkeypatch, tmp_path):
    ran = []
    for name in ("panel_site", "jobs_via_panel", "refresh_panel_jobs"):
        monkeypatch.setattr(setup, name, lambda: None)
    monkeypatch.setattr(setup.backup, "BK_PLIST", tmp_path / "tidak-ada")
    monkeypatch.setattr(setup, "stream", lambda cmd, **kw: ran.append(cmd[1:]))
    setup.upgrade()
    assert ["isolate", "_renew"] not in ran, "nothing is isolated here"
    record(toko={})
    setup.upgrade()
    assert ran.count(["isolate", "_renew"]) == 1


def test_the_backup_has_the_record_and_not_what_the_sites_left_in_their_boxes(capsys):
    record(toko={})
    (isolaterec.state("toko") / "tmp").mkdir(parents=True)
    preview.skip(SimpleNamespace(what="paths"))
    out = capsys.readouterr().out.splitlines()
    assert str(isolaterec.state("toko")) in out and str(isolaterec.DIR) not in out


def test_the_agent_of_a_php_in_a_box_is_not_restored(tmp_path, monkeypatch):
    """It starts a PHP for a site that may not be there. `macpanel isolate _renew` makes it again."""
    from labcli import restore

    monkeypatch.setattr(restore, "LAUNCH", tmp_path)
    monkeypatch.setattr(restore, "HOME", tmp_path)
    for n in (launchd.ISOLATED + "toko", "com.lab.job.bersih"):
        (tmp_path / f"{n}.plist").write_text("x")
    names = {p.name for group in restore.plain_files() if isinstance(group, list) for p in group}
    assert "com.lab.job.bersih.plist" in names and launchd.ISOLATED + "toko.plist" not in names


# ---------------------------------------------------------------- composer in Terminal


@pytest.mark.parametrize(
    "cmd, step", [("install", "composer_install"), ("install-nodev", "composer_install_nodev"), ("update", "composer_update"), ("dump-autoload", "dump_autoload"), ("validate", "validate")]
)
def test_composer_in_terminal_runs_the_step_of_that_name(monkeypatch, cmd, step):
    """`install` and `update` were refused as unknown steps."""
    ran = []
    monkeypatch.setattr(composer, "project", lambda site: (Path("/x"), PHP))
    monkeypatch.setattr(composer, "run_step", lambda s, d, v: ran.append(s) or True)
    with pytest.raises(SystemExit) as e:
        composer.composer(SimpleNamespace(act="run", site="toko", cmd=cmd))
    assert e.value.code == 0 and ran == [step]


# ---------------------------------------------------------------- a clone


@pytest.mark.skipif(not FPM.exists(), reason="needs PHP 8.4")
def test_a_clone_of_an_isolated_site_is_isolated_too():
    kit = Kit(tempfile.mkdtemp(prefix="m"))
    try:
        d = kit.www / "toko/public"
        d.mkdir(parents=True)
        (d / "index.php").write_text("<?php echo getenv('MACPANEL_SITE');")
        kit.ok("site", "add", "toko", d, "--php", PHP)
        kit.ok("siteclone", "toko", "bebas")
        kit.ok("isolate", "on", "toko")
        kit.ok("siteclone", "toko", "kembar")
        kit.ok("isolate", "status", "--json")
        sites = json.loads(kit.out)["sites"]
        assert {n: s["state"] for n, s in sites.items()} == {"toko": "on", "kembar": "on", "bebas": "off"}
        assert re.search(r"fastcgi_pass unix:(\S+);", (kit.sites / "kembar.conf").read_text())[1].endswith(f"/s/kembar/php-fpm-dev-{PHP}.sock")
    finally:
        kit.close()


def test_the_modules_of_this_test_are_there():
    assert install.isolaterec is isolaterec and core.LABBIN
