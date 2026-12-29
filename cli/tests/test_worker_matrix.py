"""Matrix of macpanel worker / macpanel job: every kind of schedule x type of program x PHP/non-PHP, run through the real CLI dispatch.

Goal: the same as test_service_matrix.py. The branches per kind (worker KeepAlive vs job; --every/--at/--cron boot/interval/calendar; shell script vs command
vs URL; with/without --php) must not crash in any combination. The full flow per combination: add -> list -> status -> logs -> restart -> remove. launchctl and
plutil are fakes (subprocess of the worker module is replaced); all folders (LaunchAgents, logs, scripts, wwwroot) are in tmp_path. Note: `macpanel worker` has no
start/stop; restart uses `launchctl kickstart -k` and remove uses `bootout`.
"""

import functools
import io
import plistlib
import sys
import types
from pathlib import Path

import pytest
from labcli import cli, launchd, worker

NAME = "tugas"


class _R:
    def __init__(self, rc=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = rc, out, err


class FakeLaunchd:
    """Fake launchctl + plutil: records the calls and keeps the labels that are loaded."""

    def __init__(self):
        self.calls = []
        self.loaded = set()
        self.fail_bootstrap = False
        self.tmp = self.dev = Path()

    def run(self, cmd, **kw):
        cmd = list(cmd)
        self.calls.append(cmd)
        if cmd[0] == "plutil":
            plistlib.loads(Path(cmd[-1]).read_bytes())  # the plist must be valid
            return _R()
        if cmd[0] != "launchctl":
            raise AssertionError(f"perintah sistem tak terduga: {cmd}")
        op = cmd[1]
        if op == "bootstrap":
            if self.fail_bootstrap:
                return _R(5, "", "Bootstrap failed: 5: Input/output error")
            self.loaded.add(plistlib.loads(Path(cmd[-1]).read_bytes())["Label"])
            return _R()
        lbl = cmd[-1].rsplit("/", 1)[-1]
        if op == "bootout":
            self.loaded.discard(lbl)
            return _R()
        if op == "print":
            if lbl not in self.loaded:
                return _R(113, "", "Could not find service")
            if ".worker." in lbl:
                return _R(0, "\tstate = running\n\tpid = 4242\n\truns = 1\n\tlast exit code = (never exited)\n")
            return _R(0, "\tstate = not running\n\truns = 3\n\tlast exit code = 0\n")
        if op == "kickstart":
            return _R(0) if lbl in self.loaded else _R(113, "", "Could not find service")
        raise AssertionError(f"launchctl {op} tak terduga")

    def ops(self, op):
        return [c for c in self.calls if c[0] == "launchctl" and c[1] == op]


def _exe(p, body="#!/bin/sh\nexit 0\n"):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body)
    p.chmod(0o755)


@pytest.fixture
def fake(monkeypatch, tmp_path):
    f = FakeLaunchd()
    dev = (tmp_path / "wwwroot").resolve()
    (dev / "app").mkdir(parents=True)
    bindir = tmp_path / "bin"
    for prog in ("php", "node", "python3"):
        _exe(bindir / prog)
    _exe(tmp_path / "php8.4/bin/php")
    monkeypatch.setattr(worker, "DEV_ROOT", dev)
    monkeypatch.setattr(worker, "LOGS", tmp_path / "logs")
    monkeypatch.setattr(worker, "SCRIPTS", tmp_path / "tasks")
    monkeypatch.setattr(worker, "AGENTS", tmp_path / "agents")
    monkeypatch.setattr(worker, "HOME", tmp_path)
    monkeypatch.setattr(worker, "BASE_PATH", [str(bindir), "/usr/bin", "/bin"])
    monkeypatch.setattr(worker, "php_bin", lambda v: str(tmp_path / f"php{v}/bin"))
    monkeypatch.setattr(worker, "subprocess", types.SimpleNamespace(run=f.run))  # launchctl/plutil only through the fake
    f.tmp, f.dev = tmp_path, dev
    return f


@functools.cache
def _parser():
    return cli.build_parser()


def lab(*argv, stdin=""):
    """The same path as `lab ...`: the real parser, then HANDLERS (the parser is built once; parse_args keeps no state)."""
    a = _parser().parse_args([str(x) for x in argv])
    old = sys.stdin
    sys.stdin = io.StringIO(stdin)
    try:
        return cli.HANDLERS[a.mod](a)
    finally:
        sys.stdin = old


# (kind, schedule id, arguments, plist check)
SCHEDULES = [
    ("worker", "keepalive", ["--procs", "1"], lambda p: p["KeepAlive"] is True and p["RunAtLoad"] is True),
    ("worker", "keepalive-x2", ["--procs", "2"], lambda p: p["KeepAlive"] is True),
    ("job", "every-5m", ["--every", "5m"], lambda p: p["StartInterval"] == 300 and p["LabSchedule"] == "every 5m"),
    ("job", "every-1h", ["--every", "1h"], lambda p: p["StartInterval"] == 3600),
    ("job", "at", ["--at", "03:30"], lambda p: p["StartCalendarInterval"] == {"Hour": 3, "Minute": 30}),
    ("job", "cron-boot", ["--cron", "@reboot"], lambda p: p["RunAtLoad"] is True and "StartInterval" not in p and "StartCalendarInterval" not in p),
    ("job", "cron-interval", ["--cron", "* * * * *"], lambda p: p["StartInterval"] == 60),
    ("job", "cron-calendar-1", ["--cron", "0 3 * * *"], lambda p: p["StartCalendarInterval"] == {"Minute": 0, "Hour": 3}),
    ("job", "cron-calendar-n", ["--cron", "*/15 8-17 * * 1-5"], lambda p: isinstance(p["StartCalendarInterval"], list) and len(p["StartCalendarInterval"]) == 4 * 10 * 5),
]

TYPES = {
    "cmd": (["--cmd", "/bin/echo hi"], ""),
    "php": (["--cmd", "php artisan schedule:run"], ""),
    "node": (["--cmd", "node server.js"], ""),
    "python": (["--cmd", "python3 app.py"], ""),
    "shell": (["--script-stdin"], "echo halo\nls\n"),
    "url": (["--url", "https://app.lab/cron?x=1"], ""),
}


@pytest.mark.parametrize("php", [None, "8.4"], ids=["nonphp", "php8.4"])
@pytest.mark.parametrize("typ", list(TYPES))
@pytest.mark.parametrize("kind,sid,sched,check", SCHEDULES, ids=[s[1] for s in SCHEDULES])
def test_every_task_kind_full_lifecycle(fake, capsys, kind, sid, sched, check, typ, php):
    extra, stdin = TYPES[typ]
    argv = [kind, "add", NAME, "--dir", str(fake.dev / "app"), "--type", typ, *extra, *sched] + (["--php", php] if php else [])
    try:
        lab(*argv, stdin=stdin)
        names = ["tugas-1", "tugas-2"] if sid == "keepalive-x2" else [NAME]
        for n in names:
            p = launchd.unwrapped(plistlib.loads(worker.plist_path(kind, n).read_bytes()))
            assert check(p), f"{kind}/{sid}: jadwal salah di plist: {p}"
            assert p["LabType"] == typ and "_script_text" not in p
            path0 = p["EnvironmentVariables"]["PATH"].split(":")[0]
            assert (path0 == str(fake.tmp / "php8.4/bin")) == bool(php), "the PHP path must come first in PATH only with --php"
            prog = p["ProgramArguments"]
            if typ == "shell":
                assert prog == ["/bin/zsh", str(fake.tmp / f"tasks/{NAME}.sh")]
                assert (fake.tmp / f"tasks/{NAME}.sh").read_text() == stdin
            elif typ == "url":
                assert prog[0] == "/usr/bin/curl" and prog[-1] == "https://app.lab/cron?x=1"
            elif typ == "php":
                assert prog[0] == (str(fake.tmp / "php8.4/bin/php") if php else str(fake.tmp / "bin/php")), "php must come from the chosen version"
            else:
                assert Path(prog[0]).is_absolute()
        assert len(fake.ops("bootstrap")) == len(names)
        capsys.readouterr()

        lab(kind, "list")
        out = capsys.readouterr().out
        for n in names:
            assert n in out
        assert ("[shell]" in out) == (typ == "shell") and ("[url]" in out) == (typ == "url")

        lab(kind, "status", NAME)
        out = capsys.readouterr().out
        assert out.count("jalan" if kind == "worker" else "terjadwal") == len(names), out

        worker.LOGS.mkdir(parents=True, exist_ok=True)
        (worker.LOGS / f"{names[0]}.log").write_text("baris1\nbaris2\nbaris3\n")
        lab(kind, "logs", NAME, "-n", "2")
        out = capsys.readouterr().out
        assert out.count("== ") == len(names) and "baris3" in out and "baris1" not in out

        lab(kind, "restart", NAME)
        assert capsys.readouterr().out.count("restart") == len(names)
        assert len(fake.ops("kickstart")) == len(names)

        lab(kind, "remove", NAME)
        assert capsys.readouterr().out.count("dihapus:") == len(names)
        assert not list(worker.AGENTS.glob("*.plist")) and not fake.loaded
        assert not (fake.tmp / f"tasks/{NAME}.sh").exists(), "the shell script must be removed as well"
        assert (worker.LOGS / f"{names[0]}.log").exists(), "the log must be kept"
    except SystemExit as e:
        pytest.fail(f"{kind}/{sid}/{typ}/{php}: die({capsys.readouterr().err.strip()}) code={e.code}")


# Deliberate refusals: must die() with a message, must not crash Python and must not leave a plist behind.
REJECTS = [
    (["job", "add", NAME, "--cmd", "/bin/echo"], "", "pilih tepat satu"),
    (["job", "add", NAME, "--cmd", "/bin/echo", "--every", "5m", "--cron", "* * * * *"], "", "pilih tepat satu"),
    (["job", "add", NAME, "--cmd", "/bin/echo", "--at", "03:00", "--every", "5m"], "", "pilih tepat satu"),
    (["job", "add", NAME, "--cmd", "/bin/echo", "--every", "0m"], "", "--every format"),
    (["job", "add", NAME, "--cmd", "/bin/echo", "--every", "5s"], "", "--every format"),
    (["job", "add", NAME, "--cmd", "/bin/echo", "--at", "24:00"], "", "--at format"),
    (["job", "add", NAME, "--cmd", "/bin/echo", "--cron", "0 9 15 * 1"], "", "--cron:"),
    (["job", "add", NAME, "--cmd", "/bin/echo", "--cron", "*/2 */2 1-31/2 * *"], "", "terlalu rapat"),
    (["job", "add", NAME, "--cmd", "/bin/echo", "--cron", "kapan-kapan"], "", "--cron:"),
    (["job", "add", NAME, "--type", "php", "--cmd", "/bin/echo hi", "--every", "5m"], "", "program pertama harus php"),
    (["worker", "add", NAME, "--type", "node", "--cmd", "php x.php"], "", "program pertama harus node"),
    (["job", "add", NAME, "--type", "url", "--url", "ftp://x", "--every", "5m"], "", "--url harus"),
    (["job", "add", NAME, "--type", "shell", "--script-stdin", "--every", "5m"], "   \n", "skrip kosong"),
    (["worker", "add", NAME, "--cmd", ""], "", "--cmd kosong"),
    (["worker", "add", NAME, "--cmd", "programtakada-xyz"], "", "program tidak ditemukan"),
    (["worker", "add", NAME, "--cmd", "/bin/echo", "--procs", "9"], "", "--procs maks 8"),
    (["worker", "add", "Bad_Name", "--cmd", "/bin/echo"], "", "nama:"),
    (["worker", "add", NAME, "--cmd", "/bin/echo", "--env", "PATH=/x"], "", "--env tidak valid"),
]


@pytest.mark.parametrize("argv,stdin,msg", REJECTS, ids=[" ".join(r[0][:1] + r[0][3:6]) for r in REJECTS])
def test_rejections_are_controlled(fake, capsys, argv, stdin, msg):
    with pytest.raises(SystemExit) as e:
        lab(*argv, stdin=stdin)
    assert e.value.code == 1
    assert msg in capsys.readouterr().err
    assert not (worker.AGENTS.exists() and list(worker.AGENTS.glob("*.plist")))
    assert not fake.ops("bootstrap")


@pytest.mark.parametrize("kind", ["worker", "job"])
@pytest.mark.parametrize("act", ["status", "logs", "restart", "remove"])
def test_actions_on_missing_task_die_with_message(fake, capsys, kind, act):
    with pytest.raises(SystemExit):
        lab(kind, act, "tidakada")
    assert f"{kind} 'tidakada' tidak ada" in capsys.readouterr().err


@pytest.mark.parametrize("kind,sched", [("worker", []), ("job", ["--every", "5m"])])
def test_duplicate_and_launchctl_failure_leave_nothing_behind(fake, capsys, kind, sched):
    lab(kind, "add", NAME, "--cmd", "/bin/echo", *sched)
    with pytest.raises(SystemExit):
        lab(kind, "add", NAME, "--cmd", "/bin/echo", *sched)
    assert "sudah ada" in capsys.readouterr().err
    fake.fail_bootstrap = True
    with pytest.raises(SystemExit):
        lab(kind, "add", "lain", "--type", "shell", "--script-stdin", *sched, stdin="ls\n")
    assert "launchctl gagal" in capsys.readouterr().err
    assert not worker.plist_path(kind, "lain").exists() and not (fake.tmp / "tasks/lain.sh").exists()


def test_list_survives_empty_and_foreign_plists(fake, capsys):
    """An empty list and old plists without LabSchedule/LabType (made by an older version) are still shown, without a crash."""
    for kind in ("worker", "job"):
        lab(kind, "list")
    worker.AGENTS.mkdir(parents=True)
    (worker.AGENTS / "com.lab.job.lama.plist").write_bytes(plistlib.dumps({"Label": "com.lab.job.lama", "ProgramArguments": ["/bin/echo"], "StartInterval": 120}))
    lab("job", "list")
    assert "tiap 120s" in capsys.readouterr().out


def test_matrix_covers_every_type_and_cron_kind():
    assert set(TYPES) == set(worker.TYPES), "new task type: add it to this matrix"
    kinds = set()
    for _, _, sched, _ in SCHEDULES:
        if sched[0] == "--cron":
            kinds.add(worker.cronspec.parse(sched[1])[0])
    assert kinds == {"boot", "interval", "calendar"}


@pytest.mark.parametrize("kind,sched", [("worker", []), ("job", ["--every", "5m"])])
def test_add_retries_transient_bootstrap_io_error(fake, monkeypatch, capsys, kind, sched):
    """Regression: launchd may still be releasing a name that was just removed; the first bootstrap fails with 'Bootstrap failed: 5', then it works."""
    real, state = fake.run, {"fail": 1}

    def run(cmd, **kw):
        if list(cmd)[:2] == ["launchctl", "bootstrap"] and state["fail"]:
            state["fail"] -= 1
            fake.calls.append(list(cmd))
            return _R(5, "", "Bootstrap failed: 5: Input/output error")
        return real(cmd, **kw)

    monkeypatch.setattr(worker, "subprocess", types.SimpleNamespace(run=run))
    lab(kind, "add", NAME, "--cmd", "/bin/echo", *sched)
    assert f"{kind} '{NAME}' aktif" in capsys.readouterr().out
    assert len(fake.ops("bootstrap")) == 2 and worker.label(kind, NAME) in fake.loaded
    assert worker.plist_path(kind, NAME).exists()


# ----------------------------------------------------------------- failures and neighboring names


@pytest.fixture
def quiet(fake, monkeypatch):
    monkeypatch.setattr(worker, "DISABLED", fake.tmp / "disabled")
    return fake


def _cmd(fake, kind, name, *extra):
    lab(kind, "add", name, "--dir", fake.dev / "app", "--cmd", "/bin/echo hi", *extra)


def test_restart_that_fails_is_reported_as_failed(quiet):
    """Used to exit 0 always, so the panel recorded "ok" for a worker that was never restarted."""
    _cmd(quiet, "worker", "api")
    quiet.loaded.clear()
    quiet.fail_bootstrap = True
    with pytest.raises(SystemExit) as e:
        lab("worker", "restart", "api")
    assert e.value.code not in (0, None)


def test_restart_brings_back_a_task_that_is_no_longer_loaded(quiet):
    _cmd(quiet, "worker", "api")
    quiet.loaded.clear()
    lab("worker", "restart", "api")
    assert quiet.loaded == {worker.label("worker", "api")}


def test_removing_one_worker_leaves_a_different_one_with_a_numbered_name(quiet):
    _cmd(quiet, "worker", "api")
    _cmd(quiet, "worker", "api-2")
    lab("worker", "remove", "api")
    assert worker.names("worker") == ["api-2"]


def test_removing_a_procs_group_still_removes_all_of_it(quiet):
    _cmd(quiet, "worker", "api", "--procs", "3")
    lab("worker", "remove", "api")
    assert worker.names("worker") == []


def test_procs_group_is_all_or_nothing(quiet, monkeypatch):
    real = worker.install

    def install(kind, nm, p):
        quiet.fail_bootstrap = nm.endswith("-3")
        real(kind, nm, p)

    monkeypatch.setattr(worker, "install", install)
    with pytest.raises(SystemExit):
        _cmd(quiet, "worker", "api", "--procs", "3")
    assert worker.names("worker") == [] and quiet.loaded == set()


def test_shared_script_survives_until_its_last_user_and_is_never_replaced(quiet):
    def shell(kind, text, *extra):
        lab(kind, "add", "tugas", "--dir", quiet.dev / "app", "--type", "shell", "--script-stdin", *extra, stdin=text)

    sf = worker.SCRIPTS / "tugas.sh"
    shell("worker", "echo satu\n", "--procs", "2")
    lab("worker", "remove", "tugas-1")
    assert sf.read_text() == "echo satu\n", "tugas-2 still runs this script"
    with pytest.raises(SystemExit):
        shell("job", "echo dua\n", "--every", "5m")
    assert sf.read_text() == "echo satu\n" and worker.names("job") == []
    lab("worker", "remove", "tugas-2")
    assert not sf.exists()
