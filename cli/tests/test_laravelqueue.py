"""macpanel laravel queue: the same error once, only the log of the project itself, and only ids that can be a job."""

import json
from types import SimpleNamespace

import pytest
from labcli import laravelqueue as Q


@pytest.fixture
def proj(tmp_path, monkeypatch):
    d = tmp_path.resolve() / "situs"
    (d / "storage/logs").mkdir(parents=True)
    monkeypatch.setattr(Q, "laravel", lambda site: (d, "8.4"))
    monkeypatch.setattr(Q, "php_binary", lambda v: "/bin/echo")
    monkeypatch.setattr(Q.projects, "projects", lambda: [{"site": "situs", "queue": {"workers": ["situs-queue"], "state": "present"}}])
    return d


LOG = """[2026-01-02 03:04:05] local.ERROR: Order 12 not found {"exception":"[object] (Exception(code: 0): x at /a.php:1)
[stacktrace]
#0 /a.php(1): rahasia()
"}
[2026-01-02 03:04:06] local.INFO: biasa
[2026-01-02 03:05:00] production.CRITICAL: Disk full
[2026-01-02 03:06:00] local.ERROR: Order 99 not found {"email":"rahasia@contoh.id","exception":"x"}
"""


def test_the_same_error_once_newest_first(proj):
    (proj / "storage/logs/laravel.log").write_text(LOG)
    got = Q.errors(proj)
    assert [(e["text"], e["n"], e["level"]) for e in got] == [("Order 99 not found", 2, "error"), ("Disk full", 1, "critical")]
    assert "rahasia" not in json.dumps(got) and got[0]["at"] > got[1]["at"] > 0


def test_times_are_read_in_the_zone_of_the_app(proj):
    (proj / "storage/logs/laravel.log").write_text(LOG)
    assert Q.errors(proj, Q.zone("UTC"))[1]["at"] == 1767323100  # 2026-01-02 03:05:00 UTC
    assert Q.errors(proj, Q.zone("Asia/Jakarta"))[1]["at"] == 1767323100 - 7 * 3600
    assert Q.zone("../../etc/passwd") is None and Q.zone("Mars/Olympus") is None


def test_a_log_that_leads_out_of_the_project_is_not_read(proj, tmp_path):
    (tmp_path / "lain.log").write_text(LOG)
    (proj / "storage/logs/laravel.log").symlink_to(tmp_path / "lain.log")
    assert Q.errors(proj) == []


def test_no_packages_is_said_without_running_the_project(proj, capsys, monkeypatch):
    monkeypatch.setattr(Q.subprocess, "run", lambda *a, **k: pytest.fail("the project must not run"))
    Q.show("situs")
    d = json.loads(capsys.readouterr().out)
    assert (d["error"], d["workers"], d["failed"], d["errors"]) == ("vendor", ["situs-queue"], [], [])


def test_output_of_the_project_itself_does_not_confuse_it(proj, monkeypatch):
    out = 'halo dari proyek\nLABQUEUE {"total": 3, "error": ""}\n'
    monkeypatch.setattr(Q.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=out, stderr="", returncode=0))
    assert Q.probe(proj, "8.4")["total"] == 3
    monkeypatch.setattr(Q.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="Fatal error", stderr="", returncode=255))
    assert Q.probe(proj, "8.4") == {"error": "boot"}


def test_commands(proj, monkeypatch, capsys):
    ran = []
    monkeypatch.setattr(Q.subprocess, "run", lambda c, **k: ran.append(c[2:-2]) or SimpleNamespace(stdout="", stderr="", returncode=0))
    uid = "0b0e8c9a-1111-4222-8333-0123456789ab"
    Q.act("situs", "retry", ["5", uid])
    Q.act("situs", "retry", [])
    Q.act("situs", "forget", ["5", "6"])
    Q.act("situs", "forget", [])
    assert ran == [["queue:retry", "5", uid], ["queue:retry", "all"], ["queue:forget", "5"], ["queue:forget", "6"], ["queue:flush"]]


@pytest.mark.parametrize("bad", ["all", "--queue=x", "5;id", "", "range=1-9"])
def test_other_words_are_refused(proj, bad, monkeypatch):
    monkeypatch.setattr(Q.subprocess, "run", lambda *a, **k: pytest.fail("must not run"))
    with pytest.raises(SystemExit):
        Q.act("situs", "retry", [bad])


def test_a_refusal_of_artisan_is_passed_on(proj, monkeypatch, capsys):
    monkeypatch.setattr(Q.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="", stderr="baris\nNo such table\n", returncode=1))
    with pytest.raises(SystemExit):
        Q.act("situs", "retry", [])
    assert "No such table" in capsys.readouterr().err
