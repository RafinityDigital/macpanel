"""Safeguards for Homebrew updates: pin guard, dry-run plan, linkage after an upgrade, partial status, restarts through lab,
and the bind guard (incidents: protobuf 36 -> 37 broke the pinned mysql@8.4; mailpit was open to the LAN after a brew restart)."""

import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_update_apply as tua
from labcli import services as svcmod
from labcli import update
from labcli import updatecheck as uc

# The fixture is shared with test_update_apply (fake Homebrew state).
env = tua.env
fake = tua.fake

# ---- guard for pinned dependents (pure)


def outdated_row(name, cur, new, kind="lib", pinned=False):
    return dict(kind=kind, source="homebrew", name=name, **{"from": cur, "to": new}, pinned=pinned, major=uc.is_major(cur, new), upgradable=False, target=name, note="")


GRAPH = {"used_by_all": {"protobuf": {"mysql@8.4", "netdata"}, "abseil": {"protobuf", "mysql@8.4", "netdata"}, "zstd": {"mysql@8.4", "postgresql@17"}}}
PINS = {"mysql@8.4", "postgresql@17"}


def test_pinned_dependent_without_rebuild_blocks_the_lib():
    """Real incident: protobuf 36.2 -> 37.0, the pinned mysql@8.4 links libprotobuf-lite.36.2.0.dylib, and there is no revision yet."""
    rows = [outdated_row("protobuf", "36.2", "37.0")]
    uc.guard_libs(rows, PINS, GRAPH, {"mysql@8.4": {"protobuf", "abseil", "zstd"}})
    r = rows[0]
    assert r["skip"] == "blocked" and r["blocked_by"] == ["mysql@8.4"] and r["pinned_dependents"] == ["mysql@8.4"]
    ok, co, skipped = uc.lib_plan(rows)
    assert ok == [] and co == [] and skipped[0]["name"] == "protobuf" and skipped[0]["blocked_by"] == ["mysql@8.4"]


def test_pinned_dependent_with_rebuild_is_upgraded_together():
    """Homebrew provides mysql@8.4 8.4.13.1_1 (same version, rebuilt for protobuf 37) -> upgraded together with it."""
    rows = [outdated_row("protobuf", "36.2", "37.0"), outdated_row("mysql@8.4", "8.4.13.1", "8.4.13.1_1", kind="service", pinned=True)]
    uc.guard_libs(rows, PINS, GRAPH, {"mysql@8.4": {"protobuf"}})
    assert "skip" not in rows[0] and rows[0]["with_pinned"] == ["mysql@8.4"]
    assert uc.lib_plan(rows) == (["protobuf"], ["mysql@8.4"], [])


def test_pinned_dependent_with_only_major_update_still_blocks():
    rows = [outdated_row("protobuf", "36.2", "37.0"), outdated_row("mysql@8.4", "8.4.13", "9.0.0", kind="service", pinned=True)]
    uc.guard_libs(rows, PINS, GRAPH, {"mysql@8.4": {"protobuf"}})
    assert rows[0]["skip"] == "blocked"


def test_pinned_dependent_that_does_not_link_the_lib_is_not_at_risk():
    rows = [outdated_row("zstd", "1.5.6", "1.5.7")]
    uc.guard_libs(rows, PINS, GRAPH, {"mysql@8.4": {"protobuf"}, "postgresql@17": {"openssl@4"}})
    assert "skip" not in rows[0] and rows[0]["pinned_dependents"] == []


def test_unknown_linkage_is_treated_as_at_risk():
    rows = [outdated_row("zstd", "1.5.6", "1.5.7")]
    uc.guard_libs(rows, PINS, GRAPH, {"mysql@8.4": None, "postgresql@17": {"zstd"}})
    assert rows[0]["skip"] == "blocked" and rows[0]["blocked_by"] == ["mysql@8.4", "postgresql@17"]


def test_major_and_pinned_libs_keep_their_reason():
    rows, _ = (
        [
            dict(outdated_row("cryptography", "50.0.2", "51.0.1"), skip="major", used_by=["mycli"]),
            dict(outdated_row("nss", "3.1", "3.2"), used_by=["poppler"]),
        ],
        None,
    )
    ok, co, skipped = uc.lib_plan(rows)
    assert ok == ["nss"] and skipped == [dict(name="cryptography", reason="major", blocked_by=[], used_by=["mycli"])]


def test_brew_items_major_paths_never_dead_end():
    out = {
        "formulae": [
            {"name": "ripgrep", "installed_versions": ["15.2.0"], "current_version": "16.0.0"},
            {"name": "postgresql@17", "installed_versions": ["17.1"], "current_version": "18.0"},
            {"name": "mailpit", "installed_versions": ["1.0"], "current_version": "2.0"},
            {"name": "python@3.14", "installed_versions": ["3.14.1"], "current_version": "3.15.0"},
            {"name": "cryptography", "installed_versions": ["50.0.2"], "current_version": "51.0.1"},
        ]
    }
    g = {"used_by": {"cryptography": {"mycli"}}, "homepage": {"ripgrep": "https://github.com/BurntSushi/ripgrep", "mailpit": "javascript:alert(1)"}}
    rows = {r["name"]: r for r in uc.brew_items(out, set(), {"mailpit"}, {"ripgrep"}, g)}
    assert rows["ripgrep"]["upgradable"] and rows["ripgrep"]["major"] and rows["ripgrep"]["homepage"].startswith("https://")
    assert not rows["postgresql@17"]["upgradable"] and rows["postgresql@17"]["action_page"] == "database"
    assert rows["mailpit"]["action_page"] == "aplikasi" and "homepage" not in rows["mailpit"], "a homepage that is not http(s) must be dropped"
    assert rows["python@3.14"]["action_page"] == "runtime"
    assert rows["cryptography"]["skip"] == "major" and rows["cryptography"]["used_by"] == ["mycli"] and not rows["cryptography"]["upgradable"]


def test_brew_graph_reverse_deps_direct_and_recursive():
    info = {
        "formulae": [
            {
                "name": "mysql@8.4",
                "dependencies": ["protobuf"],
                "installed": [{"version": "8.4.13.1", "installed_on_request": True, "runtime_dependencies": [{"full_name": "protobuf"}, {"full_name": "abseil"}]}],
                "pinned": True,
            },
            {"name": "protobuf", "dependencies": ["abseil"], "installed": [{"version": "36.2", "runtime_dependencies": [{"full_name": "abseil"}]}]},
            {"name": "abseil", "dependencies": [], "installed": [{"version": "1"}]},
            {"name": "netdata", "dependencies": ["protobuf"], "installed": [{"version": "2.13.0", "runtime_dependencies": []}]},
        ]
    }
    g = uc.brew_graph(info)
    assert g["used_by"]["protobuf"] == {"mysql@8.4", "netdata"} and g["used_by"]["abseil"] == {"protobuf"}
    assert g["used_by_all"]["abseil"] == {"protobuf", "mysql@8.4", "netdata"}, "netdata uses abseil through protobuf (recursive)"
    assert g["pinned"] == {"mysql@8.4"} and g["on_request"]["mysql@8.4"] and not g["on_request"]["protobuf"]


def test_parse_linkage_reads_only_homebrew_libraries():
    text = "System libraries:\n  /usr/lib/libSystem.B.dylib\nHomebrew libraries:\n  /opt/homebrew/opt/protobuf/lib/libprotobuf-lite.36.2.0.dylib (protobuf)\n  /opt/homebrew/opt/zstd/lib/libzstd.1.dylib (zstd)\n"
    assert uc.parse_linkage(text) == {"protobuf", "zstd"}
    assert uc.parse_linkage("") == set()


# ---- parsers for the dry run and linkage --test


DRY = """==> Downloading bottle manifests
✔︎ Bottle Manifest protobuf (37.0)
==> Would upgrade 2 requested outdated packages
protobuf      36.2     -> 37.0    (10.8MB)
libgit2       1.9.7_2  -> 1.9.8   (4.1MB)
Warning: Not upgrading 1 pinned dependent:
mysql@8.4 8.4.13.1
==> Would upgrade 3 dependents
netdata  2.13.0  -> 2.13.0_1  (104.3MB)
bat      0.26.1  -> 0.27.0    (2MB)
[1mcomposer[0m 2.11.3 -> 2.11.4
"""


def test_parse_dry_run_lists_dependents_and_pinned():
    d = uc.parse_dry_run(DRY)
    assert [x["name"] for x in d["requested"]] == ["protobuf", "libgit2"]
    assert d["dependents"] == [{"name": "netdata", "from": "2.13.0", "to": "2.13.0_1"}, {"name": "bat", "from": "0.26.1", "to": "0.27.0"}, {"name": "composer", "from": "2.11.3", "to": "2.11.4"}]
    assert d["pinned_skipped"] == ["mysql@8.4"]
    assert uc.parse_dry_run("") == {"requested": [], "dependents": [], "pinned_skipped": [], "installs": [], "current": []}


def test_parse_dry_run_single_package_and_one_dependent():
    d = uc.parse_dry_run("==> Would upgrade 1 requested outdated package\nopenssl@3 3.5.9 -> 3.5.10 (10.8MB)\n==> Would upgrade 1 dependent\nmycli 2.32.1 -> 2.33.2 (104.3MB)\n")
    assert d["requested"][0]["to"] == "3.5.10" and d["dependents"] == [{"name": "mycli", "from": "2.32.1", "to": "2.33.2"}]


def test_linkage_test_parser_finds_broken_only():
    text = (
        "==> Checking netdata linkage\nBroken dependencies:\n  /opt/homebrew/opt/protobuf/lib/libprotobuf.36.2.0.dylib (protobuf)\n"
        "==> Checking bat linkage\nMissing libraries:\n  /opt/homebrew/opt/libgit2/lib/libgit2.1.9.dylib\n"
        "==> Checking gh linkage\n==> Checking tidy linkage\nUndeclared dependencies with linkage:\n  x (y)\n"
    )
    assert uc.broken_from_linkage_test(text) == {"netdata", "bat"}


# ---- bind guard


def test_bind_widened_mailpit_case():
    before = {"127.0.0.1:8025", "127.0.0.1:1025"}
    assert uc.bind_widened(before, {"*:8025", "*:1025"}) == ["*:1025", "*:8025"]
    assert uc.bind_widened(before, set(before)) == []
    assert uc.bind_widened(before, {"[::1]:8025", "127.0.0.1:1025"}) == []
    assert uc.bind_widened(set(), {"*:8025"}) == [], "without data from before, nothing can be compared"
    assert uc.bind_widened({"*:19999"}, {"*:19999"}) == [], "a port that was already open before must not count"
    assert uc.parse_lsof_listen("p13673\nf7\nn127.0.0.1:8025\nf8\nn*:1025\n") == {"127.0.0.1:8025", "*:1025"}


# ---- restart through lab (custom plist)


def test_mailpit_restart_goes_through_custom_plist(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(svcmod, "sh", lambda cmd, **kw: calls.append(list(cmd)) or SimpleNamespace(stdout="", stderr="", returncode=0))
    monkeypatch.setitem(svcmod.CUSTOM_PLIST, "mailpit", lambda: str(tmp_path / "mailpit.plist"))
    svcmod.restart_brew("mailpit")
    assert calls == [[svcmod.BREW, "services", "restart", "mailpit", f"--file={tmp_path / 'mailpit.plist'}"]]
    assert svcmod.brew_service_argv("restart", "netdata") == [svcmod.BREW, "services", "restart", "netdata"]
    assert svcmod.brew_service_argv("stop", "mailpit") == [svcmod.BREW, "services", "stop", "mailpit"]
    assert set(svcmod.CUSTOM_PLIST) >= {"mailpit", "httpd"}


def test_update_never_calls_brew_services_restart_directly():
    src = (Path(update.__file__)).read_text()
    assert not re.search(r'"services",\s*"(re)?start"', src), "a restart in the update flow must go through services.restart_brew (custom plist)"


# ---- eksekutor brew_upgrade


def test_pinned_dependent_unpinned_upgraded_and_pinned_again(fake):
    fake.versions.update({"protobuf": "36.2", "mysql@8.4": "8.4.13.1"})
    fake.to.update({"protobuf": "37.0", "mysql@8.4": "8.4.13.1_1"})
    fake.pins.add("mysql@8.4")
    fake.started.add("mysql@8.4")
    assert update.brew_upgrade(["protobuf"], ["mysql@8.4"]) == 0
    up = next(c for c in fake.calls if c[1:2] == ["upgrade"])
    assert up[2:] == ["protobuf", "mysql@8.4"]
    assert fake.pin_ops == [("unpin", "mysql@8.4"), ("pin", "mysql@8.4")] and "mysql@8.4" in fake.pins
    assert fake.versions["mysql@8.4"] == "8.4.13.1_1" and ("restart", "mysql@8.4") in fake.restarts


def test_pin_restored_even_when_upgrade_crashes(fake):
    fake.versions.update({"protobuf": "36.2", "mysql@8.4": "8.4.13.1"})
    fake.to.update({"protobuf": "37.0", "mysql@8.4": "8.4.13.1_1"})
    fake.pins.add("mysql@8.4")
    fake.raise_on_upgrade = True
    with pytest.raises(KeyboardInterrupt):
        update.brew_upgrade(["protobuf"], ["mysql@8.4"])
    assert "mysql@8.4" in fake.pins and fake.pin_ops[-1] == ("pin", "mysql@8.4")


def test_nonzero_brew_exit_but_everything_upgraded_is_success(fake, capsys):
    """Real finding: brew upgrade exits non-zero although all 21 libraries were upgraded."""
    fake.versions.update(nss="3.1", zstd="1.5")
    fake.to.update(nss="3.2", zstd="1.6")
    fake.upgrade_rc = 1
    assert update.brew_upgrade(["nss", "zstd"], []) == 0
    assert "2/2" in capsys.readouterr().out


def test_partial_vs_failed(fake):
    fake.versions.update(nss="3.1", zstd="1.5")
    fake.to.update(nss="3.2", zstd="1.6")
    fake.ignore = {"zstd"}
    fake.upgrade_rc = 1
    assert update.brew_upgrade(["nss", "zstd"], []) == update.EXIT_PARTIAL
    fake.versions.update(a="1")
    fake.to.update(a="2")
    fake.ignore = {"a"}
    assert update.brew_upgrade(["a"], []) == 1


def test_cleanup_deferred_and_broken_dependents_repaired_then_restarted(fake):
    """Real finding: auto-cleanup deleted the old kegs (protobuf 36.2, libgit2) before netdata/bat were rebuilt."""
    fake.versions.update(protobuf="36.2", netdata="2.13.0", bat="0.26.1")
    fake.to.update(protobuf="37.0")
    fake.used_by_all = {"protobuf": {"netdata", "bat"}}
    fake.started.add("netdata")
    fake.broken = {"netdata", "bat"}

    orig = fake.upgrade

    def upgrade(names, env=None):
        rc = orig(names, env)
        fake.versions["netdata"] = "2.13.0_1"  # the dependent changes too because of the repair
        return rc

    fake.upgrade = upgrade
    assert update.brew_upgrade(["protobuf"], []) == 0
    assert all(e.get("HOMEBREW_NO_INSTALL_CLEANUP") == "1" for e in fake.env_seen)
    assert [c[1:3] for c in fake.calls if c[1:2] == ["reinstall"]] == [["reinstall", "bat"], ["reinstall", "netdata"]]
    assert fake.cleanups, "cleanup must come only after linkage passes"
    assert ("restart", "netdata") in fake.restarts


def test_broken_pinned_dependent_is_reported_and_cleanup_skipped(fake, capsys):
    fake.versions.update({"protobuf": "36.2", "mysql@8.4": "8.4.13.1"})
    fake.to.update(protobuf="37.0")
    fake.pins.add("mysql@8.4")
    fake.used_by_all = {"protobuf": {"mysql@8.4"}}
    fake.broken = {"mysql@8.4"}
    assert update.brew_upgrade(["protobuf"], []) == update.EXIT_PARTIAL
    out = capsys.readouterr().out
    assert "PERINGATAN KERAS: mysql@8.4 di-pin" in out and fake.cleanups == []
    assert not any(c[1:2] in (["reinstall"],) for c in fake.calls), "a pinned formula must not be touched automatically"


def test_mailpit_bind_widening_is_restored_via_lab_path(fake, capsys):
    fake.versions.update(mailpit="1.34.0")
    fake.to.update(mailpit="1.35.0")
    fake.started.add("mailpit")
    fake.binds["mailpit"] = {"127.0.0.1:8025", "127.0.0.1:1025"}
    fake.binds_after["mailpit"] = {"*:8025", "*:1025"}  # the first restart opens it to the LAN
    assert update.brew_upgrade(["mailpit"], []) == update.EXIT_PARTIAL
    assert fake.restarts == [("restart", "mailpit"), ("restart", "mailpit")]
    assert "DIPULIHKAN" in capsys.readouterr().out


def test_mailpit_bind_still_wide_after_restore_stops_service(fake, capsys, monkeypatch):
    fake.versions.update(mailpit="1.34.0")
    fake.to.update(mailpit="1.35.0")
    fake.started.add("mailpit")
    fake.binds["mailpit"] = {"127.0.0.1:8025"}
    monkeypatch.setattr(update, "listeners", lambda n: {"*:8025"} if fake.restarts else {"127.0.0.1:8025"})
    assert update.brew_upgrade(["mailpit"], []) == update.EXIT_PARTIAL
    assert ("stop", "mailpit") in fake.restarts and "DIHENTIKAN" in capsys.readouterr().out


def test_only_started_and_changed_services_restart(fake):
    fake.versions.update(nginx="1.1", redis="7", gh="2.1")
    fake.to.update(nginx="1.2", gh="2.2")
    fake.started |= {"nginx", "redis"}
    assert update.brew_upgrade(["nginx", "gh"], []) == 0
    assert fake.restarts == [("restart", "nginx")]


# ---- plan for one formula


def test_formula_plan_refuses_when_dependency_lib_is_blocked(fake, monkeypatch):
    items = [
        dict(outdated_row("imagemagick", "7.1.2-36", "7.1.2-38", kind="tool"), upgradable=True),
        dict(outdated_row("protobuf", "36.2", "37.0"), skip="blocked", blocked_by=["mysql@8.4"]),
    ]
    monkeypatch.setattr(update, "brew_graph", lambda: {"deps_all": {"imagemagick": {"protobuf"}}, "used_by_all": {}})
    with pytest.raises(SystemExit):
        update.formula_plan("imagemagick", items)


def test_formula_plan_major_tool_needs_allow_major_and_service_major_points_to_page(fake, monkeypatch, capsys):
    monkeypatch.setattr(update, "brew_graph", lambda: {"deps_all": {}, "used_by_all": {}})
    rg = dict(outdated_row("ripgrep", "15.2.0", "16.0.0", kind="tool"), upgradable=True)
    with pytest.raises(SystemExit):
        update.formula_plan("ripgrep", [rg])
    assert update.formula_plan("ripgrep", [rg], allow_major=True)["names"] == ["ripgrep"]
    pg = dict(outdated_row("postgresql@17", "17.1", "18.0", kind="service"), action_page="database")
    with pytest.raises(SystemExit):
        update.formula_plan("postgresql@17", [pg], allow_major=True)
    assert "halaman Database" in capsys.readouterr().err


def test_formula_plan_pinned_target_is_unpinned_not_requested(fake, monkeypatch):
    monkeypatch.setattr(update, "brew_graph", lambda: {"deps_all": {}, "used_by_all": {}})
    row = outdated_row("postgresql@17", "17.1", "17.2", kind="service", pinned=True)
    with pytest.raises(SystemExit):
        update.formula_plan("postgresql@17", [row])
    p = update.formula_plan("postgresql@17", [row], allow_pinned=True)
    assert p["names"] == [] and p["pinned"] == ["postgresql@17"]


def test_formula_plan_major_lib_only_with_flag_and_not_pinned_or_blocked(fake, monkeypatch, capsys, err_code):
    monkeypatch.setattr(update, "brew_graph", lambda: {"deps_all": {}, "used_by_all": {}})
    fzf = dict(outdated_row("fzf", "0.75.0", "0.76.0"), skip="major", used_by=["mycli"])
    assert fzf["major"]
    with pytest.raises(SystemExit):
        update.formula_plan("fzf", [fzf])
    p = update.formula_plan("fzf", [fzf], allow_major=True)
    assert p["names"] == ["fzf"] and p["pinned"] == [] and p["libs"] == []
    capsys.readouterr()
    with pytest.raises(SystemExit):
        update.formula_plan("fzf", [dict(fzf, pinned=True)], allow_major=True, allow_pinned=True)
    assert err_code(capsys.readouterr().err) == ("err.updates.lib_pinned_unpin_first", {"name": "fzf"})
    with pytest.raises(SystemExit):
        update.formula_plan("fzf", [dict(fzf, blocked_by=["mysql@8.4"])], allow_major=True)
    assert err_code(capsys.readouterr().err) == ("err.updates.lib_blocked_by_pinned", {"name": "fzf", "users": "mysql@8.4"})
    for skip in ("pinned", "blocked"):
        with pytest.raises(SystemExit):
            update.formula_plan("fzf", [dict(fzf, skip=skip)], allow_major=True)
    with pytest.raises(SystemExit):
        update.formula_plan("nss", [outdated_row("nss", "3.1", "3.2")], allow_major=True)


def test_formula_plan_major_lib_takes_its_pinned_dependents_along(fake, monkeypatch):
    monkeypatch.setattr(update, "brew_graph", lambda: {"deps_all": {"protobuf": {"protobuf"}}, "used_by_all": {}})
    rows = [dict(outdated_row("protobuf", "36.2", "37.0"), skip="major"), outdated_row("mysql@8.4", "8.4.13.1", "8.4.13.1_1", kind="service", pinned=True)]
    uc.guard_libs(rows, PINS, GRAPH, {"mysql@8.4": {"protobuf"}})
    assert rows[0]["skip"] == "major" and rows[0]["with_pinned"] == ["mysql@8.4"]
    p = update.formula_plan("protobuf", rows, allow_major=True)
    assert p["names"] == ["protobuf"] and p["pinned"] == ["mysql@8.4"] and p["libs"] == []


def test_guard_libs_marks_major_lib_blocked_by_but_keeps_reason():
    rows = [dict(outdated_row("protobuf", "36.2", "37.0"), skip="major")]
    uc.guard_libs(rows, PINS, GRAPH, {"mysql@8.4": {"protobuf"}})
    assert rows[0]["skip"] == "major" and rows[0]["blocked_by"] == ["mysql@8.4"]
    assert uc.lib_plan(rows)[0] == []


def test_formula_plan_refuses_tool_whose_major_dependency_lib_is_blocked(fake, monkeypatch):
    items = [
        dict(outdated_row("imagemagick", "7.1.2-36", "7.1.2-38", kind="tool"), upgradable=True),
        dict(outdated_row("protobuf", "36.2", "37.0"), skip="major", blocked_by=["mysql@8.4"]),
    ]
    monkeypatch.setattr(update, "brew_graph", lambda: {"deps_all": {"imagemagick": {"protobuf"}}, "used_by_all": {}})
    with pytest.raises(SystemExit):
        update.formula_plan("imagemagick", items)


# ---- inventaris


def test_inventory_classifies_like_updatecheck():
    info = {
        "formulae": [
            {"name": "mailpit", "installed": [{"version": "1.35.0", "installed_on_request": True}], "outdated": True, "versions": {"stable": "1.35.1"}, "homepage": "https://mailpit.axllent.org/"},
            {"name": "php@8.3", "installed": [{"version": "8.3.36", "installed_on_request": True}]},
            {"name": "gh", "installed": [{"version": "2.1", "installed_on_request": True}]},
            {"name": "protobuf", "installed": [{"version": "37.0"}], "dependencies": []},
            {
                "name": "mysql@8.4",
                "dependencies": ["protobuf"],
                "installed": [{"version": "8.4.13.1_1", "installed_on_request": True}],
                "pinned": True,
                "revision": 1,
                "versions": {"stable": "8.4.13.1"},
            },
        ],
        "casks": [{"token": "iterm2", "installed": "3.6", "version": "3.7", "outdated": True, "homepage": "https://iterm2.com/"}],
    }
    rows = {r["name"]: r for r in uc.inventory_items(info, {"mailpit"}, {"gh", "mailpit", "php@8.3"}, {"mysql@8.4"})}
    assert rows["mailpit"]["kind"] == "app" and rows["mailpit"]["service"] and rows["mailpit"]["latest"] == "1.35.1"
    assert rows["php@8.3"]["kind"] == "runtime" and rows["gh"]["kind"] == "tool"
    assert rows["protobuf"]["kind"] == "lib" and rows["protobuf"]["used_by"] == ["mysql@8.4"] and not rows["protobuf"]["on_request"]
    assert rows["mysql@8.4"]["kind"] == "app" and rows["mysql@8.4"]["pinned"] and rows["mysql@8.4"]["latest"] == ""
    assert rows["iterm2"]["cask"] and rows["iterm2"]["kind"] == "app" and rows["iterm2"]["latest"] == "3.7"
    assert [r["kind"] for r in uc.inventory_items(info, {"mailpit"}, {"gh"}, set())] == sorted([r["kind"] for r in rows.values()], key=uc.INV_KINDS.index)


def test_update_brew_versions_uses_active_keg_while_cleanup_deferred(monkeypatch):
    """Real regression: cleanup postponed -> `brew list --versions` = 'mailpit 1.35.1 1.35.0'. The last column (the old keg)
    made apply decide that 'nothing was upgraded', so linkage and restart were skipped."""
    from types import SimpleNamespace

    from labcli import services, update

    monkeypatch.setattr(services, "sh", lambda cmd, **kw: SimpleNamespace(stdout="mailpit 1.35.1 1.35.0\n", stderr="", returncode=0))
    monkeypatch.setattr(services.os.path, "realpath", lambda p: "/x/Cellar/mailpit/1.35.1")
    assert update.brew_versions() == {"mailpit": "1.35.1"}


def test_dry_run_dependency_section_counts_as_extra_change():
    """Real regression: `brew upgrade --dry-run mycli` pulls in cryptography 50 -> 51 (major) in the part
    '==> Would upgrade 1 dependency:'. That part used to be ignored, so the plan mentioned only mycli."""
    out = uc.parse_dry_run("==> Would upgrade 1 dependency:\ncryptography 50.0.2_2 -> 51.0.1\n==> Would upgrade 1 requested outdated package\nmycli 2.32.1 -> 2.33.2 (104.3MB)\n")
    assert [r["name"] for r in out["requested"]] == ["mycli"]
    assert out["dependents"] == [{"name": "cryptography", "from": "50.0.2_2", "to": "51.0.1"}]


def test_mise_attestation_failure_suggests_updating_mise():
    """Real regression: mise 2026.11.14 refuses pnpm 12.29 (a new signer identity). The suggestion must appear."""
    err = "mise ERROR Failed to install aqua:pnpm/pnpm@latest: GitHub artifact attestations verification failed: Verification failed"
    assert "Perbarui mise dulu" in update.mise_hint(err)
    assert update.mise_hint("mise ERROR network timeout") == ""
    assert update.mise_hint("") == ""


def test_mise_apply_prints_hint_only_on_failure(monkeypatch, capsys, tmp_path):
    mise = tmp_path / "mise"  # do not depend on a mise that happens to be installed on this machine
    mise.write_text("#!/bin/sh\n")
    mise.chmod(0o755)
    monkeypatch.setattr(update, "MISE", str(mise))
    err = "GitHub artifact attestations verification failed"
    monkeypatch.setattr(update, "stream_tee", lambda cmd: (1, err))
    with pytest.raises(SystemExit) as ex:
        update.apply(SimpleNamespace(target="mise:pnpm", dry_run=False, allow_pinned=False, allow_major=False))
    assert ex.value.code == 1
    assert "Perbarui mise dulu" in capsys.readouterr().out
    monkeypatch.setattr(update, "stream_tee", lambda cmd: (0, err))
    with pytest.raises(SystemExit) as ex:
        update.apply(SimpleNamespace(target="mise:pnpm", dry_run=False, allow_pinned=False, allow_major=False))
    assert ex.value.code == 0
    assert "Perbarui mise dulu" not in capsys.readouterr().out
