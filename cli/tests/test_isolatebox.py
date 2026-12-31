"""The closed box of a public site (isolatebox.py) with the real sandbox-exec: what the site can still do, what it cannot, and what the proof accepts."""

import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import pytest
from labcli import backupdest, backuploc, boxkit, core, isolatebox, isolaterec

pytestmark = pytest.mark.macos
NAME = "toko"
READ = "import sys\nfor p in sys.argv[1:]:\n  try: open(p).read(); print('baca')\n  except OSError as e: print(e.errno)"
WRITE = "import sys\nfor p in sys.argv[1:]:\n  try: open(p, 'a').write('x'); print('tulis')\n  except OSError as e: print(e.errno)"
CONNECT = "import socket, sys\nfor p in sys.argv[1:]:\n  try: socket.create_connection(('127.0.0.1', int(p)), 3).close(); print('sambung')\n  except OSError as e: print(e.errno)"


@pytest.fixture
def top(monkeypatch):
    top = Path(os.path.realpath(tempfile.mkdtemp(prefix="m")))
    root = top / "MacPanel"
    for m, k, v in (
        (core, "HOME", top),
        (core, "ROOT", root),
        (core, "APPS_DIR", root / "wwwroot"),
        (isolaterec, "DIR", root / "server/isolate"),
        (isolatebox, "RUN", top / "r"),
        (backupdest, "DEST_CONF", top / ".config/macminiops/backup-dest.conf"),
        (backuploc, "CATALOG", top / ".config/macminiops/backup-catalog.json"),
        (backuploc, "INTERNAL_ROOT", root / "backup/staging"),
    ):
        monkeypatch.setattr(m, k, v)
    for f in ("Documents/surat.txt", ".ssh/id", "Library/Keychains/login.keychain-db", ".config/macminiops/panel.db", "MacPanel/backup/staging/a.tar", "MacPanel/server/tasks/lain.sh"):
        (top / f).parent.mkdir(parents=True, exist_ok=True)
        (top / f).write_text("isi")
    for site in (NAME, "lain"):
        (root / "wwwroot" / site / ".git/hooks").mkdir(parents=True)
        (root / "wwwroot" / site / ".git/config").write_text("alamat")
        (root / "wwwroot" / site / ".env").write_text("rahasia")
    isolatebox.folders(NAME)
    yield top
    shutil.rmtree(top, ignore_errors=True)


def site(**kw):
    return isolatebox.Site(NAME, core.APPS_DIR / NAME, **kw)


def rules(*allow, trial=False, **kw):
    return isolatebox.profile(site(**kw), [{"kind": k, "what": str(w)} for k, w in allow], trial)


def inside(profile, *argv, **kw):
    return subprocess.run(isolatebox.boxed(profile, argv), capture_output=True, text=True, timeout=30, **kw)


def python(profile, code, *args):
    r = inside(profile, "/usr/bin/python3", "-I", "-c", code, *map(str, args))
    return r.stdout.split() or r.stderr


@pytest.fixture
def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(5)
        yield s.getsockname()[1]


# ---------------------------------------------------------------- files


def test_a_site_reads_and_writes_its_own_folder(top):
    own, box = core.APPS_DIR / NAME, isolaterec.state(NAME)
    assert python(rules(), READ, own / ".env") == ["baca"]
    assert python(rules(), WRITE, own / "a.txt", box / "tmp/a", box / "home/a", box / "log/php.log") == ["tulis"] * 4


def test_a_site_cannot_read_what_is_not_its_own(top):
    others = ["Documents/surat.txt", "MacPanel/wwwroot/lain/.env", ".ssh/id", "Library/Keychains/login.keychain-db", ".config/macminiops/panel.db", "MacPanel/backup/staging/a.tar"]
    others += ["MacPanel/server/tasks/lain.sh", f"MacPanel/wwwroot/{NAME}/.git/config", f"MacPanel/server/isolate/{NAME}/log/serve.log"]
    assert python(rules(), READ, *(top / x for x in others)) == ["1"] * len(others)
    r = inside(rules(), "/bin/ls", str(top))
    assert r.returncode and boxkit.REFUSED in r.stderr


def test_a_site_cannot_write_outside_or_change_its_git(top):
    own = core.APPS_DIR / NAME
    places = [top / "baru.txt", top / "Documents/surat.txt", own / ".git/config", own / ".git/hooks/post-merge", isolaterec.state(NAME) / "fpm.conf", isolaterec.state(NAME) / "log/serve.log"]
    assert python(rules(), WRITE, *places) == ["1"] * len(places)
    assert (top / "Documents/surat.txt").read_text() == "isi"


def test_nothing_that_is_found_by_its_path_can_be_replaced(top):
    box = isolaterec.state(NAME)
    code = "import os, sys\nfor p in sys.argv[1:]:\n  for f in (os.unlink, os.rmdir, lambda p: os.rename(p, p + '.x'), lambda p: os.symlink('/etc', p + '/../lain-' + os.path.basename(p))):\n    try: f(p); print('bisa')\n    except OSError as e: print(e.errno)"
    places = [core.APPS_DIR / NAME, box / "tmp", box / "home", box / "log", box / "log/php.log", isolatebox.RUN / NAME]
    assert "bisa" not in python(rules(), code, *places)
    assert all(p.exists() and not p.is_symlink() for p in places)


def test_the_script_of_its_own_schedule_can_be_read_and_not_changed(top):
    f = core.ROOT / "server/tasks/lain.sh"
    assert python(rules(scripts=(f,)), READ, f) == ["baca"] and python(rules(scripts=(f,)), WRITE, f) == ["1"]


def test_a_log_of_launchd_can_be_asked_what_it_is(top):
    """Its output goes to a log that it may not open. Node calls fstat on it and aborts when that is refused."""
    f = top / "Library/Logs/lab/toko.log"
    f.parent.mkdir(parents=True)
    code = "import os, sys\nos.fstat(1)\ntry: open(sys.argv[1]); print('baca')\nexcept OSError as e: print(e.errno)"
    with f.open("a") as out:
        r = subprocess.run(isolatebox.boxed(rules(outputs=(f,)), ["/usr/bin/python3", "-I", "-c", code, str(f)]), stdout=out, stderr=subprocess.DEVNULL, timeout=30)
    assert (r.returncode, f.read_text()) == (0, "1\n")


# ---------------------------------------------------------------- the network


def test_only_the_ports_of_the_site_can_be_reached_on_this_mac(top, port):
    assert python(rules(), CONNECT, port) == ["1"]
    assert python(rules(ports=(port,)), CONNECT, port) == ["sambung"]
    assert python(rules(("port", port)), CONNECT, port) == ["sambung"]


def test_an_app_can_listen_on_its_own_port_only(top, port):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    code = "import socket, sys\nfor p in sys.argv[1:]:\n  s = socket.socket()\n  try: s.bind(('127.0.0.1', int(p))); s.listen(); print('dengar')\n  except OSError as e: print(e.errno)"
    assert python(rules(listen=(free,)), code, free, free + 1) == ["dengar", "1"]


def test_the_shared_php_and_other_sockets_are_closed(top):
    d = Path(tempfile.mkdtemp(prefix="s", dir="/private/tmp"))
    with socket.socket(socket.AF_UNIX) as s:
        s.bind(str(d / "a.sock"))
        s.listen(1)
        code = "import socket, sys\ns = socket.socket(socket.AF_UNIX)\ntry: s.connect(sys.argv[1]); print('sambung')\nexcept OSError as e: print(e.errno)"
        assert python(rules(), code, d / "a.sock") == ["1"]
    assert '"/opt/homebrew/var"' in rules().split("(deny network-outbound", 1)[1].split("\n")[0]


# ---------------------------------------------------------------- what the owner allows


def test_the_owner_can_open_a_folder_to_read_or_to_write(top):
    f = top / "Documents/surat.txt"
    assert python(rules(("read", f.parent)), READ, f) == ["baca"] and python(rules(("read", f.parent)), WRITE, f) == ["1"]
    assert python(rules(("write", f.parent)), WRITE, f) == ["tulis"]


@pytest.mark.parametrize("trial", [False, True])
def test_keys_the_panel_and_the_backups_cannot_be_opened_by_anything(top, trial):
    """Not by allowing the folder, not by allowing the whole home folder, and not during a trial."""
    closed = [".ssh/id", "Library/Keychains/login.keychain-db", ".config/macminiops/panel.db", "MacPanel/backup/staging/a.tar", "MacPanel/server/tasks/lain.sh"]
    for allow in ([("write", top)], [("write", (top / x).parent) for x in closed]):
        r = rules(*allow, *(("port", p) for p in isolatebox.PANEL_PORTS), trial=trial)
        assert python(r, READ, *(top / x for x in closed)) == ["1"] * len(closed)
        assert python(r, WRITE, *(top / x for x in closed)) == ["1"] * len(closed)
        assert python(r, CONNECT, *isolatebox.PANEL_PORTS) == ["1"] * len(isolatebox.PANEL_PORTS)


def test_every_known_place_of_backups_is_closed(top):
    (top / ".config/macminiops/backup-dest.conf").write_text("BACKUP_DIR=/Volumes/Baru\nOFFSITE_DIR=/Volumes/Lama/salinan\n")
    (top / ".config/macminiops/backup-catalog.json").write_text(json.dumps({"items": [{"loc": "/Volumes/Dulu/arsip", "name": "20260101-010101", "at": 1, "size": 1}]}))
    got = [str(p) for p in isolatebox.never()]
    assert {"/Volumes/Baru/macmini-backup", "/Volumes/Lama/salinan", "/Volumes/Dulu/arsip/macmini-backup"} <= {*got}
    assert isolatebox.ANY_BACKUP in rules()


def test_during_a_trial_reading_is_allowed_and_writing_is_not(top, port):
    r = rules(trial=True)
    assert python(r, READ, top / "Documents/surat.txt", core.APPS_DIR / "lain/.env") == ["baca", "baca"]
    assert python(r, WRITE, top / "Documents/surat.txt") == ["1"] and python(r, CONNECT, port) == ["sambung"]


# ---------------------------------------------------------------- other programs


def test_programs_that_do_work_elsewhere_are_refused(top):
    for x in boxkit.HELPERS:
        if Path(x).exists():
            r = inside(rules(), x)
            assert r.returncode and boxkit.REFUSED in r.stderr, x


def test_a_site_cannot_stop_or_look_at_other_programs(top):
    p = subprocess.Popen(["/bin/sleep", "30"])
    try:
        code = "import os, sys\ntry: os.kill(int(sys.argv[1]), 0); print('bisa')\nexcept OSError as e: print(e.errno)"
        assert python(rules(), code, p.pid) == ["1"] and p.poll() is None
    finally:
        p.kill()
        p.wait()


# ---------------------------------------------------------------- the proof


def test_the_proof_holds_for_the_real_rules(top):
    for trial in (False, True):
        isolatebox.prove(site(), rules(trial=trial), trial)
    assert not [*isolaterec.DIR.glob(".bait-*"), *isolatebox.bait_folder().iterdir()], "nothing is left behind"


@pytest.mark.parametrize(
    "broken",
    [
        "(version 1)\n(allow default)\n",
        "(version 1)\n(deny default)\n",
        "(version 1)\n(rusak",
        "",
    ],
)
def test_the_proof_refuses_a_box_that_does_not_hold(top, broken):
    with pytest.raises(boxkit.Unproven):
        isolatebox.prove(site(), broken)


@pytest.mark.parametrize(
    "gone, trial",
    [
        (') file-read* (subpath "', False),  # the private files of the owner
        ("(deny file-write* (with", False),
        ("(deny file-write* (with", True),
        ('network-outbound (remote ip "localhost:*")', False),
        ("(require-all (require-any", True),  # the keys, the panel and the backups, when nothing else closes them
        ('network-outbound (remote ip "localhost:22")', True),
    ],
)
def test_the_proof_notices_a_rule_that_is_gone(top, gone, trial):
    """What a new version of macOS could do: accept the rules, and leave one out."""
    lines = rules(trial=trial).splitlines()
    left = [x for x in lines if gone not in x]
    assert len(left) == len(lines) - 1
    with pytest.raises(boxkit.Unproven):
        isolatebox.prove(site(), "\n".join(left), trial)


def test_the_proof_fails_when_the_tool_is_gone(top, monkeypatch):
    monkeypatch.setattr(isolatebox, "SANDBOX", "/tidak/ada")
    with pytest.raises(boxkit.Unproven):
        isolatebox.prove(site(), rules())


def test_the_processes_of_a_site_are_found(top):
    p = subprocess.Popen(isolatebox.boxed(rules(), ["/bin/sleep", "30"]))
    q = subprocess.Popen(["/bin/sleep", "30"])
    try:
        for _ in range(50):
            if p.pid in isolatebox.members(NAME):
                break
            time.sleep(0.05)
        here = isolatebox.members(NAME)
        assert p.pid in here and q.pid not in here
    finally:
        for x in (p, q):
            x.kill()
            x.wait()
