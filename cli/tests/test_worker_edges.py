"""Workers and cron jobs: edge cases that used to hit ANOTHER task, use the wrong program, or make the whole list unreadable."""

import plistlib

import pytest
import test_worker_matrix as twm
from labcli import launchd, worker

fake = twm.fake
quiet = twm.quiet
lab = twm.lab
_cmd = twm._cmd


# ---------------------------------------------------------------- target: only the one that is meant


@pytest.mark.parametrize("act", ["remove", "restart", "status", "logs"])
def test_action_on_a_gone_name_never_reaches_a_numbered_neighbour(quiet, act):
    """A second tab or a repeated click: `api` is already removed and the same request comes again. `api-2` is another worker, created separately."""
    _cmd(quiet, "worker", "api")
    _cmd(quiet, "worker", "api-2")
    lab("worker", "remove", "api")
    with pytest.raises(SystemExit):
        lab("worker", act, "api")
    assert worker.names("worker") == ["api-2"] and worker.label("worker", "api-2") in quiet.loaded


def test_procs_group_is_recognised_by_its_mark_not_by_its_name(quiet):
    _cmd(quiet, "worker", "api", "--procs", "2")
    _cmd(quiet, "worker", "api-7")  # a name that happens to look alike
    lab("worker", "remove", "api")
    assert worker.names("worker") == ["api-7"]


def _unmark(name):
    f = worker.plist_path("worker", name)
    p = launchd.unwrapped(plistlib.loads(f.read_bytes()))
    p.pop("LabGroup", None)
    f.write_bytes(plistlib.dumps(p))


def test_group_made_before_the_mark_existed_is_still_a_group(quiet):
    _cmd(quiet, "worker", "api", "--procs", "3")
    for i in (1, 2, 3):
        _unmark(f"api-{i}")
    lab("worker", "remove", "api")
    assert worker.names("worker") == []


def test_unmarked_neighbours_with_different_commands_are_not_a_group(quiet):
    lab("worker", "add", "mail-1", "--dir", quiet.dev / "app", "--cmd", "/bin/echo satu")
    lab("worker", "add", "mail-2", "--dir", quiet.dev / "app", "--cmd", "/bin/echo dua")
    with pytest.raises(SystemExit):
        lab("worker", "remove", "mail")
    assert worker.names("worker") == ["mail-1", "mail-2"]


# ---------------------------------------------------------------- list


@pytest.mark.parametrize("n", [23, 24, 25, 40])
def test_long_name_keeps_its_own_column(quiet, capsys, n):
    """The name column used to be exactly 24 characters: a longer name ran into its status, and the panel showed a name that never existed."""
    name = "a" * n
    _cmd(quiet, "worker", name)
    capsys.readouterr()
    lab("worker", "list")
    row = capsys.readouterr().out.splitlines()[1].split("\t")[0].split()
    assert row[:2] == [name, "jalan"]


def test_one_broken_plist_does_not_hide_every_other_task(quiet, capsys):
    _cmd(quiet, "worker", "api")
    worker.plist_path("worker", "rusak").write_bytes(b"\x00bukan plist")
    worker.DISABLED.mkdir(parents=True)
    worker.disabled_path("worker", "rusak2").write_bytes(b"")
    capsys.readouterr()
    lab("worker", "list")
    out = capsys.readouterr().out
    assert "api " in out and "rusak " in out and "rusak2" in out and "plist tidak terbaca" in out
    lab("worker", "remove", "rusak")
    lab("worker", "remove", "rusak2")
    assert worker.names("worker") == ["api"] and worker.disabled_names("worker") == [], "broken ones must be removable"


@pytest.mark.parametrize("text,want", [("last exit code = 0", "0"), ("last exit code = 1", "1"), ("last exit code = 78: EX_CONFIG", "78"), ("last exit code = (never exited)", "-")])
def test_exit_code_is_a_number(monkeypatch, text, want):
    monkeypatch.setattr(worker, "lc", lambda *a: twm._R(0, f"\tstate = running\n\tpid = 7\n\truns = 2\n\t{text}\n"))
    assert worker.info("job", "x")[2] == want


# ---------------------------------------------------------------- PHP version and folder


@pytest.mark.parametrize("prog", ["php artisan queue:work", "composer run jobs", "/bin/echo x"])
def test_php_version_that_is_not_installed_is_refused(quiet, prog, capsys):
    """PATH used to fall back to the default php: a worker that was asked to use 8.2 silently ran with another version."""
    twm._exe(quiet.tmp / "bin/composer")
    with pytest.raises(SystemExit):
        lab("worker", "add", "api", "--dir", quiet.dev / "app", "--php", "8.2", "--cmd", prog)
    assert "PHP 8.2 belum terpasang" in capsys.readouterr().err and worker.names("worker") == []


def test_installed_php_version_is_the_one_that_runs(quiet):
    lab("worker", "add", "api", "--dir", quiet.dev / "app", "--php", "8.4", "--cmd", "php artisan queue:work")
    p = launchd.unwrapped(plistlib.loads(worker.plist_path("worker", "api").read_bytes()))
    assert p["ProgramArguments"][0] == str(quiet.tmp / "php8.4/bin/php")


def test_macpanel_folder_behind_a_symlink_is_accepted(quiet, monkeypatch, tmp_path):
    """~/MacPanel moved to another disk through a symlink: the panel sends the real path, so the root has to be compared as a real path too."""
    link = tmp_path / "MacPanelLink"
    link.symlink_to(quiet.dev)
    monkeypatch.setattr(worker, "DEV_ROOT", link)
    lab("worker", "add", "api", "--dir", quiet.dev / "app", "--cmd", "/bin/echo x")
    lab("job", "add", "api", "--cmd", "/bin/echo x", "--every", "5m")  # without --dir = the root of wwwroot
    p = launchd.unwrapped(plistlib.loads(worker.plist_path("worker", "api").read_bytes()))
    worker.save_disabled("worker", "toko", dict(p, Label="com.lab.worker.toko"))
    lab("worker", "enable", "toko")
    assert worker.names("worker") == ["api", "toko"]
    with pytest.raises(SystemExit):
        lab("worker", "add", "luar", "--dir", tmp_path, "--cmd", "/bin/echo x")


# ---------------------------------------------------------------- a removal that did not finish


def test_remove_reports_a_job_that_launchd_still_holds(quiet, monkeypatch, capsys):
    _cmd(quiet, "worker", "api")
    real = quiet.run

    def run(cmd, **kw):
        if list(cmd)[:2] == ["launchctl", "bootout"]:
            return twm._R(1, "", "Boot-out failed: 1: Operation not permitted")
        return real(cmd, **kw)

    monkeypatch.setattr(worker, "subprocess", twm.types.SimpleNamespace(run=run))
    with pytest.raises(SystemExit) as e:
        lab("worker", "remove", "api")
    o = capsys.readouterr()
    assert e.value.code == 1 and "masih berjalan" in o.err and "Operation not permitted" in o.err and "dihapus: api" not in o.out
    assert worker.names("worker") == ["api"], "must stay visible so that it can be tried again"


def test_group_removal_continues_past_a_stuck_member_and_reports_it(quiet, monkeypatch, capsys):
    _cmd(quiet, "worker", "api", "--procs", "3")
    real = quiet.run

    def run(cmd, **kw):
        if list(cmd)[:2] == ["launchctl", "bootout"] and str(cmd[-1]).endswith("api-2"):
            return twm._R(1, "", "Boot-out failed: 1: Operation not permitted")
        return real(cmd, **kw)

    monkeypatch.setattr(worker, "subprocess", twm.types.SimpleNamespace(run=run))
    with pytest.raises(SystemExit) as e:
        lab("worker", "remove", "api")
    assert e.value.code == 1 and "api-2" in capsys.readouterr().err
    assert worker.names("worker") == ["api-2"]


def test_removing_an_unloaded_task_still_works(quiet):
    _cmd(quiet, "worker", "api")
    quiet.loaded.clear()
    lab("worker", "remove", "api")
    assert worker.names("worker") == []
