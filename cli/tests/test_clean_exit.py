"""Kode keluar `lab clean ... --apply`: item yang gagal tidak boleh berakhir dengan kode 0 (skrip dan panel membacanya).

Sebagian berhasil = 3 (sama dengan `lab update apply` dan `lab pkg`), semua gagal = 1, pratinjau dan sukses penuh = 0 (None).
Keluaran JSON tetap dicetak supaya panel bisa menampilkan rinciannya.
"""

import json
import types

import pytest
from labcli import clean, cleanagents, cleanapps, cleaninst, cleanopt, cleanpurge
from test_clean import mk


def ns(**kw):
    base = dict(cact="run", ids=[], apply=True, confirm_careful=False, confirm_review=False)
    base.update(kw)
    return types.SimpleNamespace(**base)


@pytest.fixture
def env(tmp_path, monkeypatch):
    h, r = mk(tmp_path)
    monkeypatch.setattr(clean, "running", lambda names: [])
    cat = clean.catalog(h, r)
    monkeypatch.setattr(clean, "catalog", lambda *a, **k: cat)
    return h, r, cat


def _break_child(monkeypatch, name):
    real = clean._rm_child

    def rm(child):
        if child.name == name:
            raise PermissionError(13, "Permission denied")
        real(child)

    monkeypatch.setattr(clean, "_rm_child", rm)


def test_run_apply_with_failed_item_exits_nonzero(env, monkeypatch, capsys):
    h, _r, _cat = env
    _break_child(monkeypatch, "a")  # isi go-build tidak bisa dihapus
    rc = clean.clean_cmd(ns(ids=["go-build"]))
    out = json.loads(capsys.readouterr().out)
    assert out["items"][0]["error"], "galatnya tetap dilaporkan di JSON"
    assert rc == 1, "satu-satunya item gagal: kode 1, bukan 0"
    assert (h / "Library/Caches/go-build/a/f.bin").exists()


def test_run_apply_partial_failure_exits_3(env, monkeypatch, capsys):
    _break_child(monkeypatch, "a")
    rc = clean.clean_cmd(ns(ids=["go-build", "homebrew-cache"]))
    out = json.loads(capsys.readouterr().out)
    assert [bool(i["error"]) for i in out["items"]] == [True, False]
    assert rc == clean.EXIT_PARTIAL == 3


def test_run_apply_all_ok_and_preview_exit_zero(env, monkeypatch, capsys):
    assert clean.clean_cmd(ns(ids=["go-build"], apply=False)) is None, "pratinjau tidak pernah gagal karena item"
    _break_child(monkeypatch, "a")
    assert clean.clean_cmd(ns(ids=["go-build"], apply=False)) is None, "pratinjau tidak menghapus, jadi tidak ada galat hapus"
    monkeypatch.undo()
    capsys.readouterr()


def test_run_apply_success_exits_zero(env, capsys):
    assert clean.clean_cmd(ns(ids=["go-build"])) is None
    assert json.loads(capsys.readouterr().out)["items"][0]["error"] is None


FAILED = dict(dry_run=False, items=[dict(id="x", label="x", tier="safe", bytes=0, error="Permission denied")], skipped=[], bytes=0)
MIXED = dict(dry_run=False, items=[dict(id="x", label="x", tier="safe", bytes=0, error="boom"), dict(id="y", label="y", tier="safe", bytes=5, error=None)], skipped=[], bytes=5)
FINE = dict(dry_run=False, items=[dict(id="y", label="y", tier="safe", bytes=5, error=None)], skipped=[], bytes=5)


@pytest.mark.parametrize(
    "mod,fn,args",
    [
        (cleanopt, "run", dict(cact="optimize", oact="run", ids=["op:ql-cache"])),
        (cleanapps, "remove", dict(cact="apps", aact="remove", ids=["ap:000000000000"])),
        (cleanagents, "act", dict(cact="agents", gact="trash", ids=["la:000000000000"])),
        (cleanpurge, "purge", dict(cact="purge", pact="run", ids=["pg:000000000000"])),
        (cleaninst, "trash", dict(cact="installers", iact="trash", ids=["in:000000000000"])),
    ],
)
def test_every_apply_subcommand_reports_failed_items(monkeypatch, capsys, mod, fn, args):
    """Semua anak `lab clean` berbentuk hasil yang sama (items/skipped); kegagalan item harus sampai ke kode keluar."""
    for res, want in ((FAILED, 1), (MIXED, 3), (FINE, None)):
        monkeypatch.setattr(mod, fn, lambda *a, _r=res, **k: _r)
        assert clean.clean_cmd(ns(**args)) == want, (mod.__name__, res)
        assert json.loads(capsys.readouterr().out) == res, "JSON tetap dicetak apa adanya"
    monkeypatch.setattr(mod, fn, lambda *a, **k: dict(FAILED, dry_run=True))
    assert clean.clean_cmd(ns(**dict(args, apply=False))) is None, "pratinjau: kode 0"
    capsys.readouterr()
