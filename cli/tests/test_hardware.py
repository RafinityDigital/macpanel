"""macpanel sys hw / ssd: parsers and data source logic (macmon first, Netdata as the fallback)."""

import json
import plistlib
import subprocess

import pytest
from labcli import hardware as hw


@pytest.fixture(autouse=True)
def _pmset(monkeypatch):
    """hw_snapshot without `therm` runs pmset; its answer must not depend on this machine."""
    monkeypatch.setattr(hw, "sh", lambda cmd, **k: subprocess.CompletedProcess(cmd, 1, "", ""))


MACMON = {
    "temp": {"cpu_temp_avg": 42.66346, "gpu_temp_avg": 41.989582},
    "fans": [{"name": "fan0", "rpm": 1000, "max_rpm": 4900}],
    "chip_power": 2.048594,
    "dc_in_power": 7.087473,
    "sys_power": 6.470309,
    "cpu_power": 0.695132,
    "gpu_power": 0.063534,
    "ane_power": 0.0,
    "ram_power": 0.178365,
    "memory": {"pressure_level": 0, "pressure_percent": 40, "ram_total": 17179869184, "ram_usage": 12549144576, "swap_total": 1073741824, "swap_usage": 19922944},
}


def line(d):
    return json.dumps(d) + "\n"


def test_parse_macmon_normal():
    r = hw.parse_macmon(line(MACMON))
    assert r["temps"] == {"cpu": 42.7, "gpu": 42.0}
    assert r["fan"] == {"rpm": 1000, "max": 4900}
    assert r["power"] == {"chip": 2.05, "dc_in": 7.09, "system": 6.47, "cpu": 0.7, "gpu": 0.06, "ane": 0.0, "ram": 0.18}
    assert r["mem"] == {"pressure_pct": 40.0, "swap_used_mb": 19.0, "swap_total_mb": 1024}


def test_parse_macmon_takes_last_line_and_skips_noise():
    first = dict(MACMON, temp={"cpu_temp_avg": 10.0, "gpu_temp_avg": 10.0})
    r = hw.parse_macmon("peringatan teks\n" + line(first) + "bukan json {\n" + line(MACMON))
    assert r["temps"]["cpu"] == 42.7


@pytest.mark.parametrize("bad", ["", "bukan json", "[1,2]", "{}", '{"temp": 5}', '{"temp": {}, "fans": []}'])
def test_parse_macmon_garbage_gives_none(bad):
    assert hw.parse_macmon(bad) is None


@pytest.mark.parametrize("v", [0, -5, 0.0, 4.9, 125.1, 500, 99999, float("nan"), True, None, "42", [42]])
def test_impossible_temperatures_are_dropped_not_invented(v):
    d = dict(MACMON, temp={"cpu_temp_avg": v, "gpu_temp_avg": 50.0})
    r = hw.parse_macmon(line(d))
    assert "cpu" not in r["temps"] and r["temps"]["gpu"] == 50.0


def test_temperature_range_edges_accepted():
    for v in (5.0, 125.0):
        assert hw.parse_macmon(line(dict(MACMON, temp={"cpu_temp_avg": v})))["temps"]["cpu"] == v


def test_missing_parts_become_null():
    r = hw.parse_macmon(line({"temp": {"cpu_temp_avg": 50.0}}))
    assert r["fan"] is None and r["power"] is None and r["mem"] is None
    r = hw.parse_macmon(line({"temp": {"cpu_temp_avg": 50.0}, "fans": [{"rpm": -1}], "memory": {"pressure_percent": 150}}))
    assert r["fan"] is None and r["mem"] is None  # impossible values are dropped


def test_fan_at_zero_rpm_is_real_data_not_missing():
    r = hw.parse_macmon(line(dict(MACMON, fans=[{"rpm": 0, "max_rpm": 4900}])))
    assert r["fan"] == {"rpm": 0, "max": 4900}


def test_impossible_power_dropped():
    r = hw.parse_macmon(line(dict(MACMON, chip_power=-3, dc_in_power=5000, sys_power=12.0, gpu_power=-1, ram_power=2000)))
    assert r["power"] == {"chip": None, "dc_in": None, "system": 12.0, "cpu": 0.7, "gpu": None, "ane": 0.0, "ram": None}


def nd(avg):
    return {"labels": ["time", "min", "avg", "max"], "data": [[1, 0, avg, 0]]}


def test_parse_netdata_temp():
    assert hw.parse_netdata_temp(nd(55.5)) == 55.5
    assert hw.parse_netdata_temp(nd(0)) is None  # a sensor that does not exist is reported as 0
    assert hw.parse_netdata_temp({"labels": ["time", "x"], "data": [[1, 5]]}) is None
    assert hw.parse_netdata_temp({"labels": ["time", "avg"], "data": []}) is None
    assert hw.parse_netdata_temp({}) is None and hw.parse_netdata_temp(None) is None


def test_netdata_temps_collects_and_survives_failures():
    def fetch(url):
        if "storage" in url:
            raise OSError("netdata mati")
        if "gpu" in url:
            return nd(0)
        return nd(50.04)

    t = hw.netdata_temps(fetch)
    assert t == {"cpu": 50.0, "memory": 50.0, "ambient": 50.0}


def test_snapshot_prefers_macmon_and_adds_missing_sensors_from_netdata():
    s = hw.hw_snapshot(
        smart=lambda: None,
        macmon=lambda: (hw.parse_macmon(line(MACMON)), None),
        netdata=lambda: {"cpu": 99.0, "ssd": 48.1, "ambient": 39.0},
        therm={"speed_limit": 100, "throttled": False},
        now=lambda: 1700000000,
    )
    assert s["source"] == "macmon" and s["errors"] == []
    assert s["temps"]["cpu"] == 42.7  # not the 99 from Netdata: different sensor scales are not mixed
    assert s["temps"]["ssd"] == 48.1 and s["temps"]["ambient"] == 39.0
    assert s["at"] == 1700000000


def test_snapshot_falls_back_to_netdata_and_says_so():
    s = hw.hw_snapshot(smart=lambda: None, macmon=lambda: (None, "macmon tidak terpasang"), netdata=lambda: {"cpu": 55.0}, therm=None)
    assert s["source"] == "netdata" and s["temps"] == {"cpu": 55.0}
    assert s["fan"] is None and s["power"] is None  # Netdata's power value is proven wrong: not used
    assert any("macmon tidak terpasang" in e for e in s["errors"])
    assert any("skala" in e for e in s["errors"])


def test_snapshot_with_no_source_reports_none_honestly():
    s = hw.hw_snapshot(smart=lambda: None, macmon=lambda: (None, "macmon gagal"), netdata=lambda: {}, therm=None)
    assert s["source"] == "none" and s["temps"] == {}
    assert any("brew install macmon" in e for e in s["errors"])


def test_parse_thermal():
    assert hw.parse_thermal("Note: No thermal warning level has been recorded\n") == {"speed_limit": 100, "throttled": False}
    assert hw.parse_thermal("CPU_Scheduler_Limit = 100\nCPU_Speed_Limit = 75\n") == {"speed_limit": 75, "throttled": True}


def plist(**kw):
    return plistlib.dumps(kw)


def test_parse_diskutil():
    r = hw.parse_diskutil(plist(MediaName="APPLE SSD AP0256Z", SolidState=True, SMARTStatus="Verified", TotalSize=245054767104, ParentWholeDisk="disk0"))
    assert r == {"parent": "disk0", "name": "APPLE SSD AP0256Z", "solid_state": True, "smart": "Verified", "size": 245054767104}
    assert hw.parse_diskutil(plist(SMARTStatus="Failing"))["smart"] == "Failing"
    assert hw.parse_diskutil(plist(MediaName="x"))["smart"] is None  # no status: "Verified" is not made up
    assert hw.parse_diskutil(b"bukan plist") is None


def test_new_subcommands_are_registered():
    from labcli.cli import HANDLERS, build_parser

    a = build_parser().parse_args(["sys", "hw"])
    assert a.mod == "sys" and a.act == "hw" and "sys" in HANDLERS
    assert build_parser().parse_args(["sys", "ssd"]).act == "ssd"


def test_parse_macmon_load_and_disk_activity():
    d = dict(MACMON, gpu_usage=[502, 0.186563], ecpu_usage=[1783, 0.15595], pcpu_usage=[2595, 0.019684], disk_read=13632062.7, disk_write=5930988)
    r = hw.parse_macmon(line(d))
    assert r["use"] == {"gpu": 18.7, "ecpu": 15.6, "pcpu": 2.0}
    assert r["io"] == {"read": 13632063, "write": 5930988}


@pytest.mark.parametrize("bad", [None, [502], [502, 1.5], [502, -0.1], [502, "x"], [502, True], "0.5", 0.5])
def test_parse_macmon_rejects_malformed_load(bad):
    r = hw.parse_macmon(line(dict(MACMON, gpu_usage=bad, ecpu_usage=[1, 0.5])))
    assert r["use"] == {"gpu": None, "ecpu": 50.0, "pcpu": None}


def test_parse_macmon_without_load_or_disk_fields_reports_none_not_zero():
    base = {k: v for k, v in MACMON.items() if k not in ("gpu_usage", "ecpu_usage", "pcpu_usage", "disk_read", "disk_write")}
    r = hw.parse_macmon(line(base))
    assert r["use"] is None and r["io"] is None
    r = hw.parse_macmon(line(dict(base, disk_read=-5, disk_write=3e10)))
    assert r["io"] is None
    r = hw.parse_macmon(line(dict(base, disk_read=0, disk_write=True)))
    assert r["io"] == {"read": 0, "write": None}


def test_ssd_temperature_comes_from_smart_and_wins_over_netdata():
    assert hw.parse_smart_temp('{"temperature": {"current": 52}}') == 52
    assert hw.parse_smart_temp('{"temperature": {"current": 0}}') is None
    assert hw.parse_smart_temp("{}") is None and hw.parse_smart_temp("bukan json") is None and hw.parse_smart_temp("[]") is None
    ok = {"speed_limit": 100, "throttled": False}
    s = hw.hw_snapshot(macmon=lambda: (hw.parse_macmon(line(MACMON)), None), netdata=lambda: {}, smart=lambda: 52, therm=ok)
    assert s["temps"]["ssd"] == 52 and s["source"] == "macmon" and s["errors"] == []
    s = hw.hw_snapshot(macmon=lambda: (hw.parse_macmon(line(MACMON)), None), netdata=lambda: {"ssd": 48.1}, smart=lambda: 52, therm=ok)
    assert s["temps"]["ssd"] == 52


def test_smart_temp_survives_missing_tool_and_timeout(monkeypatch):
    monkeypatch.setattr(hw.shutil, "which", lambda *a, **k: None)
    assert hw.smart_temp() is None
    monkeypatch.setattr(hw.shutil, "which", lambda *a, **k: "/x/smartctl")

    def slow(*a, **k):
        raise hw.subprocess.TimeoutExpired("smartctl", 8)

    assert hw.smart_temp(run=slow) is None
