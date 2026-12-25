"""Plan = reality, a real backup, and "already up to date" (real bugs from 2026-12-23 in the job history of the Updates page)."""

import io
import shutil
import subprocess
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_update_apply as tua
from labcli import pkglock, update
from labcli import updatecheck as uc

env = tua.env
fake = tua.fake
args = tua.args

PG = "postgresql@17"


def row(name, cur, new, kind="lib", **kw):
    return dict(dict(kind=kind, source="homebrew", name=name, pinned=False, major=uc.is_major(cur, new), upgradable=kind != "lib", target=name, note="", **{"from": cur, "to": new}), **kw)


def graph(compat=None, built=None):
    """freetds and krb5 are used by php; krb5 is also used by the pinned postgresql@17. Exactly the shape of the incident in job 497."""
    deps = {"php": {"freetds", "krb5"}, "php@8.2": {"freetds", "krb5"}, PG: {"krb5"}, "freetds": set(), "krb5": set(), "zstd": set()}
    used = {"freetds": {"php", "php@8.2"}, "krb5": {"php", "php@8.2", PG}}
    return dict(deps_all=deps, used_by_all=used, compat=compat or {}, built=built or {})


def incident(g):
    rows = [row("freetds", "1.6.4", "1.6.5"), row("krb5", "1.22.3", "1.22.5"), row("zstd", "1.5.6", "1.5.7"), row("php", "8.6.0", "8.6.1", "runtime"), row("php@8.2", "8.2.36", "8.2.37", "runtime")]
    uc.guard_libs(rows, {PG}, g, {PG: {"krb5"}})
    return uc.mark_blocked_rows(rows, g)


@pytest.fixture
def world(fake, monkeypatch):
    g = graph()
    fake.graph = g
    fake.needs = g["deps_all"]
    fake.used_by_all = g["used_by_all"]
    fake.versions.update({"freetds": "1.6.4", "krb5": "1.22.3", "zstd": "1.5.6", "php": "8.6.0", "php@8.2": "8.2.36", PG: "17.12"})
    fake.to.update({"freetds": "1.6.5", "krb5": "1.22.5", "zstd": "1.5.7", "php": "8.6.1", "php@8.2": "8.2.37"})
    fake.also = {"freetds": ["php", "php@8.2"]}
    fake.pins = {PG}
    fake.started |= {"php", "php@8.2", PG}
    monkeypatch.setattr(update, "collect_brew", lambda: (incident(g), {PG}))
    monkeypatch.setattr(update.phpmod, "prepare_fpm", lambda v: [])  # the real one changes this machine's PHP-FPM config
    return fake


# ---- (1) the pin guard must not be bypassed through a dependent


def test_incident_497_blocked_lib_never_rises_through_a_dependent(world, capsys):
    """lib:all said that krb5 was skipped, then brew upgraded php (a dependent of freetds) and krb5 went along. Now freetds is held back as well,
    because php has to go along, and php pulls in krb5. The unrelated zstd is still upgraded."""
    update.apply(args("lib:all"))
    assert world.versions["krb5"] == "1.22.3" and world.versions["php"] == "8.6.0" and world.versions["php@8.2"] == "8.2.36"
    assert world.versions["zstd"] == "1.5.7" and world.versions["freetds"] == "1.6.4"
    out = capsys.readouterr().out
    assert "freetds (ikut menaikkan krb5" in out
    assert world.restarts == [], "the library button must not restart PHP"


def test_brew_never_upgrades_dependents_on_its_own(world):
    update.apply(args("lib:all"))
    assert world.env_seen and all(e.get("HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK") == "1" for e in world.env_seen)


def test_php_row_says_beforehand_why_it_is_held(world, capsys, err_code):
    r = {x["name"]: x for x in update.collect_brew()[0]}["php"]
    assert r["upgradable"] is False and r["note"] == "blocked" and r["blocked_libs"] == ["krb5"] and r["blocked_by"] == [PG]
    with pytest.raises(SystemExit):
        update.apply(args("php"))
    code, got = err_code(capsys.readouterr().err)
    assert code == "err.updates.held_by_pin" and got["libs"] == "krb5" and got["name"] == "php"
    assert world.versions["php"] == "8.6.0"


def test_dependent_that_must_follow_is_in_the_plan_with_its_restart(world, monkeypatch, capsys):
    """Without the pin: php has to go along with freetds (compatibility is not declared). That is fine as long as it is written before the confirmation."""
    g = graph()
    rows = [row("freetds", "1.6.4", "1.6.5"), row("php", "8.6.0", "8.6.1", "runtime"), row("krb5", "1.22.3", "1.22.5")]
    monkeypatch.setattr(update, "collect_brew", lambda: (rows, set()))
    world.pins = set()
    p = uc.full_plan(["freetds"], rows, g)
    assert p["along"] == ["php"] and p["deps"] == ["krb5"] and set(p["touched"]) == {"freetds", "php", "krb5"}
    update.plan(SimpleNamespace(target="lib:all", json=False))
    out = capsys.readouterr().out
    assert "php 8.6.0 -> 8.6.1" in out and "restart layanan: php" in out


def test_compatible_library_leaves_dependents_alone():
    g = graph(compat={"freetds": 1}, built={"php": {"freetds": 1}, "php@8.2": {"freetds": 1}})
    rows = incident(g)
    assert uc.lib_plan(rows)[0] == ["freetds", "zstd"]
    p = uc.full_plan(["freetds"], rows, g)
    assert p["touched"] == ["freetds"] and not p["along"]


@pytest.mark.parametrize("new,old", [(None, None), (1, None), (None, 1), (2, 1), (True, 1), ("1", "1")])
def test_unknown_or_changed_compat_is_not_compatible(new, old):
    assert not uc.abi_declared("x", "u", dict(compat={"x": new}, built={"u": {"x": old}}))


def test_major_dependent_makes_library_wait_with_a_next_step():
    rows = [row("libx", "1.0", "1.1"), row("app", "1.0", "2.0", "tool")]
    g = dict(deps_all={"app": {"libx"}, "libx": set()}, used_by_all={"libx": {"app"}})
    uc.mark_blocked_rows(rows, g)
    assert rows[0]["skip"] == "needs" and rows[0]["needs"] == ["app"]
    assert uc.lib_plan(rows)[2][0]["needs"] == ["app"]


def test_dry_run_that_names_something_else_stops_before_backup(world, monkeypatch, capsys):
    world.surprise = ["nginx"]
    with pytest.raises(SystemExit):
        update.apply(args("lib:all"))
    assert "nginx akan ikut berubah" in capsys.readouterr().err
    assert not any(c[1:2] == ["upgrade"] or "backup.sh" in " ".join(c) for c in world.calls)


def test_change_outside_the_plan_is_reported(fake, capsys):
    fake.versions.update(a="1", b="1")
    fake.to.update(a="2", b="2")
    fake.needs = {"a": {"b"}}
    assert update.brew_upgrade(["a"], [], expected=["a"]) == update.EXIT_PARTIAL
    assert "berubah di luar rencana: b" in capsys.readouterr().out


def test_repair_does_not_raise_a_library_held_by_a_pin(world, capsys):
    world.broken = {"php"}
    world.graph = dict(graph(), used_by_all={"zstd": {"php"}})
    assert update.brew_upgrade(["zstd"], [], expected=["zstd"]) == update.EXIT_PARTIAL
    assert world.versions["krb5"] == "1.22.3" and "php: rusak, perbaikan ditahan pin" in capsys.readouterr().out
    assert world.cleanups == []


def test_parse_dry_run_reads_new_dependencies_and_current():
    d = uc.parse_dry_run("==> Would install 1 dependency for mycli:\nlibnew 1.0 (1MB)\n==> Would upgrade 1 requested outdated package\nmycli 1.0 -> 1.1\nWarning: gh 2.108.0 already installed\n")
    assert d["installs"] == ["libnew"] and d["current"] == ["gh"] and [x["name"] for x in d["requested"]] == ["mycli"]


# ---- (2) compatible patches: only with proof

COMPAT = dict(compat={"krb5": 1}, built={PG: {"krb5": 1}, "php": {"krb5": 1}, "php@8.2": {"krb5": 1}})


def test_declared_compatible_patch_becomes_a_check_not_a_block():
    rows = {r["name"]: r for r in incident(graph(**COMPAT))}
    assert rows["krb5"]["check_abi"] == [PG] and "skip" not in rows["krb5"] and rows["php"]["upgradable"]


def test_unreadable_linkage_or_major_never_becomes_a_check():
    g = graph(**COMPAT)
    for r, links in ((row("krb5", "1.22.3", "1.22.5"), {PG: None}), (row("krb5", "1.22.3", "2.0", skip="major"), {PG: {"krb5"}})):
        uc.guard_libs([r], {PG}, g, links)
        assert r["blocked_by"] == [PG] and "check_abi" not in r


@pytest.mark.parametrize("proof,version", [((True, ""), "1.22.5"), ((False, "x"), "1.22.3")])
def test_apply_upgrades_pinned_library_only_when_proven(world, monkeypatch, proof, version):
    g = graph(**COMPAT)
    world.graph = g
    monkeypatch.setattr(update, "collect_brew", lambda: (incident(g), {PG}))
    monkeypatch.setattr(update, "abi_proof", lambda lib, pins: proof)
    update.apply(args("lib:all"))
    assert world.versions["krb5"] == version and world.versions["zstd"] == "1.5.7"


def bottle(tmp_path, files):
    p = tmp_path / "b.tar.gz"
    with tarfile.open(p, "w:gz") as t:
        for name, data in files.items():
            m = tarfile.TarInfo(f"krb5/1.22.5/lib/{name}")
            if isinstance(data, str):
                m.type, m.linkname = tarfile.SYMTYPE, data
                t.addfile(m)
            else:
                m.size = len(data)
                t.addfile(m, io.BytesIO(data))
    return p


@pytest.mark.parametrize(
    "files,old,new,ok",
    [
        ({"libg.2.dylib": b"x"}, ((2, 0, 0), {"_a", "_b"}), ((2, 0, 0), {"_a", "_b", "_c"}), True),
        ({"libg.2.dylib": "libg.2.2.dylib", "libg.2.2.dylib": b"x"}, ((2, 0, 0), {"_a"}), ((2, 1, 0), {"_a"}), True),
        ({"libg.3.dylib": b"x"}, ((2, 0, 0), {"_a"}), ((2, 0, 0), {"_a"}), False),
        ({"libg.2.dylib": b"x"}, ((2, 0, 0), {"_a", "_b"}), ((2, 0, 0), {"_a"}), False),
        ({"libg.2.dylib": b"x"}, ((2, 1, 0), {"_a"}), ((2, 0, 0), {"_a"}), False),
        ({"libg.2.dylib": b"x"}, ((2, 0, 0), {"_a"}), None, False),
    ],
)
def test_abi_proof_compares_names_versions_and_symbols(tmp_path, monkeypatch, files, old, new, ok):
    b = bottle(tmp_path, files)

    def sh(cmd, **kw):
        out = {"linkage": "Homebrew libraries:\n  /opt/homebrew/opt/krb5/lib/libg.2.dylib (krb5)\n", "--cache": str(b)}.get(cmd[1], "")
        return SimpleNamespace(stdout=out, stderr="", returncode=0)

    monkeypatch.setattr(update, "sh", sh)
    monkeypatch.setattr(update, "dylib_facts", lambda p: old if str(p).startswith("/opt/") else new)
    assert update.abi_proof("krb5", [PG])[0] is ok


def test_abi_proof_fails_closed_without_linkage_or_bottle(tmp_path, monkeypatch):
    monkeypatch.setattr(update, "sh", lambda cmd, **kw: SimpleNamespace(stdout="", stderr="", returncode=0))
    assert update.abi_proof("krb5", [PG])[0] is False
    link = "Homebrew libraries:\n  /opt/homebrew/opt/krb5/lib/libg.2.dylib (krb5)\n"
    monkeypatch.setattr(update, "sh", lambda cmd, **kw: SimpleNamespace(stdout=link if cmd[1] == "linkage" else str(tmp_path / "tidak-ada"), stderr="", returncode=0))
    assert update.abi_proof("krb5", [PG])[0] is False


@pytest.mark.skipif(not (shutil.which("cc") and Path("/usr/bin/otool").exists()), reason="needs the Xcode tools")
def test_dylib_facts_reads_a_real_dylib(tmp_path):
    (tmp_path / "a.c").write_text("int satu(void){return 1;} int dua(void){return 2;}")
    subprocess.run(["cc", "-dynamiclib", "-compatibility_version", "2.0.0", "-current_version", "2.2.0", "-o", str(tmp_path / "a.dylib"), str(tmp_path / "a.c")], check=True)
    assert update.dylib_facts(tmp_path / "a.dylib") == ((2, 0, 0), {"_satu", "_dua"})
    assert update.dylib_facts(tmp_path / "a.c") is None


# ---- (3) backup


@pytest.fixture
def no_disk(monkeypatch):
    monkeypatch.setattr(update, "backup_state", lambda: dict(ok=False, loc="Disk", last=0))


def test_missing_backup_disk_stops_without_consent(world, no_disk, capsys, err_code):
    with pytest.raises(SystemExit):
        update.apply(args("lib:all"))
    assert err_code(capsys.readouterr().err)[0] == "err.updates.backup_disk_missing"
    assert world.versions["zstd"] == "1.5.6"


def test_missing_backup_disk_with_consent_says_so_and_runs(world, no_disk, capsys):
    update.apply(args("lib:all", no_backup=True))
    assert "TANPA backup" in capsys.readouterr().out and world.versions["zstd"] == "1.5.7"
    assert not any("backup.sh" in " ".join(c) for c in world.calls)


def test_database_plan_is_refused_without_backup_even_with_consent(world, no_disk, monkeypatch, capsys, err_code):
    r = row(PG, "17.12", "17.13", "service", pinned=True)
    world.to[PG] = "17.13"
    monkeypatch.setattr(update, "collect_brew", lambda: ([r], {PG}))
    with pytest.raises(SystemExit):
        update.apply(args(PG, pinned=True, no_backup=True))
    assert err_code(capsys.readouterr().err)[0] == "err.updates.backup_needed_database"
    assert world.versions[PG] == "17.12" and world.pins == {PG}


def test_library_linked_by_a_pinned_database_counts_as_database():
    rows = incident(graph(**COMPAT))
    p = uc.full_plan(["krb5"], rows, graph(**COMPAT))
    assert update.databases_in(p, update.by_formula(rows)) == [PG]


def test_backup_that_exits_zero_without_a_backup_is_a_failure(world, monkeypatch, capsys):
    """backup.sh exits with 0 even when it is skipped; only a new backup record proves that a backup was made."""
    monkeypatch.setattr(update, "backup_state", lambda: dict(ok=True, loc="", last=1))
    with pytest.raises(SystemExit):
        update.apply(args("lib:all", no_backup=True))
    assert "backup gagal" in capsys.readouterr().err and world.versions["zstd"] == "1.5.6"


# ---- (4) already up to date is not a failure


def test_second_run_on_current_package_is_ok(world, monkeypatch, capsys):
    monkeypatch.setattr(update, "collect_brew", lambda: ([], set()))
    world.versions["netdata"] = "2.13.1"
    update.apply(args("netdata"))
    assert "OK: netdata sudah versi terbaru" in capsys.readouterr().out and not any("backup.sh" in " ".join(c) for c in world.calls)
    update.apply(args("lib:all"))
    with pytest.raises(SystemExit):
        update.apply(args("tidak-ada"))


def test_one_package_job_at_a_time(world, capsys, err_code):
    with pkglock.try_hold("pembaruan otomatis") as got:
        assert got
        with pytest.raises(SystemExit):
            update.apply(args("lib:all"))
    assert err_code(capsys.readouterr().err) == ("err.updates.package_job_running", {"what": "pembaruan otomatis"})
    update.apply(args("lib:all"))


# ---- (6) the active version


def test_from_is_the_active_keg_not_the_oldest():
    out = {"formulae": [{"name": "tailscale", "installed_versions": ["1.104.7", "1.106.6"], "current_version": "1.106.7"}]}
    assert uc.brew_items(out, set(), {"tailscale"}, set(), {}, {"tailscale": "1.106.6"})[0]["from"] == "1.106.6"
    assert uc.brew_items(out, set(), {"tailscale"}, set())[0]["from"] == "1.106.6", "without an opt symlink: the newest keg"
    out["formulae"][0]["installed_versions"] = ["1.106.6", "1.106.7"]
    assert uc.brew_items(out, set(), {"tailscale"}, set(), {}, {"tailscale": "1.106.6"})[0]["from"] == "1.106.6"


def test_graph_and_inventory_use_the_linked_keg():
    info = {
        "formulae": [{"name": "x", "linked_keg": "1.0", "installed": [{"version": "1.0"}, {"version": "0.9"}]}, {"name": "y", "linked_keg": None, "installed": [{"version": "1"}, {"version": "2"}]}]
    }
    assert uc.brew_graph(info)["version"] == {"x": "1.0", "y": "2"}
    assert {r["name"]: r["version"] for r in uc.inventory_items(info, set(), set(), (), {"y": "1"})} == {"x": "1.0", "y": "1"}


@pytest.mark.parametrize("run", [update.apply, update.plan])
def test_new_php_series_never_raises_a_library_under_a_pin(world, monkeypatch, capsys, err_code, run):
    """The flow for a new series does not unpin; when a library that goes along needs a pinned formula rebuilt, it stops before anything changes."""
    new = dict(row("PHP 8.7", "8.6.0", "8.7.0", "newver"), formula="php", target="newver:php:8.7")
    lib = dict(row("krb5", "1.22.3", "1.22.5", "lib"), with_pinned=[PG])
    monkeypatch.setattr(update, "collect_brew", lambda: ([new, lib, row(PG, "17.12", "17.12_1", "service", pinned=True)], {PG}))
    with pytest.raises(SystemExit):
        run(args("newver:php:8.7"))
    assert err_code(capsys.readouterr().err)[0] == "err.updates.needs_first"
    assert world.versions["krb5"] == "1.22.3" and world.versions["php"] == "8.6.0"
    assert not any("backup.sh" in " ".join(c) or c[1:2] == ["upgrade"] and "--dry-run" not in c for c in world.calls)
