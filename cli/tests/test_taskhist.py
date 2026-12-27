"""History of workers and cron jobs: the script that runs them (cli/labcli/taskrun.sh), what `lab` makes of its notes, and putting it in front of old tasks."""

import json
import os
import plistlib
import signal
import subprocess
import time

import pytest
import test_worker_matrix as twm
from labcli import launchd, taskhist, worker

fake = twm.fake
quiet = twm.quiet
lab = twm.lab


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(taskhist, "HISTORY", tmp_path / "Library/Logs/lab/history")
    log = tmp_path / "t.log"

    def start(sh, name="job.t"):
        with log.open("ab") as out:
            return subprocess.Popen(["/bin/bash", str(taskhist.SOURCE), name, str(log), "/bin/sh", "-c", sh], stdout=out, stderr=out, env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"})

    start.log = log
    start.dir = tmp_path
    return start


def wait_for(f, s=5):
    end = time.time() + s
    while not f() and time.time() < end:
        time.sleep(0.02)
    assert f()


# ---------------------------------------------------------------- taskrun.sh


def test_a_run_is_written_down_with_its_result(box):
    assert box("echo hello; exit 0").wait() == 0
    (r,) = taskhist.read("job", "t")
    assert r["code"] == 0 and 0 <= r["end"] - r["start"] <= 2 and abs(r["start"] - time.time()) < 5
    assert box.log.read_text() == "hello\n", "the log holds the output of the task and nothing else"
    assert not list(taskhist.HISTORY.glob("*.out")) and taskhist.HISTORY.stat().st_mode & 0o777 == 0o700


def test_a_failure_keeps_its_own_output_only(box):
    box.log.write_text("yesterday\n")
    assert box("echo reason >&2; exit 7").wait() == 7
    (r,) = taskhist.read("job", "t")
    assert r["code"] == 7 and taskhist.output("job", "t", r["start"]) == "reason\n"
    assert (taskhist.HISTORY / "job.t.out" / str(r["start"])).stat().st_mode & 0o777 == 0o600


def test_arguments_arrive_unchanged(tmp_path):
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}
    args = ["two words", "$HOME", "`id`", "", "*", "-n"]
    r = subprocess.run(["/bin/bash", str(taskhist.SOURCE), "job.t", "/dev/null", "/usr/bin/printf", "[%s]", *args], capture_output=True, text=True, env=env)
    assert r.stdout == "".join(f"[{a}]" for a in args)


def test_the_task_keeps_the_umask_and_folder_it_had(tmp_path):
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}
    subprocess.run(["/bin/bash", str(taskhist.SOURCE), "job.t", "/dev/null", "/usr/bin/touch", "made"], cwd=tmp_path, env=env, check=True)
    assert (tmp_path / "made").stat().st_mode & 0o777 == 0o644


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGHUP])
def test_a_stop_reaches_the_task_and_waits_for_it(box, sig):
    p = box(f"trap 'echo cleaning; sleep 0.3; echo done; exit 0' {sig.name[3:]}; echo up; while :; do sleep 0.05; done")
    wait_for(lambda: "up" in box.log.read_text())
    p.send_signal(sig)
    assert p.wait(5) == 0 and box.log.read_text() == "up\ncleaning\ndone\n"
    assert taskhist.read("job", "t")[0]["code"] == 0


def test_a_task_that_dies_from_a_stop_ends_the_same_way(box):
    p = box("echo up; exec sleep 30")
    wait_for(lambda: "up" in box.log.read_text())
    p.terminate()
    assert p.wait(5) == -signal.SIGTERM, "launchd sees a signal, not a failure"
    r = taskhist.report("job", "t", False, True)
    assert r["runs"][0]["state"] == "stopped" and r["day"]["failed"] == 0 and not (taskhist.HISTORY / "job.t.out").exists()


def test_a_crash_is_reported_as_the_signal_it_was(box):
    assert box("kill -9 $$").wait() == -signal.SIGKILL
    assert taskhist.report("job", "t", False, True)["runs"][0]["state"] == "failed"
    assert box("exit 255").wait() == 255, "PHP ends like this on a fatal error; it is no signal"


def test_recording_never_stops_the_task(box):
    (box.dir / "Library").write_text("not a folder")
    assert box("echo works; exit 3").wait() == 3 and box.log.read_text() == "works\n"


def test_the_history_stays_small_and_keeps_failures_longest(box):
    f = taskhist.HISTORY / "job.t"
    f.parent.mkdir(parents=True)
    f.write_text("".join(f"S {i}\nE {i} {i + 1} {int(i % 1000 == 0)}\n" for i in range(100000, 112000)))
    box("exit 0").wait()
    runs = taskhist.read("job", "t")
    assert len(f.read_text().splitlines()) < 4400 and runs[-1]["code"] == 0 and runs[-1]["start"] > 200000
    assert [r["start"] for r in runs if r["code"] == 1][:2] == [100000, 101000]


def test_a_rotated_log_and_many_failures(box):
    out = taskhist.HISTORY / "job.t.out"
    out.mkdir(parents=True)
    for i in range(1, 31):
        (out / str(i)).write_text("old")
    box.log.write_text("x" * 9000)
    assert box(f": > {box.log}; echo after rotation; exit 1").wait() == 1
    kept = sorted(int(p.name) for p in out.iterdir())
    assert len(kept) == 20 and kept[0] == 12 and taskhist.output("job", "t", kept[-1]) == "after rotation\n"


# ---------------------------------------------------------------- lab


def notes(kind, name, text):
    taskhist.HISTORY.mkdir(parents=True, exist_ok=True)
    (taskhist.HISTORY / f"{kind}.{name}").write_text(text)


def test_the_last_day_in_numbers():
    now = 1_000_000
    notes(
        "job",
        "t",
        f"S 10\nE 10 20 1\nS {now - 5000}\nE {now - 5000} {now - 4990} 0\nS {now - 4000}\nE {now - 4000} {now - 3970} 0\nS {now - 3000}\nE {now - 3000} {now - 2999} 9\nS {now - 2000}\nS {now - 9}\n",
    )
    r = taskhist.report("job", "t", True, True, now)
    assert r["day"] == {"runs": 5, "failed": 1, "median": 30, "longest": 30}
    assert [x["state"] for x in r["runs"]] == ["running", "cut", "failed", "ok", "ok", "failed"]
    assert taskhist.report("job", "t", False, True, now)["runs"][0]["state"] == "cut"


def test_half_a_line_and_nonsense_are_skipped():
    notes("job", "t", "S 100\nE 100 9")
    assert taskhist.read("job", "t") == [{"start": 100, "end": None, "code": None}]
    notes("job", "t", "E 5 1 0\nS x\n\0\0\nE 7 8 0 9\n")
    assert taskhist.read("job", "t") == [{"start": 5, "end": 5, "code": 0}], "a clock that was set back does not give a negative time"
    assert taskhist.read("job", "none") == []


def test_an_old_failure_is_still_listed_after_many_good_runs():
    notes("job", "t", "E 1 2 5\n" + "".join(f"E {i} {i} 0\n" for i in range(10, 900)))
    rows = taskhist.report("job", "t", False, True)["runs"]
    assert len(rows) == 201 and rows[-1]["start"] == 1


def raw(kind, name):
    return plistlib.loads(worker.plist_path(kind, name).read_bytes())


def test_new_tasks_are_recorded_and_look_the_same_everywhere_else(quiet, capsys):
    lab("job", "add", "malam", "--dir", quiet.dev / "app", "--cmd", "node a.js", "--every", "5m")
    args = raw("job", "malam")["ProgramArguments"]
    assert args[:4] == ["/bin/bash", str(taskhist.RUNNER), "job.malam", str(worker.LOGS / "malam.log")] and args[5:] == ["a.js"]
    assert os.access(taskhist.RUNNER, os.X_OK) and taskhist.RUNNER.read_bytes() == taskhist.SOURCE.read_bytes()
    capsys.readouterr()
    lab("job", "list")
    out = capsys.readouterr().out
    assert "node a.js" in out and "taskrun" not in out
    lab("job", "show", "malam")
    assert json.loads(capsys.readouterr().out)["cmd"] == "node a.js"
    lab("job", "disable", "malam")
    assert "taskrun" not in worker.disabled_path("job", "malam").read_text()
    lab("job", "enable", "malam")
    assert raw("job", "malam")["ProgramArguments"] == args, "not wrapped twice"


def test_a_project_on_an_external_disk_keeps_its_own_permission(tmp_path):
    p = {"WorkingDirectory": "/Volumes/Disk/app", "ProgramArguments": ["/x/php", "a"]}
    assert taskhist.wrapped("job", "t", p) is p


def test_history_goes_with_the_task_but_survives_an_edit(quiet, capsys):
    lab("job", "add", "malam", "--dir", quiet.dev / "app", "--cmd", "node a.js", "--every", "5m")
    notes("job", "malam", "E 1 2 5\n")
    (taskhist.HISTORY / "job.malam.out").mkdir()
    lab("job", "edit", "malam", "--cmd", "node b.js")
    capsys.readouterr()
    lab("job", "runs", "malam", "--json")
    (t,) = json.loads(capsys.readouterr().out)["tasks"]
    assert t["recording"] is True and [r["code"] for r in t["runs"]] == [5]
    lab("job", "runs", "malam")
    assert "gagal (kode 5)" in capsys.readouterr().out
    lab("job", "remove", "malam")
    assert not list(taskhist.HISTORY.iterdir())


def unwrap_on_disk(kind, name):
    p = launchd.unwrapped(raw(kind, name))
    worker.plist_path(kind, name).write_bytes(plistlib.dumps(p))
    return worker.plist_path(kind, name).read_bytes()


def test_upgrade_records_old_cron_jobs_without_running_them(quiet):
    for n, when in (("a", ["--every", "5m"]), ("boot", ["--cron", "@reboot"])):
        lab("job", "add", n, "--dir", quiet.dev / "app", "--cmd", "node a.js", *when)
        unwrap_on_disk("job", n)
    lab("worker", "add", "w", "--dir", quiet.dev / "app", "--cmd", "node a.js")
    unwrap_on_disk("worker", "w")
    quiet.calls.clear()
    assert worker.record_all() == ["a"]
    assert worker.recorded("job", "a") and not worker.recorded("job", "boot") and not worker.recorded("worker", "w")
    assert not quiet.ops("kickstart") and len(quiet.ops("bootstrap")) == 1
    quiet.calls.clear()
    assert worker.record_all() == [] and not quiet.ops("bootout"), "running it again changes nothing"


@pytest.mark.parametrize("kind,when,kicks", [("worker", [], 0), ("job", ["--every", "5m"], 1), ("job", ["--cron", "@reboot"], 0)])
def test_restart_starts_an_old_task_once_and_records_it(quiet, kind, when, kicks):
    lab(kind, "add", "t", "--dir", quiet.dev / "app", "--cmd", "node a.js", *when)
    unwrap_on_disk(kind, "t")
    quiet.calls.clear()
    lab(kind, "restart", "t")
    assert worker.recorded(kind, "t") and len(quiet.ops("bootstrap")) == 1 and len(quiet.ops("kickstart")) == kicks


def test_a_failed_reload_gives_the_old_task_back(quiet, monkeypatch, capsys):
    lab("job", "add", "t", "--dir", quiet.dev / "app", "--cmd", "node a.js", "--every", "5m")
    old = unwrap_on_disk("job", "t")
    real = quiet.run

    def run(cmd, **kw):
        if list(cmd)[:2] == ["launchctl", "bootstrap"] and "taskrun" in worker.plist_path("job", "t").read_text():
            return twm._R(5, "", "Bootstrap failed: 5")
        return real(cmd, **kw)

    monkeypatch.setattr(worker.subprocess, "run", run)
    assert worker.record_all() == [] and "Bootstrap failed: 5" in capsys.readouterr().out
    assert worker.plist_path("job", "t").read_bytes() == old and worker.label("job", "t") in quiet.loaded


def test_the_script_is_replaced_when_it_changed():
    taskhist.RUNNER.write_text("old")
    taskhist.place()
    assert taskhist.RUNNER.read_bytes() == taskhist.SOURCE.read_bytes() and len(list(taskhist.RUNNER.parent.glob(".task*"))) == 0
