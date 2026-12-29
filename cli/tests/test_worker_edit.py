"""macpanel worker|job edit, disable, show, and `macpanel sys tasks`: an edit changes only what was asked, a failed one leaves everything as it was."""

import json
import plistlib

import pytest
import test_worker_matrix as twm
from labcli import cli, launchd, worker

fake = twm.fake
quiet = twm.quiet
lab = twm.lab
_cmd = twm._cmd


def plist(kind, name, on=True):
    return launchd.unwrapped(plistlib.loads((worker.plist_path if on else worker.disabled_path)(kind, name).read_bytes()))


def show(capsys, kind, name):
    capsys.readouterr()
    lab(kind, "show", name)
    return json.loads(capsys.readouterr().out)


def shell(f, kind="worker", name="toko", text="echo satu", *extra):
    lab(kind, "add", name, "--dir", f.dev / "app", "--type", "shell", "--script-stdin", *(extra or (() if kind == "worker" else ("--every", "5m"))), stdin=text)


# ---------------------------------------------------------------- show


def test_show_gives_back_what_was_typed(quiet, capsys):
    lab("job", "add", "malam", "--dir", quiet.dev / "app", "--php", "8.4", "--cmd", "php artisan report:send --day=1", "--at", "03:30", "--env", "APP_MODE=night")
    d = show(capsys, "job", "malam")
    assert (d["name"], d["type"], d["cmd"], d["php"], d["schedule"]) == ("malam", "cmd", "php artisan report:send --day=1", "8.4", "30 03 * * *")
    assert d["env"] == ["APP_MODE"] and "night" not in json.dumps(d), "a value can be a secret"
    assert d["dir"] == str(quiet.dev / "app") and d["members"] == [{"name": "malam", "on": True}]


def test_show_keeps_a_path_that_was_typed_in_full(quiet, capsys):
    """`node` from another folder than the one PATH finds: shortening it would run another program after the next edit."""
    other = quiet.tmp / "lain/node"
    twm._exe(other)
    lab("worker", "add", "api", "--dir", quiet.dev / "app", "--cmd", f"{other} server.js")
    assert show(capsys, "worker", "api")["cmd"] == f"{other} server.js"


@pytest.mark.parametrize("ask", ["antre", "antre-1", "antre-2"])
def test_show_answers_for_the_whole_procs_group(quiet, capsys, ask):
    _cmd(quiet, "worker", "antre", "--procs", "2")
    _cmd(quiet, "worker", "antre-9")  # looks alike, is another worker
    d = show(capsys, "worker", ask)
    assert d["name"] == "antre" and d["procs"] == 2 and [m["name"] for m in d["members"]] == ["antre-1", "antre-2"]


def test_show_reads_the_script(quiet, capsys):
    shell(quiet, text="cd app\necho hai")
    d = show(capsys, "worker", "toko")
    assert d["type"] == "shell" and d["script"] == "cd app\necho hai\n" and d["cmd"] == ""


# ---------------------------------------------------------------- edit


def test_edit_changes_only_what_was_given(quiet):
    lab("job", "add", "malam", "--dir", quiet.dev / "app", "--php", "8.4", "--cmd", "php artisan a", "--at", "03:30", "--env", "APP_MODE=night")
    old = plist("job", "malam")
    lab("job", "edit", "malam", "--cmd", "php artisan b --force")
    new = plist("job", "malam")
    assert new["ProgramArguments"] == [str(quiet.tmp / "php8.4/bin/php"), "artisan", "b", "--force"]
    assert {k: v for k, v in new.items() if k != "ProgramArguments"} == {k: v for k, v in old.items() if k != "ProgramArguments"}
    assert worker.label("job", "malam") in quiet.loaded


@pytest.mark.parametrize(
    "args,key,want",
    [
        (["--every", "10m"], "StartInterval", 600),
        (["--at", "04:15"], "StartCalendarInterval", {"Hour": 4, "Minute": 15}),
        (["--cron", "@reboot"], "RunAtLoad", True),
    ],
)
def test_edit_replaces_the_whole_schedule(quiet, args, key, want):
    lab("job", "add", "malam", "--dir", quiet.dev / "app", "--cmd", "/bin/echo x", "--at", "03:30")
    lab("job", "edit", "malam", *args)
    p = plist("job", "malam")
    assert p[key] == want
    assert len([k for k in ("StartInterval", "StartCalendarInterval", "RunAtLoad") if k in p]) == 1, "the old schedule must not run next to the new one"


def test_a_schedule_the_cli_cannot_write_survives_an_edit(quiet):
    """StartInterval in seconds from a task made by hand or by an old version, without the LabSchedule note."""
    lab("job", "add", "malam", "--dir", quiet.dev / "app", "--cmd", "/bin/echo x", "--every", "5m")
    f = worker.plist_path("job", "malam")
    p = launchd.unwrapped(plistlib.loads(f.read_bytes()))
    del p["LabSchedule"]
    p["StartInterval"] = 90
    f.write_bytes(plistlib.dumps(p | {"SoftResourceLimits": {"NumberOfFiles": 4096}, "EnvironmentVariables": p["EnvironmentVariables"] | {"DSN": "mysql://u:p w@h"}}))
    lab("job", "edit", "malam", "--cmd", "/bin/echo y")
    p = plist("job", "malam")
    assert p["StartInterval"] == 90 and p["ProgramArguments"][1] == "y"
    assert p["SoftResourceLimits"] == {"NumberOfFiles": 4096} and p["EnvironmentVariables"]["DSN"] == "mysql://u:p w@h"


def test_edit_the_number_of_processes(quiet):
    _cmd(quiet, "worker", "antre")
    lab("worker", "edit", "antre", "--procs", "3")
    assert worker.names("worker") == ["antre-1", "antre-2", "antre-3"] and all(plist("worker", n)["LabGroup"] == "antre" for n in worker.names("worker"))
    lab("worker", "edit", "antre-2", "--procs", "1")  # any member stands for the group
    assert worker.names("worker") == ["antre"] and "LabGroup" not in plist("worker", "antre")
    assert quiet.loaded == {worker.label("worker", "antre")}


@pytest.mark.parametrize("procs", ["0", "9"])
def test_edit_refuses_a_wrong_number_of_processes(quiet, procs):
    _cmd(quiet, "worker", "antre")
    if procs == "0":
        lab("worker", "edit", "antre", "--procs", procs)  # 0 = not given
        assert worker.names("worker") == ["antre"]
        return
    with pytest.raises(SystemExit):
        lab("worker", "edit", "antre", "--procs", procs)
    assert worker.names("worker") == ["antre"]


def test_edit_never_takes_over_the_name_of_another_worker(quiet, capsys):
    _cmd(quiet, "worker", "antre")
    _cmd(quiet, "worker", "antre-2")
    before = {n: plist("worker", n) for n in worker.names("worker")}
    with pytest.raises(SystemExit):
        lab("worker", "edit", "antre", "--procs", "2")
    assert "antre-2" in capsys.readouterr().err and {n: plist("worker", n) for n in worker.names("worker")} == before
    assert not quiet.ops("bootout"), "a refusal must come before anything is stopped"


@pytest.mark.parametrize("wrong", [["--dir", "/"], ["--cmd", "tidakada x"], ["--php", "8.2"], ["--type", "url"], ["--type", "shell"]])
def test_a_wrong_edit_is_refused_before_anything_is_stopped(quiet, wrong):
    lab("worker", "add", "api", "--dir", quiet.dev / "app", "--cmd", "php artisan queue:work")
    before = plist("worker", "api")
    with pytest.raises(SystemExit):
        lab("worker", "edit", "api", *wrong)
    assert plist("worker", "api") == before and not quiet.ops("bootout")


def test_an_edit_that_launchd_refuses_brings_the_old_one_back(quiet, monkeypatch, capsys):
    shell(quiet, text="echo lama")
    _cmd(quiet, "worker", "antre", "--procs", "2")
    before = {n: plist("worker", n) for n in worker.names("worker")}
    real, broken = quiet.run, {"n": 0}

    def run(cmd, **kw):
        if list(cmd)[:2] == ["launchctl", "bootstrap"] and b"baru" in open(cmd[-1], "rb").read():
            broken["n"] += 1
            return twm._R(5, "", "Bootstrap failed: 5: Input/output error")
        return real(cmd, **kw)

    monkeypatch.setattr(worker, "subprocess", twm.types.SimpleNamespace(run=run))
    with pytest.raises(SystemExit):
        lab("worker", "edit", "antre", "--cmd", "/bin/echo baru")
    o = capsys.readouterr()
    assert broken["n"] and "launchctl gagal" in o.err and "versi sebelumnya dikembalikan" in o.out
    assert {n: plist("worker", n) for n in worker.names("worker")} == before
    assert quiet.loaded == {worker.label("worker", n) for n in before}


@pytest.mark.macos  # turning a script on needs /bin/zsh
def test_a_failed_edit_brings_the_old_script_back(quiet, monkeypatch):
    shell(quiet, text="echo lama")
    f = worker.SCRIPTS / "toko.sh"
    quiet.fail_bootstrap = True
    with pytest.raises(SystemExit):
        lab("worker", "edit", "toko", "--script-stdin", stdin="echo baru")
    # launchd refuses the old one as well here: it must still be there, switched off, with its own script
    assert worker.names("worker") == [] and plist("worker", "toko", on=False)["_script_text"] == "echo lama\n"
    quiet.fail_bootstrap = False
    lab("worker", "enable", "toko")
    assert f.read_text() == "echo lama\n" and worker.names("worker") == ["toko"]


def test_edit_a_script(quiet):
    shell(quiet, "job", text="echo lama")
    lab("job", "edit", "toko", "--script-stdin", stdin="echo baru")
    f = worker.SCRIPTS / "toko.sh"
    assert f.read_text() == "echo baru\n" and f.stat().st_mode & 0o777 == 0o700 and plist("job", "toko")["StartInterval"] == 300


def test_a_script_shared_with_a_task_of_the_same_name_is_not_changed_behind_its_back(quiet, capsys):
    shell(quiet, "worker", text="echo sama")
    shell(quiet, "job", text="echo sama")
    with pytest.raises(SystemExit):
        lab("job", "edit", "toko", "--script-stdin", stdin="echo beda")
    assert "toko.sh" in capsys.readouterr().err and (worker.SCRIPTS / "toko.sh").read_text() == "echo sama\n" and not quiet.ops("bootout")
    lab("job", "edit", "toko", "--every", "10m")  # everything but the script can be changed
    assert plist("job", "toko")["StartInterval"] == 600 and (worker.SCRIPTS / "toko.sh").exists()


def test_from_script_to_command_removes_the_script(quiet):
    shell(quiet)
    lab("worker", "edit", "toko", "--type", "php", "--cmd", "php artisan horizon")
    p = plist("worker", "toko")
    assert p["LabType"] == "php" and "LabScript" not in p and not (worker.SCRIPTS / "toko.sh").exists()


def test_an_edit_without_a_change_does_not_restart_anything(quiet, capsys):
    _cmd(quiet, "worker", "antre", "--procs", "2")
    capsys.readouterr()
    lab("worker", "edit", "antre", "--procs", "2")
    assert "tidak berubah" in capsys.readouterr().out and not quiet.ops("bootout")


def test_php_auto_follows_the_site_again(quiet, monkeypatch):
    monkeypatch.setattr(worker.siteroots, "owner", lambda d: {"php": "8.4", "name": "toko"})
    lab("worker", "add", "api", "--dir", quiet.dev / "app", "--cmd", "/bin/echo x")
    lab("worker", "edit", "api", "--cmd", "php artisan queue:work")
    assert plist("worker", "api")["ProgramArguments"][0] == str(quiet.tmp / "bin/php"), "an edit does not pick a version by itself"
    lab("worker", "edit", "api", "--php", "auto")
    assert plist("worker", "api")["ProgramArguments"][0] == str(quiet.tmp / "php8.4/bin/php")


@pytest.mark.parametrize("act", [["edit", "--cmd", "/bin/echo x"], ["show"], ["disable"]])
def test_an_unknown_or_broken_task_is_named(quiet, capsys, act):
    with pytest.raises(SystemExit):
        lab("worker", act[0], "hantu", *act[1:])
    assert "'hantu' tidak ada" in capsys.readouterr().err
    worker.AGENTS.mkdir(parents=True, exist_ok=True)
    worker.plist_path("worker", "rusak").write_bytes(b"\x00")
    with pytest.raises(SystemExit):
        lab("worker", act[0], "rusak", *act[1:])
    assert "'rusak' tidak terbaca" in capsys.readouterr().err and worker.plist_path("worker", "rusak").exists()


# ---------------------------------------------------------------- pause


@pytest.mark.macos  # turning a script on needs /bin/zsh
def test_pause_and_turn_on_again(quiet, capsys):
    shell(quiet, "job", text="echo hai")
    before = plist("job", "toko")
    lab("job", "disable", "toko")
    assert worker.names("job") == [] and worker.disabled_names("job") == ["toko"] and not quiet.loaded
    assert not (worker.SCRIPTS / "toko.sh").exists() and worker.disabled_path("job", "toko").stat().st_mode & 0o077 == 0
    with pytest.raises(SystemExit):
        lab("job", "disable", "toko")
    assert "sudah dimatikan" in capsys.readouterr().err
    lab("job", "enable", "toko")
    assert plist("job", "toko") == before and (worker.SCRIPTS / "toko.sh").read_text() == "echo hai\n" and worker.disabled_names("job") == []


def test_pause_a_group_and_edit_it_while_it_is_off(quiet):
    _cmd(quiet, "worker", "antre", "--procs", "2")
    lab("worker", "disable", "antre")
    assert worker.disabled_names("worker") == ["antre-1", "antre-2"] and not quiet.loaded
    lab("worker", "edit", "antre", "--cmd", "/bin/echo baru", "--procs", "3")
    assert worker.disabled_names("worker") == ["antre-1", "antre-2", "antre-3"] and not quiet.loaded, "editing a paused task must not start it"
    lab("worker", "enable", "antre")
    assert worker.names("worker") == ["antre-1", "antre-2", "antre-3"] and plist("worker", "antre-1")["ProgramArguments"][1] == "baru"
    lab("worker", "disable", "antre")
    lab("worker", "remove", "antre")
    assert worker.disabled_names("worker") == [] == worker.names("worker")


def test_each_process_keeps_its_own_state_in_an_edit(quiet):
    _cmd(quiet, "worker", "antre", "--procs", "2")
    lab("worker", "disable", "antre-1")
    lab("worker", "edit", "antre-2", "--cmd", "/bin/echo baru")
    assert worker.names("worker") == ["antre-2"] and worker.disabled_names("worker") == ["antre-1"]
    assert plist("worker", "antre-1", on=False)["ProgramArguments"][1] == "baru"


def test_a_task_that_does_not_stop_is_not_paused(quiet, monkeypatch, capsys):
    _cmd(quiet, "worker", "api")
    real = quiet.run
    stuck = lambda cmd, **kw: twm._R(1, "", "Boot-out failed: 1") if list(cmd)[:2] == ["launchctl", "bootout"] else real(cmd, **kw)
    monkeypatch.setattr(worker, "subprocess", twm.types.SimpleNamespace(run=stuck))
    with pytest.raises(SystemExit):
        lab("worker", "disable", "api")
    assert "belum dijeda" in capsys.readouterr().err and worker.names("worker") == ["api"] and worker.disabled_names("worker") == []


def test_removing_a_paused_task_keeps_a_script_that_another_one_uses(quiet):
    shell(quiet, "worker", text="echo sama")
    shell(quiet, "job", text="echo sama")
    lab("job", "disable", "toko")
    lab("job", "remove", "toko")
    assert (worker.SCRIPTS / "toko.sh").exists() and worker.disabled_names("job") == []


# ---------------------------------------------------------------- readings for the alerts


@pytest.mark.parametrize(
    "args,want",
    [
        (["--every", "5m"], True),
        (["--every", "1h"], False),
        (["--at", "03:30"], False),
        (["--cron", "*/15 8-17 * * *"], True),
        (["--cron", "0 * * * *"], False),
        (["--cron", "0,30 3 * * 1"], True),
        (["--cron", "0 3,4 * * *"], False),
        (["--cron", "@reboot"], False),
    ],
)
def test_often_means_more_than_once_an_hour(quiet, args, want):
    lab("job", "add", "t", "--dir", quiet.dev / "app", "--cmd", "/bin/echo x", *args)
    assert worker.often(plist("job", "t")) is want


def test_sys_tasks_lists_both_kinds_without_the_paused_ones(quiet, capsys):
    _cmd(quiet, "worker", "api")
    _cmd(quiet, "worker", "mati")
    lab("worker", "disable", "mati")
    lab("job", "add", "malam", "--dir", quiet.dev / "app", "--cmd", "/bin/echo x", "--at", "03:30")
    worker.plist_path("job", "rusak").write_bytes(b"\x00")
    capsys.readouterr()
    cli.HANDLERS["sys"](cli.build_parser().parse_args(["sys", "tasks"]))
    rows = json.loads(capsys.readouterr().out)["tasks"]
    assert [(r["kind"], r["name"], r["state"], r["exit"], r["runs"], r["often"]) for r in rows] == [
        ("worker", "api", "jalan", "-", 1, False),
        ("job", "malam", "terjadwal", "0", 3, False),
        ("job", "rusak", "tidak dimuat", "-", 0, False),
    ]
