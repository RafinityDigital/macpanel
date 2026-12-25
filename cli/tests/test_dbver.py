import json
import re
from pathlib import Path

import pytest
from labcli import dbver

CLI = Path(__file__).resolve().parents[1]


def test_defaults_match_what_runs_today(tmp_path):
    assert dbver.load(tmp_path / "none.json") == {"mariadb": "11.8", "mysql": "8.4", "pgsql": "17"}


def test_save_then_load_roundtrip_and_private_mode(tmp_path):
    p = tmp_path / "sub" / "v.json"
    dbver.save("pgsql", "18", p)
    assert dbver.load(p)["pgsql"] == "18" and dbver.load(p)["mysql"] == "8.4"
    assert oct(p.stat().st_mode & 0o777) == "0o600"
    dbver.save("mariadb", "12.3", p)
    assert dbver.load(p) == {"mariadb": "12.3", "mysql": "8.4", "pgsql": "18"}


@pytest.mark.parametrize("bad", ["", "x", "17;id", "../17", "8.4.1", "100", "-1", "8.", ".4", "17 "])
def test_save_rejects_malformed_versions(tmp_path, bad):
    with pytest.raises(ValueError):
        dbver.save("pgsql", bad, tmp_path / "v.json")
    assert not (tmp_path / "v.json").exists()


def test_save_rejects_unknown_engine(tmp_path):
    with pytest.raises(ValueError):
        dbver.save("oracle", "17", tmp_path / "v.json")


def test_load_ignores_garbage_and_unknown_keys(tmp_path):
    p = tmp_path / "v.json"
    p.write_text(json.dumps({"pgsql": "17;rm", "mysql": 8.4, "evil": "1", "mariadb": "11.4"}))
    assert dbver.load(p) == {"mariadb": "11.4", "mysql": "8.4", "pgsql": "17"}
    p.write_text("bukan json")
    assert dbver.load(p)["pgsql"] == "17"
    p.write_text("[1,2]")
    assert dbver.load(p)["pgsql"] == "17"


def test_names_derive_from_active_version(tmp_path, monkeypatch):
    p = tmp_path / "v.json"
    dbver.save("pgsql", "18", p)
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(p))
    assert dbver.formula("pgsql") == "postgresql@18"
    assert dbver.bindir("pgsql") == "/opt/homebrew/opt/postgresql@18/bin/"
    assert dbver.label("pgsql") == "PostgreSQL 18"
    assert dbver.datadir("pgsql") == "/opt/homebrew/var/postgresql@18"
    assert dbver.formula("mysql") == "mysql@8.4" and dbver.datadir("mysql") == "/opt/homebrew/var/mysql"
    assert dbver.formula("mariadb", "12.3") == "mariadb@12.3" and dbver.datadir("mariadb") == "/opt/homebrew/var/mariadb"


def test_services_catalog_follows_dbver(tmp_path, monkeypatch):
    import importlib

    from labcli import services

    p = tmp_path / "v.json"
    dbver.save("pgsql", "18", p)
    dbver.save("mysql", "9.7", p)
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(p))
    importlib.reload(services)
    try:
        by = {c["id"]: c for c in services.CATALOG}
        assert by["postgresql"]["name"] == "postgresql@18" and by["postgresql"]["label"] == "PostgreSQL 18"
        assert by["mysql"]["name"] == "mysql@9.7" and by["mysql"]["label"] == "MySQL 9.7"
    finally:
        monkeypatch.delenv("MACPANEL_DB_VERSIONS")
        importlib.reload(services)


# Guard: database versions must not be hard-coded (except in dbver.py, the standalone uninstall.py, and tests).
HARD = re.compile(r"postgresql@\d|mysql@\d|mariadb@\d|PostgreSQL \d|MySQL \d|MariaDB \d")
ALLOWED = {"dbver.py", "uninstall.py"}


def test_no_hardcoded_database_versions_in_cli_source():
    bad = []
    for f in list((CLI / "labcli").glob("*.py")) + [CLI / "backup.sh", CLI / "logrotate.sh"]:
        if f.name in ALLOWED:
            continue
        for n, ln in enumerate(f.read_text().splitlines(), 1):
            code = ln.split("#", 1)[0] if f.suffix == ".py" else ln
            if HARD.search(code) and "postgresql@*" not in code:
                bad.append(f"{f.name}:{n}: {ln.strip()[:90]}")
    assert not bad, "versi database tertulis tetap:\n" + "\n".join(bad)


def test_clean_protects_every_postgres_data_dir_including_old_versions(tmp_path):
    from labcli import clean

    for n in ("postgresql@17", "postgresql@18", "mysql", "mariadb", "redis"):
        (tmp_path / n).mkdir()
    got = [p.name for p in clean.db_data_dirs(str(tmp_path))]
    assert got == ["mysql", "mariadb", "postgresql@17", "postgresql@18"]
    assert [p.name for p in clean.db_data_dirs(str(tmp_path / "tidak-ada"))] == ["mysql", "mariadb"]
