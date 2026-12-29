"""`macpanel` and `lab` are one program with two names, and the short commands about MacPanel itself."""

import argparse
import contextlib
import json
import os
import pty
import re
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from labcli import cli, core, panelcmd, selfupdate, updatecheck

LAB = Path(__file__).resolve().parents[1] / "lab"
ROOT = LAB.parents[1]


@pytest.fixture
def two(tmp_path):
    """Both names as install.sh links them, with a home folder of their own."""
    d = tmp_path / "bin"
    d.mkdir()
    for n in ("lab", "macpanel"):
        (d / n).symlink_to(LAB)
    env = {"HOME": str(tmp_path), "MACPANEL_HOME": str(tmp_path / "MacPanel"), "PATH": os.environ["PATH"], "COLUMNS": "100000", "MACPANEL_LANG": "en"}
    return lambda name, *a, **k: subprocess.run([sys.executable, str(d / name), *a], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120, env={**env, **k.pop("env", {})}, **k)


def without_name(r):
    """The name may differ in the usage line and in front of an error, and nowhere else."""
    name = Path(r.args[1]).name
    return r.returncode, re.sub(rf"(?m)^(usage: |){name}(?=[ :])", r"\1<name>", r.stdout), re.sub(rf"(?m)^(usage: |){name}(?=[ :])", r"\1<name>", r.stderr)


def test_both_names_are_the_same_program(two):
    calls = [(c, x) for c in cli.HANDLERS for x in ("--help", "--no-such-option")] + [
        ("--help",),
        ("--version",),
        ("no-such-command",),
        ("help",),
        ("version",),
        ("update", "--check"),
        ("open", "x y"),
        ("app", "install", "x"),
    ]
    with ThreadPoolExecutor(8) as pool:
        old, new = list(pool.map(lambda c: two("lab", *c), calls)), list(pool.map(lambda c: two("macpanel", *c), calls))
    for c, a, b in zip(calls, old, new, strict=True):
        assert without_name(a) == without_name(b), c
        assert "usage: lab" not in b.stdout + b.stderr, c
    codes = {c: a.returncode for c, a in zip(calls, new, strict=True)}
    assert all(codes[(c, "--help")] == 0 and codes[(c, "--no-such-option")] == 2 for c in cli.HANDLERS), codes
    assert new[calls.index(("db", "--help"))].stdout.startswith("usage: macpanel db")
    assert old[calls.index(("db", "--help"))].stdout.startswith("usage: lab db")
    # The panel (Go) looks for exactly this prefix.
    assert old[calls.index(("app", "install", "x"))].stderr.startswith("lab: aplikasi 'x'")
    assert new[calls.index(("app", "install", "x"))].stderr.startswith("macpanel: aplikasi 'x'")


@pytest.mark.parametrize(("argv0", "name"), [("/opt/homebrew/bin/lab", "lab"), ("macpanel", "macpanel"), ("/x/pytest/__main__.py", "macpanel"), ("", "macpanel")])
def test_the_name_follows_the_call(argv0, name):
    assert core.called(argv0) == name


def in_terminal(argv, env):
    """Run as a shell runs a typed command: with a terminal, in a process group of its own. (Everything on the screen, exit code.)"""
    screen, end = pty.openpty()
    p = subprocess.Popen(argv, stdin=end, stdout=end, stderr=end, env=env, start_new_session=True)
    os.close(end)
    out = b""
    with contextlib.suppress(OSError):  # Linux: EIO when the other side is gone
        while part := os.read(screen, 4096):
            out += part
    os.close(screen)
    return out.decode(), p.wait(60)


def test_only_a_person_who_types_lab_is_told_about_the_new_name(tmp_path, two):
    env = {"HOME": str(tmp_path), "MACPANEL_HOME": str(tmp_path / "MacPanel"), "PATH": os.environ["PATH"], "MACPANEL_LANG": "en"}
    lab, new = str(tmp_path / "bin/lab"), str(tmp_path / "bin/macpanel")
    note = "The name lab is going away. Use macpanel"
    assert note in in_terminal([sys.executable, lab, "version"], env)[0]
    assert "Nama lab akan dihapus" in in_terminal([sys.executable, lab, "version"], {**env, "MACPANEL_LANG": "id"})[0]
    assert note not in in_terminal([sys.executable, new, "version"], env)[0]
    script = f"'{sys.executable}' '{lab}' version; exit 7"
    assert in_terminal(["/bin/bash", "-c", script], env) == ("MacPanel dev\r\n", 7), "a script in a terminal"
    for own_group in (False, True):  # the panel (Setpgid in internal/core/runner.go) and launchd give it a process group of its own as well
        r = two("lab", "version", start_new_session=own_group)
        assert (r.stdout, r.stderr) == ("MacPanel dev\n", ""), "the panel and launchd: no terminal"
    out = tmp_path / "out"
    in_terminal(["/bin/bash", "-c", f"exec '{sys.executable}' '{lab}' version > '{out}'"], env)
    assert out.read_text() == "MacPanel dev\n", "never in the output"


def test_the_name_alone_is_status(monkeypatch):
    said = []
    monkeypatch.setitem(cli.HANDLERS, "status", lambda a: said.append(a.mod) or 1)
    for argv in (["macpanel"], ["macpanel", "status"]):
        monkeypatch.setattr(sys, "argv", argv)
        with pytest.raises(SystemExit) as e:
            cli.main()
        assert e.value.code == 1
    assert said == ["status", "status"]


# ---- status


@contextlib.contextmanager
def panel(path, body, code=200):
    seen = []

    class H(socketserver.StreamRequestHandler):
        def handle(self):
            seen.append(self.rfile.readline().decode().split()[1])
            while self.rfile.readline().strip():
                pass
            self.wfile.write(f"HTTP/1.1 {code} X\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body)

    path.parent.mkdir(parents=True, exist_ok=True)
    with socketserver.ThreadingUnixStreamServer(str(path), H) as s:
        threading.Thread(target=s.serve_forever, daemon=True).start()
        try:
            yield seen
        finally:
            s.shutdown()
            path.unlink()


@pytest.fixture
def sock(monkeypatch):
    d = tempfile.mkdtemp(prefix="mp", dir="/tmp")  # the path of a Unix socket is 104 characters at most
    monkeypatch.setattr(panelcmd, "SOCKET", Path(d, "s/menubar.sock"))
    monkeypatch.setattr(panelcmd, "tld", lambda: "lab")
    monkeypatch.setattr(updatecheck, "fetch_version", lambda *a: "")
    monkeypatch.setattr(updatecheck, "read_version", lambda *a: "v1.10.0")
    yield panelcmd.SOCKET
    shutil.rmtree(d)


SAMPLE = json.loads((ROOT / "menubar/Tests/summary.json").read_text())


def test_status_says_what_the_panel_shows(sock, capsys):
    with panel(sock, json.dumps(SAMPLE).encode()) as seen:
        assert panelcmd.show_status(None) == 0
    assert seen == ["/v1/summary?lang=id"]
    assert capsys.readouterr().out.splitlines() == [
        *["MacPanel v1.10.0", "Panel    : berjalan", "Masalah  : 1", "  - MariaDB tidak berjalan (Status: berhenti)", "Alamat   : https://panel.lab"],
    ]
    with panel(sock, json.dumps({**SAMPLE, "alerts": []}).encode()):
        panelcmd.show_status(None)
    assert "Masalah  : tidak ada" in capsys.readouterr().out


def test_status_of_a_panel_that_is_down_names_the_way_out(sock, capsys, monkeypatch):
    assert panelcmd.show_status(None) == 1
    out = capsys.readouterr().out
    assert "MacPanel v1.10.0\nPanel    : tidak menjawab. Jalankan: macpanel restart\n" in out
    assert "Masalah" not in out
    monkeypatch.setattr(panelcmd, "both", lambda id_, en: en)
    assert panelcmd.show_status(None) == 1
    assert "Panel    : not responding. Run: macpanel restart\n" in capsys.readouterr().out


@pytest.mark.parametrize("body", [b"nonsense", b"[]", b'{"api":2,"version":"v3.0.0"}', json.dumps({**SAMPLE, "known": False}).encode()])
def test_status_never_calls_unknown_none(sock, capsys, monkeypatch, body):
    monkeypatch.setattr(updatecheck, "fetch_version", lambda *a: "v1.10.0")  # the panel itself answers
    with panel(sock, body):
        assert panelcmd.show_status(None) == 0
    assert "Masalah  : belum diketahui" in capsys.readouterr().out


# ---- open, logs, restart


def page(p):
    return argparse.Namespace(page=p)


def test_open_only_opens_pages_of_the_panel(monkeypatch, capsys):
    opened = []
    monkeypatch.setattr(panelcmd, "tld", lambda: "lab")
    monkeypatch.setattr(panelcmd, "sh", lambda cmd: opened.append(cmd) or subprocess.CompletedProcess(cmd, 0))
    for p in ("ringkasan", "backup", "#/website/toko/"):
        assert panelcmd.open_page(page(p)) == 0
    assert [c[1] for c in opened] == ["https://panel.lab/#/ringkasan", "https://panel.lab/#/backup", "https://panel.lab/#/website/toko"]
    for p in ("https://example.com", "backup/../x", "tidakada", "-a", "backup@example.com", "", "Backup"):
        with pytest.raises(SystemExit) as e:
            panelcmd.open_page(page(p))
        assert e.value.code == 2
    assert len(opened) == 3


def test_the_pages_are_those_of_the_interface():
    src = (ROOT / "ui/src/App.tsx").read_text()
    assert set(re.findall(r'^      case "([a-z]+)": return <', src, re.M)) | {"backup"} == set(panelcmd.PAGES)


def test_logs(tmp_path, monkeypatch, capfd):
    monkeypatch.setattr(panelcmd, "LOG", tmp_path / "panel.log")
    with pytest.raises(SystemExit):
        panelcmd.show_logs(argparse.Namespace(lines=2, follow=False))
    capfd.readouterr()
    (tmp_path / "panel.log").write_text("a\nb\nc\n")
    assert panelcmd.show_logs(argparse.Namespace(lines=2, follow=False)) == 0
    assert capfd.readouterr().out == "b\nc\n"


@pytest.fixture
def launchd_calls(tmp_path, monkeypatch):
    calls, answers = [], {"alive": ["", "v1.10.0"], "jobs": 0, "bootstrap": 0}
    agent = tmp_path / "panel.plist"
    agent.write_text("x")
    monkeypatch.setattr(panelcmd, "AGENT", agent)
    monkeypatch.setattr(panelcmd, "tld", lambda: "lab")
    monkeypatch.setattr(updatecheck, "fetch_version", lambda *a: answers["alive"].pop(0) if len(answers["alive"]) > 1 else answers["alive"][0])

    def sh(cmd):
        calls.append(cmd[1])
        return subprocess.CompletedProcess(cmd, {"print": 113, "bootstrap": answers["bootstrap"]}.get(cmd[1], 0), "", "Input/output error")

    def run(cmd, **k):
        calls.append(Path(cmd[1]).name)
        return subprocess.CompletedProcess(cmd, answers["jobs"])

    monkeypatch.setattr(panelcmd, "sh", sh)
    monkeypatch.setattr(panelcmd.subprocess, "run", run)
    return calls, answers


def test_restart_waits_for_the_jobs_of_a_running_panel(launchd_calls, capsys):
    calls, answers = launchd_calls
    assert panelcmd.restart(None) == 0
    assert calls == ["bootout", "print", "bootstrap"], "a panel that is down has no jobs"
    assert "OK: MacPanel v1.10.0 berjalan di https://panel.lab" in capsys.readouterr().out
    calls.clear()
    answers["alive"] = ["v1.10.0"]
    assert panelcmd.restart(None) == 0
    assert calls[0] == "wait-jobs.sh"
    calls.clear()
    answers["jobs"] = 1
    with pytest.raises(SystemExit):
        panelcmd.restart(None)
    assert calls == ["wait-jobs.sh"], "a job that is still running is not cut off"


def test_restart_that_fails_says_why(launchd_calls, capsys):
    _, answers = launchd_calls
    answers["bootstrap"] = 5
    with pytest.raises(SystemExit) as e:
        panelcmd.restart(None)
    assert e.value.code == 1 and "Input/output error" in capsys.readouterr().err
    answers.update(bootstrap=0, alive=[""])
    with pytest.raises(SystemExit):
        panelcmd.restart(None)
    assert "macpanel logs" in capsys.readouterr().err


# ---- update


@pytest.fixture
def news(monkeypatch):
    n = {"ok": True, "version": "v1.10.0", "latest": "v1.10.1", "behind": 3}
    applied = []
    monkeypatch.setattr(selfupdate, "news", lambda: n)
    monkeypatch.setattr(cli, "apply", lambda a: applied.append((a.target, a.allow_pinned, a.no_backup, a.dry_run)))
    return n, applied


def run_update(monkeypatch, *args, tty=False, answer=None):
    def ask(text):
        assert tty, "a question without a terminal"
        if answer is None:
            raise EOFError
        return answer

    monkeypatch.setattr("builtins.input", ask)
    monkeypatch.setattr(sys, "stdin", argparse.Namespace(isatty=lambda: tty))
    return cli.HANDLERS["update"](cli.build_parser().parse_args(["update", *args]))


def test_update_takes_the_path_of_update_apply_panel(news, monkeypatch, capsys):
    _, applied = news
    assert not run_update(monkeypatch, "--yes")
    assert not run_update(monkeypatch, tty=True, answer="ya")
    assert applied == [("panel", False, False, False)] * 2
    assert "Versi sekarang : v1.10.0\nVersi baru     : v1.10.1" in capsys.readouterr().out


def test_update_does_nothing_without_a_yes(news, monkeypatch, capsys):
    n, applied = news
    assert run_update(monkeypatch, "--check") == 0
    assert run_update(monkeypatch) == 1, "a script gets no question"
    assert "--yes" in capsys.readouterr().err
    for answer in ("", "n", "t", None):
        assert run_update(monkeypatch, tty=True, answer=answer) == 1
    n["behind"] = 0
    assert run_update(monkeypatch, "--yes") == 0
    n["ok"] = False
    with pytest.raises(SystemExit):
        run_update(monkeypatch, "--yes")
    assert applied == []


def test_update_with_a_word_after_it_is_unchanged(news, monkeypatch):
    _, applied = news
    run_update(monkeypatch, "apply", "redis", "--dry-run")
    assert applied == [("redis", False, False, True)]
    with pytest.raises(SystemExit) as e:
        run_update(monkeypatch, "--yes", "apply", "redis")
    assert e.value.code == 2 and len(applied) == 1


# ---- language


def test_language(monkeypatch):
    said = {"out": ""}
    monkeypatch.setattr(core.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, said["out"], ""))
    for env, macos, want in [
        ("id", "", "id"),
        ("en", '(\n    "id-ID"\n)', "en"),
        ("", '(\n    "id-ID",\n    "en-ID"\n)', "id"),
        ("", '(\n    "en-ID",\n    "id-ID"\n)', "en"),
        ("fr", "(\n    id\n)", "id"),
        ("", "", "en"),
    ]:
        core.lang.cache_clear()
        monkeypatch.setenv("MACPANEL_LANG", env)
        said["out"] = macos
        assert core.lang() == want, (env, macos)
    core.lang.cache_clear()


def test_the_short_commands_have_both_languages(two):
    for args in (["help"], ["open", "x"], ["logs"], ["restart"]):
        a, b = (two("macpanel", *args, env={"MACPANEL_LANG": x}) for x in ("id", "en"))
        assert a.returncode == b.returncode and a.stdout + a.stderr != b.stdout + b.stderr, args
