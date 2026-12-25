import json
import os
import time

import pytest
from labcli import cleanlarge

NOW = 2_000_000_000.0
MB = 1000 * 1000


def blob(p, size, mtime=None):
    """A file with blocks that are really used (not sparse)."""
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(os.urandom(1024) * (size // 1024))
    if mtime is not None:
        os.utime(p, (mtime, mtime))
    return p


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    return h


def paths(res):
    return [r["path"] for r in res["rows"]]


def test_finds_large_files_sorted_by_allocated_size_with_relative_paths_and_age(home):
    blob(home / "a.bin", 3 * MB, NOW - 10 * 86400)
    blob(home / "Movies/film.mov", 9 * MB, NOW - 400 * 86400)
    blob(home / "x/y/z/deep.iso", 5 * MB, NOW)
    blob(home / "kecil.txt", 100 * 1000)
    res = cleanlarge.scan(home, min_bytes=2 * MB, now=NOW)
    assert paths(res) == ["~/Movies/film.mov", "~/x/y/z/deep.iso", "~/a.bin"]
    assert [r["age_days"] for r in res["rows"]] == [400, 0, 10]
    assert res["total"] == sum(r["bytes"] for r in res["rows"]) and res["complete"] is True and res["unreadable"] == [] and res["truncated"] is False
    assert res["dirs"] >= 5 and all(r["bytes"] >= 2 * MB for r in res["rows"])


def test_sparse_file_is_measured_by_allocated_blocks_not_apparent_size(home):
    f = home / "disk.img"
    with open(f, "wb") as fh:
        fh.truncate(5000 * MB)  # apparent size 5 GB, almost no blocks used
    blob(home / "nyata.bin", 3 * MB)
    res = cleanlarge.scan(home, min_bytes=2 * MB, now=NOW)
    assert paths(res) == ["~/nyata.bin"], "a sparse file must not show up as 5 GB"


def test_skips_library_trash_symlinks_and_other_top_level_only_for_those_names(home, tmp_path):
    blob(home / "Library/Caches/big.bin", 3 * MB)
    blob(home / ".Trash/sampah.bin", 3 * MB)
    blob(home / "Documents/Library/boleh.bin", 3 * MB)  # "Library" is skipped only at the top level
    outside = blob(tmp_path / "luar.bin", 3 * MB)
    (home / "tautan.bin").symlink_to(outside)
    (home / "folder-tautan").symlink_to(tmp_path)
    res = cleanlarge.scan(home, min_bytes=2 * MB, now=NOW)
    assert paths(res) == ["~/Documents/Library/boleh.bin"]


def test_row_cap_total_and_truncated_flag(home):
    for i in range(7):
        blob(home / f"f{i}.bin", (3 + i) * MB)
    res = cleanlarge.scan(home, min_bytes=2 * MB, max_rows=3, now=NOW)
    assert len(res["rows"]) == 3 and res["truncated"] is True
    assert [r["path"] for r in res["rows"]] == ["~/f6.bin", "~/f5.bin", "~/f4.bin"]
    assert res["total"] == sum(r["bytes"] for r in res["rows"])


def test_time_limit_marks_result_incomplete_instead_of_pretending(home):
    blob(home / "a/f.bin", 3 * MB)
    blob(home / "b/g.bin", 3 * MB)
    ticks = iter([0.0] + [100.0] * 50)
    res = cleanlarge.scan(home, min_bytes=2 * MB, limit=60, now=NOW, clock=lambda: next(ticks))
    assert res["complete"] is False
    full = cleanlarge.scan(home, min_bytes=2 * MB, now=NOW)
    assert full["complete"] is True and len(full["rows"]) == 2


def test_unreadable_directories_are_reported_by_top_level_name(home, monkeypatch):
    blob(home / "ok/f.bin", 3 * MB)
    (home / "Desktop").mkdir()
    (home / "Desktop/sub").mkdir()
    real = os.scandir

    def deny(p):
        if str(p).endswith("Desktop") or str(p).endswith("Desktop/sub"):
            raise PermissionError(1, "Operation not permitted")
        return real(p)

    monkeypatch.setattr(os, "scandir", deny)
    res = cleanlarge.scan(home, min_bytes=2 * MB, now=NOW)
    assert paths(res) == ["~/ok/f.bin"] and res["unreadable"] == ["Desktop"]


def test_unreadable_home_and_missing_home(tmp_path, monkeypatch):
    res = cleanlarge.scan(tmp_path / "tidak-ada", min_bytes=1, now=NOW)
    assert res["rows"] == [] and res["complete"] is False and res["unreadable"] == ["tidak-ada"]
    h = tmp_path / "h"
    h.mkdir()
    monkeypatch.setattr(os, "scandir", lambda p: (_ for _ in ()).throw(PermissionError(1, "x")))
    res = cleanlarge.scan(h, min_bytes=1, now=NOW)
    assert res["rows"] == [] and res["unreadable"] == ["h"]


def test_control_characters_in_names_are_neutralised(home):
    blob(home / "baris\nbaru.bin", 3 * MB)
    res = cleanlarge.scan(home, min_bytes=2 * MB, now=NOW)
    assert paths(res) == ["~/baris?baru.bin"]


def test_other_device_directories_are_not_entered(home, monkeypatch):
    blob(home / "lokal/f.bin", 3 * MB)
    blob(home / "mount/g.bin", 3 * MB)
    orig_scandir = os.scandir

    class E:
        def __init__(self, e):
            self._e, self.name, self.path = e, e.name, e.path

        def is_symlink(self):
            return self._e.is_symlink()

        def is_dir(self, follow_symlinks=True):
            return self._e.is_dir(follow_symlinks=follow_symlinks)

        def is_file(self, follow_symlinks=True):
            return self._e.is_file(follow_symlinks=follow_symlinks)

        def stat(self, follow_symlinks=True):
            st = self._e.stat(follow_symlinks=follow_symlinks)
            if self.name == "mount":

                class S:
                    st_dev = st.st_dev + 1

                return S()
            return st

    monkeypatch.setattr(os, "scandir", lambda p: [E(e) for e in orig_scandir(p)])
    res = cleanlarge.scan(home, min_bytes=2 * MB, now=NOW)
    assert paths(res) == ["~/lokal/f.bin"]


def test_save_load_roundtrip_permissions_and_corruption(tmp_path):
    p = tmp_path / "cfg/large.json"
    data = dict(at=1, rows=[dict(path="~/a", bytes=5, age_days=1)], total=5, dirs=1, unreadable=[], complete=True, truncated=False)
    cleanlarge.save(data, p)
    assert cleanlarge.load(p) == data and oct(p.stat().st_mode & 0o777) == "0o600"
    assert cleanlarge.load(tmp_path / "tidak-ada.json") is None
    for bad in ("{rusak", "[]", "null", '{"rows": "x"}', '{"rows": [1]}', '{"rows": [{"path": 1, "bytes": 1}]}', '{"rows": [{"path": "a", "bytes": "1"}]}'):
        p.write_text(bad)
        assert cleanlarge.load(p) is None, bad


def test_cli_large_prints_json_and_persists(home, monkeypatch, capsys):
    import types

    from labcli import clean

    blob(home / "besar.bin", 3 * MB)
    monkeypatch.setattr(cleanlarge, "HOME", home)
    monkeypatch.setattr(cleanlarge, "MIN_BYTES", 2 * MB)
    monkeypatch.setattr(cleanlarge, "LARGE_FILE", home / "cfg/large.json")
    real = cleanlarge.scan_bounded
    monkeypatch.setattr(cleanlarge, "scan_bounded", lambda: real(home=home, min_bytes=2 * MB, now=NOW))
    assert clean.clean_cmd(types.SimpleNamespace(cact="large", lact="last")) is None
    assert json.loads(capsys.readouterr().out) is None
    clean.clean_cmd(types.SimpleNamespace(cact="large", lact="scan"))
    out = json.loads(capsys.readouterr().out)
    assert [r["path"] for r in out["rows"]] == ["~/besar.bin"]
    clean.clean_cmd(types.SimpleNamespace(cact="large", lact="last"))
    assert json.loads(capsys.readouterr().out) == out


def test_threshold_is_inclusive_at_the_exact_allocated_size(home):
    f = blob(home / "pas.bin", 3 * MB)
    exact = os.stat(f).st_blocks * 512
    assert paths(cleanlarge.scan(home, min_bytes=exact, now=NOW)) == ["~/pas.bin"]
    assert paths(cleanlarge.scan(home, min_bytes=exact + 1, now=NOW)) == []


def test_media_libraries_are_skipped_without_opening_them(home, monkeypatch):
    """A Photos Library triggers the macOS permission dialog and holds up the process: never open it."""
    lib = home / "Pictures/Photos Library.photoslibrary/originals"
    lib.mkdir(parents=True)
    opened = []
    real = cleanlarge.os.scandir
    monkeypatch.setattr(cleanlarge.os, "scandir", lambda p: opened.append(str(p)) or real(p))
    cleanlarge.scan(home=home, min_bytes=1)
    assert not any("photoslibrary" in p for p in opened)


def test_scan_bounded_returns_partial_result_when_a_folder_open_hangs(home, monkeypatch):
    """A permission dialog that is not answered = os.scandir blocks forever; partial results must come back within the hard limit."""
    import threading

    gate = threading.Event()
    real = cleanlarge.os.scandir

    def slow(p):
        if str(p).endswith("macet"):
            gate.wait(5)
        return real(p)

    (home / "macet").mkdir()
    monkeypatch.setattr(cleanlarge.os, "scandir", slow)
    t = time.monotonic()
    d = cleanlarge.scan_bounded(hard=0.3, home=home, min_bytes=1)
    gate.set()
    assert time.monotonic() - t < 2
    assert d["complete"] is False and d["stuck"] == "~/macet"
