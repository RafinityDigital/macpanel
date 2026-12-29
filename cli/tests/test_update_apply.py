import sqlite3
import time
from types import SimpleNamespace

import pytest
from labcli import update


def args(target, dry=False, pinned=False, major=False, no_backup=False):
    return SimpleNamespace(target=target, dry_run=dry, allow_pinned=pinned, allow_major=major, no_backup=no_backup)


@pytest.fixture
def env(tmp_path, monkeypatch):
    ops, root = tmp_path / "server", tmp_path
    app = ops / "apps/9router"
    app.mkdir(parents=True)
    (app / "package.json").write_text('{"dependencies":{"9router":"^0.5.119"}}')
    (app / "package-lock.json").write_text('{"v":1}')
    data = tmp_path / "home/.9router"
    (data / "db").mkdir(parents=True)
    (data / "runtime").mkdir()
    (data / "runtime/big.bin").write_text("dibangun ulang")
    (data / "jwt-secret").write_text("lama")
    con = sqlite3.connect(data / "db/data.sqlite")
    con.execute("pragma journal_mode=wal")
    con.execute("create table t(v)")
    con.execute("insert into t values ('lama')")
    con.commit()
    con.close()
    monkeypatch.setattr(update, "OPS", ops)
    monkeypatch.setattr(update, "ROOT", root)
    monkeypatch.setattr(update, "HOME", tmp_path / "home")
    monkeypatch.setattr(update, "NPM_DATA", {"9router": data})
    calls = []
    state = {"alive": True, "install_rc": 0, "outdated": {"9router": {"current": "0.5.119", "latest": "0.5.123"}}}

    def stream(cmd, **kw):
        calls.append(list(map(str, cmd)))
        if "install" in cmd and "--prefix" in cmd:
            (app / "package.json").write_text('{"dependencies":{"9router":"^NEW"}}')
            return state["install_rc"]
        return 0

    def sh(cmd, **kw):
        calls.append(list(map(str, cmd)))
        if "kickstart" in cmd and state.get("migrate"):
            # The new version migrates the data at start (and leaves its own WAL behind).
            c = sqlite3.connect(data / "db/data.sqlite")
            c.execute("update t set v='migrasi-baru'")
            c.commit()
            c.close()
            (data / "jwt-secret").write_text("baru")
        if cmd[:2] == ["/bin/launchctl", "print"]:
            return SimpleNamespace(stdout="", stderr="Could not find service", returncode=113)  # already booted out
        return SimpleNamespace(stdout="", stderr="", returncode=0)

    monkeypatch.setattr(update, "stream", stream)
    monkeypatch.setattr(update, "sh", sh)
    monkeypatch.setattr(update.uc, "read_npm_outdated", lambda npm, folder: state["outdated"])
    monkeypatch.setattr(update, "_alive", lambda port, wait=45: state["alive"])
    monkeypatch.setattr(update.svcmod, "launchd_loaded", lambda label: True)  # the service is running (for a stopped one: test_update_reads.py)
    monkeypatch.setattr(update.svcmod, "launchd_disabled", lambda label: False)
    monkeypatch.setattr(update, "backup_state", lambda: dict(ok=True, loc="", last=int(time.time()) + 5))
    return SimpleNamespace(app=app, calls=calls, state=state, root=root, data=data)


def dbval(env):
    c = sqlite3.connect(env.data / "db/data.sqlite")
    try:
        return c.execute("select v from t").fetchone()[0]
    finally:
        c.close()


def installs(env):
    return [c for c in env.calls if "--prefix" in c]


def kicks(env):
    return [c for c in env.calls if "kickstart" in c]


def test_panel_target_goes_to_the_self_update(env, monkeypatch):
    started = []
    monkeypatch.setattr(update.selfupdate, "start", lambda: started.append(1))
    update.apply(args("panel"))
    assert started == [1] and env.calls == []


@pytest.mark.parametrize("name", ["lain", "../x", "x;id", "9router2", ""])
def test_npm_unknown_or_unsafe_names_refused(env, name):
    with pytest.raises(SystemExit):
        update.apply(args(f"npm:{name}"))
    assert env.calls == []


def test_npm_major_refused(env):
    env.state["outdated"] = {"9router": {"current": "0.5.119", "latest": "0.6.0"}}
    with pytest.raises(SystemExit):
        update.apply(args("npm:9router"))
    assert installs(env) == []


def test_npm_major_with_allow_backs_up_data_and_upgrades(env):
    env.state["outdated"] = {"9router": {"current": "0.5.119", "latest": "0.6.0"}}
    update.apply(args("npm:9router", major=True))
    bk = next((env.root / "backup").glob("update-npm-9router-*")) / "data"
    c = sqlite3.connect(bk / "db/data.sqlite")
    assert c.execute("select v from t").fetchone()[0] == "lama", "the SQLite copy from the backup API must hold the data, also what is still in the WAL"
    c.close()
    assert (bk / "jwt-secret").read_text() == "lama" and not (bk / "runtime").exists(), "the runtime is rebuilt and need not be copied"
    assert oct(bk.stat().st_mode & 0o777) == "0o700"
    assert "9router@0.6.0" in installs(env)[0] and len(kicks(env)) == 1


def test_npm_major_unhealthy_restores_migrated_data_with_service_stopped(env):
    env.state.update(outdated={"9router": {"current": "0.5.119", "latest": "0.6.0"}}, alive=False, migrate=True)
    with pytest.raises(SystemExit):
        update.apply(args("npm:9router", major=True))
    assert dbval(env) == "lama" and (env.data / "jwt-secret").read_text() == "lama", "data migrated by the new version must be restored to the old state"
    assert "9router@0.5.119" in installs(env)[1] and "^0.5.119" in (env.app / "package.json").read_text()
    seq = [c[1] for c in env.calls if c and c[0] == "/bin/launchctl" and c[1] != "print"]
    assert seq == ["kickstart", "bootout", "bootstrap"], "the service must be stopped before the data is restored, then started again"


def test_npm_already_current_is_success(env, capsys):
    env.state["outdated"] = {}
    update.apply(args("npm:9router"))
    assert installs(env) == [] and "OK: 9router sudah versi terbaru" in capsys.readouterr().out


def test_npm_dry_run_changes_nothing(env):
    update.apply(args("npm:9router", dry=True))
    assert env.calls == [] and not (env.root / "backup").exists()


def test_npm_success_backs_up_installs_without_scripts_and_restarts(env):
    update.apply(args("npm:9router"))
    bk = next((env.root / "backup").glob("update-npm-9router-*"))
    assert (bk / "package.json").read_text().count("^0.5.119") == 1 and (bk / "package-lock.json").exists()
    inst = installs(env)
    assert len(inst) == 1 and "9router@0.5.123" in inst[0] and "--ignore-scripts" in inst[0]
    assert len(kicks(env)) == 1 and "com.macminiops.9router" in kicks(env)[0][-1]


def test_npm_unhealthy_rolls_back_files_and_version(env):
    env.state["alive"] = False
    with pytest.raises(SystemExit):
        update.apply(args("npm:9router"))
    inst = installs(env)
    assert len(inst) == 2 and "9router@0.5.123" in inst[0] and "9router@0.5.119" in inst[1]
    assert "^0.5.119" in (env.app / "package.json").read_text()
    assert [c[1] for c in env.calls if c and c[0] == "/bin/launchctl" and c[1] != "print"] == ["kickstart", "bootout", "bootstrap"]


def test_npm_install_failure_restores_and_never_restarts(env):
    env.state["install_rc"] = 1
    with pytest.raises(SystemExit):
        update.apply(args("npm:9router"))
    assert "^0.5.119" in (env.app / "package.json").read_text()
    assert kicks(env) == []


def brew_rows(*rows):
    base = dict(source="homebrew", pinned=False)
    return [dict(base, kind=k, name=n, **{"from": f, "to": t}, major=m, upgradable=False, target=n, note="", **({"skip": "major"} if m and k == "lib" else {})) for k, n, f, t, m in rows], set()


class FakeBrew:
    """Fake Homebrew state for the brew_upgrade executor: installed versions, started services, pins, linkage, listeners."""

    def __init__(self, versions, started=(), pins=(), outdated_to=None, used_by_all=None):
        self.versions = dict(versions)
        self.started = set(started)
        self.pins = set(pins)
        self.to = dict(outdated_to or {})  # name -> the new version that is available
        self.used_by_all = used_by_all or {}
        self.broken = set()  # broken after the upgrade (filled in by the test)
        self.fix_on_repair = True
        self.binds = {}  # name -> set of addresses (before)
        self.binds_after = {}  # name -> set of addresses after the first restart
        self.restarts = []
        self.upgrade_rc = 0
        self.pin_ops = []
        self.ignore = set()  # targets that do not get upgraded
        self.cleanups = []
        self.env_seen = []
        self.also = {}
        self.needs = {}  # formula -> its dependencies: brew upgrades the outdated ones together with that formula
        self.surprise = []  # names the dry run mentions unexpectedly
        self.raise_on_upgrade = False

    def bump(self, n):
        for d in self.needs.get(n, ()):
            if d in self.to and d not in self.pins:
                self.versions[d] = self.to.pop(d)
        self.versions[n] = self.to.pop(n)

    def dry_run(self, names):
        """Like the real brew: outdated dependencies of what was REQUESTED are mentioned, dependencies of a dependent are not."""
        old = [n for n in names if n in self.to]
        deps = sorted({d for n in old for d in self.needs.get(n, ()) if d in self.to} - set(old))
        out = [f"Warning: {n} {self.versions.get(n, '1')} already installed" for n in names if n not in self.to]
        if deps:
            out += [f"==> Would upgrade {len(deps)} dependencies:", *(f"{d} {self.versions[d]} -> {self.to[d]}" for d in deps)]
        if old:
            out += [f"==> Would upgrade {len(old)} requested outdated packages", *(f"{n} {self.versions[n]} -> {self.to[n]} (1MB)" for n in old)]
        if self.surprise:
            out += [f"==> Would upgrade {len(self.surprise)} dependents", *(f"{n} 1 -> 2" for n in self.surprise)]
        return "\n".join(out)

    def upgrade(self, names, env=None):
        self.env_seen.append(dict(env or {}))
        for n in names:
            if n in self.pins:
                continue  # brew does not upgrade a pinned formula
            if n in self.to and n not in self.ignore:
                self.bump(n)
                if (env or {}).get("HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK") != "1":
                    for d in self.also.get(n, ()):  # dependents that brew upgrades of its own accord, together with their dependencies
                        if d in self.to and d not in self.pins:
                            self.bump(d)
        if self.raise_on_upgrade:
            raise KeyboardInterrupt
        return self.upgrade_rc


@pytest.fixture
def fake(env, monkeypatch):
    fb = FakeBrew({})
    fb.raw = []  # argv as it is; elsewhere --formula (names the kind, checked in test_tap_packages.py) is stripped so that names are easy to compare
    base_sh, base_stream = update.sh, update.stream

    def plain(cmd):
        fb.raw.append(list(map(str, cmd)))
        return [x for x in fb.raw[-1] if x != "--formula"]

    def sh(cmd, **kw):
        c = plain(cmd)
        if c[1:2] == ["unpin"]:
            fb.pin_ops.append(("unpin", c[2]))
            fb.pins.discard(c[2])
        elif c[1:2] == ["pin"]:
            fb.pin_ops.append(("pin", c[2]))
            fb.pins.add(c[2])
        elif c[1:3] == ["list", "--pinned"]:
            return SimpleNamespace(stdout="\n".join(sorted(fb.pins)), stderr="", returncode=0)
        elif c[1:3] == ["upgrade", "--dry-run"]:
            return SimpleNamespace(stdout=fb.dry_run(c[3:]), stderr="", returncode=0)
        elif c[1:2] == ["cleanup"]:
            fb.cleanups.append(c[2:])
        elif c[1:3] == ["services", "stop"]:
            fb.started.discard(c[3])
            fb.restarts.append(("stop", c[3]))
        return base_sh(cmd, **kw)

    def stream(cmd, **kw):
        c = plain(cmd)
        env.calls.append(c)
        if c[1:2] == ["upgrade"] and "--dry-run" not in c:
            return fb.upgrade(c[2:], kw.get("env"))
        if c[1:2] == ["reinstall"] or c[1:2] == ["upgrade"]:
            if fb.fix_on_repair:
                fb.broken.discard(c[2])
            return 0
        return base_stream(cmd, **kw)

    def restart(name):
        fb.restarts.append(("restart", name))
        if fb.binds_after.get(name) is not None and fb.restarts.count(("restart", name)) == 1:
            fb.binds[name + ":now"] = fb.binds_after[name]
        else:
            fb.binds[name + ":now"] = fb.binds.get(name, set())
        return SimpleNamespace(stdout="", stderr="", returncode=0)

    monkeypatch.setattr(update, "sh", sh)
    monkeypatch.setattr(update, "stream", stream)
    monkeypatch.setattr(update, "brew_versions", lambda: dict(fb.versions))
    monkeypatch.setattr(update, "started_services", lambda: set(fb.started))
    monkeypatch.setattr(update, "outdated_names", lambda: set(fb.to) | {n for n in fb.ignore})
    monkeypatch.setattr(update, "listeners", lambda n: set(fb.binds.get(n + ":now", fb.binds.get(n, set()))))
    monkeypatch.setattr(update, "linkage_broken", lambda names: set(fb.broken) & set(names))
    fb.graph = {}
    monkeypatch.setattr(update, "brew_graph", lambda: {"used_by_all": fb.used_by_all, "deps_all": fb.needs, **fb.graph})
    monkeypatch.setattr(update, "collect_brew", lambda: ([], set()))
    monkeypatch.setattr(update.svcmod, "restart_brew", restart)
    monkeypatch.setattr(update.time, "sleep", lambda s: None)
    fb.calls = env.calls
    return fb


@pytest.fixture
def libs(env, fake, monkeypatch):
    items = brew_rows(("lib", "nss", "3.1", "3.2", False), ("lib", "libpq", "18", "19", True), ("tool", "gh", "2.1", "2.2", False), ("lib", "zstd", "1.5", "1.6", False))
    monkeypatch.setattr(update, "collect_brew", lambda: items)
    fake.versions.update(nss="3.1", zstd="1.5", libpq="18", gh="2.1")
    fake.to.update(nss="3.2", zstd="1.6", libpq="19", gh="2.2")
    return env


def test_lib_all_upgrades_only_safe_libs_after_backup(libs):
    update.apply(args("lib:all"))
    cmds = libs.calls
    assert any("backup.sh" in " ".join(c) for c in cmds)
    up = next(c for c in cmds if c[1:2] == ["upgrade"])
    assert up[2:] == ["nss", "zstd"]
    assert cmds.index(next(c for c in cmds if "backup.sh" in " ".join(c))) < cmds.index(up)


def test_lib_all_dry_run_touches_nothing(libs):
    update.apply(args("lib:all", dry=True))
    assert libs.calls == []


def test_lib_all_with_nothing_safe_refuses(env, monkeypatch):
    monkeypatch.setattr(update, "collect_brew", lambda: brew_rows(("lib", "libpq", "18", "19", True)))
    with pytest.raises(SystemExit):
        update.apply(args("lib:all"))
    assert env.calls == []


def test_single_lib_and_major_formula_refused(libs):
    for t in ("nss", "libpq"):
        with pytest.raises(SystemExit):
            update.apply(args(t))
    assert not any(c[1:2] == ["upgrade"] for c in libs.calls)


def test_major_skipped_lib_upgrades_alone_with_allow_major(libs):
    """A library that was skipped ONLY because it is a major update may be updated on its own after a confirmation (--allow-major)."""
    update.apply(args("libpq", major=True))
    cmds = libs.calls
    up = next(c for c in cmds if c[1:2] == ["upgrade"])
    assert up[2:] == ["libpq"]
    assert cmds.index(next(c for c in cmds if "backup.sh" in " ".join(c))) < cmds.index(up)


def test_lib_not_skipped_for_major_still_refused_with_allow_major(libs):
    with pytest.raises(SystemExit):
        update.apply(args("nss", major=True))
    assert not any(c[1:2] == ["upgrade"] for c in libs.calls)


# ---- PHP upgrade: Homebrew puts the default www.conf back (TCP 127.0.0.1:9000)


@pytest.fixture
def fpm(env, fake, monkeypatch, tmp_path):
    from labcli import php as phpmod

    etc = tmp_path / "etc"
    d = etc / "8.3/php-fpm.d"
    d.mkdir(parents=True)
    (d / "www.conf").write_text("[www]\nlisten = 127.0.0.1:9000\n")
    (d / "dev.conf").write_text("[dev]\nlisten = /opt/homebrew/var/run/php-fpm-dev-8.3.sock\npm.max_children = 99\n")
    monkeypatch.setattr(phpmod, "ETC", etc)
    monkeypatch.setattr(phpmod, "php_prefix", lambda v: "/fake/php" + v)
    tests = []
    monkeypatch.setattr(phpmod, "sh", lambda cmd, **kw: tests.append(list(map(str, cmd))) or SimpleNamespace(stdout="", stderr="", returncode=0))
    row = dict(source="homebrew", pinned=False, kind="runtime", name="php@8.3", major=False, upgradable=True, target="php@8.3", note="", **{"from": "8.3.36", "to": "8.3.37"})
    monkeypatch.setattr(update, "collect_brew", lambda: ([row], set()))
    fake.versions.update({"php@8.3": "8.3.36", "nginx": "1.1"})
    fake.to.update({"php@8.3": "8.3.37", "nginx": "1.2"})
    fake.started |= {"php@8.3", "nginx"}
    copies = []
    monkeypatch.setattr(update.previewbox, "restart_php", copies.append)
    return SimpleNamespace(dir=d, tests=tests, env=env, fake=fake, copies=copies)


def test_php_upgrade_disables_www_conf_before_restart_and_keeps_pool_tuning(fpm):
    update.apply(args("php@8.3"))
    assert not (fpm.dir / "www.conf").exists() and (fpm.dir / "www.conf.disabled").exists()
    assert "pm.max_children = 99" in (fpm.dir / "dev.conf").read_text()
    assert any(c[-1] == "-t" for c in fpm.tests)
    assert any(c[1:3] == ["upgrade", "php@8.3"] for c in fpm.env.calls)
    assert fpm.fake.restarts == [("restart", "php@8.3")], "restart goes through lab, after the upgrade and prepare_fpm"
    assert fpm.copies == ["8.3"], "the test copies on it have to leave the version that is gone"


def test_php_upgrade_config_test_failure_stops_before_restart(fpm, monkeypatch):
    from labcli import php as phpmod

    monkeypatch.setattr(phpmod, "sh", lambda cmd, **kw: SimpleNamespace(stdout="", stderr="boom", returncode=1))
    with pytest.raises(SystemExit):
        update.apply(args("php@8.3"))
    assert fpm.fake.restarts == []


def test_non_php_upgrade_never_touches_fpm_config(fpm, monkeypatch):
    row = dict(source="homebrew", pinned=False, kind="service", name="nginx", major=False, upgradable=True, target="nginx", note="restart", **{"from": "1.1", "to": "1.2"})
    monkeypatch.setattr(update, "collect_brew", lambda: ([row], set()))
    update.apply(args("nginx"))
    assert (fpm.dir / "www.conf").exists() and fpm.tests == []


def test_prepare_fpm_is_idempotent_and_reports_steps(tmp_path, monkeypatch):
    from labcli import php as phpmod

    d = tmp_path / "8.4/php-fpm.d"
    d.mkdir(parents=True)
    monkeypatch.setattr(phpmod, "php_prefix", lambda v: "/fake")
    monkeypatch.setattr(phpmod, "sh", lambda cmd, **kw: SimpleNamespace(stdout="", stderr="", returncode=0))
    assert phpmod.prepare_fpm("8.4", tmp_path) == ["pool dev ditulis"]
    assert phpmod.prepare_fpm("8.4", tmp_path) == []
    (d / "www.conf").write_text("x")
    assert phpmod.prepare_fpm("8.4", tmp_path) == ["www.conf dinonaktifkan"]
    assert phpmod.version_of_formula("php@8.3") == "8.3" and phpmod.version_of_formula("nginx") is None
