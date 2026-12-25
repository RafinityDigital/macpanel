import os
from pathlib import Path

import pytest
from labcli import clean, cleaninst

NOW = 2_000_000_000.0
OLD = NOW - 40 * 86400


def put(p, size=10, mtime=OLD):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * size)
    os.utime(p, (mtime, mtime))
    return p


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    (h / "Downloads").mkdir(parents=True)
    (h / "Desktop").mkdir()
    return h


def names(res):
    return sorted(r["name"] for r in res["rows"])


def test_scan_finds_installers_in_both_roots_with_size_age_where_and_sorts_by_size(home):
    put(home / "Downloads/app.dmg", 300)
    put(home / "Downloads/tool.PKG", 100)
    put(home / "Desktop/linux.iso", 900)
    put(home / "Downloads/sub/deep.xip", 50)
    put(home / "Downloads/notes.txt", 5000)
    put(home / "Documents/lain.dmg", 5000)
    res = cleaninst.scan(home, NOW)
    assert names(res) == ["app.dmg", "deep.xip", "linux.iso", "tool.PKG"]
    assert [r["bytes"] for r in res["rows"]] == [900, 300, 100, 50]
    r = {x["name"]: x for x in res["rows"]}
    assert r["deep.xip"]["where"] == "Downloads/sub" and r["linux.iso"]["where"] == "Desktop"
    assert r["app.dmg"]["age_days"] == 40 and res["total"] == 1350 and res["unreadable"] == [] and res["truncated"] is False
    assert all(cleaninst.ID_RE.match(x["id"]) for x in res["rows"]) and len({x["id"] for x in res["rows"]}) == 4


def test_scan_ignores_hidden_symlinks_partial_recent_deep_and_wrong_ext(home, tmp_path):
    put(home / "Downloads/.hidden.dmg")
    put(home / "Downloads/.hiddendir/x.dmg")
    put(home / "Downloads/file.dmg.download")
    put(home / "Downloads/file.iso.crdownload")
    put(home / "Downloads/baru.dmg", mtime=NOW - 60)
    put(home / "Downloads/a/b/dalam.dmg")
    put(home / "Downloads/readme.dmg.txt")
    outside = put(tmp_path / "luar.dmg", 77)
    (home / "Downloads/tautan.dmg").symlink_to(outside)
    (home / "Downloads/folder-tautan").symlink_to(tmp_path)
    (home / "Downloads/bundel.dmg").mkdir()
    put(home / "Downloads/ok.dmg", 1)
    res = cleaninst.scan(home, NOW)
    assert "ok.dmg" in names(res)
    assert not {"tautan.dmg", "baru.dmg", "dalam.dmg", "luar.dmg", ".hidden.dmg", "x.dmg", "readme.dmg.txt"} & set(names(res))
    assert not any(n.endswith((".download", ".crdownload")) for n in names(res))


def test_scan_reports_unreadable_root_not_as_empty(home, monkeypatch):
    put(home / "Desktop/linux.iso", 9)
    real = Path.iterdir

    def boom(self):
        if self == home / "Downloads":
            raise PermissionError(1, "Operation not permitted")
        return real(self)

    monkeypatch.setattr(Path, "iterdir", boom)
    res = cleaninst.scan(home, NOW)
    assert res["unreadable"] == ["Downloads"] and names(res) == ["linux.iso"]


def test_scan_missing_roots_is_empty_and_row_cap(home, tmp_path):
    assert cleaninst.scan(tmp_path / "kosong", NOW)["rows"] == []
    for i in range(cleaninst.MAX_ROWS + 5):
        put(home / f"Downloads/a{i}.dmg", i + 1)
    res = cleaninst.scan(home, NOW)
    assert len(res["rows"]) == cleaninst.MAX_ROWS and res["truncated"] is True
    assert res["total"] == sum(r["bytes"] for r in res["rows"]), "the total should come only from the rows that are shown"
    assert res["rows"][0]["bytes"] == cleaninst.MAX_ROWS + 5


def test_preview_changes_nothing_and_apply_moves_to_trash_and_records_history(home, tmp_path):
    f = put(home / "Downloads/app.dmg", 300)
    i = cleaninst.scan(home, NOW)["rows"][0]["id"]
    hp = tmp_path / "hist.jsonl"
    pre = cleaninst.trash([i], False, home, NOW, hp)
    assert pre["dry_run"] and pre["bytes"] == 300 and f.exists() and not (home / ".Trash").exists() and not hp.exists()
    res = cleaninst.trash([i], True, home, NOW, hp)
    assert not res["dry_run"] and res["bytes"] == 300 and res["items"][0]["error"] is None and res["items"][0]["label"] == "app.dmg"
    assert not f.exists() and (home / ".Trash/app.dmg").read_bytes() == b"x" * 300
    h = clean.load_history(path=hp)
    assert h["runs"] == 1 and h["total_freed"] == 300 and str(home) not in hp.read_text()


def test_trash_name_collision_keeps_both(home):
    put(home / "Downloads/app.dmg", 5)
    (home / ".Trash").mkdir()
    (home / ".Trash/app.dmg").write_text("lama")
    i = cleaninst.scan(home, NOW)["rows"][0]["id"]
    cleaninst.trash([i], True, home, NOW, home / "h.jsonl")
    assert (home / ".Trash/app.dmg").read_text() == "lama"
    assert len(list((home / ".Trash").iterdir())) == 2


def test_only_ids_from_a_fresh_scan_are_acted_on(home, tmp_path):
    keep = put(home / "Documents/penting.dmg", 5)
    i = cleaninst.scan(home, NOW)["rows"]
    assert i == []
    res = cleaninst.trash(["in:000000000000", "../../etc/passwd", "in:ZZZ", "", "in:" + "a" * 12 + "\n"], True, home, NOW, home / "h.jsonl")
    codes = [s["code"] for s in res["skipped"]]
    assert codes == ["gone", "bad_id", "bad_id", "bad_id", "bad_id"] and res["items"] == []
    assert keep.exists()
    with pytest.raises(clean.CleanError):
        cleaninst.trash([], True, home, NOW)


def test_file_removed_or_replaced_by_symlink_after_listing_is_not_trashed(home, tmp_path):
    a = put(home / "Downloads/a.dmg", 5)
    b = put(home / "Downloads/b.dmg", 6)
    ids = {r["name"]: r["id"] for r in cleaninst.scan(home, NOW)["rows"]}
    secret = put(tmp_path / "rahasia.txt", 3)
    a.unlink()
    b.unlink()
    b.symlink_to(secret)
    res = cleaninst.trash([ids["a.dmg"], ids["b.dmg"]], True, home, NOW, home / "h.jsonl")
    assert {s["id"]: s["code"] for s in res["skipped"]} == {ids["a.dmg"]: "gone", ids["b.dmg"]: "gone"} and res["items"] == []
    assert secret.exists() and not (home / ".Trash").exists()


def test_symlinked_subfolder_swapped_after_scan_is_refused(home, tmp_path, monkeypatch):
    c = put(home / "Downloads/sub/c.dmg", 7)
    cid = cleaninst.scan(home, NOW)["rows"][0]["id"]
    outside = tmp_path / "lain"
    put(outside / "c.dmg", 7)
    real = cleaninst.scan

    def scan_then_swap(h=None, n=None):
        out = real(h, n)
        c.unlink()
        (home / "Downloads/sub").rmdir()
        (home / "Downloads/sub").symlink_to(outside)
        return out

    monkeypatch.setattr(cleaninst, "scan", scan_then_swap)
    res = cleaninst.trash([cid], True, home, NOW, home / "h.jsonl")
    assert [s["code"] for s in res["skipped"]] == ["changed"] and res["items"] == []
    assert (outside / "c.dmg").exists() and not (home / ".Trash").exists()


def test_rename_failure_is_reported_and_not_counted(home, monkeypatch):
    put(home / "Downloads/a.dmg", 5)
    i = cleaninst.scan(home, NOW)["rows"][0]["id"]

    def fail(a, b):
        raise OSError(18, "Cross-device link")

    monkeypatch.setattr(os, "rename", fail)
    res = cleaninst.trash([i], True, home, NOW, home / "h.jsonl")
    assert res["bytes"] == 0 and "Cross-device" in res["items"][0]["error"] and (home / "Downloads/a.dmg").exists()


def test_bundle_folder_pkg_is_measured(home):
    d = home / "Downloads/multi.mpkg"
    put(d / "isi.bin", 8192)
    r = cleaninst.scan(home, NOW)["rows"][0]
    assert r["name"] == "multi.mpkg" and r["bytes"] >= 8192
    i = r["id"]
    cleaninst.trash([i], True, home, NOW, home / "h.jsonl")
    assert not d.exists() and (home / ".Trash/multi.mpkg/isi.bin").exists()


def test_symlinked_root_folder_is_not_scanned(tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    real = tmp_path / "elsewhere"
    put(real / "x.dmg", 5)
    (h / "Downloads").symlink_to(real)
    assert cleaninst.scan(h, NOW)["rows"] == []


def test_file_swapped_for_symlink_between_listing_and_move_is_refused(home, monkeypatch):
    f = put(home / "Downloads/a.dmg", 5)
    keep = put(home / "Downloads/b.dmg", 6)
    ids = {r["name"]: r["id"] for r in cleaninst.scan(home, NOW)["rows"]}
    real = cleaninst.scan

    def scan_then_swap(h=None, n=None):
        out = real(h, n)
        f.unlink()
        f.symlink_to(keep)  # still inside Downloads, so only the symlink check catches it
        return out

    monkeypatch.setattr(cleaninst, "scan", scan_then_swap)
    res = cleaninst.trash([ids["a.dmg"]], True, home, NOW, home / "h.jsonl")
    assert [s["code"] for s in res["skipped"]] == ["changed"] and res["items"] == []
    assert keep.exists() and f.is_symlink() and not (home / ".Trash").exists()


def test_one_unreadable_subfolder_does_not_hide_the_other_installers(home):
    put(home / "Downloads/app.dmg", 300)
    put(home / "Downloads/b/lain.iso", 100)
    locked = home / "Downloads/a-terkunci"
    locked.mkdir()
    locked.chmod(0)
    try:
        res = cleaninst.scan(home, NOW)
    finally:
        locked.chmod(0o700)
    assert names(res) == ["app.dmg", "lain.iso"] and res["unreadable"] == ["Downloads/a-terkunci"]
