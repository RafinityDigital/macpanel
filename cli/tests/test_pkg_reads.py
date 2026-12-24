"""lab pkg: Homebrew yang gagal dibaca bukan "tidak terpasang", "tidak ada layanan berjalan", atau "tidak ada pustaka yang tidak terpakai"."""

import json
from types import SimpleNamespace

import pytest
from labcli import pkg

INFO = json.dumps(
    {
        "formulae": [
            {"name": "bat", "installed": [{"version": "1", "installed_on_request": True}]},
            {"name": "libfoo", "installed": [{"version": "1", "installed_on_request": False}]},
        ],
        "casks": [],
    }
)
OUT = {"info": INFO, "leaves": "bat\n", "services": "Name Status User File\n", "list": "", "autoremove": "==> Would autoremove 1 unneeded formula:\nlibfoo\n"}


@pytest.fixture
def brew(monkeypatch, tmp_path):
    """Homebrew tiruan; `broken` = anak perintah yang gagal (kode 1, tanpa keluaran)."""
    st = SimpleNamespace(broken=set(), streams=[])

    def sh(cmd, **kw):
        sub = str(cmd[1])
        if sub in st.broken:
            return SimpleNamespace(returncode=1, stdout="", stderr="Error: homebrew sedang rusak\n")
        return SimpleNamespace(returncode=0, stdout=OUT.get(sub, ""), stderr="")

    monkeypatch.setattr(pkg, "sh", sh)
    monkeypatch.setattr(pkg, "stream", lambda cmd, env=None, **kw: st.streams.append(cmd) or 0)
    monkeypatch.setattr(pkg, "protected_formulas", lambda **k: {})
    monkeypatch.setattr(pkg, "du_kb", lambda p, timeout=40: 100)
    monkeypatch.setattr(pkg, "brewfile_path", lambda: tmp_path / "Brewfile")
    monkeypatch.setattr(pkg.pkglock, "PATH", tmp_path / "update.lock")
    return st


def args(name=None, **kw):
    return SimpleNamespace(name=name, cask=False, dry_run=kw.get("dry_run", False), yes=kw.get("yes", False), json=kw.get("json", False), expect=None)


@pytest.mark.parametrize("sub", ["info", "services", "leaves"])
@pytest.mark.parametrize("kw", [{"yes": True}, {"dry_run": True, "json": True}])
def test_remove_stops_when_homebrew_cannot_be_read(brew, capsys, sub, kw):
    """`brew services list` yang gagal dulu berarti "tidak ada layanan berjalan", dan `brew info` yang gagal berarti "tidak terpasang"."""
    brew.broken = {sub}
    with pytest.raises(SystemExit) as e:
        pkg.remove(args("bat", **kw))
    err = capsys.readouterr().err
    assert e.value.code == 1 and "Homebrew tidak terbaca" in err and "homebrew sedang rusak" in err and "tidak terpasang" not in err
    assert brew.streams == []


@pytest.mark.parametrize("kw", [{"yes": True}, {"dry_run": True}, {"dry_run": True, "json": True}])
def test_a_failed_autoremove_preview_is_not_nothing_to_remove(brew, capsys, kw):
    brew.broken = {"autoremove"}
    with pytest.raises(SystemExit) as e:
        pkg.autoremove(args(**kw))
    out = capsys.readouterr()
    assert e.value.code == 1 and "Homebrew tidak terbaca" in out.err and "Tidak ada pustaka" not in out.out and brew.streams == []


def test_a_readable_homebrew_still_works(brew, capsys):
    assert pkg.remove(args("bat", dry_run=True, json=True)) == 0
    assert json.loads(capsys.readouterr().out)["eligible"] is True
    assert pkg.autoremove(args(dry_run=True, json=True)) == 0
    assert [i["name"] for i in json.loads(capsys.readouterr().out)["items"]] == ["libfoo"]


def test_brewfile_that_cannot_be_written_is_reported_after_the_uninstall(brew, monkeypatch, capsys):
    """Paketnya sudah terhapus: jangan traceback, dan jangan menulis bahwa penghapusannya gagal."""

    def denied(*a, **k):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(pkg, "brewfile_remove", denied)
    monkeypatch.setattr(pkg, "installed", lambda name, cask: False)
    assert pkg.remove(args("bat", yes=True)) == 3
    out = capsys.readouterr().out
    assert "OK: bat dihapus" in out and "Brewfile tidak bisa diubah" in out


def test_every_protection_reason_has_a_text():
    assert set(pkg.REASONS) == set(pkg.PROTECT_TEXT)
