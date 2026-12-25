"""Damaged or truncated backup archives: every reader answers with a message, not a traceback, and leaves nothing behind.

`zlib.error` is not a subclass of OSError, so it is easy to miss: about 1 in 14 random corruptions ends in it.
"""

import gzip
import hashlib
import io
import random
import tarfile
import types
import zlib

import pytest
from labcli import backup as B
from labcli import backupidx as X
from labcli import db, restorebox, restoredb
from labcli.setup import SetupError


def break_gz(raw, kind):
    if kind == "terpotong":
        return raw[: len(raw) // 2]
    rnd = random.Random(1)
    for _ in range(2000):
        b = bytearray(raw)
        i = rnd.randrange(12, len(b) - 20)
        b[i : i + 8] = rnd.randbytes(8)
        try:
            gzip.decompress(bytes(b))
        except zlib.error:
            return bytes(b)
        except (OSError, EOFError):
            continue
    raise AssertionError("tidak menemukan kerusakan yang memberi zlib.error")


SQL = "".join(f"INSERT INTO t VALUES ({i}, 'baris {i}');\n" for i in range(20000)).encode()


def tar_gz():
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tf:
        for n, data in (("MacPanel", None), ("MacPanel/wwwroot", None), ("MacPanel/wwwroot/toko", None), ("MacPanel/wwwroot/toko/isi.sql", SQL)):
            ti = tarfile.TarInfo(n)
            ti.type, ti.mode, ti.size = (tarfile.DIRTYPE, 0o755, 0) if data is None else (tarfile.REGTYPE, 0o644, len(data))
            tf.addfile(ti, io.BytesIO(data or b""))
    return out.getvalue()


@pytest.fixture(params=["terpotong", "zlib"])
def bad(request, tmp_path, monkeypatch):
    d = tmp_path / "20260101-020000"
    d.mkdir()
    (d / "developer.tar.gz").write_bytes(break_gz(tar_gz(), request.param))
    (d / "postgres-all.sql.gz").write_bytes(break_gz(gzip.compress(b"\\connect toko\n" + SQL), request.param))
    (d / "toko.sql.gz").write_bytes(break_gz(gzip.compress(SQL), request.param))
    (d / "SHA256SUMS").write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(d.iterdir())))
    monkeypatch.setattr(X, "INDEX_DIR", tmp_path / "idx")
    monkeypatch.setattr(B, "RESTORE_DIR", tmp_path / "hasil")
    monkeypatch.setattr(B, "bk_archive", lambda name, part: d / "developer.tar.gz")
    monkeypatch.setattr(B.loc, "find", lambda name: None)
    return d


@pytest.mark.parametrize("fn", [B.bk_ls, B.bk_extract])
def test_browsing_and_extracting(bad, tmp_path, capsys, fn):
    with pytest.raises(SystemExit):
        fn(types.SimpleNamespace(name=bad.name, part="developer", prefix="", path="MacPanel/wwwroot/toko"))
    err = capsys.readouterr().err
    assert "Traceback" not in err and ("rusak" in err or "ekstrak gagal" in err)
    assert not (tmp_path / "hasil").exists() or list((tmp_path / "hasil").iterdir()) == []


def test_database_dump(bad, capsys):
    with pytest.raises(SystemExit):
        db.scan_dump(bad / "toko.sql.gz", "pgsql")
    assert "tidak bisa dibaca" in capsys.readouterr().err
    with pytest.raises(SetupError, match="rusak"):
        restoredb.databases(bad / "postgres-all.sql.gz", "pgsql")


def test_restoring_a_site(bad, tmp_path):
    with pytest.raises(SetupError):
        restorebox.scan(bad)
    (tmp_path / "keluar").mkdir()
    with pytest.raises(SetupError):
        restorebox.extract(bad, "MacPanel", {"toko": tmp_path / "keluar"}, "/srv/lama/MacPanel")


def test_the_contents_stay_visible_when_the_disk_is_full(tmp_path, monkeypatch):
    """The index is only a cache: failing to save it must not block the contents of a backup, and a full disk is exactly when people look for them."""
    f = tmp_path / "developer.tar.gz"
    f.write_bytes(tar_gz())
    monkeypatch.setattr(X, "INDEX_DIR", tmp_path / "idx")

    def full(*a):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(X.os, "replace", full)
    assert X.load(f)["files"] == 1 and list((tmp_path / "idx").iterdir()) == []
