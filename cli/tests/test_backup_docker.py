"""Databases of Docker apps in a backup (labcli/backupdocker.py): reported only when they may hold something no backup has."""

import json
import os
import subprocess
import time
import types

import pytest
from labcli import backupdocker as A

COMPOSE = "services:\n  # the database\n  postgres:\n    image: postgres:17\n  web:\n    image: x\nvolumes:\n  pgdata:\n"
HOUR = 3600


@pytest.mark.parametrize(
    "text, want",
    [
        (COMPOSE, True),
        ('name: shop\nservices:\n    web:\n        image: x\n\n    postgres:\n        image: "postgres:17"', True),
        ("services:\n  web:\n    postgres:\n      x: 1\n", False),  # a key inside a service
        ("services:\n  web:\n    image: x\nvolumes:\n  postgres:\n", False),  # a volume
        ("services:\n  db:\n    image: postgres:17\n", False),  # backup.sh only dumps the service name postgres
        ("", False),
    ],
)
def test_the_service_name_decides(text, want):
    assert A.has_postgres(text) is want


@pytest.fixture
def mac(tmp_path, monkeypatch):
    """One Compose project `shop` with a postgres service. Docker is off; its disk was last written at m.now."""
    m = types.SimpleNamespace(root=tmp_path / "staging", disks=tmp_path / "disks", up=False, ps="", ended="", now=int(time.time()) - 100 * HOUR)
    (tmp_path / "www/shop").mkdir(parents=True)
    (tmp_path / "www/shop/compose.yml").write_text(COMPOSE)
    (tmp_path / "www/blog").mkdir()
    (tmp_path / "www/blog/compose.yml").write_text("services:\n  web:\n    image: x\n")
    m.out = m.root / "20990101-000000"  # the backup that is being written
    m.out.mkdir(parents=True)

    def run(args, timeout):
        if m.up == "stuck":
            raise subprocess.TimeoutExpired(args, timeout)
        return subprocess.CompletedProcess(args, 0, m.ended if args[0] == "inspect" else m.ps, "")

    def written(at):
        (m.disks / "colima").mkdir(parents=True, exist_ok=True)
        f = m.disks / "colima/datadisk"
        f.touch()
        os.utime(f, (at, at))

    def backup(at, *files, **manifest):
        d = m.root / time.strftime("%Y%m%d-%H%M%S", time.localtime(at))
        d.mkdir()
        for f in ("developer.tar.gz", *files):
            (d / f).write_bytes(b"x")
        (d / "manifest.json").write_text(json.dumps(manifest))
        (d / "SHA256SUMS").write_text("".join(f"{'0' * 64}  {f}\n" for f in ("developer.tar.gz", *files)))
        return d

    monkeypatch.setattr(A.docker, "WWW", tmp_path / "www")
    monkeypatch.setattr(A.docker, "running", lambda: bool(m.up))
    monkeypatch.setattr(A.docker, "_run", run)
    monkeypatch.setattr(A.dockerloc, "DISKS", m.disks)
    monkeypatch.setattr(A.loc, "root_of", lambda loc: m.root)
    monkeypatch.setattr(A.loc, "listing", lambda: [dict(name=p.name, loc="internal", available=True) for p in m.root.iterdir()])
    m.written, m.backup = written, backup
    written(m.now)
    return m


DUMP = "docker-shop-postgres-1.sql.gz"


def test_docker_that_was_never_set_up_is_not_a_gap(mac):
    (mac.disks / "colima/datadisk").unlink()
    (mac.disks / "colima").rmdir()
    assert A.missing(mac.out) == []


def test_data_that_no_backup_has_is_reported(mac):
    mac.backup(mac.now + HOUR)
    assert A.missing(mac.out) == ["shop"], "blog has no database"


@pytest.mark.parametrize("ran_on, want", [(-HOUR, []), (HOUR / 2, []), (2 * HOUR, ["shop"])])
def test_a_stopped_docker_is_only_a_gap_when_it_ran_on_after_the_last_dump(mac, ran_on, want):
    """Start Docker, back up, stop Docker: what the shutdown writes does not count as new data."""
    mac.backup(mac.now - ran_on, DUMP)
    mac.backup(mac.now + 5 * HOUR)  # a later backup without Docker changes nothing
    assert A.missing(mac.out) == want


def test_a_dump_in_a_copy_that_was_cut_off_does_not_count(mac):
    (mac.backup(mac.now + HOUR, DUMP) / "developer.tar.gz").unlink()
    assert A.missing(mac.out) == ["shop"]


@pytest.mark.parametrize(
    "manifest, want",
    [
        (dict(docker=dict(running=True, volumes=["other_pgdata"])), []),
        (dict(docker=dict(running=True, volumes=["shop_pgdata"])), ["shop"]),
        (dict(docker=dict(running=True, volumes=[]), skipped=["docker:shop"]), ["shop"]),
        (dict(docker=dict(running=False, volumes=[])), ["shop"]),
        (dict(docker=None), ["shop"]),
    ],
)
def test_an_app_that_had_no_data_while_docker_ran_is_not_a_gap(mac, manifest, want):
    mac.backup(mac.now + HOUR, **manifest)
    assert A.missing(mac.out) == want


def test_a_disk_that_is_unplugged_counts_as_changed(mac, tmp_path):
    mac.backup(mac.now + HOUR, DUMP)
    (mac.disks / "colima/datadisk").unlink()
    (mac.disks / "colima").rmdir()
    (mac.disks / "colima").symlink_to(tmp_path / "unplugged")
    assert A.missing(mac.out) == ["shop"]


def test_a_running_database_must_be_in_this_backup(mac):
    mac.up, mac.ps = True, "1\tshop-postgres-1\trunning\n2\tblog-web-1\trunning\n"
    mac.backup(mac.now + HOUR, DUMP)
    assert A.missing(mac.out) == ["shop"], "the dump failed"
    (mac.out / DUMP).write_bytes(b"x")
    assert A.missing(mac.out) == []


@pytest.mark.parametrize("state, ended, want", [("exited", -HOUR, []), ("exited", 3 * HOUR, ["shop"]), ("exited", None, ["shop"]), ("created", None, [])])
def test_a_stopped_container_is_a_gap_when_it_ran_after_the_last_dump(mac, state, ended, want):
    at = mac.now
    mac.backup(at, DUMP)
    mac.up, mac.ps = True, f"1\tshop-postgres-1\t{state}\n"
    mac.ended = time.strftime("%Y-%m-%dT%H:%M:%S.123456789Z\n", time.gmtime(at + ended)) if ended is not None else "?\n"
    assert A.missing(mac.out) == want


def test_a_docker_that_hangs_reports_every_app(mac):
    mac.up = "stuck"
    mac.backup(mac.now + HOUR, DUMP)
    assert A.missing(mac.out) == ["shop"]
