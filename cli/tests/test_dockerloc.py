import json
import os

import pytest
from labcli import dockerloc as dl

GB = 1000**3


def vols(ssd_free=100 * GB, int_free=100 * GB):
    return [
        {"name": "Macintosh HD", "mount": "/System/Volumes/Data", "kind": "internal", "fs": "apfs", "free": int_free, "readonly": False},
        {"name": "SSD", "mount": "/Volumes/SSD", "kind": "external", "fs": "apfs", "free": ssd_free, "readonly": False},
        {"name": "HDD", "mount": "/Volumes/HDD", "kind": "external", "fs": "exfat", "free": 400 * GB, "readonly": False},
        {"name": "RO", "mount": "/Volumes/RO", "kind": "external", "fs": "apfs", "free": 400 * GB, "readonly": True},
        {"name": "NAS", "mount": "/Volumes/NAS", "kind": "network", "fs": "smbfs", "free": 400 * GB, "readonly": False},
    ]


def test_current_internal_external_missing(tmp_path):
    link = tmp_path / "colima"
    assert dl.current(vols(), link)["kind"] == "missing"
    link.mkdir()
    assert dl.current(vols(), link)["kind"] == "internal"
    link.rmdir()
    ext = tmp_path / "ext"
    ext.mkdir()
    link.symlink_to(ext)
    c = dl.current([{"name": "X", "mount": str(tmp_path), "kind": "external"}], link)
    assert c["kind"] == "external" and c["name"] == "X" and c["path"] == str(ext)
    ext.rmdir()
    assert dl.current(vols(), link)["kind"] == "broken"


def test_candidates_reasons():
    cur = {"kind": "internal", "path": "/x", "mount": None}
    c = {x["target"]: x for x in dl.candidates(vols(), 10 * GB, cur)}
    assert c["internal"]["ok"] is False and c["internal"]["reason"] == "current"
    assert c["/Volumes/SSD"]["ok"] is True
    assert c["/Volumes/HDD"]["reason"] == "fs"
    assert c["/Volumes/RO"]["reason"] == "readonly"
    assert "/Volumes/NAS" not in c
    small = {x["target"]: x for x in dl.candidates(vols(ssd_free=5 * GB), 10 * GB, cur)}
    assert small["/Volumes/SSD"]["reason"] == "space"
    ext = {"kind": "external", "path": "/Volumes/SSD/colima", "mount": "/Volumes/SSD"}
    e = {x["target"]: x for x in dl.candidates(vols(int_free=1 * GB), 10 * GB, ext)}
    assert e["/Volumes/SSD"]["reason"] == "current"
    assert e["internal"]["reason"] == "space"


def test_state_private_and_backup_never_active(tmp_path):
    p = tmp_path / "st.json"
    dl.save_state({"backup": str(tmp_path / "b")}, p)
    assert oct(os.stat(p).st_mode & 0o777) == "0o600"
    assert dl.load_state(p)["backup"].endswith("/b")
    b = tmp_path / "b"
    b.mkdir()
    (b / "datadisk").write_bytes(b"x" * 10)
    assert dl.backup_info({"backup": str(b)}, {"path": str(tmp_path / "other")})["path"] == str(b)
    assert dl.backup_info({"backup": str(b)}, {"path": str(b)}) is None
    assert dl.backup_info({}, {"path": "/x"}) is None
    (tmp_path / "bad.json").write_text("{")
    assert dl.load_state(tmp_path / "bad.json") == {}


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Fake environment: Colima's internal disk folder and one external APFS disk in tmp."""
    disks = tmp_path / "home/_disks"
    disks.mkdir(parents=True)
    src = disks / "colima"
    src.mkdir()
    (src / "datadisk").write_bytes(os.urandom(4096))
    ext = tmp_path / "Volumes/SSD"
    ext.mkdir(parents=True)
    vs = [
        {"name": "Mac", "mount": str(tmp_path / "home"), "kind": "internal", "fs": "apfs", "free": 100 * GB, "readonly": False},
        {"name": "SSD", "mount": str(ext), "kind": "external", "fs": "apfs", "free": 100 * GB, "readonly": False},
    ]
    calls = []
    st = {"running": True, "fail_start": False}
    monkeypatch.setattr(dl, "DISKS", disks)
    monkeypatch.setattr(dl, "LINK", src)
    monkeypatch.setattr(dl, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(dl, "_vols", lambda: vs)
    monkeypatch.setattr(dl, "_docker_running", lambda: st["running"])
    monkeypatch.setattr(dl, "_containers", lambda: ["app", "db"])

    def svc(act):
        calls.append(act)
        if act == "start" and st["fail_start"] and len([c for c in calls if c == "start"]) == 1:
            return "gagal start Docker (kode 1)"
        return ""

    monkeypatch.setattr(dl, "_svc", svc)
    assert dl.current(vs)["path"] == str(src), "the test must use the fake folder, not the real Colima disk"
    monkeypatch.setattr(dl, "load_state", lambda p=None: json.loads((tmp_path / "state.json").read_text()) if (tmp_path / "state.json").exists() else {})
    monkeypatch.setattr(dl, "save_state", lambda d, p=None: (tmp_path / "state.json").write_text(json.dumps(d)))
    return dict(tmp=tmp_path, disks=disks, src=src, ext=ext, calls=calls, st=st)


def ns(target):
    import argparse

    return argparse.Namespace(lact="move", target=target)


def test_move_internal_to_external_keeps_backup(world, capsys):
    data = (world["src"] / "datadisk").read_bytes()
    dl.move(ns(str(world["ext"])))
    link = world["disks"] / "colima"
    assert link.is_symlink()
    dest = world["ext"] / dl.EXT_SUBDIR
    assert os.readlink(link) == str(dest)
    assert (dest / "datadisk").read_bytes() == data
    backups = [p for p in world["disks"].iterdir() if p.name.startswith("colima.bak-")]
    assert len(backups) == 1 and (backups[0] / "datadisk").read_bytes() == data
    assert world["calls"] == ["stop", "start"]
    assert "OK: data Docker sekarang di SSD" in capsys.readouterr().out


def test_move_back_to_internal(world):
    dl.move(ns(str(world["ext"])))
    # the backup from the first step must be deleted before moving again
    with pytest.raises(SystemExit):
        dl.move(ns("internal"))
    dl.forget_backup(None)
    dl.move(ns("internal"))
    link = world["disks"] / "colima"
    assert link.is_dir() and not link.is_symlink()
    st = json.loads((world["tmp"] / "state.json").read_text())
    assert st["backup"] == str(world["ext"] / dl.EXT_SUBDIR)


def test_failed_start_rolls_back(world):
    world["st"]["fail_start"] = True
    with pytest.raises(SystemExit):
        dl.move(ns(str(world["ext"])))
    link = world["disks"] / "colima"
    assert link.is_dir() and not link.is_symlink(), "it must go back to the original internal folder"
    assert world["calls"] == ["stop", "start", "stop", "start"], "it must be stopped first: launchd still tries the new copy while the link is put back"
    st = json.loads((world["tmp"] / "state.json").read_text())
    assert st["failed"] is True and st["backup"] == str(world["ext"] / dl.EXT_SUBDIR)


def test_refuses_bad_targets(world):
    for t in ("/Volumes/Tidak-ada", "internal"):
        with pytest.raises(SystemExit):
            dl.move(ns(t))
    (world["ext"] / dl.EXT_SUBDIR).mkdir(parents=True)
    with pytest.raises(SystemExit):
        dl.move(ns(str(world["ext"])))
    assert world["calls"] == [], "Docker must not be stopped when the destination is refused"


def test_stopped_docker_stays_stopped(world):
    world["st"]["running"] = False
    dl.move(ns(str(world["ext"])))
    assert world["calls"] == []


def test_unwritable_destination_is_found_before_docker_is_stopped(world, monkeypatch):
    """macOS denies the external disk (Removable Volumes permission): Docker used to be stopped already when the command crashed, and Docker stayed off."""
    from types import SimpleNamespace

    calls = []
    monkeypatch.setattr(dl, "_svc", lambda act: calls.append(act) or "")
    ext = dl._vols()[1]["mount"]
    os.chmod(ext, 0o500)
    try:
        with pytest.raises(SystemExit):
            dl.move(SimpleNamespace(target=ext))
    finally:
        os.chmod(ext, 0o700)
    assert calls == []


def test_failed_switch_puts_the_old_location_back(world, monkeypatch):
    """Without _disks/colima, Colima creates a new, empty data disk when it starts: all containers seem to be gone."""

    def refuse(self, target, target_is_directory=False):
        raise OSError(1, "Operation not permitted")

    before = (world["src"] / "datadisk").read_bytes()
    monkeypatch.setattr(dl.Path, "symlink_to", refuse)
    with pytest.raises(SystemExit):
        dl.move(ns(str(world["ext"])))
    assert not world["src"].is_symlink() and (world["src"] / "datadisk").read_bytes() == before
    assert world["calls"] == ["stop", "start"]
