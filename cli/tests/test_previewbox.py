"""The closed box of a test copy (previewbox.py) with the real sandbox-exec: what gets out, what the proof accepts, and which processes belong to it."""

import json
import os
import signal
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import pytest
from labcli import core, previewbox, previewrec

pytestmark = pytest.mark.macos
NAME = "toko-a"


@pytest.fixture
def box(monkeypatch):
    top = Path(os.path.realpath(tempfile.mkdtemp(prefix="m")))
    for m, k, v in (
        (core, "HOME", top),
        (core, "ROOT", top / "MacPanel"),
        (core, "APPS_DIR", top / "MacPanel/wwwroot"),
        (previewrec, "DIR", top / "MacPanel/server/preview"),
        (previewbox, "RUN", top / "r"),
    ):
        monkeypatch.setattr(m, k, v)
    own = previewrec.folder(NAME)
    (own / ".git/hooks").mkdir(parents=True)
    (own / ".git/config").write_text("rahasia")
    (previewrec.folder("toko")).mkdir()
    (previewrec.folder("toko") / ".env").write_text("rahasia induk")
    (top / ".ssh").mkdir()
    (top / ".ssh/id").write_text("kunci")
    previewbox.folders(NAME)
    return top


def rules(opened=False, **c):
    return previewbox.profile(NAME, {"kind": "php", **c}, opened)


def inside(profile, *argv, **kw):
    return subprocess.run([previewbox.SANDBOX, "-p", profile, *map(str, argv)], capture_output=True, text=True, timeout=30, **kw)


def python(profile, code, *args):
    r = inside(profile, "/usr/bin/python3", "-I", "-c", code, *args)
    return r.stdout.strip() or r.stderr


def test_the_proof_holds_for_the_real_rules(box):
    previewbox.prove(rules())
    previewbox.prove(rules(port=18080, engine="mariadb", db="toko_a"))
    previewbox.prove(rules(opened=True), opened=True)


@pytest.mark.parametrize(
    "hole",
    [
        "(allow network*)",
        '(allow network-outbound (remote ip "*:587"))',
        '(allow network-outbound (remote ip "*:443"))',
        '(allow network-outbound (remote ip "localhost:*"))',
        '(allow network-outbound (remote udp "*:53"))',
    ],
)
def test_every_hole_is_noticed(box, hole):
    with pytest.raises(previewbox.Unproven):
        previewbox.prove(rules() + hole)


def test_rules_without_the_ban_are_noticed(box):
    with pytest.raises(previewbox.Unproven):
        previewbox.prove(rules().replace("(deny network*)", ""))


def test_only_a_refusal_of_macos_is_proof(box, monkeypatch):
    """The words that the probe looks for must come from the error, not from the name that bash puts in front of it."""
    monkeypatch.setattr(previewbox, "REFUSED", "No route to host")
    with pytest.raises(previewbox.Unproven):
        previewbox.prove(rules())


@pytest.mark.parametrize("fake", ["/usr/bin/false", "/usr/bin/true", "/nonexistent"])
def test_a_probe_that_does_not_run_is_no_proof(box, monkeypatch, fake):
    monkeypatch.setattr(previewbox, "SANDBOX", fake)
    with pytest.raises(previewbox.Unproven):
        previewbox.prove(rules())


def test_a_probe_that_hangs_is_no_proof(box, monkeypatch):
    monkeypatch.setattr(previewbox, "PROBE", "sleep 30")
    monkeypatch.setattr(previewbox, "PROBE_SECS", 1)
    with pytest.raises(previewbox.Unproven):
        previewbox.prove(rules())


READ = "import sys\nfor p in sys.argv[1:]:\n  try: open(p).read(); print('baca')\n  except OSError as e: print(e.errno)"
WRITE = "import sys\nfor p in sys.argv[1:]:\n  try: open(p, 'a').write('x'); print('tulis')\n  except OSError as e: print(e.errno)"


def test_the_box_reads_and_writes_only_its_own(box):
    own, toko = previewrec.folder(NAME), previewrec.folder("toko")
    (own / "a.txt").write_text("a")
    link = own / "tautan"
    link.symlink_to(toko / ".env")
    record = previewrec.DIR / "preview.json"
    record.write_text("{}")
    assert python(rules(), READ, own / "a.txt", toko / ".env", link, box / ".ssh/id", record, own / ".git/config").split() == ["baca", *["1"] * 5]
    assert python(rules(), WRITE, own / "a.txt", toko / ".env", toko / "baru", link, box / "x", record, own / ".git/hooks/x").split() == ["tulis", *["1"] * 6]
    assert (toko / ".env").read_text() == "rahasia induk"


def test_a_name_with_quotes_cannot_add_rules(box, monkeypatch):
    monkeypatch.setattr(core, "HOME", box / 'a") (allow network*) ("')
    previewbox.prove(rules())
    monkeypatch.setattr(core, "HOME", box / "a\nb")
    with pytest.raises(previewbox.Unproven):
        rules()


CONNECT = "import socket, sys\nfor a in sys.argv[1:]:\n  s = socket.socket(); s.settimeout(3)\n  try: s.connect(('127.0.0.1', int(a))); print('masuk')\n  except OSError as e: print(e.errno)"


def test_only_the_port_of_its_own_database_is_open(box, monkeypatch):
    with socket.socket() as db, socket.socket() as other:
        for s in (db, other):
            s.bind(("127.0.0.1", 0))
            s.listen(5)
        monkeypatch.setitem(previewbox.dbcore.ENG["mariadb"], "port", db.getsockname()[1])
        ports = (db.getsockname()[1], other.getsockname()[1])
        assert python(rules(engine="mariadb", db="toko_a"), CONNECT, *ports).split() == ["masuk", "1"]
        assert python(rules(engine="mariadb", db=""), CONNECT, *ports).split() == ["1", "1"], "no database of its own: not even the port of the engine"


def test_what_lives_in_the_box_is_found_and_ended(box):
    free = subprocess.Popen(["/bin/sleep", "60"])
    # leaves its parent and its process group, as a daemon does
    code = "import os, subprocess, sys\nif os.fork(): os._exit(0)\nos.setsid()\np = subprocess.Popen(['/bin/sleep', '60'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\nprint(os.getpid(), p.pid, flush=True)\nos.close(1); os.close(2); p.wait()"
    try:
        here = sorted(map(int, python(rules(), code).split()))
        assert len(here) == 2 and sorted(previewbox.members(NAME)) == here
        assert previewbox.members(NAME, only_open=True) == []
        previewbox.end(NAME)
        assert previewbox.members(NAME) == [] and free.poll() is None
    finally:
        free.kill()
        free.wait()


def test_an_open_box_is_told_from_a_closed_one(box):
    procs = [subprocess.Popen([previewbox.SANDBOX, "-p", rules(o), "/bin/sleep", "60"]) for o in (False, True)]
    try:
        until = time.monotonic() + 10
        while len(previewbox.members(NAME)) < 2 and time.monotonic() < until:
            time.sleep(0.1)
        assert previewbox.members(NAME, only_open=True) == [procs[1].pid]
        previewbox.end(NAME, only_open=True)
        assert procs[0].poll() is None and procs[1].wait(5) == -signal.SIGKILL
    finally:
        for p in procs:
            p.kill()
            p.wait()


def test_the_box_of_another_copy_is_not_this_one(box):
    (previewrec.folder("toko-b") / ".git").mkdir(parents=True)
    previewbox.folders("toko-b")
    p = subprocess.Popen([previewbox.SANDBOX, "-p", previewbox.profile("toko-b", {"kind": "php"}), "/bin/sleep", "60"])
    try:
        until = time.monotonic() + 10
        while not previewbox.members("toko-b") and time.monotonic() < until:
            time.sleep(0.1)
        assert previewbox.members("toko-b") == [p.pid] and previewbox.members(NAME) == []
    finally:
        p.kill()
        p.wait()


def test_an_app_on_all_networks_is_refused(box):
    for host, ok in (("127.0.0.1", True), ("0.0.0.0", False)):
        with socket.socket() as s:
            s.bind((host, 0))
            s.listen(1)
            port = s.getsockname()[1]
            assert (previewbox.listens_outside(port, [os.getpid()]) == "") is ok
            assert previewbox.listens_outside(port, [1]) == "port aplikasi di salinan ini dipakai program lain"
    assert previewbox.listens_outside(port, [os.getpid()]) != "", "nobody listens"


def test_the_app_gets_no_settings_of_the_panel(box, monkeypatch):
    monkeypatch.setenv("MACPANEL_SECRET", "x")
    monkeypatch.setenv("SSH_AUTH_SOCK", "/tmp/x")
    e = previewbox.environment(NAME)
    assert "MACPANEL_SECRET" not in e and "SSH_AUTH_SOCK" not in e and e["HOME"].endswith(f"preview/{NAME}/home")


def test_how_an_app_is_started_is_private_and_without_mise(box, monkeypatch):
    own = previewrec.folder(NAME)
    (own / "package.json").write_text(json.dumps({"scripts": {"start": "next start"}}))
    monkeypatch.setattr(previewbox, "_where", lambda t: f"/alat/{t}/bin")
    previewbox.write_app(NAME, [core.MISE, "exec", "node@24", "--", "pnpm", "start", "-p", "3001"], {"HOST": "0.0.0.0", "A": "b"})
    assert (previewrec.state(NAME) / "run.json").stat().st_mode & 0o777 == 0o600
    argv, env = previewbox.program(NAME, {"kind": "next", "port": 3001})
    assert argv == ["/bin/sh", "-c", "next start -p 3001"]
    assert env["HOST"] == env["HOSTNAME"] == "127.0.0.1" and env["PORT"] == "3001" and env["A"] == "b" and "/alat/node@24/bin" in env["PATH"]


def test_an_app_that_answers_from_outside_the_box_is_not_ready(box, monkeypatch):
    monkeypatch.setattr(previewbox, "_listens", lambda *a: True)
    with pytest.raises(previewbox.Unproven):
        previewbox._ready(NAME, {"kind": "php", "php": "8.4"})
