"""macpanel restore check|show|apply: the plan and its engine, without macOS tools and without real services (also runs on Linux)."""

import json
import os
import plistlib
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import backuploc, dbver, deploy, nginxlinks, restoredb, waf, waflists, worker
from labcli import restoreplan as P
from labcli import restorerun as R
from labcli.setup import SetupError
from test_backup_schedule import running_backup
from test_restorebox import backup, entry, folder, pack, seal

OLD = "/Users/example/MacPanel"
CONF = f"""server {{
    listen 80; listen [::]:80;
    server_name toko.lab;
    root {OLD}/wwwroot/toko/public;
    include {OLD}/server/nginx/snippets/tailnet_only.conf;
    fastcgi_pass unix:/opt/homebrew/var/run/php-fpm-dev-8.4.sock;
}}
"""


@pytest.fixture
def mac(tmp_path, monkeypatch):
    """An empty new Mac: all folders in tmp_path, without a database engine, without nginx."""
    root = (tmp_path / "home/MacPanel").resolve()
    www, sites = root / "wwwroot", root / "server/nginx/sites"
    www.mkdir(parents=True)
    sites.mkdir(parents=True)
    for m in (P, R):
        monkeypatch.setattr(m, "ROOT", root)
        monkeypatch.setattr(m, "APPS_DIR", www)
        monkeypatch.setattr(m, "SITES", sites)
        monkeypatch.setattr(m, "tld", lambda: "lab")
    monkeypatch.setattr(P, "HOME", root.parent)
    monkeypatch.setattr(P, "STATE", tmp_path / "state")
    monkeypatch.setattr(P, "needs", lambda s: [])
    monkeypatch.setattr(P, "engine_up", lambda e: True)
    monkeypatch.setattr(P, "exists", lambda e, n: False)
    for n in ("AGENTS", "LOGS", "SCRIPTS", "DISABLED"):
        monkeypatch.setattr(worker, n, tmp_path / n.lower())
    # address and site checks need nginx: tested in test_restore_e2e.py
    monkeypatch.setattr(R.Restore, "do_domain", lambda self, s: ("ok", []))
    monkeypatch.setattr(R.Restore, "do_check", lambda self, s: ("ok", []))
    monkeypatch.setattr(P, "site_exists", lambda n: False)
    return SimpleNamespace(www=www, root=root, tmp=tmp_path)


def args(d, **kw):
    a = dict(backup=str(d), loc="", key_stdin=False, sites="", dbs="", tasks="", pair=None, replace="", no_build=False, yes=True)
    a.update(kw)
    return SimpleNamespace(**a)


def site_files(name="toko", conf=True):
    out = [folder(f"MacPanel/wwwroot/{name}"), folder(f"MacPanel/wwwroot/{name}/public"), entry(f"MacPanel/wwwroot/{name}/public/index.php", b"<?php")]
    return out + ([entry(f"MacPanel/server/nginx/sites/{name}.conf", CONF.replace("toko", name).encode())] if conf else [])


def state(d):
    return P.load_state(R.box.backup_id(d))


# ---------------------------------------------------------------- never overwrites


def test_an_existing_folder_is_refused_and_untouched(mac, tmp_path):
    d = backup(tmp_path, site_files())
    (mac.www / "toko").mkdir()
    (mac.www / "toko/milik").write_text("asli")
    with pytest.raises(SetupError, match="sudah ada"):
        R.apply_backup(args(d, sites="toko"))
    assert [p.name for p in (mac.www / "toko").iterdir()] == ["milik"]


def test_a_folder_that_appears_during_the_restore_is_not_overwritten(mac, tmp_path, monkeypatch):
    """A race: the folder was free in the plan, but someone else creates it before the extracted files are moved there."""
    d = backup(tmp_path, site_files())
    real = R.box.extract

    def late(*a):
        r = real(*a)
        (mac.www / "toko").mkdir()
        return r

    monkeypatch.setattr(R.box, "extract", late)
    assert R.apply_backup(args(d, sites="toko")) == 1
    assert list((mac.www / "toko").iterdir()) == [] and state(d)["results"]["site:toko"]["status"] == "fail"
    assert not list(mac.www.glob(".pulih-*")), "the temporary folder must be cleaned up"


def test_a_folder_filled_by_someone_else_during_the_move_only_fails_that_site(mac, tmp_path, monkeypatch):
    d = backup(tmp_path, [*site_files("satu"), *site_files("dua")])
    real = os.rename

    def busy(src, dst):
        if Path(dst).name == "satu":
            (Path(dst) / "milik").write_text("asli")
        return real(src, dst)

    monkeypatch.setattr(R.os, "rename", busy)
    assert R.apply_backup(args(d, sites="satu,dua")) == 3
    assert [p.name for p in (mac.www / "satu").iterdir()] == ["milik"] and (mac.www / "dua/public/index.php").exists()


def test_a_folder_replaced_after_the_restore_is_no_longer_ours(mac, tmp_path):
    d = backup(tmp_path, site_files())
    assert R.apply_backup(args(d, sites="toko")) == 0
    st = state(d)
    assert P.ours(st, "toko")
    (mac.www / "toko").rename(mac.www / "lama")
    (mac.www / "toko").mkdir()
    assert not P.ours(st, "toko")


def test_unknown_or_unselectable_items_stop_before_anything_changes(mac, tmp_path):
    d = backup(tmp_path, site_files())
    for bad in (dict(sites="tidakada"), dict(dbs="mariadb:tidakada"), dict(tasks="com.lab.job.tidakada"), dict(sites="toko", pair=["mariadb:x=toko"])):
        with pytest.raises(SetupError):
            R.apply_backup(args(d, **bad))
    assert list(mac.www.iterdir()) == []


# ---------------------------------------------------------------- failures, continuing, disk space


def test_one_failing_site_does_not_stop_the_others_and_a_rerun_continues(mac, tmp_path, monkeypatch):
    d = backup(tmp_path, [*site_files("satu"), *site_files("dua")])
    calls, broken = [], {"satu"}

    def build(self, s):
        calls.append(s["id"])
        if s["id"] in broken:
            raise RuntimeError("meledak")  # unexpected errors too
        return "ok", []

    monkeypatch.setattr(R.Restore, "do_build", build)
    assert R.apply_backup(args(d, sites="satu,dua")) == 3
    res = state(d)["results"]
    assert res["site:satu"]["status"] == "fail" and res["site:satu"]["step"] == "build" and res["site:dua"]["status"] == "ok"
    broken.clear()
    calls.clear()
    ino = (mac.www / "satu").stat().st_ino
    assert R.apply_backup(args(d, sites="satu")) == 0
    assert calls == ["satu"] and (mac.www / "satu").stat().st_ino == ino


def test_an_interrupted_run_is_shown_as_failed_not_running(mac, tmp_path):
    d = backup(tmp_path, site_files())
    R.check_backup(args(d))
    st = state(d)
    st["results"] = {"site:toko": dict(status="run", step="files", steps={}, notes=[], error="", fix="")}
    r = P.overlay(st)["sites"][0]["result"]
    assert r["status"] == "fail" and "terputus" in r["error"] and r["fix"]
    with P.lock():
        assert P.overlay(st)["running"] and P.overlay(st)["sites"][0]["result"]["status"] == "run"
        with pytest.raises(P.Busy):
            R.apply_backup(args(d, sites="toko"))


def test_too_little_disk_space_is_refused_before_writing(mac, tmp_path, monkeypatch):
    d = backup(tmp_path, site_files())
    monkeypatch.setattr(P, "free_space", lambda: 1000)
    with pytest.raises(SetupError, match="ruang disk kurang"):
        R.apply_backup(args(d, sites="toko"))
    assert list(mac.www.iterdir()) == []


def test_a_missing_tool_is_refused_unless_the_build_step_is_off(mac, tmp_path, monkeypatch):
    monkeypatch.setattr(P, "needs", lambda s: [P.need("Composer", False, False, "macpanel composer install", "php")])
    d = backup(tmp_path, [*site_files(), entry("MacPanel/wwwroot/toko/composer.json", b"{}"), entry("MacPanel/wwwroot/toko/composer.lock", b"{}")])
    with pytest.raises(SetupError, match="macpanel composer install"):
        R.apply_backup(args(d, sites="toko"))
    monkeypatch.setattr(deploy, "run_step", lambda *a, **k: pytest.fail("project code must not be run"))
    assert R.apply_backup(args(d, sites="toko", no_build=True)) == 0


def test_a_failed_composer_install_puts_the_saved_vendor_back(mac, tmp_path, monkeypatch):
    files = [
        *site_files(),
        entry("MacPanel/wwwroot/toko/composer.json", b"{}"),
        entry("MacPanel/wwwroot/toko/composer.lock", b"{}"),
        folder("MacPanel/wwwroot/toko/vendor"),
        entry("MacPanel/wwwroot/toko/vendor/autoload.php", b"lama"),
    ]
    d = backup(tmp_path, files)

    def half(step, dir_, v, run=None):
        (dir_ / "vendor").mkdir()
        return False

    monkeypatch.setattr(deploy, "run_step", half)
    assert R.apply_backup(args(d, sites="toko")) == 1
    assert (mac.www / "toko/vendor/autoload.php").read_text() == "lama" and not (mac.www / "toko/.vendor-pulih").exists()


def test_a_command_over_its_time_limit_is_killed_with_its_children(tmp_path):
    f = tmp_path / "anak"
    child = f"import time,pathlib;time.sleep(3);pathlib.Path({str(f)!r}).touch()"
    t0 = time.time()
    rc = R.run_limited([sys.executable, "-c", f"import subprocess,sys;subprocess.run([sys.executable,'-c',{child!r}])"], env=dict(os.environ), limit=1)
    assert rc == 124 and time.time() - t0 < 3
    time.sleep(3)
    assert not f.exists(), "a child process is still running"


# ---------------------------------------------------------------- old backups, without a key


def test_an_old_backup_still_works_and_says_what_is_missing(mac, tmp_path):
    d = backup(tmp_path, [*site_files(), entry("MacPanel/wwwroot/toko/package.json", b"{}")])
    R.check_backup(args(d))
    o = P.overlay(state(d))
    assert o["sites"][0]["folder"] == "toko" and o["old_home"] == "/Users/example", "the old root should be read from the nginx conf"
    text = " ".join(o["missing"])
    assert "versi lama" in text and "Worker dan cron tidak ada" in text and ".env" in text
    assert R.apply_backup(args(d, sites="all")) == 0
    r = state(d)["results"]["site:toko"]
    assert r["status"] == "todo" and any(".env" in n["text"] for n in r["notes"])


def test_a_backup_that_was_never_checked_says_so(mac, tmp_path, capsys):
    d = backup(tmp_path, site_files())
    R.show(args(d))
    assert json.loads(capsys.readouterr().out)["unchecked"] is True


# ---------------------------------------------------------------- database pairs


@pytest.mark.parametrize(
    ("env", "want"),
    [
        ("DB_CONNECTION=mysql\nDB_HOST=127.0.0.1\nDB_PORT=3306\nDB_DATABASE=toko", "mariadb:toko"),
        ("DB_CONNECTION=mysql\nDB_PORT=3307\nDB_DATABASE=toko", "mysql:toko"),
        ('DATABASE_URL="postgresql://u:p%40ss@localhost:5432/toko?schema=public"', "pgsql:toko"),
        ("DB_CONNECTION=mysql\nDB_DATABASE=toko", None),  # exists in two engines: not guessed
        ("DB_CONNECTION=mysql\nDB_HOST=db.lain.com\nDB_PORT=3306\nDB_DATABASE=toko", None),
        ("DB_CONNECTION=sqlite\nDB_DATABASE=toko", None),
        ("APP_NAME=toko", None),
    ],
)
def test_a_database_is_matched_only_when_certain(env, want):
    have = {e: {"toko": {}} for e in ("mariadb", "mysql", "pgsql")}
    assert P.match_db(P.db_of_env(P.dotenv(env)), have) == want


def test_a_similar_name_is_only_a_hint_and_the_users_choice_is_kept(mac, tmp_path, monkeypatch):
    d = backup(tmp_path, site_files(), **{"mariadb-all.sql.gz": b"x"})
    monkeypatch.setattr(restoredb, "databases", lambda f, e: {"toko": dict(size=1, tables=1)})
    R.check_backup(args(d))
    row = state(d)["info"]["databases"][0]
    assert (row["how"], row["sites"], row["hint"]) == ("unknown", [], "toko")
    monkeypatch.setattr(restoredb, "restore_one", lambda *a: pytest.fail("it is not time for this yet"))
    R.apply_backup(args(d, dbs="mariadb:toko", pair=["mariadb:toko=toko"], yes=False))
    assert state(d)["info"]["databases"][0]["how"] == "unknown", "nothing should be recorded without --yes"


def test_the_new_password_is_written_into_env_and_wp_config(tmp_path):
    (tmp_path / ".env").write_text("A=1\nDB_USERNAME=lama\nDB_PASSWORD='x y'\nDB_DATABASE=toko\nB=2\n")
    assert R.point_config(tmp_path, "toko", "baru", "rahasia-uji") == (".env", ["DB_USERNAME", "DB_PASSWORD"])
    assert (tmp_path / ".env").read_text() == "A=1\nDB_USERNAME=baru\nDB_PASSWORD=rahasia-uji\nDB_DATABASE=toko\nB=2\n"
    assert (tmp_path / ".env").stat().st_mode & 0o777 == 0o600
    (tmp_path / ".env").write_text("DATABASE_URL=postgresql://lama:x@127.0.0.1:5432/toko?a=1\n")
    R.point_config(tmp_path, "toko", "baru", "a/b@c")
    ref = P.db_of_env(P.dotenv((tmp_path / ".env").read_text()))
    assert (ref["user"], ref["password"], ref["name"]) == ("baru", "a/b@c", "toko")
    (tmp_path / ".env").unlink()
    (tmp_path / "wp-config.php").write_text("<?php\ndefine('DB_NAME', 'toko');\ndefine( \"DB_USER\", \"lama\" );\ndefine('DB_PASSWORD', 'x');\n")
    assert R.point_config(tmp_path, "toko", "baru", "rahasia-uji") == ("wp-config.php", ["DB_USER", "DB_PASSWORD"])
    assert "define( \"DB_USER\", 'baru' );" in (tmp_path / "wp-config.php").read_text()


def test_env_is_never_written_through_a_link(tmp_path):
    (tmp_path / "luar").write_text("DB_DATABASE=toko\n")
    (tmp_path / "situs").mkdir()
    (tmp_path / "situs/.env").symlink_to(tmp_path / "luar")
    with pytest.raises(SetupError, match="tautan"):
        R.point_config(tmp_path / "situs", "toko", "u", "rahasia-uji")
    assert (tmp_path / "luar").read_text() == "DB_DATABASE=toko\n"


REAL_DOMAIN = R.Restore.do_domain


def test_a_password_protected_site_is_never_registered_without_its_password(mac, monkeypatch):
    (mac.www / "toko/public").mkdir(parents=True)
    calls = []
    monkeypatch.setattr(R, "nginx_test", lambda: subprocess.CompletedProcess([], 0, "", ""))
    monkeypatch.setattr(R, "sh", lambda argv, **k: calls.append(argv) or subprocess.CompletedProcess(argv, 1, "", "berhenti di sini"))
    monkeypatch.setattr(R.Restore, "restore_conf", lambda self, s: "memuat pengaturan yang tidak diizinkan panel")
    r = R.Restore.__new__(R.Restore)
    r.st = {}
    s = dict(name="toko", kind="php", folder="toko", root="public", port=None, php="8.4", wildcard=False, enabled=True, auth=True)
    with pytest.raises(SetupError, match="kata sandi"):
        REAL_DOMAIN(r, s)
    with pytest.raises(SetupError, match="kata sandi"):
        REAL_DOMAIN(r, dict(s, kind="apache"))
    assert calls == []
    with pytest.raises(SetupError, match="berhenti di sini"):
        REAL_DOMAIN(r, dict(s, auth=False))
    assert calls[0][1:] == ["toko", str(mac.www / "toko/public"), "--php", "8.4"]


ASKED = '{"public": {"toko": {"auth": true}}}'


@pytest.mark.parametrize(
    ("guard", "users", "locked"),
    [(ASKED, "tim:x\n", ["tim:x\n"]), (ASKED, None, [""]), ("{}", "tim:x\n", []), ("rusak", "tim:x\n", ["tim:x\n"]), (None, "tim:x\n", ["tim:x\n"]), ("rusak", None, [])],
)
def test_the_password_of_the_public_address_comes_back(monkeypatch, guard, users, locked):
    seen = []
    monkeypatch.setattr(waf, "lock_public", lambda name, text: seen.append(text))
    monkeypatch.setattr(R.Restore, "restore_conf", lambda self, s: "")
    monkeypatch.setattr(R, "nginx_test", lambda: subprocess.CompletedProcess([], 0, "", ""))
    r = R.Restore.__new__(R.Restore)
    r.st, r.held, r.raw = {}, None, {"guard": guard, "auth": {"toko": users} if users else {}}
    status, notes = REAL_DOMAIN(r, dict(name="toko", kind="proxy", folder="toko", root="", port=3000, php=None, wildcard=False, enabled=True, auth=False))
    assert status == "ok" and seen == locked and len(notes) == len(locked)

    def broken(name, text):
        raise waf.Problem("nginx menolak")

    monkeypatch.setattr(waf, "lock_public", broken)
    assert all("sebelum situs ini dibuka ke internet" in n for n in r.lock_public({"name": "toko"})) and len(r.lock_public({"name": "toko"})) == len(locked)


def test_an_isolated_site_comes_back_without_the_box_of_the_old_mac(mac, monkeypatch):
    """Its config leads to a PHP and to a file of nginx that are not in the backup. With those nginx would refuse the config, and the site would lose its own settings."""
    boxed = nginxlinks.put(CONF.replace("/run/php-fpm", "/run/macpanel-site/toko/php-fpm"), "toko", True).replace(str(nginxlinks.DIR), f"{OLD}/server/nginx/links")
    r = R.Restore.__new__(R.Restore)
    r.paths, r.info, s = P.Paths("/Users/example", OLD), {"old_tld": "lab"}, {"name": "toko", "enabled": True}
    assert r.conf_text(s, boxed) == r.conf_text(s, CONF) and "macpanel-site" not in r.conf_text(s, boxed)
    for text, told in ((boxed, 1), (CONF, 0), (None, 0)):
        r.raw = {"confs": {"toko.conf": text}}
        assert len(r.unboxed(s)) == told


# ---------------------------------------------------------------- paths and workers


def test_only_whole_old_paths_are_rewritten(mac):
    h = "/Users/user"
    p = P.Paths(h, f"{h}/MacPanel")
    new = str(mac.root)
    assert p.swap(f"X={h}/MacPanel/wwwroot/a") == f"X={new}/wwwroot/a"
    assert p.swap(f"{h}/.config") == f"{mac.root.parent}/.config"
    for same in (f"{h}dua/x", f"/backup{h}/x", f"https://x.id{h}", f"{h}-lama/x"):
        assert p.swap(same) == same
    assert P.Paths("/", "../x").pairs == [] and P.Paths(f"{h}/../b", None).pairs == []


def task_plist(**kw):
    p = {
        "Label": "com.lab.worker.antre",
        "ProgramArguments": [f"{OLD}/wwwroot/toko/run", "x"],
        "WorkingDirectory": f"{OLD}/wwwroot/toko",
        "EnvironmentVariables": {"PATH": "/bin", "DYLD_INSERT_LIBRARIES": "/x"},
        "LabType": "cmd",
        "KeepAlive": True,
    }
    p.update(kw)
    return p


def with_task(tmp_path, p):
    d = backup(tmp_path, site_files())
    pack(d / "config.tar.gz", [entry("Library/LaunchAgents/com.lab.worker.antre.plist", plistlib.dumps(p))])
    return seal(d)


def test_a_worker_is_saved_off_with_only_known_settings(mac, tmp_path):
    p = task_plist(StandardOutPath="/etc/x", UserName="root", Sockets={"a": {}}, WatchPaths=["/"])
    d = with_task(tmp_path, p)
    assert R.apply_backup(args(d, tasks="com.lab.worker.antre")) == 0
    got = plistlib.loads((worker.DISABLED / "com.lab.worker.antre.plist").read_bytes())
    assert got["ProgramArguments"][0] == f"{mac.www}/toko/run" and got["WorkingDirectory"] == f"{mac.www}/toko"
    assert not {"UserName", "Sockets", "WatchPaths"} & set(got) and "DYLD_INSERT_LIBRARIES" not in got["EnvironmentVariables"]
    assert got["StandardOutPath"].startswith(str(worker.LOGS)) and not worker.AGENTS.exists()


@pytest.mark.parametrize("p", [task_plist(WorkingDirectory="/etc"), task_plist(WorkingDirectory=f"{OLD}/wwwroot/../../x"), task_plist(Label="com.lab.worker.lain"), {"Label": "com.lab.worker.antre"}])
def test_a_worker_outside_the_site_folders_or_damaged_is_refused(mac, tmp_path, p):
    with pytest.raises(SetupError):
        R.apply_backup(args(with_task(tmp_path, p), tasks="com.lab.worker.antre"))
    assert not worker.DISABLED.exists()


def test_an_existing_worker_is_not_replaced(mac, tmp_path):
    worker.AGENTS.mkdir()
    (worker.AGENTS / "com.lab.worker.antre.plist").write_bytes(b"asli")
    with pytest.raises(SetupError, match="sudah ada"):
        R.apply_backup(args(with_task(tmp_path, task_plist()), tasks="com.lab.worker.antre"))
    assert (worker.AGENTS / "com.lab.worker.antre.plist").read_bytes() == b"asli"


def test_a_token_in_a_worker_command_is_not_shown(mac, tmp_path):
    d = with_task(tmp_path, task_plist(ProgramArguments=["/bin/x", "--token=abc123rahasia", "mysql://u:sandi99@h/d"]))
    R.check_backup(args(d))
    text = json.dumps(state(d))
    assert "abc123rahasia" not in text and "sandi99" not in text


# ---------------------------------------------------------------- the list of backups and the output for the panel


def test_a_backup_still_being_written_is_not_called_broken(tmp_path, monkeypatch):
    names = ["20261223-180800", "20261223-180145"]
    rows = [dict(loc="internal", name=n, at=1, size=5, files=["developer.tar.gz"]) for n in names]
    monkeypatch.setattr(backuploc, "volumes", lambda run=None: [])
    monkeypatch.setattr(backuploc, "scan_root", lambda x: rows)
    monkeypatch.setattr(backuploc, "active", lambda: backuploc.INTERNAL)
    monkeypatch.setattr(backuploc, "load_catalog", lambda: {"items": []})
    monkeypatch.setattr(P, "ROOT", tmp_path)
    (tmp_path / "backup/.lock").mkdir(parents=True)
    pid = tmp_path / "backup/.lock/pid"
    with running_backup() as running:
        pid.write_text(str(running))
        assert [(b["making"], b["complete"]) for b in P.listing()["backups"]] == [(True, False), (False, False)]
    for stale in ("999999", str(os.getpid()), "", "0"):  # dead, reused by another process, empty
        pid.write_text(stale)
        assert not any(b["making"] for b in P.listing()["backups"]), stale


def test_a_cut_off_copy_is_shown_as_incomplete(tmp_path, monkeypatch):
    """SHA256SUMS and the site archives have been copied, the database dumps have not: it must not show as ready to restore."""
    d = tmp_path / "staging/20261223-180800"
    d.mkdir(parents=True)
    (d / "developer.tar.gz").write_bytes(b"x")
    monkeypatch.setattr(backuploc, "INTERNAL_ROOT", d.parent)
    monkeypatch.setattr(backuploc, "volumes", lambda run=None: [])
    monkeypatch.setattr(backuploc, "active", lambda: backuploc.INTERNAL)
    monkeypatch.setattr(backuploc, "load_catalog", lambda: {"items": []})
    for sums, want in (("a  developer.tar.gz\nb  mariadb-all.sql.gz\n", False), ("a  developer.tar.gz\n", True)):
        (d / "SHA256SUMS").write_text(sums)
        assert [b["complete"] for b in P.listing()["backups"]] == [want]


def test_the_list_names_the_disk_that_is_not_connected(monkeypatch):
    ssd = "/Volumes/SSD - Ext"
    monkeypatch.setattr(backuploc, "volumes", lambda run=None: [])
    monkeypatch.setattr(backuploc, "scan_root", lambda x: [])
    monkeypatch.setattr(backuploc, "is_mounted", lambda x: x != ssd)
    monkeypatch.setattr(backuploc, "active", lambda: ssd)
    item = dict(loc=ssd, name="20261223-023000", at=1, size=5, files=["SHA256SUMS", "developer.tar.gz", "manifest.json"])
    monkeypatch.setattr(backuploc, "load_catalog", lambda: {"items": [item]})
    got = P.listing()
    assert got["active"] == dict(loc=ssd, disk="SSD - Ext", mounted=False)
    assert [(b["name"], b["available"], b["complete"], b["old"], b["secrets"]) for b in got["backups"]] == [("20261223-023000", False, True, False, False)]
    with pytest.raises(SetupError, match="SSD - Ext tidak terpasang"):
        P.by_location(ssd, "20261223-023000")
    for loc, name in (("/etc", "20261223-023000"), ("internal", "../x"), ("internal", None)):
        with pytest.raises(SetupError, match="tidak valid"):
            P.by_location(loc, name)


def test_output_for_the_panel_survives_its_secret_masking():
    """core.Scrub masks 'password: x' up to the next space, including the closing quote of the JSON."""
    text = json.dumps(R.tame({"a": ["(using password: YES)", "token=abc"], "b": {"c": "aman"}}))
    assert "password:" not in text and "token=" not in text and json.loads(text)["b"]["c"] == "aman"


@pytest.mark.parametrize("enabled", [True, False])
def test_the_error_pages_of_a_backup_from_before_1_6_are_put_first(mac, monkeypatch, enabled):
    """The panel refuses `error_page` behind the access list since 1.6. A site from an older backup lost its own settings, and one with a password was not
    registered at all."""
    nginx, seen, pages = mac.root / "server/nginx", [], []
    monkeypatch.setattr(waf, "NG", nginx)
    monkeypatch.setattr(waf, "refresh", lambda: pages.append(1) or "")
    monkeypatch.setattr(R, "nginx_test", lambda: subprocess.CompletedProcess([], 0, "", ""))
    monkeypatch.setattr(R, "sh", lambda argv, **k: subprocess.CompletedProcess(argv, 0, "", ""))
    monkeypatch.setattr(R.domain, "CERTS", mac.tmp)
    for x in ("", "-key"):
        (mac.tmp / f"toko.lab{x}.pem").write_text("")
    monkeypatch.setattr(R.Restore, "policy_ok", lambda self, s, text: seen.append(text) or "")
    monkeypatch.setattr(R.Restore, "conf_text", lambda self, s, text: text)
    monkeypatch.setattr(R.Restore, "own_conf", lambda self, s, f: None)
    r = R.Restore.__new__(R.Restore)
    include, own = f"\n    include {nginx}/snippets/tailnet_only.conf;", "\n    error_page 404 /404.html;"
    name = "toko.conf" if enabled else "toko.conf.disabled"
    r.raw = {"confs": {name: f"server {{\n    listen 443 ssl;{include}{own}\n}}\n"}, "auth": {}}
    assert r.restore_conf(dict(name="toko", enabled=enabled, auth=False)) == ""
    now = f"server {{{own}\n    listen 443 ssl;{include}\n}}\n"
    assert seen == [now] and (nginx / "sites" / name).read_text() == now and len(pages) == (not enabled)


def test_the_saved_state_is_private_and_every_engine_has_a_label(mac, tmp_path):
    d = backup(tmp_path, site_files())
    R.check_backup(args(d))
    f = P.state_file(R.box.backup_id(d))
    assert f.stat().st_mode & 0o777 == 0o600 and P.STATE.stat().st_mode & 0o777 == 0o700
    assert set(R.box.DUMPS) <= set(dbver.LABEL)


def test_policy_refusal_and_a_broken_checker_are_told_apart(tmp_path, monkeypatch):
    (tmp_path / "panel").mkdir()
    exe = tmp_path / "panel/panel"
    monkeypatch.setattr(R, "OPS", tmp_path)
    monkeypatch.setattr(R, "ROOT", tmp_path)
    r = R.Restore.__new__(R.Restore)
    for body, want in (("exit 0", ""), ("echo 'panel: direktif dilarang' >&2; exit 1", "tidak diizinkan"), ("exit 2", "tidak bisa memeriksanya")):
        exe.write_text(f"#!/bin/sh\ncat >/dev/null\n{body}\n")
        exe.chmod(0o755)
        got = r.policy_ok({"name": "toko"}, CONF)
        assert (want in got) if want else got == ""


def test_help_never_offers_the_key_as_an_argument():
    out = subprocess.run([sys.executable, str(Path(__file__).parents[1] / "macpanel"), "restore", "apply", "--help"], capture_output=True, text=True).stdout
    assert "--key-stdin" in out and "--key " not in out


def test_what_was_chosen_for_the_forms_comes_back(monkeypatch):
    seen = []
    monkeypatch.setattr(waf, "forms_before", lambda text, name: seen.append((text, name)) or True)
    monkeypatch.setattr(R.Restore, "restore_conf", lambda self, s: "")
    monkeypatch.setattr(R, "nginx_test", lambda: subprocess.CompletedProcess([], 0, "", ""))
    r = R.Restore.__new__(R.Restore)
    r.st, r.held, r.raw = {}, None, {"guard": "{}", "auth": {}}
    site = dict(name="toko", kind="proxy", folder="toko", root="", port=3000, php=None, wildcard=False, enabled=True, auth=False)
    status, notes = REAL_DOMAIN(r, site)
    assert status == "ok" and seen == [("{}", "toko")] and notes == ["isi formulir di alamat publiknya diperiksa seperti di backup"]

    def full(text, name):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(waf, "forms_before", full)
    status, notes = REAL_DOMAIN(r, site)
    assert status == "ok" and "Atur lagi di tab Publik" in notes[0], "the site itself is back"


def test_the_lists_of_bad_addresses_are_on_again_with_the_first_site(monkeypatch):
    left = [True, False]
    monkeypatch.setattr(waflists, "before", lambda text: left.pop(0))
    monkeypatch.setattr(R.Restore, "restore_conf", lambda self, s: "")
    monkeypatch.setattr(R, "nginx_test", lambda: subprocess.CompletedProcess([], 0, "", ""))
    r = R.Restore.__new__(R.Restore)
    r.st, r.held, r.raw = {}, None, {"guard": "{}", "auth": {}}
    site = dict(name="toko", kind="proxy", folder="toko", root="", port=3000, php=None, wildcard=False, enabled=True, auth=False)
    assert REAL_DOMAIN(r, site) == ("ok", ["daftar alamat jahat menyala lagi seperti di backup; panel mengunduh isinya sendiri"])
    assert REAL_DOMAIN(r, site) == ("ok", [])

    def full(text):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(waflists, "before", full)
    status, notes = REAL_DOMAIN(r, site)
    assert status == "ok" and "Nyalakan di halaman WAF" in notes[0], "the site itself is back"
