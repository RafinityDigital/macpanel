"""macpanel support: until when the installed versions get fixes."""

import datetime
import json

import pytest
from labcli import support as U

TODAY = datetime.date(2026, 12, 28)


def test_the_shipped_table_is_complete_and_has_real_dates():
    t = U.table()
    assert set(t["kinds"]) == set(U.NAMES)
    for kind, rows in t["kinds"].items():
        assert rows, kind
        for c, r in rows.items():
            assert set(r) == {"support", "eol"}, (kind, c)
            for v in r.values():
                assert v == "" or datetime.date.fromisoformat(v)


@pytest.mark.parametrize("version, want", [("8.4.29", "8.4"), ("24.1.0", "24"), ("17.12", "17"), ("v10.50.0", "10"), ("9.9.9", None), ("", None), ("dev-main", None)])
def test_which_row_belongs_to_a_version(version, want):
    assert U.cycle(version, {"8.4": {}, "24": {}, "17": {}, "10": {}}) == want


@pytest.mark.parametrize(
    "eol, support, want",
    [
        ("2026-12-27", "", ("ended", -1)),
        ("2026-12-28", "", ("soon", 0)),  # the last day still counts
        ("2027-03-28", "2026-01-01", ("soon", 90)),
        ("2027-03-29", "2026-01-01", ("security", 91)),
        ("2029-12-31", "2027-12-31", ("ok", 1099)),
        ("", "", ("ok", None)),
    ],
)
def test_state(eol, support, want):
    assert U.state(eol, support, TODAY) == want


def test_unknown_versions_are_left_out_and_the_urgent_ones_come_first(monkeypatch):
    monkeypatch.setattr(
        U,
        "table",
        lambda: {
            "made": "2026-12-01",
            "kinds": {"php": {"8.2": {"support": "", "eol": "2026-12-31"}, "8.5": {"support": "", "eol": "2029-12-31"}}, "laravel": {"10": {"support": "", "eol": "2025-02-04"}}},
        },
    )
    monkeypatch.setattr(U, "installed", lambda: [("php", "8.5.1", []), ("php", "9.0.0", ["x"]), ("php", "8.2.3", ["shop"]), ("laravel", "10.5.0", ["~/shop"]), ("ruby", "3.0", [])])
    got = U.rows(TODAY)
    assert [(r["name"], r["cycle"], r["state"], r["days"]) for r in got["rows"]] == [("Laravel", "10", "ended", -692), ("PHP", "8.2", "soon", 3), ("PHP", "8.5", "ok", 1099)]


def test_laravel_version_from_a_lock_file(tmp_path):
    p = tmp_path / "composer.lock"
    p.write_text(json.dumps({"packages": [{"name": "x/y", "version": "1"}, {"name": "laravel/framework", "version": "v10.50.0"}]}))
    assert U.framework(p) == "10.50.0"
    for bad in ("", "[]", '{"packages": [1]}', '{"packages": [{"name": "laravel/framework"}]}'):
        p.write_text(bad)
        assert U.framework(p) == ""
    assert U.framework(tmp_path / "none") == ""


def test_the_version_of_a_formula_comes_from_its_link(tmp_path):
    (tmp_path / "Cellar/php/8.5.14_1").mkdir(parents=True)
    (tmp_path / "opt").symlink_to(tmp_path / "Cellar/php/8.5.14_1")
    assert U.cellar(tmp_path / "opt") == "8.5.14"
    assert U.cellar(tmp_path / "none") == ""
