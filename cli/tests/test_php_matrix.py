"""PHP, extensions, `php.ini`, pool and runtime in the sandbox (sitebox.py): the REAL modules `php`, `ext`, `ini`, `phpdefault` and `runtime`; brew, php,
pecl and php-fpm are fakes. PHP startup warnings are imitated exactly like the real PHP: to stdout, except with display_errors=stderr."""

import fcntl
import json
import plistlib

import pytest
from sitebox import Box

pytestmark = pytest.mark.macos


@pytest.fixture
def box(tmp_path):
    return Box(tmp_path)


def confd(box, v="8.4"):
    return box.brew / f"etc/php/{v}/conf.d"


def fpm_up(box, v="8.4"):
    return (box.brew / f"var/run/php-fpm-dev-{v}.sock").exists()


# ---------------------------------------------------------------- list


def test_a_broken_extension_does_not_hide_php_or_its_extensions(box):
    """One extension that fails to load (common after `brew upgrade`) makes PHP print a warning to stdout. That PHP version used to vanish from the panel, and
    all its extensions showed as not installed, so there was no way to repair it from the panel."""
    box.ok("ext", "install", "8.4", "redis")
    box.flag("php-warning-8.4")
    line = next(ln for ln in box.ok("php", "list").splitlines() if ln.startswith("8.4 "))
    assert "versi=8.4.99" in line and line.endswith("fpm_socket=ada"), line
    r = box.run(["/bin/bash", box.ops / "scripts/macpanel", "ext", "list", "8.4"])
    out = json.loads(box.out[box.out.index("{") : box.out.rindex("}") + 1])
    assert r == 0 and next(e for e in out["managed"] if e["name"] == "redis")["installed"] is True
    assert out["builtin"] == ["Core", "json"], "a warning is not a module name"


# ---------------------------------------------------------------- installing and removing PHP


def test_install_and_remove_php(box):
    assert "8.5  terpasang=tidak" in box.ok("php", "list")
    box.ok("php", "install", "8.5")
    pool = box.brew / "etc/php/8.5/php-fpm.d/dev.conf"
    assert pool.exists() and fpm_up(box, "8.5")
    pool.write_text(pool.read_text().replace("pm.max_children = 8", "pm.max_children = 20"))
    box.ok("php", "install", "8.5")
    assert "pm.max_children = 20" in pool.read_text(), "the user's tuning must not be overwritten"
    box.ok("php", "remove", "8.5")
    assert "8.5  terpasang=tidak" in box.ok("php", "list")


def plist(box, name, v, where="Library/LaunchAgents"):
    d = box.home / where
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_bytes(plistlib.dumps({"Label": name[:-6], "ProgramArguments": ["php"], "EnvironmentVariables": {"PATH": f"{box.brew}/opt/php@{v}/bin:/usr/bin"}}))


def test_php_in_use_is_not_removed(box):
    """Only active nginx sites used to be checked: removing PHP killed Apache sites, paused sites and workers that used it."""
    box.ok("site", "add", "ap", box.project("ap"), "--php", "8.3", "--apache")
    box.ok("site", "add", "jeda", box.project("jeda"), "--php", "8.3")
    box.ok("site", "disable", "jeda")
    plist(box, "com.lab.worker.antrean.plist", "8.3")
    plist(box, "com.lab.job.malam.plist", "8.3", ".config/macminiops/disabled-tasks")
    plist(box, "com.lab.worker.lain.plist", "8.4")
    out = box.bad("php", "remove", "8.3")
    for x in ("ap", "jeda (dijeda)", "worker antrean", "cron malam"):
        assert x in out, (x, out)
    assert "lain" not in out and fpm_up(box, "8.3") and (box.brew / "opt/php@8.3").exists()
    box.ok("site", "remove", "ap")
    box.ok("site", "remove", "jeda")
    for p in (*box.home.glob("Library/LaunchAgents/*antrean*"), *box.home.glob(".config/macminiops/disabled-tasks/*")):
        p.unlink()
    box.ok("php", "remove", "8.3")


def test_refused_uninstall_does_not_leave_php_stopped(box):
    """brew refuses to remove a formula that is still needed (composer needs php). FPM used to be stopped before that."""
    box.flag("brew-uninstall-fail")
    out = box.bad("php", "remove", "8.3")
    assert "required by composer" in out and fpm_up(box, "8.3")


def test_removing_the_default_cli_version_moves_the_default(box):
    box.ok("php", "default", "8.3")
    out = box.ok("php", "remove", "8.3")
    assert json.loads(box.ok("php", "status", "--json"))["default"] == "8.4" and "8.4" in out


# ---------------------------------------------------------------- extensions


@pytest.mark.parametrize("act", ["install", "enable"])
def test_extension_that_stops_fpm_is_switched_off_again(box, act):
    """An extension can load in the CLI but keep FPM from starting. It used to be left enabled: all sites on that PHP version went down (502)."""
    if act == "enable":
        box.ok("ext", "install", "8.4", "redis")
        box.ok("ext", "disable", "8.4", "redis")
    box.flag("fpm-crash-with-redis")
    out = box.bad("ext", act, "8.4", "redis")
    assert "dibatalkan" in out and not (confd(box) / "ext-lab-redis.ini").exists() and fpm_up(box)
    box.flag("fpm-crash-with-redis", False)
    box.ok("ext", act, "8.4", "redis")


def test_extension_that_does_not_load_is_switched_off_again(box):
    box.flag("ext-broken")
    assert "dibatalkan" in box.bad("ext", "install", "8.4", "redis")
    assert not (confd(box) / "ext-lab-redis.ini").exists() and fpm_up(box)


def test_extension_cycle(box):
    ini = confd(box) / "ext-lab-xdebug.ini"
    box.ok("ext", "install", "8.4", "xdebug")
    assert "zend_extension=xdebug.so" in ini.read_text() and "xdebug.so" not in (box.brew / "etc/php/8.4/php.ini").read_text(), "line from pecl must be moved"
    box.ok("ext", "disable", "8.4", "xdebug")
    assert not ini.exists()
    box.bad("ext", "disable", "8.4", "xdebug")
    box.ok("ext", "enable", "8.4", "xdebug")
    box.ok("ext", "remove", "8.4", "xdebug")
    assert not ini.exists() and not (box.brew / "lib/php/8.4/xdebug.so").exists()
    assert "belum terpasang" in box.bad("ext", "enable", "8.4", "xdebug")
    assert not list((box.brew / "etc/php/8.3").rglob("ext-lab-*")), "other PHP versions must not be touched"


# ---------------------------------------------------------------- `php.ini` and pool


def test_ini_change_is_undone_when_fpm_refuses(box):
    box.ok("php", "install", "8.4")
    pool = box.brew / "etc/php/8.4/php-fpm.d/dev.conf"
    old = pool.read_text()
    box.flag("fpm-t-fail")
    assert "dikembalikan" in box.bad("ini", "set", "8.4", "memory_limit=1G")
    assert pool.read_text() == old
    box.flag("fpm-t-fail", False)
    box.ok("ini", "set", "8.4", "memory_limit=1G", "pm.max_children=12")
    assert "php_admin_value[memory_limit] = 1G\n" in pool.read_text() and "pm.max_children = 12\n" in pool.read_text()
    for bad in ("memory_limit=1G\n", "memory_limit=1G; x", "max_execution_time=5\n", "pm.max_children=0", "auto_prepend_file=/tmp/x"):
        box.bad("ini", "set", "8.4", bad)


def test_a_change_to_php_reaches_the_test_copies(box):
    """The PHP of a test copy is a process of its own (macpanel preview), so restarting the shared one does nothing for it."""
    box.ok("php", "install", "8.4")
    copy = {"parent": "toko", "branch": "b", "kind": "php", "php": "8.4"}
    (box.ops / "preview").mkdir()
    (box.ops / "preview/preview.json").write_text(json.dumps({"version": 1, "limits": {}, "sites": {}, "copies": {"toko-b": copy, "toko-c": {**copy, "php": "8.3"}}}))
    agents = box.home / "Library/LaunchAgents"
    agents.mkdir(parents=True, exist_ok=True)
    for n in ("toko-b", "toko-c"):
        (agents / f"com.lab.preview.{n}.plist").write_text("")
    for args in (("php", "install", "8.4"), ("ini", "set", "8.4", "memory_limit=1G"), ("ext", "install", "8.4", "redis")):
        box.calls(clear=True)
        box.ok(*args)
        assert [c.rsplit("/", 1)[-1] for c in box.calls() if c.startswith("launchctl kickstart")] == ["com.lab.preview.toko-b"], args


# ---------------------------------------------------------------- Stop stays off, and one package lock


def test_settings_extensions_and_deploy_do_not_start_a_stopped_fpm(box):
    """`brew services restart` starts what is off, so just saving settings used to be enough to undo Stop."""
    box.ok("site", "add", "toko", box.project("toko"), "--php", "8.4")
    box.ok("php", "install", "8.4")
    box.fpm("8.4", up=False)
    box.flag("brew-services", text='[{"name": "php@8.4", "status": "none"}]')
    assert "OK: memory_limit=1G disimpan. FPM 8.4 sedang dimatikan, jadi baru berlaku saat dinyalakan" in box.ok("ini", "set", "8.4", "memory_limit=1G")
    assert "php_admin_value[memory_limit] = 1G\n" in (box.brew / "etc/php/8.4/php-fpm.d/dev.conf").read_text()
    for act in ("install", "disable", "enable", "remove"):
        assert "FPM-nya sedang dimatikan dan tetap mati" in box.ok("ext", act, "8.4", "redis")
    box.flag("ext-broken")
    assert "dibatalkan" in box.bad("ext", "install", "8.4", "redis") and not (confd(box) / "ext-lab-redis.ini").exists()
    assert "tidak dimulai ulang" in box.ok("deploy", "run", "toko", "fpm_restart")
    assert not fpm_up(box)
    box.ok("php", "install", "8.4")
    assert fpm_up(box), "installing PHP does start it"


@pytest.mark.parametrize(
    "cmd",
    [
        "php install 8.5",
        "php remove 8.3",
        "php rotate",
        "ext install 8.4 redis",
        "ext enable 8.4 redis",
        "ext disable 8.4 redis",
        "ext remove 8.4 redis",
        "composer install",
        "composer update",
        "setup db mariadb",
    ],
)
def test_php_commands_share_the_package_lock(box, cmd):
    """Two `brew` runs at once wait for each other's lock and then fail halfway, and a package update restarts the same FPM."""
    if cmd == "composer install":
        (box.brew / "bin/composer").unlink()
    lock = box.home / ".config/macminiops/update.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    box.calls(clear=True)
    with open(lock, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write('{"pid": 1, "what": "update brew:php"}')
        f.flush()
        out = box.bad(*cmd.split())
        assert "pekerjaan paket lain sedang berjalan (update brew:php); coba lagi setelah selesai" in out
        assert not [c for c in box.calls() if c.startswith(("brew install", "brew upgrade", "brew uninstall", "brew services", "pecl"))]
        box.ok("ext", "list", "8.4")
        box.ok("php", "list")


# ---------------------------------------------------------------- runtime


def test_runtime_used_by_a_project_is_not_removed(box):
    """`php remove` checks who uses it; `runtime remove` did not: Python and Next.js apps died at their next restart."""
    box.ok("appinstall", "python", "api")
    out = box.bad("runtime", "remove", "python", "24.1.0")
    assert "api" in out and not any(c.startswith("mise uninstall") for c in box.calls())
    box.ok("runtime", "remove", "node", "24.1.0")
    box.ok("runtime", "remove", "python", "23.0.0")
