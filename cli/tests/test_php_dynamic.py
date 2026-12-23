"""Versi PHP tidak boleh di-hardcode: worker, appinstall, dan addsite.sh mengikuti PHP yang terpasang."""

import os
import subprocess

import pytest
from labcli import phpdefault as pd
from labcli import worker

ADDSITE = str(__import__("pathlib").Path(__file__).resolve().parents[1] / "addsite.sh")


def test_worker_php_bin_uses_real_formula_for_any_series(monkeypatch):
    monkeypatch.setattr(worker, "formula", lambda v: "php" if v == "8.7" else f"php@{v}")
    assert worker.php_bin("8.6") == "/opt/homebrew/opt/php@8.6/bin"
    assert worker.php_bin("8.2") == "/opt/homebrew/opt/php@8.2/bin"
    assert worker.php_bin("8.7") == "/opt/homebrew/opt/php/bin"


def test_preferred_php_is_cli_default_when_installed(monkeypatch):
    monkeypatch.setattr(pd, "PHPS", ["8.2", "8.3", "8.6"])
    monkeypatch.setattr(pd, "php_home", lambda v: type("P", (), {"exists": lambda s: True})())
    monkeypatch.setattr(pd, "read_default", lambda: "8.3")
    assert pd.preferred_php() == "8.3"


def test_preferred_php_falls_back_to_newest_installed(monkeypatch):
    monkeypatch.setattr(pd, "PHPS", ["8.2", "8.3", "8.6"])
    monkeypatch.setattr(pd, "php_home", lambda v: type("P", (), {"exists": lambda s, v=v: v != "8.6"})())
    monkeypatch.setattr(pd, "read_default", lambda: "")
    assert pd.preferred_php() == "8.3"
    monkeypatch.setattr(pd, "read_default", lambda: "8.6")
    assert pd.preferred_php() == "8.3", "default yang tidak terpasang diabaikan"


def test_preferred_php_empty_when_nothing_installed(monkeypatch):
    monkeypatch.setattr(pd, "PHPS", ["8.3"])
    monkeypatch.setattr(pd, "php_home", lambda v: type("P", (), {"exists": lambda s: False})())
    monkeypatch.setattr(pd, "read_default", lambda: "")
    assert pd.preferred_php() == ""


@pytest.fixture
def home(tmp_path):
    """Akar MacPanel sementara: addsite.sh membaca server/tld, dan tes tidak boleh bergantung pada milik mesin ini."""
    (tmp_path / "server").mkdir()
    (tmp_path / "server" / "tld").write_text("lab\n")
    return tmp_path


def run_addsite(home, php):
    env = dict(os.environ, MACPANEL_HOME=str(home))
    r = subprocess.run(["bash", ADDSITE, "zz-cek", str(home / "tidak-ada"), "--php", php], capture_output=True, text=True, env=env)
    return r.returncode, (r.stdout + r.stderr).strip()


def test_addsite_accepts_any_major_minor_and_only_the_fpm_socket_decides(home):
    for v in ("8.77", "9.0"):  # tidak ada socket FPM-nya: ditolak karena itu, bukan karena daftar tetap
        code, out = run_addsite(home, v)
        assert code != 0 and f"FPM {v} belum jalan" in out, (v, out)
    code, out = run_addsite(home, "8.6")  # 8.6 dulu ditolak daftar tetap 8.2-8.5; kini lolos validasi versi
    assert "mayor.minor" not in out and "harus 8.3" not in out, out


def test_addsite_rejects_malformed_php_values(home):
    for v in ("8", "8.x", "8.5; id", "../8.5", "8.123"):
        code, out = run_addsite(home, v)
        assert code != 0 and "mayor.minor" in out, (v, out)
