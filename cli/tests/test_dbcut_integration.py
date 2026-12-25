"""Integration test of the cutover with the REAL BINARIES on temporary instances (live services are not touched).

Run: MACPANEL_DB_INTEGRATION=1 pytest cli/tests/test_dbcut_integration.py
"""

import os

import pytest
from labcli import dbcut, dbver
from labcli import dbswitch as sw
from test_dbswitch_integration import ENABLED, PAIRS, have, seed


@pytest.fixture(params=PAIRS, ids=[p[0] for p in PAIRS])
def sb(request, tmp_path, monkeypatch):
    eng, old, new, probe = request.param
    if not ENABLED:
        pytest.skip("integration tests are off (set MACPANEL_DB_INTEGRATION=1)")
    if not (have(eng, old, probe) and have(eng, new, probe)):
        pytest.skip(f"biner {eng} {old} atau {new} belum terpasang")
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(tmp_path / "v.json"))
    src = sw.new_temp(eng, old)
    drv = dbcut.SandboxDriver(src, new)
    try:
        sw.init_start(src)
        seed(src)
        yield src, drv, new
    finally:
        if drv.dst:
            sw.destroy_temp(drv.dst)
        sw.destroy_temp(src)


def write_as_app(i, n):
    """Try an INSERT as the project user (not root), like a real app. Returns the returncode."""
    if i.eng == "pgsql":
        return sw.sh(
            [i.bin + "psql", "-h127.0.0.1", f"-p{i.port}", "-Uapp1", "-d", "app1", "-At", "-c", f"INSERT INTO logs(msg) VALUES ('w{n}')"], {"PGPASSWORD": "rahasia-uji-1"}, check=False
        ).returncode
    c = i.bin + ("mariadb" if i.eng == "mariadb" else "mysql")
    return sw.sh([c, "-h127.0.0.1", f"-P{i.port}", "-uapp1", "-e", f"INSERT INTO app1.logs(msg) VALUES ('w{n}')"], {"MYSQL_PWD": "rahasia-uji-1"}, check=False).returncode


def test_freeze_blocks_application_writes_and_unfreeze_restores_them(sb):
    src, drv, _ = sb
    assert write_as_app(src, 1) == 0
    drv.freeze()
    assert write_as_app(src, 2) != 0, "the app can still write while frozen"
    drv.unfreeze()
    assert write_as_app(src, 3) == 0


def test_full_cutover_leaves_new_version_serving_on_the_live_port(sb, tmp_path):
    src, drv, new = sb
    live_port = src.port
    before = sw.fingerprint(src)
    logs = []
    r = dbcut.switch(drv, new, tmp_path / "w", log=logs.append)
    assert r["ok"] and r["to"] == new
    assert dbver.active(src.eng) == new
    assert drv.dst.port == live_port and drv.dst.started
    assert sw.diff(before, sw.fingerprint(drv.dst)) == []
    assert not src.started
    if src.eng == "pgsql":
        assert sw.pg_cli(drv.dst, "SELECT version()").stdout.startswith("PostgreSQL " + new)
    else:
        assert sw.my_cli(drv.dst, "SELECT VERSION()").stdout.startswith(new)
    assert write_as_app(drv.dst, 9) == 0, "the new version must accept writes"
    for f in (tmp_path / "w").iterdir():
        assert oct(f.stat().st_mode & 0o777) == "0o600"
    assert any("cocok" in x for x in logs)


def test_failed_activation_restarts_source_with_data_and_writes_enabled(sb, tmp_path, monkeypatch):
    src, drv, new = sb
    before = sw.fingerprint(src)
    real = drv.activate_dst

    def boom():
        real()  # the target really is moved to the live port, then it is made to fail
        raise sw.SwitchError("simulasi gagal setelah aktivasi")

    monkeypatch.setattr(drv, "activate_dst", boom)
    with pytest.raises(sw.SwitchError, match="sumber dipulihkan"):
        dbcut.switch(drv, new, tmp_path / "w", log=lambda m: None)
    assert dbver.active(src.eng) == dbver.DEFAULTS[src.eng]
    assert drv.dst is None, "the target must be discarded"
    assert src.started
    after = sw.fingerprint(src)
    assert sw.diff(before, after) == []
    assert write_as_app(src, 7) == 0, "the source must be writable again after the rollback"


def test_failed_verification_changes_nothing_and_thaws(sb, tmp_path, monkeypatch):
    src, drv, new = sb
    real = sw.migrate

    def broken(s, d, w):
        out = real(s, d, w)
        if s.eng == "pgsql":
            sw.pg_cli(d, "DELETE FROM users WHERE id<=5", db="app1")
        else:
            sw.my_cli(d, "DELETE FROM app1.users WHERE id<=5")
        return out

    monkeypatch.setattr(sw, "migrate", broken)
    with pytest.raises(sw.SwitchError, match="verifikasi gagal"):
        dbcut.switch(drv, new, tmp_path / "w", log=lambda m: None)
    assert src.started and write_as_app(src, 8) == 0
    assert dbver.active(src.eng) == dbver.DEFAULTS[src.eng]
    assert os.path.exists(src.datadir)
