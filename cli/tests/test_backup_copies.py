"""One backup on two disks: delete and move act on the copy that is meant, and cleaning up does exactly what the preview showed."""

import json

import pytest
from labcli import backup as B
from labcli import backupdest as bd
from labcli import backuploc as L
from labcli import cli, dbver
from test_backup_location_matrix import EXT, INT, make_backup, world  # noqa: F401 - fixture


@pytest.fixture
def two(world):  # noqa: F811
    """The active location is the external disk; EXT[0] is on the internal disk as well."""
    world.mounted.add(str(world.disk))
    world.fs[str(world.disk)] = "apfs"
    bd.write_dest({"BACKUP_DIR": str(world.disk), "OFFSITE_DIR": "", "AGE_RECIPIENT": ""})
    make_backup(world.internal, EXT[0])
    L.refresh()
    world.root, world.ext = world.disk / L.SUBDIR, str(world.disk)
    return world


def lab(*argv):
    B.backup(cli.build_parser().parse_args(["backup", *argv]))


def refused(capsys, *argv):
    with pytest.raises(SystemExit):
        lab(*argv)
    return capsys.readouterr().err


# ---------------------------------------------------------------- delete


def test_without_a_location_a_backup_on_two_disks_is_not_touched(two, capsys):
    err = refused(capsys, "delete", EXT[0])
    assert "2 lokasi" in err and two.ext in err and "internal" in err
    assert (two.root / EXT[0]).is_dir() and (two.internal / EXT[0]).is_dir()


@pytest.mark.parametrize("where", ["internal", "external"])
def test_the_copy_that_is_named_is_the_one_that_goes(two, where):
    at, gone, stays = ("internal", two.internal, two.root) if where == "internal" else (two.ext, two.root, two.internal)
    lab("delete", EXT[0], "--loc", at)
    assert not (gone / EXT[0]).exists() and (stays / EXT[0]).is_dir()


def test_each_name_can_have_its_own_location(two):
    lab("delete", EXT[0], INT[0], EXT[1], "--loc", two.ext, "internal", two.ext)
    assert not (two.root / EXT[0]).exists() and (two.internal / EXT[0]).is_dir()
    assert not (two.internal / INT[0]).exists() and not (two.root / EXT[1]).exists()


def test_a_location_too_many_or_too_few_deletes_nothing(two, capsys):
    assert "satu lokasi" in refused(capsys, "delete", INT[0], INT[1], EXT[1], "--loc", "internal", "internal")
    assert (two.internal / INT[0]).is_dir() and (two.internal / INT[1]).is_dir() and (two.root / EXT[1]).is_dir()


def test_a_backup_that_is_not_at_the_named_location_is_not_looked_for_elsewhere(two, capsys):
    assert "tidak ada" in refused(capsys, "delete", INT[0], "--loc", two.ext)
    assert (two.internal / INT[0]).is_dir()


def test_one_copy_of_the_newest_backup_may_go_but_never_the_last_one(two, capsys):
    new = EXT[-1]
    make_backup(two.internal, new)
    assert "terbaru" in refused(capsys, "delete", new, new, "--loc", "internal", two.ext)
    assert (two.internal / new).is_dir() and (two.root / new).is_dir(), "refused before anything is deleted"
    lab("delete", new, "--loc", "internal")
    assert not (two.internal / new).exists()
    assert "terbaru" in refused(capsys, "delete", new)
    assert (two.root / new).is_dir()


def test_the_last_dump_of_a_database_may_lose_one_of_two_copies(two, monkeypatch, capsys):
    monkeypatch.setattr(B, "registered", lambda what: True)
    for root in (two.internal, two.root):
        (root / EXT[0] / dbver.DUMPS["mysql"]).write_bytes(b"x")
    lab("delete", EXT[0], "--loc", two.ext)
    assert "terakhir yang memuat MySQL" in refused(capsys, "delete", EXT[0])
    assert (two.internal / EXT[0]).is_dir()


# ---------------------------------------------------------------- move


def test_moving_takes_the_copy_that_is_named(two, capsys):
    bd.write_dest({"BACKUP_DIR": "", "OFFSITE_DIR": "", "AGE_RECIPIENT": ""})
    other = two.vols / "Other"
    two.mounted.add(str(other))
    two.fs[str(other)] = "apfs"
    make_backup(other / L.SUBDIR, EXT[1])
    cat = L.load_catalog()
    cat["items"].append({"loc": str(other), "name": EXT[1], "at": 1, "size": 1, "files": []})
    L.save_catalog(cat)
    assert "2 lokasi" in refused(capsys, "loc", "move", "--names", EXT[1])
    lab("loc", "move", "--names", EXT[1], "--from", str(other))
    assert (two.internal / EXT[1]).is_dir() and not (other / L.SUBDIR / EXT[1]).exists() and (two.root / EXT[1]).is_dir()


def test_a_backup_that_is_already_there_is_not_moved(two, capsys):
    assert "sudah ada di lokasi aktif" in refused(capsys, "loc", "move", "--names", EXT[0], "--from", "internal")
    assert (two.internal / EXT[0]).is_dir()


# ---------------------------------------------------------------- clean up


def preview(capsys):
    lab("prune", "--keep", "1", "--dry-run")
    plan = json.loads(capsys.readouterr().out)
    return plan["loc"], [r["name"] for r in plan["remove"]]


def test_cleaning_up_deletes_what_the_preview_showed_and_only_there(two, capsys):
    loc, names = preview(capsys)
    assert loc == two.ext and names == [EXT[1], EXT[0]]
    lab("prune", "--keep", "1", "--expect", *names, "--loc", loc)
    assert not any((two.root / n).exists() for n in names)
    assert (two.internal / EXT[0]).is_dir(), "the copy on the other disk is not part of the plan"


def test_a_backup_made_after_the_preview_stops_the_clean_up(two, capsys):
    loc, names = preview(capsys)
    make_backup(two.root, "20260301-020000")
    assert "berubah" in refused(capsys, "prune", "--keep", "1", "--expect", *names, "--loc", loc)
    assert all((two.root / n).is_dir() for n in [*names, EXT[-1]])


def test_another_disk_chosen_after_the_preview_stops_the_clean_up(two, capsys):
    _, names = preview(capsys)
    assert "berubah" in refused(capsys, "prune", "--keep", "1", "--expect", *names, "--loc", "internal")
    assert all((two.root / n).is_dir() for n in names)


def test_an_empty_preview_deletes_nothing_later(two, capsys):
    assert "berubah" in refused(capsys, "prune", "--keep", "1", "--expect")
    assert (two.root / EXT[0]).is_dir()


# ---------------------------------------------------------------- Docker apps


DUMP = "docker-shop-postgres-1.sql.gz"


@pytest.fixture
def shop(two, monkeypatch):
    """Only the oldest backup holds the database of the Docker app `shop`."""
    (two.root / EXT[0] / DUMP).write_bytes(b"x")
    two.apps = ["shop"]
    monkeypatch.setattr(B.apps, "projects", lambda: two.apps)
    return two


def test_the_last_dump_of_a_docker_app_is_never_pruned(shop):
    lab("prune", "--keep", "1")
    assert (shop.root / EXT[0]).is_dir() and not (shop.root / EXT[1]).exists()
    (shop.root / EXT[-1] / DUMP).write_bytes(b"x")
    lab("prune", "--keep", "1")
    assert not (shop.root / EXT[0]).exists(), "a newer backup has it now"


def test_the_last_dump_of_a_docker_app_goes_by_hand_only_once_the_app_is_gone(shop, capsys):
    assert "terakhir yang memuat shop (Docker)" in refused(capsys, "delete", EXT[0], "--loc", shop.ext)
    shop.apps = []
    lab("delete", EXT[0], "--loc", shop.ext)
    assert not (shop.root / EXT[0]).exists()
