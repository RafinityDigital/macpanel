"""Restored workers and cron jobs: stored switched off outside LaunchAgents, and turned on only by `macpanel worker|job enable`."""

import plistlib
import subprocess
from types import SimpleNamespace

import pytest
from labcli import worker


@pytest.fixture
def box(tmp_path, monkeypatch):
    dev = (tmp_path / "wwwroot").resolve()
    (dev / "toko").mkdir(parents=True)
    calls = []
    monkeypatch.setattr(worker, "DEV_ROOT", dev)
    for n in ("AGENTS", "LOGS", "SCRIPTS", "DISABLED"):
        monkeypatch.setattr(worker, n, tmp_path / n.lower())
    monkeypatch.setattr(worker, "lc", lambda *a: calls.append(a) or subprocess.CompletedProcess(a, 1 if a[0] == "print" else 0, "", ""))
    monkeypatch.setattr(worker, "lint_plist", lambda f: "")
    return SimpleNamespace(dev=dev, calls=calls, tmp=tmp_path)


def saved(box, kind="worker", **kw):
    p = {"Label": f"com.lab.{kind}.toko", "ProgramArguments": ["/bin/echo", "hai"], "WorkingDirectory": str(box.dev / "toko"), "EnvironmentVariables": {"PATH": "/bin"}, "LabType": "cmd"}
    p.update(KeepAlive=True, RunAtLoad=True) if kind == "worker" else p.update(StartInterval=60, LabSchedule="every 1m")
    p.update(kw)
    worker.save_disabled(kind, "toko", p)
    return p


def act(kind, name, **kw):
    return worker.run(kind, SimpleNamespace(act=name, name="toko", n=5, **kw))


def test_a_saved_task_is_listed_as_off_and_launchd_is_not_told(box, capsys):
    saved(box)
    assert not worker.AGENTS.exists() and box.calls == []
    assert worker.DISABLED.stat().st_mode & 0o077 == 0 and next(worker.DISABLED.iterdir()).stat().st_mode & 0o077 == 0
    act("worker", "list")
    row = capsys.readouterr().out.splitlines()[1]
    assert row.split()[:4] == ["toko", "nonaktif", "-", "-"] and "/bin/echo" in row


def test_enable_moves_it_into_launchagents_once(box, capsys):
    saved(box, "job")
    act("job", "enable")
    f = worker.AGENTS / "com.lab.job.toko.plist"
    assert plistlib.loads(f.read_bytes())["StartInterval"] == 60 and not list(worker.DISABLED.iterdir())
    assert any(c[0] == "bootstrap" for c in box.calls)
    with pytest.raises(SystemExit):
        act("job", "enable")


def test_enable_never_replaces_an_existing_task(box):
    saved(box)
    worker.AGENTS.mkdir()
    f = worker.AGENTS / "com.lab.worker.toko.plist"
    f.write_bytes(b"milik lain")
    with pytest.raises(SystemExit):
        act("worker", "enable")
    assert f.read_bytes() == b"milik lain" and list(worker.DISABLED.iterdir())
    with pytest.raises(FileExistsError):
        worker.save_disabled("worker", "toko", {})


@pytest.mark.parametrize("broken", [{"WorkingDirectory": "/tidak/ada"}, {"WorkingDirectory": "/"}, {"ProgramArguments": ["/tidak/ada/php", "artisan"]}])
def test_enable_explains_what_is_missing_and_keeps_the_task(box, broken, capsys):
    saved(box, **broken)
    with pytest.raises(SystemExit):
        act("worker", "enable")
    assert "macpanel:" in capsys.readouterr().err and list(worker.DISABLED.iterdir()) and not worker.AGENTS.exists()


def test_a_failed_start_keeps_the_task_and_its_script(box, monkeypatch):
    saved(box, "job", LabType="shell", LabScript=str(worker.SCRIPTS / "toko.sh"), ProgramArguments=["/bin/sh", str(worker.SCRIPTS / "toko.sh")], _script_text="echo hai")
    ok = worker.lc
    monkeypatch.setattr(worker, "lc", lambda *a: subprocess.CompletedProcess(a, 5, "", "gagal"))
    with pytest.raises(SystemExit):
        act("job", "enable")
    assert list(worker.DISABLED.iterdir()) and not (worker.SCRIPTS / "toko.sh").exists() and not list(worker.AGENTS.iterdir())
    monkeypatch.setattr(worker, "lc", ok)
    act("job", "enable")
    assert (worker.SCRIPTS / "toko.sh").read_text() == "echo hai\n"


def test_remove_works_on_a_task_that_was_never_enabled(box):
    saved(box)
    act("worker", "remove")
    assert not list(worker.DISABLED.iterdir())
