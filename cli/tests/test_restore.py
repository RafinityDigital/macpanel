"""macpanel restore: manifest, plan, packages, and loading dumps. Fake backup in a temporary folder; no package is installed."""

import gzip
import hashlib
import json
import os
import plistlib
import subprocess
import tarfile
import types
from pathlib import Path

import pytest
from labcli import dbswitch as sw
from labcli import dbver
from labcli import restore as R
from labcli.setup import SetupError

CLI = Path(__file__).resolve().parents[1]
M = {
    "manifest": 1,
    "home": "/Users/example",
    "tld": "lab",
    "brew": {
        "formulae": [
            {"name": "redis", "tap": "homebrew/core", "version": "8.0", "pinned": False},
            {"name": "jq", "tap": "homebrew/core", "version": "1", "pinned": False},
            {"name": "php@8.4", "tap": "homebrew/core", "version": "8.4.1", "pinned": False},
            {"name": "mysql@8.4", "tap": "homebrew/core", "version": "8.4.1", "pinned": True},
            {"name": "alat", "tap": "orang/tap", "version": "1", "pinned": False},
            {"name": "--force", "tap": "homebrew/core", "version": "1", "pinned": False},
            {"name": "a;reboot", "tap": "", "version": "1", "pinned": False},
        ],
        "casks": [{"name": "iterm2", "tap": "homebrew/cask"}, {"name": "-x", "tap": ""}],
    },
    "mise": [
        {"tool": "node", "version": "24.1.0", "default": "lts"},
        {"tool": "node", "version": "22.1.0", "default": None},
        {"tool": "go", "version": "--help", "default": None},
        {"tool": "ubi", "version": "1.0", "default": None},
    ],
    "php": [{"version": "8.4", "extensions": ["redis", "--evil"]}, {"version": "8.4 x", "extensions": []}],
    "databases": {"mysql": "8.4", "oracle": "1"},
    "sites": [{"name": "toko", "enabled": True, "root": "/Users/example/MacPanel/wwwroot/toko/public", "port": None, "php": "8.4"}, {"name": "../x"}],
    "workers": ["com.lab.worker.toko"],
    "config_skipped": ["/opt/homebrew/etc/redis.conf"],
    "docker": {"running": False, "volumes": []},
}


def make(root, name="20260101-023000", manifest=M, **files):
    d = root / name
    d.mkdir(parents=True)
    if manifest is not None:
        (d / "manifest.json").write_text(json.dumps(manifest))
    for n, data in files.items():
        (d / n.replace("__", "-").replace("_gz", ".sql.gz")).write_bytes(data)
    (d / "SHA256SUMS").write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(d.iterdir())))
    return d


@pytest.fixture
def empty(monkeypatch, tmp_path):
    """New Mac: only jq is installed."""
    monkeypatch.setattr(R, "brew_state", lambda: {"formulae": [{"name": "jq"}], "casks": []})
    monkeypatch.setattr(R, "php_state", lambda: [])
    monkeypatch.setattr(R, "mise_state", lambda: [])
    monkeypatch.setattr(R, "sh", lambda *a, **k: types.SimpleNamespace(returncode=0, stdout="jq\n", stderr=""))
    monkeypatch.setattr(R, "SITES", tmp_path / "sites")
    monkeypatch.setattr(R.setup, "answers", lambda e: False)


def test_packages_come_from_the_manifest_but_only_with_safe_names(tmp_path, empty):
    steps = [argv[1:] for _, argv in R.package_steps(R.read_manifest(make(tmp_path)), casks=True)]
    assert steps == [
        ["install", "redis"],
        ["php", "install", "8.4"],
        ["ext", "install", "8.4", "redis"],
        ["runtime", "use", "node", "lts"],
        ["runtime", "install", "node", "22.1.0"],
        ["install", "--cask", "iterm2"],
    ], "odd names, third-party taps, mise tools outside the list, and databases must not be installed automatically"


def test_a_php_series_newer_than_the_built_in_list_is_installed_through_the_php_formula(tmp_path, empty, monkeypatch):
    monkeypatch.setattr(R, "PHPS", ["8.4"])
    m = R.read_manifest(make(tmp_path, manifest={**M, "php": [{"version": "9.1", "extensions": []}]}))
    steps = [argv[1:] for _, argv in R.package_steps(m)]
    assert steps.index(["install", "php"]) < steps.index(["php", "install", "9.1"])


def test_packages_need_yes_and_casks_need_their_flag(tmp_path, empty, monkeypatch, capsys):
    d, ran = make(tmp_path), []
    monkeypatch.setattr(R.setup, "run_steps", lambda s: ran.append([w for w, _ in s]) or [])
    a = types.SimpleNamespace(backup=str(d), casks=False, yes=False)
    assert R.packages(a) == 0 and not ran and "iterm2" not in capsys.readouterr().out
    a.yes = True
    assert R.packages(a) == 0 and "redis" in ran[0] and "iterm2" not in ran[0]


def test_plan_names_what_is_automatic_and_what_is_not(tmp_path, empty, capsys):
    d = make(tmp_path, mysql__all_gz=b"x")
    before = sorted(p.name for p in d.iterdir())
    R.print_plan(R.plan(d))
    out = capsys.readouterr().out
    assert "TIDAK ADA di backup ini" in out, "without the age archive the secrets are missing: this must be said"
    assert "orang/tap/alat" in out and "macpanel setup db mysql" in out and "macpanel restore db mysql" in out
    assert "toko" in out and "../x" not in out and "Folder rumah berbeda" in out
    assert "redis.conf" in out and "Docker mati saat backup" in out and "com.lab.worker.toko" in out
    assert sorted(p.name for p in d.iterdir()) == before


def test_plan_in_english_has_no_indonesian(tmp_path, empty, capsys, monkeypatch):
    monkeypatch.setattr(R.setup, "LANG", "en")
    R.print_plan(R.plan(make(tmp_path, mysql__all_gz=b"x")))
    out = capsys.readouterr().out.lower()
    assert "secrets" in out and not [w for w in (" belum ", " tidak ", " hanya ", " yang ", " sudah ", "situs", "paket") if w in out]


def test_old_backup_without_manifest_still_gets_a_plan(tmp_path, empty, capsys):
    p = R.plan(make(tmp_path, manifest=None, postgres__all_gz=b"x"))
    R.print_plan(p)
    assert not p["manifest"] and p["databases"][0]["engine"] == "pgsql" and "macpanel setup stack" in capsys.readouterr().out


def test_backup_can_be_named_by_any_of_its_folders(tmp_path):
    new = make(tmp_path / "disk/macmini-backup", "20260201-023000")
    make(tmp_path / "disk/macmini-backup", "20260101-023000")
    final = make(tmp_path / "macpanel-final-1/backup/staging")
    for arg, want in ((new, new), (new.parent, new), (tmp_path / "disk", new), (tmp_path / "macpanel-final-1", final)):
        assert R.find_backup(str(arg)) == want
    with pytest.raises(SetupError):
        R.find_backup(str(tmp_path))


@pytest.mark.parametrize("bad", ["bukan json", '{"manifest": 1}', '{"manifest": 99}', "[]"])
def test_damaged_or_newer_manifest_is_an_error_not_a_guess(tmp_path, bad):
    d = make(tmp_path)
    (d / "manifest.json").write_text(bad)
    with pytest.raises(SetupError):
        R.read_manifest(d)


# ---------------------------------------------------------------- database


def db_args(d, yes=True, eng="mysql"):
    return types.SimpleNamespace(engine=eng, backup=str(d), yes=yes)


def test_dump_is_refused_when_the_engine_already_has_databases(tmp_path, monkeypatch):
    d = make(tmp_path, mysql__all_gz=gzip.compress(b"SELECT 1;"))
    monkeypatch.setattr(sw, "user_dbs", lambda i: ["toko"])
    monkeypatch.setattr(R, "load_dump", lambda *a: pytest.fail("must not load"))
    with pytest.raises(SetupError, match="sudah berisi toko"):
        R.restore_db(db_args(d), inst="x")


def test_dump_needs_yes_and_a_matching_checksum(tmp_path, monkeypatch):
    d, loaded = make(tmp_path, mysql__all_gz=gzip.compress(b"SELECT 1;")), []
    monkeypatch.setattr(sw, "user_dbs", lambda i: [])
    monkeypatch.setattr(R, "load_dump", lambda i, p: loaded.append(p))
    assert R.restore_db(db_args(d, yes=False), inst="x") == 0 and not loaded
    assert R.restore_db(db_args(d), inst="x") == 0 and loaded
    (d / "mysql-all.sql.gz").write_bytes(b"diubah")
    with pytest.raises(SetupError, match="checksum"):
        R.restore_db(db_args(d), inst="x")
    assert len(loaded) == 1


@pytest.mark.skipif(os.environ.get("MACPANEL_DB_INTEGRATION") != "1", reason="real database binaries; set MACPANEL_DB_INTEGRATION=1")
@pytest.mark.parametrize("eng", list(dbver.DEFAULTS))
def test_real_dump_round_trip_keeps_the_new_root_password(tmp_path, eng):
    """Real binaries, temporary instances: a dump exactly like backup.sh makes, loaded into an empty engine with a DIFFERENT root password."""
    ver = dbver.active(eng)
    a, b = sw.new_temp(eng, ver), sw.new_temp(eng, ver)
    try:
        for i in (a, b):
            sw.init_start(i)
        if eng == "pgsql":
            sw.pg_cli(a, "CREATE ROLE toko LOGIN PASSWORD 'rahasia-uji-1'; CREATE DATABASE toko OWNER toko;")
            sw.pg_cli(a, "CREATE TABLE t(x int); INSERT INTO t VALUES (1),(2);", db="toko")
            dump = sw.sh([a.bin + "pg_dumpall", "--no-role-passwords", "-h", "127.0.0.1", "-p", str(a.port), "-U", "dev"], sw.pg_env(a)).stdout
        else:
            sw.my_cli(
                a,
                "CREATE DATABASE toko; CREATE USER 'toko'@'127.0.0.1' IDENTIFIED BY 'rahasia-uji-1'; GRANT ALL ON toko.* TO 'toko'@'127.0.0.1'; CREATE TABLE toko.t(x INT); INSERT INTO toko.t VALUES (1),(2);",
            )
            exe, extra = ("mariadb-dump", []) if eng == "mariadb" else ("mysqldump", ["--no-tablespaces"])
            dump = sw.sh([a.bin + exe, "-h127.0.0.1", f"-P{a.port}", "-uroot", "--all-databases", "--single-transaction", "--routines", "--events", *extra], sw.my_env(a)).stdout
        d = make(tmp_path, **{R.DUMPS[eng].replace(".sql.gz", "_gz").replace("-", "__"): gzip.compress(dump.encode())})
        assert R.restore_db(db_args(d, eng=eng), inst=b) == 0
        assert sw.user_dbs(b) == ["toko"] and sw.table_rows(b, "toko") in ({"t": 2}, {"public.t": 2}), "the root password of the new engine must stay valid"
        with pytest.raises(SetupError, match="sudah berisi"):
            R.restore_db(db_args(d, eng=eng), inst=b)
        if eng != "pgsql":
            r = subprocess.run(
                [b.bin + ("mariadb" if eng == "mariadb" else "mysql"), "-h127.0.0.1", f"-P{b.port}", "-utoko", "-N", "-e", "SELECT COUNT(*) FROM toko.t"],
                env={**os.environ, "MYSQL_PWD": "rahasia-uji-1"},
                capture_output=True,
                text=True,
            )
            assert r.stdout.strip() == "2", r.stderr
    finally:
        sw.destroy_temp(a)
        sw.destroy_temp(b)


# ---------------------------------------------------------------- backup contents


@pytest.mark.parametrize(
    ("name", "text", "secret"),
    [
        ("redis.conf", "# requirepass contoh\nport 6379\n", False),
        ("redis.conf", "requirepass abc\n", True),
        ("php.ini", "; password = x\nmysqli.default_pw =\nmemory_limit = 1G\n", False),
        ("php.ini", 'mysqli.default_pw = "abc"\n', True),
        ("dev.conf", "env[API_TOKEN] = abc\n", True),
        ("my.cnf", "[client]\npassword=abc\n", True),
        ("a.conf", "server=https://u:p@example.com\n", True),
    ],
)
def test_files_with_secrets_are_kept_out_of_the_plain_archive(tmp_path, name, text, secret):
    f = tmp_path / name
    f.write_text(text)
    assert R.has_secret(f) is secret


def test_plist_secrets_are_found_in_environment_and_urls(tmp_path):
    f = tmp_path / "com.lab.worker.a.plist"
    for d, want in (
        ({"ProgramArguments": ["/bin/ls"], "EnvironmentVariables": {"PATH": "/bin"}}, False),
        ({"EnvironmentVariables": {"APP_KEY": "x"}}, True),
        ({"ProgramArguments": ["socks5://u:p@h:1"]}, True),
    ):
        f.write_bytes(plistlib.dumps(d))
        assert R.has_secret(f) is want
    f.write_text("rusak")
    assert R.has_secret(f) is True, "unreadable = must not go along in plain text"


def run_backup(tmp_path, db_env=None, manifest_ok=True, engine=True):
    """The real backup.sh with fake `lab`, sqlite3 and docker, in a HOME that has nothing yet."""
    home, bin_ = tmp_path / "home", tmp_path / "bin"
    (home / ".config/macminiops").mkdir(parents=True)
    (home / "MacPanel/wwwroot/toko").mkdir(parents=True)
    (home / "MacPanel/wwwroot/toko/index.php").write_text("<?php")
    (home / "atur.ini").write_text("x=1\n")
    if db_env:
        (home / ".config/macminiops/db.env").write_text(db_env)
    bin_.mkdir()
    src = (CLI / "backup.sh").read_text().replace("export PATH=/opt/homebrew/bin:$PATH", f"export PATH={bin_}:/usr/bin:/bin:/usr/sbin")
    (bin_ / "backup.sh").write_text(src)
    man = "echo '{\"manifest\":1}'" if manifest_ok else "exit 1"
    (bin_ / "macpanel").write_text(
        f'#!/bin/bash\ncase "$*" in "restore manifest") {man};; "restore files plain") echo "{str(home / "atur.ini")[1:]}";; "db active"*) echo "{bin_ if engine else tmp_path / "tidak-ada"}/";; esac\n'
    )
    (bin_ / "docker").write_text("#!/bin/bash\nexit 1\n")
    (bin_ / "pg_dumpall").write_text("#!/bin/bash\necho gagal >&2; exit 1\n")
    scripts = home / "MacPanel/server/scripts"
    scripts.mkdir(parents=True)
    (scripts / "macpanel").symlink_to(bin_ / "macpanel")
    for f in bin_.iterdir():
        f.chmod(0o755)
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "BACKUP_FORCE": "1", "TMPDIR": str(tmp_path)}
    r = subprocess.run(["/bin/bash", str(bin_ / "backup.sh")], env=env, capture_output=True, text=True, timeout=60)
    return r, next(iter((home / "MacPanel/backup/staging").glob("20*")), None)


@pytest.mark.macos
def test_backup_works_on_a_fresh_install_and_carries_manifest_and_config(tmp_path):
    """Used to fail: without db.env or without dotfiles, backup.sh stopped before it saved anything."""
    r, out = run_backup(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    names = {p.name for p in out.iterdir()}
    assert {"manifest.json", "config.tar.gz", "developer.tar.gz", "SHA256SUMS"} <= names and "mysql-all.sql.gz" not in names
    assert "manifest.json" in (out / "SHA256SUMS").read_text() and (out / "config.tar.gz").stat().st_mode & 0o077 == 0
    with tarfile.open(out / "config.tar.gz") as t:
        assert t.getnames()[0].endswith("home/atur.ini")


@pytest.mark.macos
def test_an_installed_database_that_cannot_be_dumped_makes_the_backup_partial(tmp_path):
    """The sites and their configuration are saved; a half-finished dump is left out, and the exit code is not 0. Full coverage in test_backup_script.py."""
    r, out = run_backup(tmp_path, db_env="POSTGRES_PASSWORD=x\n")
    assert r.returncode == 3 and "tidak memuat PostgreSQL" in r.stdout
    assert (out / "developer.tar.gz").is_file() and not (out / "postgres-all.sql.gz").exists()


@pytest.mark.macos
def test_a_failed_manifest_is_announced_and_does_not_lose_the_backup(tmp_path):
    r, out = run_backup(tmp_path, manifest_ok=False)
    assert r.returncode == 0 and "daftar paket TIDAK ada" in r.stdout and not (out / "manifest.json").exists()


@pytest.mark.macos
def test_backup_skips_engines_that_are_only_known_from_restored_credentials(tmp_path):
    r, out = run_backup(tmp_path, db_env="POSTGRES_PASSWORD=x\nMYSQL_ROOT_PASSWORD=x\n", engine=False)
    assert r.returncode == 0 and "PostgreSQL belum dipasang" in r.stdout and "MySQL belum dipasang" in r.stdout and out
