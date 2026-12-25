import os
from types import SimpleNamespace

import pytest
from labcli import core, php, update


def keg(tmp_path, opt_name, cellar_name, formula="php"):
    cellar = tmp_path / "Cellar" / formula / cellar_name
    cellar.mkdir(parents=True, exist_ok=True)
    opt = tmp_path / "opt"
    opt.mkdir(exist_ok=True)
    link = opt / opt_name
    if link.is_symlink():
        link.unlink()
    link.symlink_to(cellar)
    return str(opt)


def test_latest_series_follows_the_php_formula_symlink(tmp_path):
    opt = keg(tmp_path, "php", "8.6.0")
    assert core.latest_php_series(opt) == "8.6"
    keg(tmp_path, "php", "8.7.1")
    assert core.latest_php_series(opt) == "8.7"
    assert core.latest_php_series(str(tmp_path / "kosong")) is None


def test_phps_includes_base_installed_versioned_and_latest_sorted_numerically(tmp_path):
    opt = keg(tmp_path, "php", "8.10.0")
    keg(tmp_path, "php@8.6", "8.6.2", "php@8.6")
    got = core.phps(opt)
    assert got == ["8.2", "8.3", "8.4", "8.5", "8.6", "8.10"]
    assert core.phps(str(tmp_path / "kosong")) == ["8.2", "8.3", "8.4", "8.5"]


def test_formula_names_old_series_php_at_and_only_latest_series_php(tmp_path):
    opt = keg(tmp_path, "php", "8.6.0")
    assert core.formula("8.6", opt) == "php"
    assert core.formula("8.5", opt) == "php@8.5"
    assert core.formula("8.3", opt) == "php@8.3"
    keg(tmp_path, "php@8.5", "8.5.13", "php@8.5")
    assert core.formula("8.5", opt) == "php@8.5"
    keg(tmp_path, "php@8.6", "8.6.0", "php@8.6")  # the series Homebrew split off after 8.7 was released
    keg(tmp_path, "php", "8.7.0")
    assert core.formula("8.6", opt) == "php@8.6" and core.formula("8.7", opt) == "php"


def test_stale_series_are_old_kegs_still_in_cellar_php(tmp_path):
    opt = keg(tmp_path, "php", "8.5.12_1")
    keg(tmp_path, "php", "8.6.0")
    assert php.stale_series(tmp_path / "Cellar", opt) == ["8.5"]
    assert php.stale_series(tmp_path / "Cellar", keg(tmp_path, "php", "8.5.12_1")) == ["8.6"]
    assert php.stale_series(tmp_path / "tidak-ada", opt) == []


@pytest.fixture
def rot(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(php, "stale_series", lambda *a, **k: ["8.5"])
    monkeypatch.setattr(php, "latest_php_series", lambda *a, **k: "8.6")
    monkeypatch.setattr(php, "prepare_fpm", lambda v, etc=None: calls.append(["prepare", v]) or [])
    monkeypatch.setattr(php, "stream", lambda cmd, **kw: calls.append(list(map(str, cmd))) or 0)
    monkeypatch.setattr(php, "sh", lambda cmd, **kw: calls.append(list(map(str, cmd))) or SimpleNamespace(stdout="php started me\n", stderr="", returncode=0))
    monkeypatch.setattr(php.time, "sleep", lambda s: None)
    monkeypatch.setattr(php.Path, "exists", lambda self: True)
    return calls


def mutating(calls):
    return [c for c in calls if c and (c[1:2] in (["install"], ["upgrade"]) or c[1:3] in (["services", "stop"], ["services", "restart"], ["services", "start"]) or c[0] == "prepare")]


def idx(calls, *start):
    return next(i for i, c in enumerate(calls) if c[: len(start)] == list(start))


def test_rotate_installs_old_series_before_stopping_anything(rot):
    php.rotate(SimpleNamespace(dry_run=False))
    assert idx(rot, "prepare", "8.5") < idx(rot, "prepare", "8.6")
    stop = idx(rot, "/opt/homebrew/bin/brew", "services", "stop", "php")
    r85 = idx(rot, "/opt/homebrew/bin/brew", "services", "restart", "php@8.5")
    r86 = idx(rot, "/opt/homebrew/bin/brew", "services", "restart", "php")
    assert stop < r85 < r86


def test_rotate_dry_run_changes_nothing(rot):
    php.rotate(SimpleNamespace(dry_run=True))
    assert mutating(rot) == []


def test_rotate_with_nothing_stale_is_a_noop(rot, monkeypatch, capsys):
    monkeypatch.setattr(php, "stale_series", lambda *a, **k: [])
    php.rotate(SimpleNamespace(dry_run=False))
    assert mutating(rot) == [] and "tidak ada seri lama" in capsys.readouterr().out


def test_rotate_install_failure_stops_before_touching_running_services(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(php, "stale_series", lambda *a, **k: ["8.5"])
    monkeypatch.setattr(php, "latest_php_series", lambda *a, **k: "8.6")
    monkeypatch.setattr(php, "stream", lambda cmd, **kw: calls.append(list(map(str, cmd))) or 1)
    monkeypatch.setattr(php, "sh", lambda cmd, **kw: calls.append(list(map(str, cmd))) or SimpleNamespace(stdout="php started\n", stderr="", returncode=0))
    monkeypatch.setattr(php.time, "sleep", lambda s: None)
    monkeypatch.setattr(php.Path, "exists", lambda self: False)
    with pytest.raises(SystemExit):
        php.rotate(SimpleNamespace(dry_run=False))
    assert not any(c[1:3] == ["services", "stop"] for c in calls)


# ---- apply newver / pin


def ns(target, dry=False, off=False):
    return SimpleNamespace(target=target, dry_run=dry, allow_pinned=False, off=off)


@pytest.fixture
def ap(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(update, "ROOT", tmp_path)
    monkeypatch.setattr(update, "OPS", tmp_path / "server")
    monkeypatch.setattr(update, "stream", lambda cmd, **kw: calls.append(list(map(str, cmd))) or 0)
    monkeypatch.setattr(update, "sh", lambda cmd, **kw: calls.append(list(map(str, cmd))) or SimpleNamespace(stdout="composer\ngh\nnginx\n", stderr="", returncode=0))
    return calls


@pytest.mark.parametrize("t", ["newver:mise:ruby@3", "newver:mise:node@", "newver:mise:node@26; id", "newver:mise:python@3.x", "newver:other:x", "newver:", "newver:mise", "newver:mise:../x@1"])
def test_newver_bad_targets_refused(ap, t):
    with pytest.raises(SystemExit):
        update.apply(ns(t))
    assert ap == []


def test_newver_mise_installs_side_by_side_and_never_sets_default(ap):
    update.apply(ns("newver:mise:python@3.15"))
    assert ap[0][1:] == ["install", "python@3.15"]
    assert not any("use" in c or "uninstall" in c for c in ap)


def test_newver_mise_dry_run_touches_nothing(ap):
    update.apply(ns("newver:mise:python@3.15", dry=True))
    assert ap == []


def test_newver_php_only_for_a_series_that_is_really_offered(ap, monkeypatch):
    monkeypatch.setattr(update, "collect_brew", lambda: ([], set()))
    with pytest.raises(SystemExit):
        update.apply(ns("newver:php:8.9"))
    assert ap == []


def test_newver_php_backs_up_upgrades_then_rotates(ap, monkeypatch):
    row = dict(kind="newver", source="homebrew", name="PHP 8.7", formula="php", target="newver:php:8.7", **{"from": "8.6.0", "to": "8.7.0"})
    monkeypatch.setattr(update, "brew_graph", dict)
    monkeypatch.setattr(update, "dry_run_read", lambda n: (dict(requested=[dict(name="php")], dependents=[], pinned_skipped=[], current=[], installs=[]), ""))
    monkeypatch.setattr(update, "backup_state", lambda: dict(ok=True, loc="", last=2**40))
    monkeypatch.setattr(update, "collect_brew", lambda: ([row], set()))
    seen = []
    monkeypatch.setattr(update.phpmod, "rotate", lambda a: seen.append(a.dry_run))
    update.apply(ns("newver:php:8.7"))
    assert any("backup.sh" in " ".join(c) for c in ap) and ["/opt/homebrew/bin/brew", "upgrade", "--formula", "php"] in ap and seen == [False]


def test_pin_and_unpin_only_installed_valid_names(ap):
    update.apply_pin(ns("composer"))
    assert ["/opt/homebrew/bin/brew", "pin", "composer"] in ap
    update.apply_pin(ns("composer", off=True))
    assert ["/opt/homebrew/bin/brew", "unpin", "composer"] in ap
    ap.clear()
    for bad in ("tidak-ada", "x;id", "../x", "", "A"):
        with pytest.raises(SystemExit):
            update.apply_pin(ns(bad))
    assert not any(c[1:2] in (["pin"], ["unpin"]) for c in ap)


def test_os_environ_not_needed():
    assert os.path.isdir("/")


def test_explicit_php_at_wins_even_when_php_formula_is_the_same_series(tmp_path):
    opt = keg(tmp_path, "php", "8.5.12")
    keg(tmp_path, "php@8.5", "8.5.13", "php@8.5")
    assert core.formula("8.5", opt) == "php@8.5"


def test_series_below_minimum_are_never_listed(tmp_path):
    opt = keg(tmp_path, "php", "8.6.0")
    keg(tmp_path, "php@8.1", "8.1.30", "php@8.1")
    keg(tmp_path, "php@7.4", "7.4.33", "php@7.4")
    assert "8.1" not in core.phps(opt) and "7.4" not in core.phps(opt)
    cellar = tmp_path / "Cellar/php/8.1.30"
    cellar.mkdir(parents=True)
    assert "8.1" not in php.stale_series(tmp_path / "Cellar", opt)


def test_pin_rejects_bad_name_even_if_it_appears_installed(monkeypatch):
    monkeypatch.setattr(update, "sh", lambda cmd, **kw: SimpleNamespace(stdout="x;id\nA\n", stderr="", returncode=0))
    for bad in ("x;id", "A"):
        with pytest.raises(SystemExit):
            update.apply_pin(ns(bad))


def test_rotate_skips_series_already_running_as_versioned_formula(rot, monkeypatch, capsys):
    monkeypatch.setattr(php, "_started", lambda name: name == "php@8.5")
    php.rotate(SimpleNamespace(dry_run=False))
    assert mutating(rot) == [] and "sudah berdampingan" in capsys.readouterr().out


def test_service_catalog_php_rows_follow_detected_versions(monkeypatch):
    from labcli import services

    monkeypatch.setattr(services, "phps", lambda: ["8.2", "8.5", "8.6", "8.10"])
    monkeypatch.setattr(services, "formula", lambda v: "php" if v == "8.10" else f"php@{v}")
    rows = services.php_entries()
    assert [r["id"] for r in rows] == ["php-8.2", "php-8.5", "php-8.6", "php-8.10"]
    assert [r["name"] for r in rows] == ["php@8.2", "php@8.5", "php@8.6", "php"]
    assert rows[3]["sock"].endswith("php-fpm-dev-8.10.sock") and all(r["group"] == "PHP" for r in rows)


def test_live_catalog_has_no_duplicate_ids_and_one_row_per_php_series():
    from labcli import services

    ids = [c["id"] for c in services.CATALOG]
    assert len(ids) == len(set(ids))
    assert [c["id"] for c in services.CATALOG if c["group"] == "PHP"] == [f"php-{v}" for v in core.phps()]


def test_homebrew_alias_php_at_latest_is_not_a_versioned_formula(tmp_path):
    opt = keg(tmp_path, "php", "8.6.0")
    (tmp_path / "opt" / "php@8.6").symlink_to(tmp_path / "Cellar" / "php" / "8.6.0")  # alias made by Homebrew
    assert core.formula("8.6", opt) == "php"
    keg(tmp_path, "php@8.5", "8.5.13", "php@8.5")
    assert core.formula("8.5", opt) == "php@8.5"


def test_brew_versions_picks_active_keg_when_old_ones_linger(monkeypatch, tmp_path):
    from labcli import services

    monkeypatch.setattr(services, "sh", lambda cmd, **kw: SimpleNamespace(stdout="php 8.6.0 8.5.12_1\nnginx 1.31.10\n", stderr="", returncode=0))
    monkeypatch.setattr(services.os.path, "realpath", lambda p: "/x/Cellar/php/8.6.0" if p.endswith("/php") else "/x/Cellar/nginx/1.31.10")
    assert services.brew_versions() == {"php": "8.6.0", "nginx": "1.31.10"}
