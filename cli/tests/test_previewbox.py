"""The closed box of a test copy (previewbox.py) with the real sandbox-exec: what gets out, what the proof accepts, and which processes belong to it."""

import json
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import pytest
from labcli import boxkit, core, previewbox, previewrec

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
    yield top
    shutil.rmtree(top, ignore_errors=True)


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


# Each way to put something else at a path, tried on every argument after the first two (folders to move things to). What worked is printed.
REPLACE = """
import os, sys
for p in sys.argv[3:]:
    for how, act in (('hapus', os.unlink), ('hapus folder', os.rmdir), ('pindah', lambda p: os.rename(p, sys.argv[1] + '/x')), ('pindah 2', lambda p: os.rename(p, sys.argv[2] + '/x')),
                     ('tautan', lambda p: os.symlink('/etc/hosts', p)), ('timpa', lambda p: os.rename(sys.argv[1] + '/pengganti', p))):
        try: act(p); print('BISA', how, p)
        except OSError: pass
print('selesai')
"""


def test_the_app_cannot_put_something_else_in_the_place_of_its_folders_logs_and_socket(box):
    """nginx, launchd and MacPanel use these from outside the box, and would follow a link to anywhere."""
    own, state, run = previewrec.folder(NAME), previewrec.state(NAME), previewbox.RUN / NAME
    s = previewbox.door(NAME, "8.4")
    logs = [state / "log" / x for x in ("serve.log", *previewbox.PHP_LOGS)]
    here = [own, state, *(state / x for x in ("tmp", "home", "log")), run, previewbox.sock(NAME, "8.4"), *logs]
    before = [p.lstat().st_ino for p in here]
    for d in (own, state / "tmp", state / "home"):
        (d / "pengganti").write_text("x")
    for a, b in ((own, state / "tmp"), (state / "tmp", state / "home")):
        assert python(rules(), REPLACE, a, b, *here) == "selesai"
    assert python(previewbox.download_profile(NAME, {}), REPLACE, own, state / "tmp", own, state / "tmp") == "selesai"
    assert [p.lstat().st_ino for p in here] == before
    s.close()


def test_php_can_add_to_its_logs_and_not_to_that_of_macpanel(box):
    logs = [previewrec.state(NAME) / "log" / x for x in ("serve.log", *previewbox.PHP_LOGS)]
    code = "import sys\nfor p in sys.argv[1:]:\n  try: open(p, 'a').write('x'); print('tulis')\n  except OSError as e: print(e.errno)"
    assert python(rules(), code, *logs).split() == ["1", "tulis", "tulis"]


def test_an_app_can_ask_what_its_output_is_and_not_read_it(box):
    """Its output goes to a log that it may not open. Node calls fstat on it and aborts when that is refused."""
    f = previewbox.log(NAME)
    with f.open("a") as out:
        code = "import os, sys\nos.fstat(1)\ntry: open(sys.argv[1]); print('baca')\nexcept OSError as e: print(e.errno)"
        r = subprocess.run([previewbox.SANDBOX, "-p", rules(), "/usr/bin/python3", "-I", "-c", code, str(f)], stdout=out, stderr=subprocess.DEVNULL, timeout=30)
    assert (r.returncode, f.read_text()) == (0, "1\n")


def test_links_that_an_older_version_let_in_are_taken_away(box):
    state, far = previewrec.state(NAME), box / "luar"
    far.mkdir(mode=0o755)
    (far / "penting.txt").write_text("isi penting")
    for d in (state / "tmp", state / "home", previewbox.RUN / NAME):
        d.rmdir()
        d.symlink_to(far)
    for x, link in (("serve.log", os.symlink), ("fpm.log", os.link)):
        (state / "log" / x).unlink()
        link(far / "penting.txt", state / "log" / x)
    (state / "log/php.log").unlink()
    (state / "log/php.log").mkdir()
    previewbox.folders(NAME)
    assert not any(p.is_symlink() for p in (state / "tmp", state / "home", previewbox.RUN / NAME, *(state / "log").iterdir()))
    assert all(p.is_file() and p.stat().st_nlink == 1 and p.read_text() == "" for p in (state / "log").iterdir())
    (state / "log").rename(state / "tmp/log")
    (state / "log").symlink_to(far)
    previewbox.folders(NAME)
    boxkit.own_file(previewbox.log(NAME), empty=True)
    assert not (state / "log").is_symlink() and sorted(p.name for p in far.iterdir()) == ["penting.txt"]
    assert (far / "penting.txt").read_text() == "isi penting" and far.stat().st_mode & 0o777 == 0o755


def test_installing_and_building_cannot_use_keys(box):
    """The scripts of a package run then, with the internet open. An agent would sign with the keys without anybody reading them."""
    (box / "Library/Keychains").mkdir(parents=True)
    (box / "Library/Keychains/login.keychain-db").write_text("kunci")
    (box / ".npmrc").write_text("token")
    r = python(previewbox.download_profile(NAME, {}), READ, box / ".npmrc", box / ".ssh/id", box / "Library/Keychains/login.keychain-db")
    assert r.split() == ["baca", "1", "1"]
    for x in ("Documents/surat.txt", "Desktop/a.txt", ".zsh_history", ".aws/credentials", "Library/Messages/chat.db", "Developer/lain/.env"):
        (box / x).parent.mkdir(parents=True, exist_ok=True)
        (box / x).write_text("isi")
        assert python(previewbox.download_profile(NAME, {}), READ, box / x) == "1", f"{x}: the other files of the owner are closed too"
    _, env = previewbox.downloading(NAME, {}, ["x"], {"PATH": "/bin", "SSH_AUTH_SOCK": "/x"})
    assert env == {"PATH": "/bin", "TMPDIR": str(previewrec.state(NAME) / "tmp")}


def test_a_log_that_is_kept_keeps_its_text(box):
    f = previewbox.log(NAME)
    f.write_text("baris lama\n")
    previewbox.folders(NAME)
    assert f.read_text() == "baris lama\n"
    boxkit.own_file(f, empty=True)
    assert f.read_text() == "" and f.stat().st_mode & 0o777 == 0o600


def test_a_socket_without_its_php_is_not_ready(box):
    """It is there, and accepts connections, before PHP-FPM is."""
    c = {"kind": "php", "php": "8.4"}
    assert previewbox._listens(NAME, c) is False
    s = previewbox.door(NAME, "8.4")
    assert previewbox.sock(NAME, "8.4").stat().st_mode & 0o777 == 0o600 and s.get_inheritable()
    assert previewbox._listens(NAME, c) is False
    s.close()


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
