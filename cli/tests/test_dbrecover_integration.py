"""Integration test of `macpanel db recover` with the REAL BINARIES on temporary instances (live services are not touched).

Scenarios: a version switch stopped (a) after freezing writes, (b) when the source service was already stopped, (c) because the process was killed.
Run: MACPANEL_DB_INTEGRATION=1 pytest cli/tests/test_dbrecover_integration.py
"""

import os
import signal
from pathlib import Path

import pytest
from labcli import dbcut, dbver
from labcli import dbrecover as rc
from labcli import dbswitch as sw
from test_dbcut_integration import write_as_app
from test_dbswitch_integration import ENABLED, have, seed

ENGINES = [("pgsql", "initdb"), ("mysql", "mysqld"), ("mariadb", "mariadbd")]


@pytest.fixture(params=ENGINES, ids=[e[0] for e in ENGINES])
def inst(request, tmp_path, monkeypatch):
    eng, probe = request.param
    if not ENABLED:
        pytest.skip("integration tests are off (set MACPANEL_DB_INTEGRATION=1)")
    ver = dbver.DEFAULTS[eng]
    if not have(eng, ver, probe):
        pytest.skip(f"biner {eng} {ver} tidak terpasang")
    monkeypatch.setenv("MACPANEL_DB_VERSIONS", str(tmp_path / "v.json"))
    i = sw.new_temp(eng, ver)
    try:
        sw.init_start(i)
        seed(i)
        yield i
    finally:
        sw.destroy_temp(i)


def probes(i, tmp_path):
    return rc.SandboxProbes(i, tmp_path / "lock")


def test_freeze_left_behind_is_thawed_and_data_is_intact(inst, tmp_path):
    before = sw.fingerprint(inst)
    dbcut.freeze_inst(inst)  # then the process "dies" before it can unfreeze
    assert write_as_app(inst, 1) != 0
    p = probes(inst, tmp_path)
    assert [c for c, _ in rc.diagnose(p)] == ["frozen"]
    assert rc.recover(p, log=lambda m: None) == ["pembekuan tulis dicairkan"]
    assert write_as_app(inst, 2) == 0
    assert rc.diagnose(p) == []
    assert sw.fingerprint(inst)["databases"].keys() == before["databases"].keys()


def test_source_stopped_while_frozen_comes_back_writable(inst, tmp_path):
    """Frozen, then the service is stopped. PostgreSQL keeps the freeze in a file. Two layers: cleared before start, and lifted after it if still frozen."""
    before = sw.fingerprint(inst)
    dbcut.freeze_inst(inst)
    sw.stop(inst)
    p = probes(inst, tmp_path)
    codes = [c for c, _ in rc.diagnose(p)]
    assert "down" in codes
    acts = rc.recover(p, log=lambda m: None)
    assert "layanan versi aktif dinyalakan" in acts
    assert p.reachable() and not p.frozen()
    assert write_as_app(inst, 3) == 0, "after the recovery the app must be able to write"
    after = sw.fingerprint(inst)
    assert after["databases"]["app1"].keys() == before["databases"]["app1"].keys()
    assert after["users"] == before["users"]


def test_process_killed_with_stale_lock_is_restarted_and_data_survives(inst, tmp_path):
    before = sw.fingerprint(inst)
    lock = tmp_path / "lock"
    lock.write_text("4194999")  # no such pid: a stale lock
    if inst.eng == "pgsql":
        pid = int(Path(inst.datadir, "postmaster.pid").read_text().splitlines()[0])
        os.kill(pid, signal.SIGKILL)
    else:
        inst.extra["proc"].kill()
        inst.extra["proc"].wait(30)
    sw.time.sleep(1.5)
    p = probes(inst, tmp_path)
    assert not p.reachable()
    codes = [c for c, _ in rc.diagnose(p)]
    assert "down" in codes and "lock_stale" in codes
    rc.recover(p, log=lambda m: None)
    assert p.reachable() and not lock.exists()
    assert write_as_app(inst, 4) == 0
    after = sw.fingerprint(inst)
    assert {k: v for k, v in after["databases"]["app1"].items() if k.endswith("users")} == {k: v for k, v in before["databases"]["app1"].items() if k.endswith("users")}


def test_recover_does_nothing_to_a_healthy_instance(inst, tmp_path):
    before = sw.fingerprint(inst)
    p = probes(inst, tmp_path)
    assert rc.diagnose(p) == [] and rc.recover(p, log=lambda m: None) == []
    assert sw.fingerprint(inst) == before and write_as_app(inst, 5) == 0
