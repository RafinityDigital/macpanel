import json
import os
import stat

from labcli import volscan

NOW = 2_000_000_000.0
MB = 1000 * 1000


def blob(p, size, mtime=None):
    """A file whose blocks are really used (not sparse)."""
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(os.urandom(1024) * (size // 1024))
    if mtime is not None:
        os.utime(p, (mtime, mtime))
    return p


def test_folder_sizes_and_large_files_in_one_pass(tmp_path):
    root = tmp_path / "disk"
    blob(root / "Games" / "a" / "big.iso", 3 * MB, mtime=NOW - 5 * 86400)
    blob(root / "Games" / "small.bin", 100 * 1000)
    blob(root / "AI" / "m.gguf", 2 * MB)
    blob(root / "note.txt", 50 * 1000)
    d = volscan.scan(root, "Disk A", min_bytes=1 * MB, now=NOW)
    names = [r["name"] for r in d["dirs"]]
    assert names[:2] == ["Games", "AI"]
    assert volscan.ROOT_FILES in names
    games = next(r for r in d["dirs"] if r["name"] == "Games")
    assert games["bytes"] >= 3 * MB + 100 * 1000
    assert [r["path"] for r in d["large"]] == ["Games/a/big.iso", "AI/m.gguf"]
    assert d["large"][0]["age_days"] == 5
    assert d["complete"] is True and d["name"] == "Disk A" and d["mount"] == str(root)


def test_skips_system_dirs_appledouble_and_symlinks(tmp_path):
    root = tmp_path / "disk"
    blob(root / ".Spotlight-V100" / "idx", 2 * MB)
    blob(root / "._Games", 2 * MB)
    blob(root / "Games" / "._x.iso", 2 * MB)
    (root / "link").symlink_to(root / "Games")
    d = volscan.scan(root, "A", min_bytes=1 * MB, now=NOW)
    names = [r["name"] for r in d["dirs"]]
    assert ".Spotlight-V100" not in names and "link" not in names and "._Games" not in names
    assert d["large"] == []


def test_time_limit_marks_incomplete(tmp_path):
    root = tmp_path / "disk"
    blob(root / "A" / "b" / "f", 10 * 1000)
    ticks = iter([0.0] + [999.0] * 50)
    d = volscan.scan(root, "A", limit=1.0, now=NOW, clock=lambda: next(ticks))
    assert d["complete"] is False


def test_unreadable_folder_reported(tmp_path):
    root = tmp_path / "disk"
    locked = root / "Locked"
    blob(locked / "f", 10 * 1000)
    os.chmod(locked, 0)
    try:
        d = volscan.scan(root, "A", now=NOW)
    finally:
        os.chmod(locked, stat.S_IRWXU)
    assert d["unreadable"] == ["Locked"]


def test_resolve_only_mounted_external():
    vols = [
        {"mount": "/System/Volumes/Data", "kind": "internal"},
        {"mount": "/Volumes/SSD", "kind": "external"},
        {"mount": "/Volumes/Img", "kind": "image"},
    ]
    assert volscan.resolve("/Volumes/SSD", vols)["kind"] == "external"
    assert volscan.resolve("/System/Volumes/Data", vols) is None
    assert volscan.resolve("/Volumes/Img", vols) is None
    assert volscan.resolve("/Volumes/SSD/../x", vols) is None
    assert volscan.resolve("/Volumes/Lain", vols) is None


def test_save_and_load_all_private_and_validated(tmp_path):
    base = tmp_path / "vs"
    d = volscan.scan(tmp_path, "X", now=NOW)
    volscan.save(d, base)
    p = base / f"{volscan.vol_key(str(tmp_path))}.json"
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(base).st_mode) == 0o700
    assert list(volscan.load_all(base)) == [str(tmp_path)]
    # a broken file, or one whose name does not match its content, is skipped
    (base / "vbroken.json").write_text("{")
    (base / "v000000000000.json").write_text(json.dumps(d))
    assert list(volscan.load_all(base)) == [str(tmp_path)]
    assert volscan.load_all(tmp_path / "tidak-ada") == {}
