"""Partial backup: one database engine cannot be dumped (usually because it was stopped with Stop), the rest is saved. backup.sh itself is tested in
test_backup_script.py; tested here is what reads it: retention, deletion, the list, restore, catch-up, updates, and uninstall."""

import hashlib
import json
import subprocess
import types

import pytest
import test_uninstall as tu
from labcli import backup as B
from labcli import backupcatch as C
from labcli import backupdest as bd
from labcli import backuploc as L
from labcli import dbver, restore, restoreplan, services, setup, uninstall, update
from labcli.setup import SetupError
from test_backup_location_matrix import make_backup, world  # noqa: F401 - fixture
from test_backupcatch import at, box  # noqa: F401 - fixture
from test_restore import M, empty, make  # noqa: F401 - fixture

ALL = list(dbver.DUMPS)


@pytest.fixture
def ext(world, monkeypatch):  # noqa: F811
    """Active location = an empty external disk; all three engines are registered on this Mac."""
    world.mounted.add(str(world.disk))
    world.fs[str(world.disk)] = "apfs"
    bd.write_dest({"BACKUP_DIR": str(world.disk), "OFFSITE_DIR": "", "AGE_RECIPIENT": ""})
    world.root = world.disk / L.SUBDIR
    for old in list(world.root.iterdir()):
        B.shutil.rmtree(old)
    monkeypatch.setattr(B, "registered", lambda e: True)

    def add(day, *lost):
        d = world.root / f"202601{day:02d}-020000"
        make_backup(world.root, d.name)
        files = {dbver.DUMPS[e]: b"dump" for e in ALL if e not in lost} | {"manifest.json": json.dumps({"skipped": list(lost)}).encode()}
        for n, data in files.items():
            (d / n).write_bytes(data)
        with open(d / "SHA256SUMS", "a") as f:
            f.writelines(f"{hashlib.sha256(data).hexdigest()}  {n}\n" for n, data in files.items())
        return d.name

    world.add = add
    return world


def prune(keep, days=0):
    B.bk_prune(types.SimpleNamespace(keep=keep, days=days, dry_run=False, auto=False, expect=None, loc=""))


def delete(*names):
    B.bk_delete(types.SimpleNamespace(names=list(names), loc=[L.active()]))


def left(w):
    return sorted(p.name for p in w.root.iterdir())


# ---------------------------------------------------------------- retention and manual deletion


@pytest.mark.parametrize("keep,days", [(2, 0), (60, 1)])
def test_the_last_backup_that_has_a_database_is_never_pruned(ext, keep, days):
    """MariaDB has been off since the 4th. Only backups whose MariaDB already has a newer copy may disappear."""
    names = [ext.add(d) for d in (1, 2, 3)] + [ext.add(d, "mariadb") for d in (4, 5, 6)]
    prune(keep, days)
    assert names[2] in left(ext) and names[0] not in left(ext) and names[1] not in left(ext)
    assert names[5] in left(ext) and len(left(ext)) == (3 if keep == 2 else 2)


def test_it_can_go_once_a_newer_backup_has_that_database_again(ext):
    old, off, new = ext.add(1), ext.add(2, "mariadb"), ext.add(3)
    prune(1)
    assert left(ext) == [new], f"{old} dan {off} tidak lagi satu-satunya salinan"


def test_two_databases_can_protect_two_backups(ext):
    a, b, c, d = ext.add(1), ext.add(2, "mysql"), ext.add(3, "mysql", "pgsql"), ext.add(4, "mysql", "pgsql", "mariadb")
    prune(1)
    assert left(ext) == [a, b, c, d], "the last MySQL is in a, PostgreSQL in b, MariaDB in c"


def test_a_cut_off_copy_does_not_count_as_a_newer_copy(ext):
    good, off = ext.add(1), ext.add(2, "mariadb")
    bad = ext.add(3)
    (ext.root / bad / "developer.tar.gz").unlink()
    prune(1)
    assert {good, off} <= set(left(ext))


def test_the_last_copy_cannot_be_deleted_by_hand(ext, capsys):
    older, last, new = ext.add(1), ext.add(2), ext.add(3, "mariadb", "mysql")
    with pytest.raises(SystemExit):
        delete(older, last)
    err = capsys.readouterr().err
    assert last in err and "backup terakhir yang memuat MySQL, MariaDB" in err and left(ext) == [older, last, new], "refused before anything is deleted"
    delete(older)
    assert left(ext) == [last, new]


def test_the_last_copy_of_a_removed_database_can_be_deleted_by_hand_only(ext, monkeypatch):
    """The engine was uninstalled along with its data: no new backup will ever contain it, so that ban would never end."""
    last, new = ext.add(1), ext.add(2, "mysql")
    monkeypatch.setattr(B, "registered", lambda e: e != "mysql")
    prune(1)
    assert left(ext) == [last, new]
    delete(last)
    assert left(ext) == [new]


def test_registered_follows_the_rule_of_the_backup_script(monkeypatch, tmp_path):
    keys = {"MYSQL_ROOT_PASSWORD": "x"}
    monkeypatch.setattr(setup, "root_keys", lambda: keys)
    monkeypatch.setattr(dbver, "bindir", lambda e, v=None: str(tmp_path / "bin") + "/")
    monkeypatch.setattr(setup, "data_dir", lambda e, v: tmp_path / "data")
    assert not B.registered("mysql"), "neither the program nor its data exists"
    (tmp_path / "data").mkdir()
    assert B.registered("mysql") and not B.registered("mariadb")


# ---------------------------------------------------------------- list


def test_the_list_names_the_missing_databases_even_when_the_disk_is_away(ext, capsys):
    full, part = ext.add(1), ext.add(2, "mariadb")
    rows = {r["name"]: r for r in L.listing()}
    assert rows[full]["skipped"] == [] and rows[part]["skipped"] == ["mariadb"]
    ext.mounted.clear()
    rows = {r["name"]: r for r in L.listing()}
    assert rows[part]["available"] is False and rows[part]["skipped"] == ["mariadb"]


def test_manifests_of_unchanged_backups_are_not_read_again(ext, monkeypatch):
    ext.add(1, "mariadb")
    L.refresh()
    monkeypatch.setattr(L, "skipped", lambda d: pytest.fail(f"{d.name} dibaca ulang"))
    assert [i["skipped"] for i in L.refresh()["items"] if i["loc"] == str(ext.disk)] == [["mariadb"]]


@pytest.mark.parametrize("text", [None, "{", "[]", '{"skipped": "mariadb"}', '{"skipped": ["mariadb", "oracle", 5]}'])
def test_odd_manifests_do_not_break_the_list(tmp_path, text):
    if text is not None:
        (tmp_path / "manifest.json").write_text(text)
    assert L.skipped(tmp_path) == (["mariadb"] if text and "oracle" in text else [])


# ---------------------------------------------------------------- restore


def partial(tmp_path):
    root = tmp_path / "disk"
    make(root, "20260101-023000", mariadb__all_gz=b"x", mysql__all_gz=b"x")
    return make(root, "20260105-023000", manifest={**M, "skipped": ["mariadb"]}, mysql__all_gz=b"x")


def test_the_manifest_records_only_known_engines(monkeypatch, empty):  # noqa: F811
    monkeypatch.setattr(restore, "plain_files", lambda: ([], []))
    monkeypatch.setattr(restore, "docker_state", lambda: None)
    monkeypatch.setattr(restore.setup, "root_keys", dict)
    monkeypatch.setattr(services, "snapshot", list)
    assert restore.manifest(["mariadb", "x"])["skipped"] == ["mariadb"] and restore.manifest()["skipped"] == []


@pytest.mark.parametrize("lang,want", [("id", "MariaDB tidak ada di backup ini"), ("en", "MariaDB is not in this backup")])
def test_the_restore_plan_explains_the_missing_database(tmp_path, empty, monkeypatch, capsys, lang, want):  # noqa: F811
    monkeypatch.setattr(setup, "LANG", lang)
    d = partial(tmp_path)
    restore.print_plan(restore.plan(d))
    out = capsys.readouterr().out
    assert want in out and "20260101-023000" in out and "macpanel restore db mariadb" not in out and "macpanel restore db mysql" in out


def test_the_restore_page_explains_it_too(tmp_path):
    info = dict(manifest=True, config=True, secrets=True, databases=[1], skipped=[dict(engine="mariadb", last="20260101-023000"), dict(engine="mysql", last="")])
    a, b = restoreplan.missing(info)
    assert "MariaDB tidak ada" in a and "20260101-023000" in a and "MySQL tidak ada" in b and "terakhir" not in b
    del info["skipped"]
    assert restoreplan.missing(info) == [], "a check that was saved before the update"


def test_restoring_the_missing_database_says_where_it_is(tmp_path):
    with pytest.raises(SetupError, match="MariaDB tidak ada di backup ini.*20260101-023000"):
        restore.restore_db(types.SimpleNamespace(backup=str(partial(tmp_path)), engine="mariadb", yes=True))


# ---------------------------------------------------------------- penyusul


def test_a_partial_backup_counts_as_done(box, monkeypatch):  # noqa: F811
    def stream(cmd, env=None):
        box.ran.append(cmd)
        box.last = box.now + 600  # backup-last.json: ok:true, also for a partial one
        return 3

    monkeypatch.setattr(C, "stream", stream)
    assert box.run() == 3
    for _ in range(3):
        box.now += 3600
        assert box.run() == 0
    assert len(box.ran) == 1, "it was repeated every hour or at every login"


def test_a_stopped_database_does_not_hold_the_catch_up(monkeypatch, tmp_path):
    monkeypatch.setattr(setup, "root_keys", lambda: {k: "x" for k in setup.sw.ROOT_KEY.values()})
    monkeypatch.setattr(setup, "data_dir", lambda e, v: tmp_path)
    monkeypatch.setattr(setup, "answers", lambda e: e == "pgsql")
    monkeypatch.setattr(services, "switched_off", lambda c: c["id"] == "mariadb")
    assert C.databases_down() == ["mysql"], "MariaDB was stopped with Stop: it will not answer. MySQL has just started: it is waited for"


def test_a_database_that_never_answers_does_not_cost_the_whole_backup(box, monkeypatch):  # noqa: F811
    monkeypatch.setattr(C, "databases_down", lambda: ["mariadb"])
    assert box.run() == 0 and len(box.ran) == 1
    assert box.ran[0][0] >= at("2026-12-13 08:05") + (C.sched.MAX_TRIES - 1) * C.sched.RETRY, "the databases should get their full time first"


# ---------------------------------------------------------------- updates and uninstall


@pytest.fixture
def after(monkeypatch):
    def run(rc, skipped, databases):
        monkeypatch.setattr(update, "stream", lambda cmd, env=None: rc)
        monkeypatch.setattr(update, "backup_state", lambda: dict(ok=True, loc="", last=2**40, skipped=skipped))
        update._backup_or_die(databases)

    return run


def test_updates_go_on_after_a_partial_backup_unless_they_touch_the_missing_database(after, capsys):
    after(3, ["mariadb"], ["mysql@8.4"])
    after(3, ["mariadb"], [])
    with pytest.raises(SystemExit):
        after(3, ["mariadb", "pgsql"], ["mysql@8.4", "postgresql@17"])
    assert "tidak ikut backup barusan: PostgreSQL" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        after(1, [], [])


@pytest.mark.parametrize("text,want", [('{"ok":true,"at":7,"skipped":["mariadb","x"]}', (7, ["mariadb"])), ('{"ok":true,"at":7}', (7, []))])
def test_backup_state_reads_what_the_script_wrote(monkeypatch, tmp_path, text, want):
    monkeypatch.setattr(update, "HOME", tmp_path)
    (tmp_path / ".config/macminiops").mkdir(parents=True)
    (tmp_path / ".config/macminiops/backup-last.json").write_text(text)
    monkeypatch.setattr(update.backuploc, "active", lambda: "internal")
    st = update.backup_state()
    assert (st["last"], st["skipped"]) == want


def test_the_last_good_backup_counts_after_a_failed_one(monkeypatch, tmp_path):
    """One night without the disk made automatic updates say that there was no recent backup."""
    import os
    import time

    monkeypatch.setattr(update, "HOME", tmp_path)
    cfg, disk = tmp_path / ".config/macminiops", tmp_path / "disk"
    cfg.mkdir(parents=True)
    monkeypatch.setattr(update.backuploc, "active", lambda: str(disk))
    last = lambda: update.backup_state()["last"]
    (cfg / "backup-last.json").write_text('{"ok":false,"at":900,"error":"lokasi tidak ditemukan"}')
    assert last() == 0, "no disk and no record"
    for name, whole in (("20261227-184005", True), ("20261228-010101", False), ("bukan-backup", True)):
        d = disk / "macmini-backup" / name
        d.mkdir(parents=True)
        if whole:
            (d / "SHA256SUMS").touch()
    assert time.strftime("%Y%m%d-%H%M%S", time.localtime(last())) == "20261227-184005", "a record from before backup-good.json: the disk itself knows"
    (cfg / "backup-good.json").write_text('{"ok":true,"at":800,"skipped":["mariadb"]}')
    assert (last(), update.backup_state()["skipped"]) == (800, ["mariadb"])
    (cfg / "backup-last.json").write_text('{"ok":true,"at":1000}')
    assert (last(), update.backup_state()["skipped"]) == (1000, [])
    (cfg / "backup-last.json").write_text('{"ok":true,"at":"1000"}')
    os.remove(cfg / "backup-good.json")
    assert time.strftime("%Y", time.localtime(last())) == "2026", "a damaged record is no record"


@pytest.mark.parametrize("rc,why", [(3, "mysql-all.sql.gz"), (1, "macpanel backup gagal")])
def test_uninstall_names_the_database_a_partial_backup_lacks(tmp_path, monkeypatch, rc, why):
    """`macpanel backup run` exits 3: the backup exists, so what stops the uninstall is the data without a copy, by name."""
    import io
    import time

    env = tu.make_env(tmp_path)

    class Run(tu.Rec):
        def run(self, argv, sudo=False):
            if argv[-2:] != ["backup", "run"]:
                return super().run(argv, sudo)
            if rc == 3:
                d = env.mp / "backup/staging" / time.strftime("%Y%m%d-%H%M%S")
                d.mkdir(parents=True)
                (d / dbver.DUMPS["pgsql"]).write_bytes(b"x")
                rec = {"ok": True, "loc": "internal", "name": d.name, "at": int(time.time()), "skipped": ["mysql"]}
                (env.home / ".config/macminiops/backup-last.json").write_text(json.dumps(rec))
            return rc

    out = io.StringIO()
    assert uninstall.execute(env, uninstall.build_plan(env, 3, str(tmp_path / "out")), Run(), out) == 1
    assert why in out.getvalue() and env.mp.exists() and (env.brew / "var/mysql/data").exists()


def test_the_cli_passes_what_the_script_says_to_the_manifest(monkeypatch, capsys):
    from labcli import cli

    monkeypatch.setattr(restore, "manifest", lambda lost=(), purpose="": [list(lost), purpose])
    for argv, want in ((["--skipped", "mysql,mariadb"], [["mysql", "mariadb"], ""]), (["--purpose", "update"], [[], "update"]), ([], [[], ""])):
        monkeypatch.setattr("sys.argv", ["lab", "restore", "manifest", *argv])
        cli.main()
        assert json.loads(capsys.readouterr().out) == want


def test_dump_names_match_the_script():
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "backup.sh").read_text()
    for e, f in dbver.DUMPS.items():
        assert f"skip_db {e} {dbver.LABEL[e]} {f}" in src and f.removesuffix(".sql.gz") in src
    assert subprocess.run(["/bin/bash", "-n", str(Path(__file__).resolve().parents[1] / "backup.sh")]).returncode == 0
