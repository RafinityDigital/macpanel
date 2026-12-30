"""macpanel setup plan, db, redis, and mise: what is known before the download, what a failure halfway leaves, and the second attempt. Fake brew, lsof, and launchctl."""

import fcntl
import json
import os
import signal
import subprocess
import sys
import types
from pathlib import Path

import pytest
from labcli import backupdest, dbcore, dbver, dnscheck, pkglock, preflight, services
from labcli import cli as C
from labcli import dbswitch as sw
from labcli import setup as S
from labcli.shared_en import translate

CLI = Path(__file__).resolve().parents[1]

DRY = """==> Would install 1 formula:
mysql@8.0  8.0.46_7  (83.4MB)
==> Would install 2 dependencies for mysql@8.0:
libcbor
libfido2
==> Would upgrade 1 dependency for mysql@8.0:
protobuf 37.0 -> 37.1
"""
DRY_ALL = """==> Would install 3 formulae:
libcbor  0.13.0  (58.7KB)
libfido2  1.16.0  (381.7KB)
mysql@8.0  8.0.46_7  (83.4MB)
==> Would upgrade 1 formula:
protobuf 37.0 -> 37.1 (3.9MB)
"""
INFO = """==> mysql@8.0: stable 8.0.46 (bottled) [keg-only]
Open source relational database management system
Bottle Size: 83.4MB
Installed Size: 317.5MB
==> libcbor: stable 0.13.0 (bottled)
Installed Size: 200KB
==> protobuf: stable 37.1 (bottled)
Installed (on request)
"""


def done(rc=0, out="", err=""):
    return types.SimpleNamespace(returncode=rc, stdout=out, stderr=err)


def test_download_size_counts_the_packages_that_come_along():
    asked = []

    def run(cmd, **_):
        asked.append(cmd[1:])
        return done(out=INFO if cmd[1] == "info" else DRY_ALL if len(cmd) > 4 else DRY)

    need = preflight.brew_need("mysql@8.0", run=run, brew="brew")
    assert need == dict(download=83_400_000 + 58_700 + 381_700 + 3_900_000, packages=4, disk=83_400_000 + 58_700 + 381_700 + 3_900_000 + 317_500_000 + 200_000)
    assert all(c[0] == "info" or c[:2] == ["install", "--dry-run"] for c in asked), "read-only"


@pytest.mark.parametrize("out", ["", DRY.replace("  (83.4MB)", ""), "Error: No available formula"])
def test_an_unreadable_size_is_unknown_not_zero(out):
    need = preflight.brew_need("mysql@8.0", run=lambda cmd, **_: done(out=out), brew="brew")
    assert need["download"] is None and need["disk"] is None


def test_a_brew_that_hangs_without_internet_does_not_hang_the_plan():
    def run(cmd, timeout, **_):
        raise subprocess.TimeoutExpired(cmd, timeout)

    assert preflight.brew_need("redis", run=run, brew="brew") == dict(download=None, packages=1, disk=None)


@pytest.mark.parametrize(
    ("path", "cmd", "name"),
    [
        ("/Applications/DBngin.app/Contents/Resources/mysqld", "mysqld", "DBngin"),
        ("/System/Library/CoreServices/AirPlay Receiver.app/Contents/MacOS/AirPlay Receiver", "AirPlay Receiver", "AirPlay Receiver"),
        ("/opt/homebrew/opt/mysql/bin/mysqld", "mysqld", "mysqld"),
    ],
)
def test_the_program_on_the_port_is_named_the_way_you_know_it(path, cmd, name):
    run = lambda c, **_: done(out=f"{path}\n") if c[0] == "/bin/ps" else done(out=f"p412\nc{cmd}\nn127.0.0.1:3306\nn127.0.0.1:33060\n")
    assert preflight.port_user(3306, run=run, is_open=lambda p: True) == dict(name=name, cmd=cmd, pid=412, path=path)


def test_a_port_held_by_another_user_has_no_name_and_a_free_port_has_nobody():
    assert preflight.port_user(3306, run=lambda c, **_: done(1), is_open=lambda p: True) == dict(name="", cmd="", pid=None, path="")
    assert preflight.port_user(3306, run=None, is_open=lambda p: False) is None


@pytest.fixture
def box(tmp_path, monkeypatch):
    """b.busy = {port: program path}; b.fail = brew exit code; b.refuse = why a service does not start; b.up = a started part answers."""
    b = types.SimpleNamespace(tmp=tmp_path, calls=[], busy={}, fail=0, refuse="", up=True, started=set(), size=DRY.replace("mysql@8.0", "X"), online="401", inits=0)
    for n, p in {"PREFIX": "brew", "LAUNCH": "home/LaunchAgents", "LOGS": "home/Logs", "CRED": "home/cred", "SAVED": "mp/saved", "OPS": "mp/server", "SITES": "mp/server/nginx/sites"}.items():
        monkeypatch.setattr(S, n, tmp_path / p)
    monkeypatch.setattr(pkglock, "PATH", tmp_path / "home/update.lock")
    monkeypatch.setattr(dbver, "VAR", str(tmp_path / "brew/var"))
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(tmp_path / "versions.json"))
    for d in ("brew/etc", "brew/bin", "brew/opt", "home/cred"):
        (tmp_path / d).mkdir(parents=True)

    def add(formula):
        (tmp_path / "brew/opt" / formula).mkdir(exist_ok=True)
        if formula == "mise":
            (tmp_path / "brew/bin/mise").write_text("")

    def sh(cmd, **_):
        b.calls.append(cmd)
        if cmd[0].endswith("lsof"):
            port = int(cmd[4].rpartition(":")[2])
            return done(out=f"p77\nc{os.path.basename(b.busy[port])}\nn127.0.0.1:{port}\n" if b.busy.get(port) else "")
        if cmd[0] == "/bin/ps":
            return done(out=next(iter(b.busy.values())))
        if cmd[1] == "print":
            return done(1)
        if cmd[1:3] == ["services", "start"] or cmd[1] == "bootstrap":
            if b.refuse:
                return done(1, err=b.refuse)
            b.started.add(cmd[-1])
        if cmd[1:3] == ["install", "--dry-run"]:
            return done(out=b.size)
        return done(out=b.online if "https://ghcr.io/v2/" in cmd else "")

    def live(cmd):
        b.calls.append(cmd)
        if b.fail:
            return done(b.fail, "curl: (6) Could not resolve host: ghcr.io\n")
        add(cmd[-1])
        return done()

    def init(i):
        b.inits += 1
        S.Path(i.datadir).mkdir(parents=True)
        (S.Path(i.datadir) / "ibdata1").write_text("baru")

    def formula(eng, ver, log=print, runner=None, **_):
        if not S.have(dbver.formula(eng, ver)) and runner(["brew", "install", "--skip-post-install", dbver.formula(eng, ver)]).returncode:
            raise sw.SwitchError(f"brew install {dbver.formula(eng, ver)} gagal; tidak ada yang diubah. Pesan brew: curl: (6) Could not resolve host: ghcr.io")

    monkeypatch.setattr(S, "sh", sh)
    monkeypatch.setattr(S, "brew_live", live)
    monkeypatch.setattr(S, "answers", lambda e: b.up and bool(b.started))
    monkeypatch.setattr(S, "redis_answers", lambda: b.up and "redis" in b.started)
    monkeypatch.setattr(S, "port_open", lambda p: p in b.busy)
    monkeypatch.setattr(S, "LANG", "id")
    monkeypatch.setattr(sw, "install_formula", formula)
    monkeypatch.setattr(sw, "init_start", init)
    monkeypatch.setattr(sw, "stop_orphan", lambda *a, **k: True)
    for f, tries in ((S.setup_db, (2,)), (S.setup_redis, (2,)), (S.setup_mise, ()), (S.brew_install, (3,))):
        monkeypatch.setattr(f, "__defaults__", (*tries, lambda s: None))  # no real waiting
    b.add, b.brewed = add, lambda: [c for c in b.calls if c[1:2] == ["install"] and "--dry-run" not in c]
    b.run = lambda act, lang="id", **k: S.setup_cmd(types.SimpleNamespace(act=act, lang=lang, **k))
    return b


@pytest.mark.parametrize(("act", "extra", "port"), [("db", {"engine": "mariadb"}, 3306), ("db", {"engine": "mysql"}, 3307), ("db", {"engine": "pgsql"}, 5432), ("redis", {}, 6379)])
def test_a_busy_port_is_known_before_anything_is_downloaded(box, capsys, act, extra, port):
    box.busy[port] = "/Applications/DBngin.app/Contents/Resources/mysqld"
    assert box.run(act, **extra) == 1
    err = capsys.readouterr().err
    assert f"port {port} sedang dipakai DBngin (mysqld, PID 77)" in err and "Tutup program itu" in err
    assert box.brewed() == [] and not list((box.tmp / "brew/etc").iterdir())


def test_a_port_taken_during_the_download_names_the_step_and_keeps_the_package(box, capsys, monkeypatch):
    real = S.brew_live
    monkeypatch.setattr(S, "brew_live", lambda cmd: (real(cmd), box.busy.update({3306: "/usr/local/bin/mysqld"}))[0])
    assert box.run("db", engine="mariadb") == 1
    err = capsys.readouterr().err
    assert err.startswith("macpanel: berhenti di langkah 1 dari 3") and "mysqld (PID 77)" in err and "Jalankan lagi untuk melanjutkan" in err
    box.busy.clear()
    assert box.run("db", engine="mariadb") == 0 and len(box.brewed()) == 1, "the second attempt does not download again"


def test_no_internet_is_explained_and_the_next_try_works(box, capsys):
    box.fail = 1
    for lang, step, why in (("id", "langkah 1 dari 3", "periksa koneksi internet Mac ini"), ("en", "step 1 of 3", "check this Mac's internet connection")):
        assert box.run("db", lang, engine="mysql") == 1
        err = capsys.readouterr().err
        assert step in err and why in err and err.count("\n") == 1
    box.fail = 0
    assert box.run("db", engine="mysql") == 0 and "[3/3]" in capsys.readouterr().out


def test_an_attempt_cut_off_by_a_power_loss_does_not_block_the_next_one(box):
    data = box.tmp / "brew/var/mysql"
    left, yours = data.with_name("mysql.setup-20260101-010101"), data.with_name("mysql.setup-lama")
    for d in (left, yours):
        d.mkdir(parents=True)
        (d / "ibdata1").write_text("sisa")
    assert box.run("db", engine="mysql") == 0
    assert not left.exists() and yours.exists() and (data / "ibdata1").read_text() == "baru"


def test_our_own_server_still_starting_is_not_another_program(box, capsys):
    data = box.tmp / "brew/var/mariadb"
    data.mkdir(parents=True)
    (data / "ibdata1").write_text("penting")
    (box.tmp / "home/cred/db.env").write_text("MARIADB_ROOT_PASSWORD=lama-sekali-123\n")
    box.add(dbver.formula("mariadb"))
    box.busy[3306] = f"/opt/homebrew/opt/{dbver.formula('mariadb')}/bin/mariadbd"
    box.up = False
    assert box.run("db", engine="mariadb") == 1
    err = capsys.readouterr().err
    assert "macpanel service logs mariadb" in err and "sedang dipakai" not in err and box.inits == 0


def test_running_it_twice_changes_nothing(box, capsys):
    for act, extra in (("db", {"engine": "mariadb"}), ("redis", {}), ("mise", {})):
        assert box.run(act, **extra) == 0
    first = len(box.brewed())
    box.calls.clear()
    for act, extra in (("db", {"engine": "mariadb"}), ("redis", {}), ("mise", {})):
        assert box.run(act, **extra) == 0
    assert first == 3 and box.brewed() == [] and box.inits == 1 and capsys.readouterr().out.count("OK:") == 6


def test_redis_that_never_answers_points_to_its_log(box, capsys):
    box.up = False
    assert box.run("redis", "en") == 1
    err = capsys.readouterr().err
    assert "step 2 of 2" in err and "macpanel service logs redis" in err


def test_a_failed_brew_is_tried_again_then_reported(box, capsys):
    box.fail = 1
    assert box.run("mise") == 1
    assert len(box.brewed()) == 3 and "brew install mise gagal" in capsys.readouterr().err


def test_mise_without_its_command_is_not_reported_as_installed(box, capsys):
    box.add("mise")
    (box.tmp / "brew/bin/mise").unlink()
    assert box.run("mise") == 1 and "brew link mise" in capsys.readouterr().err


def test_two_installs_cannot_run_together_and_the_second_says_what_is_running(box, capsys):
    pkglock.PATH.write_text(json.dumps({"pid": 1, "what": "update all"}))
    fd = os.open(pkglock.PATH, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        assert box.run("redis", "en") == 1
        assert capsys.readouterr().err == "macpanel: another package job is running (update all); try again after it finishes\n"
        assert [b["code"] for b in S.plan_of("redis")["blocks"]] == ["busy"] and pkglock.owner() == "update all", "looking at the lock must not replace its note"
    finally:
        os.close(fd)
    assert pkglock.held() == "" and box.brewed() == []


def test_a_cancelled_install_says_how_far_it_got(box, capsys, monkeypatch):
    monkeypatch.setattr(S, "brew_live", lambda cmd: os.kill(os.getpid(), signal.SIGTERM))
    with pytest.raises(SystemExit) as e:
        box.run("db", engine="mysql")
    err = capsys.readouterr().err
    assert e.value.code == 128 + signal.SIGTERM and "langkah 1 dari 3" in err and "dihentikan sebelum selesai" in err
    assert not (box.tmp / "brew/var").exists() and pkglock.held() == ""


NO_BOTTLE = [
    "==> Fetching redis",
    "curl: (6) Could not resolve host: ghcr.io",
    'Error: redis: Failed to download resource "redis_bottle_manifest (8.0.3)"',
    "Download failed: https://ghcr.io/v2/homebrew/core/redis",
]


@pytest.mark.parametrize(
    ("lines", "why"),
    [
        (NO_BOTTLE, "curl: (6) Could not resolve host: ghcr.io"),
        (["Error: old", "==> x", "Error: Xcode is too old", "  Update it", ""], "Error: Xcode is too old"),
        (["a", "", "  b"], "b"),
        ([], ""),
    ],
)
def test_the_line_that_explains_a_failed_brew_is_picked_from_its_output(lines, why):
    assert S.brew_why(lines) == why


def test_a_failed_download_is_streamed_in_full_but_reported_in_one_plain_sentence(tmp_path, monkeypatch, capfd):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/brew").write_text("#!/bin/sh\n" + "\n".join(f"echo '{ln}' >&2" for ln in NO_BOTTLE) + "\nexit 1\n")
    (tmp_path / "bin/brew").chmod(0o755)
    monkeypatch.setattr(S, "PREFIX", tmp_path)
    monkeypatch.setattr(S, "FAKE", str(tmp_path))
    monkeypatch.setattr(S, "LANG", "en")
    with pytest.raises(S.SetupError) as e:
        S.brew_install("redis", retries=1)
    assert capfd.readouterr().out == "".join(f"  {ln}\n" for ln in NO_BOTTLE)
    assert S.reason(e.value) == "brew install redis failed; nothing was changed. The Homebrew download server cannot be reached: check this Mac's internet connection"


def test_an_error_of_several_lines_reaches_the_panel_as_one(box, capsys):
    box.refuse = "Error: Permission denied @ rb_sysopen\n  Try again\n"
    assert box.run("redis", "en") == 1
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "starting Redis" in err and "Permission denied @ rb_sysopen Try again. Run it again to continue" in err


@pytest.fixture
def real(tmp_path):
    """The real `lab` as its own process, in a temporary home and Homebrew prefix. brew(script) sets the fake brew. curl, lsof and launchctl are fake too, and
    every call is noted in asked(), so a test sees it when something else than brew was called."""
    prefix, log, started = tmp_path / "brew", tmp_path / "asked.log", []
    (prefix / "bin").mkdir(parents=True)

    def fake(name, script):
        (prefix / "bin" / name).write_text(f'#!/bin/sh\necho "{name} $*" >> "{log}"\n{script}\n')
        (prefix / "bin" / name).chmod(0o755)

    def start(*args):
        env = {"HOME": str(tmp_path / "home"), "MACPANEL_HOME": str(tmp_path / "mp"), "MACPANEL_BREW_PREFIX": str(prefix), "PATH": "/usr/bin:/bin"}
        cmd = [sys.executable, str(CLI / "macpanel"), "setup", *args]
        started.append(subprocess.Popen(cmd, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True))
        return started[-1]

    fake("curl", "printf 401")
    fake("lsof", "exit 1")
    fake("launchctl", "exit 1")
    installs = f'echo "==> Fetching $2"; mkdir -p "{prefix}/opt/$2"; touch "{prefix}/bin/$2"'
    brew = lambda script: fake("brew", 'case "$*" in *--dry-run*) exit 0;; esac\n' + script)
    brew("exit 1")  # without a fake in the prefix, `lab` would use the real Homebrew of this Mac
    yield types.SimpleNamespace(brew=brew, start=start, installs=installs, prefix=prefix, asked=lambda: log.read_text().splitlines() if log.exists() else [])
    for p in started:  # a failed assertion must not leave an endless fake brew behind
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL)
            p.communicate(timeout=60)


def test_the_real_command_installs_mise_once_with_the_brew_of_its_prefix(real):
    real.brew(real.installs)
    p = real.start("mise", "--lang", "en")
    out, err = p.communicate(timeout=60)
    assert (p.returncode, err) == (0, "") and "[1/1] downloading and installing mise\n  ==> Fetching mise\nOK: mise is installed." in out
    p = real.start("mise", "--lang", "id")
    assert p.communicate(timeout=60)[0] == "OK: mise sudah terpasang\n" and real.asked() == ["brew install mise"]


def test_an_install_stopped_by_the_panel_stops_brew_and_leaves_the_next_attempt_free(real):
    real.brew("trap 'touch \"$0.stopped\"; exit 1' TERM; echo '==> Fetching mise'; while :; do sleep 0.1; done")
    p = real.start("mise", "--lang", "en")
    lines = [p.stdout.readline(), p.stdout.readline()]
    p.terminate()  # only `lab` itself: it has to pass the stop on to brew
    err = p.communicate(timeout=60)[1]
    assert lines[1] == "  ==> Fetching mise\n" and p.returncode == 128 + signal.SIGTERM and (real.prefix / "bin/brew.stopped").exists()
    assert err == "macpanel: stopped at step 1 of 1 (downloading and installing mise): it was stopped before it finished. Run it again to continue; finished steps are skipped\n"
    real.brew(real.installs)
    p = real.start("mise", "--lang", "en")
    assert "OK: mise is installed." in p.communicate(timeout=60)[0] and p.returncode == 0


def test_two_real_installs_at_once_the_second_names_the_first_and_the_first_still_finishes(real):
    real.brew("echo '==> Fetching mise'; while [ ! -e \"$0.go\" ]; do sleep 0.05; done; " + real.installs)
    first = real.start("mise", "--lang", "en")
    assert [first.stdout.readline(), first.stdout.readline()][1] == "  ==> Fetching mise\n"
    second = real.start("redis", "--lang", "en")
    err = second.communicate(timeout=60)[1]
    assert second.returncode == 1 and err == "macpanel: another package job is running (setup mise); try again after it finishes\n"
    plan = json.loads(real.start("plan", "mise", "--json", "--lang", "en").communicate(timeout=60)[0])
    assert [b["code"] for b in plan["blocks"]] == ["busy"] and plan["online"] is True
    (real.prefix / "bin/brew.go").touch()
    assert "OK: mise is installed." in first.communicate(timeout=60)[0] and first.returncode == 0
    assert not [c for c in real.asked() if c.startswith(("launchctl", "brew install redis"))]


def test_the_plan_tells_size_space_port_and_what_is_in_the_way(box, capsys, monkeypatch):
    box.size = "==> Would install 1 formula:\nredis  8.12.2  (1.6MB)\n"
    p = S.plan_of("redis")
    assert (p["download"], p["packages"], p["port"], p["ready"], p["online"], p["blocks"]) == (1_600_000, 1, 6379, False, True, [])
    assert box.run("plan", target="redis", json=False) == 0 and "2 MB (1 paket)" in capsys.readouterr().out
    box.busy[6379] = "/Applications/Docker.app/Contents/MacOS/com.docker.backend"
    monkeypatch.setattr(preflight, "brew_need", lambda f, run, brew: dict(download=9, packages=1, disk=9e15))
    p = S.plan_of("redis")
    assert [b["code"] for b in p["blocks"]] == ["port", "space"] and "Docker (com.docker.backend, PID 77)" in p["blocks"][0]["text"]
    assert box.run("plan", "en", target="redis", json=False) == 1 and "BLOCKED: port 6379" in capsys.readouterr().out
    assert box.run("plan", target="redis", json=True) == 0 and json.loads(capsys.readouterr().out)["target"] == "redis"


def test_the_plan_without_internet_says_so_and_shows_no_size(box, capsys):
    box.size, box.online = "", "000"
    p = S.plan_of("mise")
    assert p["download"] is None and p["online"] is False and p["blocks"] == []
    box.run("plan", target="mise", json=False)
    out = capsys.readouterr().out
    assert "tidak terbaca" in out and "0 MB" not in out and "periksa koneksi internet" in out


def test_data_without_its_password_is_known_before_the_download(box):
    d = box.tmp / "brew/var/mysql"
    d.mkdir(parents=True)
    (d / "ibdata1").write_text("penting")
    p = S.plan_of("mysql")
    assert p["data"] == "kept" and [b["code"] for b in p["blocks"]] == ["data"] and "Data tidak disentuh" in p["blocks"][0]["text"]


def test_an_installed_part_needs_no_download_and_no_warning(box):
    box.add("mise")
    p = S.plan_of("mise")
    assert p["ready"] and p["download"] == 0 and p["blocks"] == [] and not any("--dry-run" in c for c in box.calls)


@pytest.fixture
def bare(box, monkeypatch):
    """A Mac right after a minimal install: the panel runs, everything else is empty."""
    monkeypatch.setattr(dnscheck, "system_lookup", lambda h: None)
    monkeypatch.setattr(dnscheck, "tailscale", lambda z: ("absent",))
    monkeypatch.setattr(backupdest, "read_dest", lambda: dict(BACKUP_DIR="", OFFSITE_DIR="", AGE_RECIPIENT=""))
    monkeypatch.setattr(S, "tld", lambda: "lab")
    monkeypatch.setattr(services, "switched_off", lambda c: c["id"] in box.off)
    box.off = set()
    box.rows = lambda: {r[0]: r for r in S.checks()}
    return box


def test_a_minimal_install_lists_what_is_missing_in_the_order_to_do_it(bare):
    rows = S.checks()
    todo = [r[0] for r in rows if r[1] == "todo" and not r[2]]
    want = ["php", "composer", "database", "ca", "dns", "site", "mise", "backup_disk", "backup_secrets", "tailscale"]  # a site only opens once certificates and DNS work
    assert [i for i in todo if i in want] == want
    assert [r[0] for r in rows if r[1] == "opt"] == ["mariadb", "mysql", "pgsql", "redis"], "one engine is enough, so the others are not tasks"
    assert all(r[4] and r[5] for r in rows if not r[2]), "every open item has a next step and a reason"


@pytest.mark.parametrize("lang", ["id", "en"])
def test_every_next_step_can_be_pasted_into_the_terminal(bare, monkeypatch, lang):
    monkeypatch.setattr(S, "LANG", lang)
    first = {r[0]: r[4].split()[0] for r in S.checks() if r[4]}
    assert first["https"] == "brew" and set(first.values()) <= {"macpanel", "brew", "cd", "launchctl", "mkcert", "nginx", "sudo", "tail", str(S.OPS / "panel/panel")}, first


def test_installed_parts_are_ticked_off(bare):
    for f in ("php@8.4", dbver.formula("mysql"), "redis", "mise"):
        bare.add(f)
    (bare.tmp / "brew/bin/composer").write_text("")
    (bare.tmp / "home/cred/db.env").write_text("MYSQL_ROOT_PASSWORD=rahasia-123\n")
    bare.started.add("redis")
    S.SITES.mkdir(parents=True)
    (S.SITES / "panel.conf").write_text("")
    assert not bare.rows()["site"][2], "the panel's own sites are not yours"
    (S.SITES / "toko.conf.disabled").write_text("")
    rows = bare.rows()
    assert all(rows[i][2] for i in ("php", "composer", "database", "mysql", "redis", "mise", "site")) and rows["mariadb"][1] == "opt"


def test_a_stopped_database_is_fine_when_you_stopped_it_and_a_task_when_it_died(bare):
    bare.add(dbver.formula("mysql"))
    (bare.tmp / "home/cred/db.env").write_text("MYSQL_ROOT_PASSWORD=rahasia-123\n")
    dead = bare.rows()["mysql"]
    assert dead[1:3] == ("todo", False) and dead[4] == "macpanel service start mysql" and dead[5] == "terpasang, tetapi tidak menjawab"
    bare.off.add("mysql")
    off = bare.rows()["mysql"]
    assert off[2] and off[5] == "terpasang, sedang dimatikan"


def test_every_check_speaks_the_chosen_language(bare, monkeypatch):
    idn = bare.rows()
    monkeypatch.setattr(S, "LANG", "en")
    en = bare.rows()
    assert idn.keys() == en.keys() and all(idn[i][5] != en[i][5] for i in idn if idn[i][5])


def test_check_prints_reasons_and_leaves_optional_parts_out_of_the_todo_line(monkeypatch, capsys):
    rows = [("panel", "must", True, "panel", "", ""), ("redis", "opt", False, "Redis", "macpanel setup redis", "opsional")]
    monkeypatch.setattr(S, "checks", lambda w: rows)
    monkeypatch.setattr(S, "LANG", "id")
    assert S.check(types.SimpleNamespace(wait=0, json=False)) == 0
    out = capsys.readouterr().out
    assert "  -     Redis (opsional)\n        -> macpanel setup redis" in out and "Baris ANDA" not in out
    S.check(types.SimpleNamespace(wait=0, json=True))
    assert json.loads(capsys.readouterr().out)["checks"][1] == dict(id="redis", level="opt", ok=False, what="Redis", next="macpanel setup redis", why="opsional")


def test_without_any_engine_the_error_names_the_page_that_installs_one(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(dbcore, "CRED", tmp_path)
    with pytest.raises(dbcore.NoEngine):
        dbcore.load_root()
    said = capsys.readouterr().err.removeprefix("macpanel: ").strip()
    assert said.endswith("pasang mesinnya di halaman Database, atau jalankan macpanel setup db mariadb|mysql|pgsql")
    assert translate(said).endswith("install an engine on the Databases page, or run macpanel setup db mariadb|mysql|pgsql")


def test_only_known_parts_are_accepted():
    p = C.build_parser()
    assert p.parse_args(["setup", "plan", "redis", "--json", "--lang", "en"]).target == "redis"
    for bad in (["setup", "plan", "nginx"], ["setup", "db", "redis"]):
        with pytest.raises(SystemExit):
            p.parse_args(bad)
