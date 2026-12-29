"""macpanel sys procs / kill: what may be stopped, and that kill checks again by itself. No real process is touched."""

import json
import os
from types import SimpleNamespace

import pytest
from labcli import sysinfo as S

PY = "/opt/homebrew/Cellar/python@3.14/3.14.2/Frameworks/Python.framework/Versions/3.14/Resources/Python.app/Contents/MacOS/Python"
PS = {
    # pid: (ppid, user, cpu, rss_kb, etime, program, full command)
    100: (1, "me", 0, 9000, "02:00", "/sbin/launchd-session", "x"),
    200: (100, "me", 5, 90000, "10:00", "/opt/homebrew/bin/node", "node server.js --token=RAHASIA"),
    201: (100, "me", 4, 80000, "10:00", PY, f"{PY} -m http.server"),
    202: (100, "me", 3, 70000, "10:00", "/opt/homebrew/bin/python3.14", "python3.14 app.py"),
    203: (100, "me", 3, 70000, "10:00", "/opt/homebrew/bin/php8.4", "php8.4 -S 127.0.0.1:8000"),
    300: (1, "me", 2, 60000, "10:00", "/opt/homebrew/bin/node", "node router.js"),  # job launchd
    301: (300, "me", 2, 60000, "10:00", "/opt/homebrew/bin/node", "node pekerja.js"),  # turunannya
    302: (100, "me", 2, 60000, "10:00", "/opt/homebrew/bin/python3", "python3 /Users/example/MacPanel/server/x.py"),
    303: (100, "me", 2, 60000, "10:00", "/Applications/Foto.app/Contents/Frameworks/bin/python3.11", "python3.11 bantu.py"),
    304: (100, "me", 9, 60000, "10:00", "/Applications/WhatsApp.app/Contents/MacOS/WhatsApp", "WhatsApp"),
    305: (100, "lain", 9, 60000, "10:00", "/opt/homebrew/bin/node", "node server.js"),
    306: (400, "me", 1, 60000, "10:00", "/opt/homebrew/bin/node", "node dev.js"),  # opened from Terminal
    400: (1, "me", 1, 60000, "10:00", "/System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal", "Terminal"),
}
LAUNCHCTL = "PID\tStatus\tLabel\n300\t0\tcom.macminiops.9router\n400\t0\tapplication.com.apple.Terminal.1.2\n-\t0\tsh.brew.redis\n"
LSOF_CWD = "p200\nfcwd\nn{home}/kode/toko\np201\nfcwd\nn{home}\np202\nfcwd\nn/\n"
LSOF_TCP = "p200\nf21\nn127.0.0.1:3000\nf22\nn[::1]:3000\nf23\nn*:9229\n"
STOPPABLE = {200, 201, 202, 203, 306}


@pytest.fixture
def world(monkeypatch):
    w = SimpleNamespace(ps=dict(PS), launchctl=LAUNCHCTL, killed=[])

    def sh(cmd, **kw):
        out = ""
        if cmd[0] == "/bin/launchctl":
            out = w.launchctl
        elif cmd[0] == "/usr/sbin/lsof":
            out = LSOF_TCP if "-iTCP" in cmd else LSOF_CWD.format(home=S.HOME)
        elif cmd[-1] == "pid=,command=":
            out = "\n".join(f"{p} {v[6]}" for p, v in w.ps.items())
        elif cmd[-1] == "pid=,ppid=":
            out = "\n".join(f"{p} {v[0]}" for p, v in w.ps.items())
        else:
            out = "\n".join(f"{p} {v[0]} {v[1]} {v[2]}.0 0.1 {v[3]} {v[4]} {v[5]}" for p, v in w.ps.items())
        return SimpleNamespace(stdout=out, returncode=0)

    def kill(pid, sig):
        w.killed.append((pid, sig))
        w.ps.pop(pid)

    monkeypatch.setattr(S, "sh", sh)
    monkeypatch.setenv("USER", "me")
    monkeypatch.setattr(S.os, "kill", kill)
    monkeypatch.setattr(S.time, "sleep", lambda s: None)
    return w


def listing(capsys, **kw):
    S.sys_procs(**kw)
    return json.loads(capsys.readouterr().out)


def test_which_processes_can_be_stopped(world, capsys):
    d = listing(capsys)
    assert {p["pid"] for p in d["procs"] if p["killable"]} == STOPPABLE
    assert 305 not in {p["pid"] for p in d["procs"]}  # belongs to another user


@pytest.mark.parametrize("pid", sorted(set(PS) - STOPPABLE) + [999, 1, 0])
def test_kill_rechecks_and_refuses(world, pid):
    with pytest.raises(SystemExit):
        S.sys_kill(pid)
    assert world.killed == []


def test_kill_sends_sigterm_to_an_allowed_process(world, capsys):
    S.sys_kill(201)
    assert world.killed == [(201, 15)]


def test_kill_judges_the_process_as_it_is_now(world):
    """The PID that was your node process is now used by another program."""
    world.ps[200] = (100, "me", 0, 1, "00:01", "/usr/libexec/sesuatu", "sesuatu")
    with pytest.raises(SystemExit):
        S.sys_kill(200)
    assert world.killed == []


def test_unreadable_launchd_list_means_nothing_can_be_stopped(world, capsys):
    world.launchctl = ""
    assert not any(p["killable"] for p in listing(capsys)["procs"])
    with pytest.raises(SystemExit):
        S.sys_kill(200)


def test_project_folder_name_and_ports_only(world, capsys):
    raw = (S.sys_procs(), capsys.readouterr().out)[1]
    rows = {p["pid"]: p for p in json.loads(raw)["procs"]}
    assert (rows[200]["project"], rows[200]["ports"]) == ("toko", [3000, 9229])
    assert rows[201]["project"] is None and rows[202]["project"] is None  # the home folder and / are not projects
    assert rows[304]["project"] is None
    for secret in ("RAHASIA", "kode", "--token", "/opt/homebrew", str(S.HOME)):
        assert secret not in raw


def test_reading_the_list_does_not_list_itself(world, capsys, monkeypatch):
    me = os.getpid()
    script = "/x/cli/lab"
    monkeypatch.setattr(S.sys, "argv", [script])
    world.ps[me] = (100, "me", 50, 1, "00:00", PY, f"{PY} {script} sys procs")
    world.ps[901] = (me, "me", 40, 1, "00:00", "/bin/ps", "ps")
    world.ps[902] = (100, "me", 30, 1, "00:01", PY, f"{PY} {script} sys net")
    world.ps[903] = (100, "me", 30, 1, "05:00", PY, f"{PY} {script} sys disk")  # running for a long time: still shown
    d = listing(capsys)
    pids = {p["pid"] for p in d["procs"]}
    assert not pids & {me, 901, 902} and 903 in pids
    assert d["total"] == len(pids)


def test_default_is_the_top_40_and_all_is_everything(world, capsys):
    for i in range(60):
        world.ps[2000 + i] = (100, "me", 0, 1, "10:00", "/bin/x", "x")
    d, every = listing(capsys), listing(capsys, everything=True)
    assert len(d["procs"]) == 40 and d["total"] == every["total"] == len(every["procs"]) > 60
