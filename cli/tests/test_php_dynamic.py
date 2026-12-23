"""Versi PHP tidak boleh di-hardcode: worker, appinstall, dan addsite.sh mengikuti PHP yang terpasang."""

import subprocess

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


def run_addsite(php):
    r = subprocess.run(["bash", ADDSITE, "zz-cek", "/tmp/zz-tidak-ada-folder", "--php", php], capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def test_addsite_accepts_any_major_minor_and_only_the_fpm_socket_decides():
    for v in ("8.77", "9.0"):  # tidak ada socket FPM-nya: ditolak karena itu, bukan karena daftar tetap
        code, out = run_addsite(v)
        assert code != 0 and f"FPM {v} belum jalan" in out, (v, out)
    code, out = run_addsite("8.6")  # 8.6 dulu ditolak daftar tetap 8.2-8.5; kini lolos validasi versi
    assert "mayor.minor" not in out and "harus 8.3" not in out, out


def test_addsite_rejects_malformed_php_values():
    for v in ("8", "8.x", "8.5; id", "../8.5", "8.123"):
        code, out = run_addsite(v)
        assert code != 0 and "mayor.minor" in out, (v, out)
