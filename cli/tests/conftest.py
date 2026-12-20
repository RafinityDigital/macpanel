import json
import os
import sys
from pathlib import Path

import pytest

CLI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CLI_DIR))
os.environ["COLUMNS"] = "100"  # lebar tetap supaya teks bantuan argparse deterministik

LIVE = os.environ.get("MACPANEL_LIVE") == "1"


def pytest_configure(config):
    config.addinivalue_line("markers", "live: menyentuh mesin nyata (database, docker); butuh MACPANEL_LIVE=1")


def pytest_collection_modifyitems(config, items):
    if LIVE:
        return
    skip = pytest.mark.skip(reason="tes live: set MACPANEL_LIVE=1 untuk menjalankan")
    for it in items:
        if "live" in it.keywords:
            it.add_marker(skip)


@pytest.fixture
def golden():
    return json.loads((Path(__file__).parent / "golden" / "help.json").read_text())


@pytest.fixture(autouse=True)
def _isolate_proxy_registry(tmp_path, monkeypatch):
    """Tes tidak boleh membaca atau menulis registry sumber proxy milik mesin ini."""
    from labcli import proxysrc

    monkeypatch.setattr(proxysrc, "DIR", tmp_path / "px")
    monkeypatch.setattr(proxysrc, "REG", tmp_path / "px" / "sources.json")
    monkeypatch.setattr(proxysrc, "SECRETS", tmp_path / "px" / "secrets")


@pytest.fixture(autouse=True)
def _isolate_catalog(tmp_path, monkeypatch):
    """Tes tidak boleh membaca atau menulis sumber katalog Docker milik mesin ini."""
    from labcli import catalogsrc

    monkeypatch.setattr(catalogsrc, "DIR", tmp_path / "cat")
    monkeypatch.setattr(catalogsrc, "REG", tmp_path / "cat" / "sources.json")
    monkeypatch.setattr(catalogsrc, "CLONES", tmp_path / "cat" / "clones")


@pytest.fixture(autouse=True)
def _isolate_clean_state(tmp_path, monkeypatch):
    """Tes tidak boleh membaca atau menulis hasil analisis, daftar perlindungan, riwayat, hasil file besar, atau hasil Purge milik mesin ini."""
    from labcli import clean

    monkeypatch.setattr(clean, "SCAN_FILE", tmp_path / "cl" / "scan.json")
    monkeypatch.setattr(clean, "WHITELIST_FILE", tmp_path / "cl" / "whitelist.json")
    monkeypatch.setattr(clean, "HISTORY_FILE", tmp_path / "cl" / "history.jsonl")
    from labcli import cleanapps, cleanlarge, cleanpurge

    monkeypatch.setattr(cleanlarge, "LARGE_FILE", tmp_path / "cl" / "large.json")
    monkeypatch.setattr(cleanpurge, "PURGE_FILE", tmp_path / "cl" / "purge.json")
    monkeypatch.setattr(cleanapps, "APPS_FILE", tmp_path / "cl" / "apps.json")


@pytest.fixture(autouse=True)
def _isolate_docker_datadisk(tmp_path, monkeypatch):
    """Penjaga start Docker membaca symlink disk data Colima; tes tidak boleh bergantung pada disk eksternal mesin ini."""
    from labcli import dockerloc

    monkeypatch.setattr(dockerloc, "LINK", tmp_path / "dk-disks" / "colima")


@pytest.fixture(autouse=True)
def _no_launchd_wait(monkeypatch):
    """Helper muat-ulang LaunchAgent menunggu/mengulang dengan jeda nyata; di tes jeda ditiadakan supaya tetap cepat."""
    from labcli import launchd

    monkeypatch.setattr(launchd, "_sleep", lambda s: None)
