"""Backups made for an update: updates in a row go by one backup, it is marked in its own folder, and it neither pushes out the ordinary backups nor takes a turn
of the schedule. The first half runs the real backup.sh in a fake HOME (Box in test_backup_script.py), the second half the Python that reads its result."""

import hashlib
import json
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest
from labcli import backup as B
from labcli import backupcatch as C
from labcli import backupdest as bd
from labcli import backuploc as L
from labcli import dbver, restore, restorebox, services, update
from test_backup_location_matrix import make_backup, world  # noqa: F401 - fixture
from test_backup_schedule import running_backup
from test_backup_script import Box
from test_restore import M, empty  # noqa: F401 - fixture

CLI = Path(__file__).resolve().parents[1]
HOUR, DAY = 3600, 86400
name_at = lambda t: time.strftime("%Y%m%d-%H%M%S", time.localtime(t))
mark = lambda purpose: json.dumps({"manifest": 1, "skipped": [], **({"purpose": purpose} if purpose else {})}, indent=1)


# ---------------------------------------------------------------- the real script


@pytest.fixture
def box(tmp_path):
    """`macpanel restore manifest` is fake (the real one looks at this whole Mac); listing and cleaning up are done by the real `lab`, in the fake HOME."""
    b = Box(tmp_path)
    b.stub(
        "macpanel",
        f'case "$*" in "restore manifest"*) case "$*" in *"--purpose update"*) W=\', "purpose": "update"\';; esac; echo "{{\\"skipped\\": []${{W:-}}}}";; '
        f'"backup prune"*|"backup list"*) exec "{sys.executable}" "{CLI}/macpanel" "$@";; *) :;; esac',
    )
    (b.mp / "server/scripts/backup.sh").symlink_to(b.script)
    b.purposes = lambda root=None: {n: json.loads(((root or b.staging) / n / "manifest.json").read_text()).get("purpose", "") for n in b.names(root)}

    def update_run(*databases):
        """What `macpanel update apply` does before it touches a package."""
        time.sleep(1.1)  # a backup name only goes down to the second
        env = {"HOME": str(b.home), "MACPANEL_HOME": str(b.mp), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "TMPDIR": str(b.home), "PYTHONPATH": str(CLI), "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.run([sys.executable, "-c", f"from labcli import update; update._backup_or_die({databases!r})"], env=env, capture_output=True, text=True, timeout=120)

    def old(age, purpose=""):
        d = b.staging / name_at(time.time() - age)
        d.mkdir()
        (d / "manifest.json").write_text(mark(purpose))
        (d / "SHA256SUMS").write_text(f"{'0' * 64}  manifest.json\n")
        return d.name

    b.update, b.old = update_run, old
    return b


@pytest.mark.macos
def test_three_updates_in_a_row_make_one_backup(box):
    runs = [box.update() for _ in range(3)]
    assert [r.returncode for r in runs] == [0, 0, 0], runs[-1].stdout + runs[-1].stderr
    (name,) = box.names()
    assert f"OK: {box.staging / name}" in runs[0].stdout
    assert [r.stdout for r in runs[1:]] == [f"memakai backup {name}, dibuat 1 menit lalu\n"] * 2, "one line that names it and its age"
    assert box.purposes() == {name: "update"} and box.last()["purpose"] == "update"
    assert subprocess.run(["/usr/bin/shasum", "-a", "256", "-c", "SHA256SUMS"], cwd=box.staging / name, capture_output=True).returncode == 0


@pytest.mark.macos
def test_an_update_that_touches_a_database_always_makes_its_own_backup(box):
    assert [box.update(*db).returncode for db in ((), ["mysql@8.4"], ["mysql@8.4"], ())] == [0] * 4
    assert len(box.names()) == 2 and set(box.purposes().values()) == {"update"}, "three were made, two are kept; the last update went by the newest"


@pytest.mark.macos
def test_an_ordinary_backup_from_just_now_is_enough_and_stays_ordinary(box):
    assert box.run(BACKUP_FORCE="1").returncode == 0
    assert "memakai backup" in box.update().stdout and list(box.purposes().values()) == [""]


@pytest.mark.macos
def test_updates_do_not_push_out_the_ordinary_backups(box):
    (box.cfg / "backup.conf").write_text("KEEP=4\n")
    mine = [box.old(n * DAY) for n in (4, 3, 2, 1)]
    for _ in range(4):
        assert box.update("mysql@8.4").returncode == 0
    assert box.names()[:4] == mine and len(box.names()) == 6
    time.sleep(1.1)
    assert box.run().returncode == 0
    assert set(mine) - set(box.names()) == {mine[0]}, "a scheduled one replaces the oldest ordinary one, as before"


@pytest.mark.macos
@pytest.mark.parametrize(
    "env", [{}, {"BACKUP_PURPOSE": "update"}, {"BACKUP_FORCE": "1"}, {"BACKUP_FORCE": "1", "BACKUP_PURPOSE": "x"}], ids=["schedule", "schedule-with-the-mark", "by-hand", "unknown"]
)
def test_only_a_backup_for_an_update_is_marked(box, env):
    assert box.run(**env).returncode == 0
    assert list(box.purposes().values()) == [""] and box.last()["purpose"] == "" and (box.cfg / "backup-attempt").exists()


@pytest.mark.macos
@pytest.mark.parametrize("ago,runs", [(4 * DAY, True), (1 * DAY, False)])
def test_the_schedule_goes_by_the_last_ordinary_backup(box, ago, runs):
    (box.cfg / "backup.conf").write_text("EVERY_DAYS=3\n")
    box.old(ago)
    box.old(HOUR, "update")
    box.old(2 * HOUR, "update")
    r = box.run()
    assert (len(box.names()) == 4, "kurang dari 3 hari" in r.stdout) == (runs, not runs), r.stdout


@pytest.mark.macos
def test_plugging_in_the_disk_makes_the_daily_backup_also_after_an_update(box):
    root = box.disk()
    assert box.run(BACKUP_FORCE="1", BACKUP_PURPOSE="update").returncode == 0 and list(box.purposes(root).values()) == ["update"]
    time.sleep(1.1)
    for n in (2, 2):  # the second time there is an ordinary one from today
        assert box.run(BACKUP_ON_MOUNT="1").returncode == 0 and len(box.names(root)) == n


@pytest.mark.macos
def test_the_turn_of_the_schedule_is_not_used_up_by_an_update(box):
    """`macpanel backup catchup` reads backup-attempt: the slot from before the login must still be caught up after an update."""
    assert box.run(BACKUP_FORCE="1", BACKUP_PURPOSE="update").returncode == 0
    assert not (box.cfg / "backup-attempt").exists()


@pytest.mark.macos
def test_the_schedule_waits_for_a_backup_that_is_made_for_an_update(box):
    with running_backup() as pid:
        box.lock.mkdir()
        (box.lock / "pid").write_text(str(pid))
        (box.lock / "update").touch()
        assert box.run(BACKUP_FORCE="1").returncode == 5, "a person is told at once"
        env = {"HOME": str(box.home), "MACPANEL_HOME": str(box.mp), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "TMPDIR": str(box.home)}
        p = subprocess.Popen(["/bin/bash", str(box.script)], env=env, stdout=subprocess.PIPE, text=True)
        time.sleep(1.5)
        assert p.poll() is None and box.names() == []
    out = p.communicate(timeout=60)[0]
    assert p.returncode == 0 and len(box.names()) == 1 and "sedang berjalan" not in out and not box.lock.exists()


@pytest.mark.macos
def test_the_offsite_copy_keeps_them_apart_too(box):
    root = box.disk("Offsite")
    (box.cfg / "backup-dest.conf").write_text(f"BACKUP_DIR=\nOFFSITE_DIR={root.parent}\nAGE_RECIPIENT=\n")
    (box.cfg / "backup.conf").write_text("KEEP=2\n")
    days = {"20260101-020000": "", "20260102-020000": "", "20260103-020000": "", "20260104-020000": "update", "20260105-020000": "update", "20260106-020000": "update"}
    for n, purpose in days.items():
        (root / n).mkdir()
        (root / n / "manifest.json").write_text(mark(purpose))
    assert box.run(BACKUP_FORCE="1", BACKUP_PURPOSE="update").returncode == 0
    assert box.names(root)[:-1] == ["20260102-020000", "20260103-020000", "20260106-020000"]


def test_the_script_keeps_as_many_as_the_panel():
    assert f"\nKEEP_UPDATES={L.KEEP_UPDATES} " in (CLI / "backup.sh").read_text()


# ---------------------------------------------------------------- which backup an update goes by


@pytest.fixture
def mac(world, monkeypatch, tmp_path):  # noqa: F811
    """The internal disk is the active location. x.last(...) = a backup that was started `ago` seconds ago and what backup.sh wrote about it."""
    world.now, world.made = 1_790_000_000, []
    bd.write_dest({"BACKUP_DIR": "", "OFFSITE_DIR": "", "AGE_RECIPIENT": ""})
    monkeypatch.setattr(update.time, "time", lambda: world.now)
    record = tmp_path / ".config/macminiops/backup-last.json"
    record.parent.mkdir(parents=True)

    def last(ago=300, **changed):
        d = world.internal / name_at(world.now - ago)
        make_backup(world.internal, d.name)
        (d / "manifest.json").write_text(mark("update"))
        world.record = {"ok": True, "loc": "internal", "name": d.name, "started": world.now - ago, "at": world.now - ago + 40, "unread": 0, "skipped": [], "purpose": "update", **changed}
        record.write_text(json.dumps(world.record))
        return d

    def stream(cmd, env=None):
        world.made.append(env)
        record.write_text(json.dumps({"ok": True, "at": world.now, "skipped": []}))
        return 0

    monkeypatch.setattr(update, "stream", stream)

    def reused(databases=()):
        world.made.clear()
        update._backup_or_die(databases)
        return not world.made

    world.last, world.reused, world.write = last, reused, lambda d: record.write_text(json.dumps(d))
    return world


@pytest.mark.parametrize("ago,want", [(0, True), (60 * 60, True), (60 * 60 + 1, False), (61 * 60, False), (-1, False), (-DAY, False)])
def test_a_backup_is_new_for_one_hour_after_it_was_started(mac, capsys, ago, want):
    """Below zero: the clock went back since, so nothing is known about its age."""
    d = mac.last(ago, at=mac.now - max(0, ago))
    assert mac.reused() is want
    if want:
        assert capsys.readouterr().out == f"memakai backup {d.name}, dibuat {max(1, ago // 60)} menit lalu\n"
    else:
        assert mac.made[0]["BACKUP_FORCE"] == "1" and mac.made[0]["BACKUP_PURPOSE"] == "update"


def test_never_reused_for_an_update_that_touches_a_database(mac):
    mac.last()
    assert mac.reused() and not mac.reused(["mysql@8.4"])


@pytest.mark.parametrize(
    "changed",
    [
        dict(ok=False),
        dict(loc="/Volumes/Lain"),
        dict(skipped=["mariadb"]),
        dict(skipped=None),
        dict(unread=2),
        dict(at=1_790_000_001),
        dict(started=None),
        dict(started="1"),
        dict(name="../x"),
        dict(name=None),
    ],
    ids=["failed", "elsewhere", "partial", "unknown-what-is-missing", "unreadable-files", "ended-in-the-future", "old-record", "odd-start", "odd-name", "no-name"],
)
def test_a_record_that_leaves_doubt_means_a_new_backup(mac, changed):
    mac.last()
    good = dict(mac.record)
    assert mac.reused()
    mac.write({**good, **changed})
    assert not mac.reused()


@pytest.mark.parametrize("why", ["gone", "cut-off", "no-checksums", "checksums-unreadable", "no-manifest", "partial", "link"])
def test_a_folder_that_leaves_doubt_means_a_new_backup(mac, why, tmp_path):
    d = mac.last()
    good = dict(mac.record)
    assert mac.reused()
    mac.write(good)
    if why == "gone":
        B.shutil.rmtree(d)
    if why == "cut-off":
        (d / "developer.tar.gz").unlink()
    if why == "no-checksums":
        (d / "SHA256SUMS").unlink()
    if why == "checksums-unreadable":
        (d / "SHA256SUMS").write_bytes(b"\xff\xfe")
    if why == "no-manifest":
        (d / "manifest.json").unlink()
    if why == "partial":
        (d / "manifest.json").write_text(json.dumps({"skipped": ["mariadb"]}))
    if why == "link":
        d.rename(tmp_path / "asli")
        d.symlink_to(tmp_path / "asli")
    assert not mac.reused()


def test_a_backup_at_the_location_from_before_is_not_reused(mac):
    """The disk was chosen after that backup: the update has to be able to count on the location that is in use."""
    mac.last()
    good = dict(mac.record)
    assert mac.reused()
    mac.mounted.add(str(mac.disk))
    bd.write_dest({"BACKUP_DIR": str(mac.disk), "OFFSITE_DIR": "", "AGE_RECIPIENT": ""})
    mac.write(good)
    assert not mac.reused()


# ---------------------------------------------------------------- retention


@pytest.fixture
def ext(world):  # noqa: F811
    """Active location = an external disk without backups. x.add(day, "update") adds one from that day of January 2026."""
    world.mounted.add(str(world.disk))
    bd.write_dest({"BACKUP_DIR": str(world.disk), "OFFSITE_DIR": "", "AGE_RECIPIENT": ""})
    world.root = world.disk / L.SUBDIR
    for old in list(world.root.iterdir()):
        B.shutil.rmtree(old)

    def add(day, purpose="", files=(), hour=2):
        d = world.root / f"202601{day:02d}-{hour:02d}0000"
        make_backup(world.root, d.name)
        for f, data in {"manifest.json": mark(purpose).encode(), **dict.fromkeys(files, b"dump")}.items():
            (d / f).write_bytes(data)
            with open(d / "SHA256SUMS", "a") as s:
                s.write(f"{hashlib.sha256(data).hexdigest()}  {f}\n")
        return d.name

    world.add = add
    return world


def prune(keep, days=0):
    B.bk_prune(types.SimpleNamespace(keep=keep, days=days, dry_run=False, auto=False, expect=None, loc=""))


def left(w):
    return sorted(p.name for p in w.root.iterdir())


def test_five_updates_leave_all_four_ordinary_backups(ext, capsys):
    mine = [ext.add(d) for d in (1, 2, 3, 4)]
    ups = [ext.add(d, "update") for d in (5, 6, 7, 8, 9)]
    prune(4)
    assert left(ext) == [*mine, *ups[-2:]]
    assert "melebihi 2 backup sebelum pembaruan" in capsys.readouterr().out
    ext.add(10)
    prune(4)
    assert left(ext) == [*mine[1:], *ups[-2:], "20260110-020000"]


@pytest.mark.parametrize("keep,days", [(1, 0), (2, 0), (4, 0), (60, 1), (2, 20)])
def test_the_ordinary_backups_fare_as_if_there_were_no_others(ext, monkeypatch, keep, days):
    monkeypatch.setattr(B.time, "time", lambda: L.made_at("20260128-020000"))
    for d in (3, 9, 15, 20, 26):
        ext.add(d)
    alone = B.bk_plan(keep, days)
    for d in (1, 4, 10, 16, 27):
        ext.add(d, "update")
    assert [x for x in B.bk_plan(keep, days) if not L.purpose(ext.root / x[0])] == alone


def test_age_counts_for_both_and_the_newest_of_all_stays(ext, monkeypatch):
    monkeypatch.setattr(B.time, "time", lambda: L.made_at("20260130-020000"))
    old, mine, first, second = ext.add(1), ext.add(2), ext.add(3, "update"), ext.add(4, "update")
    assert B.bk_plan(4, 7) == [(first, "lebih tua dari 7 hari"), (old, "lebih tua dari 7 hari")]
    assert {mine, second}.isdisjoint(n for n, _ in B.bk_plan(4, 7))


def test_the_last_copy_of_a_database_stays_whatever_it_was_made_for(ext):
    held = ext.add(1, "update", [dbver.DUMPS["mariadb"]])
    others = [ext.add(d, "update") for d in (2, 3, 4)]
    mine = ext.add(5)
    prune(1)
    assert left(ext) == [held, *others[-2:], mine]


def test_a_cut_off_copy_does_not_count(ext):
    whole = [ext.add(d, "update") for d in (1, 2)]
    bad = ext.add(3, "update")
    (ext.root / bad / "developer.tar.gz").unlink()
    prune(1)
    assert left(ext) == [*whole, bad]


def test_nothing_is_deleted_while_the_disk_is_away(ext):
    for d in range(1, 8):
        ext.add(d, "update")
    ext.mounted.clear()
    assert B.bk_plan(1, 1) == []


# ---------------------------------------------------------------- the mark, and those who read it


@pytest.mark.parametrize(
    "text,want", [(None, ""), ("{", ""), ("[]", ""), ('{"manifest": 1, "skipped": []}', ""), ('{"purpose": 7}', ""), ('{"purpose": "lain"}', ""), ('{"purpose": "update"}', "update")]
)
def test_backups_without_the_mark_are_ordinary(tmp_path, text, want):
    if text is not None:
        (tmp_path / "manifest.json").write_text(text)
    assert L.purpose(tmp_path) == want and L.skipped(tmp_path) == []


def test_the_restore_reads_manifests_with_and_without_the_mark(tmp_path):
    for m in (M, {**M, "purpose": "update"}):
        (tmp_path / "manifest.json").write_text(json.dumps(m))
        assert restorebox.read_manifest(tmp_path)["brew"] == M["brew"]


def test_the_manifest_has_the_mark_only_when_asked(monkeypatch, empty):  # noqa: F811
    monkeypatch.setattr(restore, "plain_files", lambda: ([], []))
    monkeypatch.setattr(restore, "docker_state", lambda: None)
    monkeypatch.setattr(restore.setup, "root_keys", dict)
    monkeypatch.setattr(services, "snapshot", list)
    assert restore.manifest(purpose="update")["purpose"] == "update" and "purpose" not in restore.manifest()


def test_the_list_knows_the_mark_also_when_the_disk_is_away(ext):
    mine, up = ext.add(1), ext.add(2, "update")
    rows = lambda: {r["name"]: r["purpose"] for r in L.listing() if r["loc"] == str(ext.disk)}
    assert rows() == {mine: "", up: "update"}
    ext.mounted.clear()
    assert rows() == {mine: "", up: "update"}


def test_a_catalog_from_the_version_before_is_read_again(ext):
    up = ext.add(20, "update")
    cat = L.refresh()
    for i in cat["items"]:
        del i["purpose"]
    L.save_catalog(cat)
    assert next(i for i in L.refresh()["items"] if i["name"] == up)["purpose"] == "update"


@pytest.fixture
def records(world, tmp_path):  # noqa: F811
    d = tmp_path / ".config/macminiops"
    d.mkdir(parents=True)
    L.save_catalog({"items": []})
    return lambda f, **k: (d / f"backup-{f}.json").write_text(json.dumps({"ok": True, "loc": "internal", "skipped": [], **k}))


def test_a_backup_for_an_update_is_no_turn_of_the_schedule(records):
    records("last", at=500)
    assert update.last_ordinary() == 500, "a record from the version before: ordinary"
    records("last", at=900, purpose="update")
    records("good", at=300, purpose="")
    assert update.last_ordinary() == 300 and update.backup_state()["last"] == 900, "for automatic updates any backup is a recent backup"


def test_the_catalog_knows_the_ordinary_backup_behind_two_updates(records):
    records("last", at=900, purpose="update")
    records("good", at=800, purpose="update")
    item = lambda n, **k: {"loc": "internal", "name": n, "at": 1, "size": 1, "files": ["SHA256SUMS"], "skipped": [], "purpose": "", **k}
    L.save_catalog({"items": [item("20260102-020000"), item("20260103-020000", files=[]), item("20260104-020000", purpose="update")]})
    assert update.last_ordinary() == L.made_at("20260102-020000")


def test_a_missed_backup_is_caught_up_although_an_update_made_one_since(monkeypatch, tmp_path):
    """The Mac was off at 02:30. Right after the login somebody updated a package, before the catch-up had its turn."""
    now = L.made_at("20261213-081000")
    monkeypatch.setattr(C, "_time", lambda: "02:30")
    monkeypatch.setattr(B, "BK_CONF", tmp_path / "backup.conf")
    monkeypatch.setattr("labcli.setup.disabled", lambda label: False)
    monkeypatch.setattr(update, "HOME", tmp_path)
    monkeypatch.setattr(L, "CATALOG", tmp_path / "catalog.json")
    (tmp_path / ".config/macminiops").mkdir(parents=True)
    C.anchor(now - 9 * DAY)
    record = {"ok": True, "loc": "internal", "name": "20261213-080200", "at": int(now) - 300, "skipped": []}
    (tmp_path / ".config/macminiops/backup-last.json").write_text(json.dumps({**record, "purpose": "update"}))
    assert C.missed(now) == L.made_at("20261213-023000")
    (tmp_path / ".config/macminiops/backup-last.json").write_text(json.dumps(record))
    assert C.missed(now) == 0
