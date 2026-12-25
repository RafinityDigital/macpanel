import json
import os
import stat

import pytest
from labcli import sysinfo


@pytest.mark.macos
def test_disk_cache_roundtrip_private(tmp_path):
    p = tmp_path / "sys-disk.json"
    sysinfo.save_disk_cache({"rows": [{"name": "a", "kb": 5}], "total": 1, "free": 1, "at": 100}, p)
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600
    d = sysinfo.load_disk_cache(p)
    assert d["rows"] == [{"name": "a", "kb": 5}] and d["at"] == 100
    # free space is read from the disk again, not the old number in the file
    assert d["total"] > 1


def test_disk_cache_rejects_bad_shapes(tmp_path):
    p = tmp_path / "c.json"
    assert sysinfo.load_disk_cache(tmp_path / "tidak-ada.json") is None
    p.write_text("{")
    assert sysinfo.load_disk_cache(p) is None
    for bad in ({"rows": "x", "at": 1}, {"rows": [], "at": "1"}, {"rows": [{"name": 1, "kb": 2}], "at": 1}, []):
        p.write_text(json.dumps(bad))
        assert sysinfo.load_disk_cache(p) is None
