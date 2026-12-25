"""Automatic updates: safety rules, schedule (missed, off, asleep, time zone, daylight saving), failures, lock, and LaunchAgent."""

import json
import os
import plistlib
import subprocess
import time
from datetime import datetime
from types import SimpleNamespace

import pytest
from labcli import autosched as sched
from labcli import autoupdate as au
from labcli import pkglock, uninstall, update
from labcli import updatecheck as uc

CFG = dict(sched.DEFAULT, enabled=True)
DAILY = dict(CFG, every="daily")


@pytest.fixture
def tz(monkeypatch):
    def use(name):
        monkeypatch.setenv("TZ", name)
        time.tzset()

    yield use
    monkeypatch.undo()
    time.tzset()


def at(s):
    return int(datetime.strptime(s, "%Y-%m-%d %H:%M").timestamp())


# ---------------------------------------------------------------- rules


def row(name, cur="1.0.0", new="1.0.1", kind="tool", **kw):
    return dict(dict(kind=kind, source="homebrew", name=name, pinned=False, major=uc.is_major(cur, new), upgradable=True, target=name, note="", **{"from": cur, "to": new}), **kw)


def graph(names, deps=None, **kw):
    deps = {n: set((deps or {}).get(n, ())) for n in names}
    used = {}
    for n, ds in deps.items():
        for d in ds:
            used.setdefault(d, set()).add(n)
    return dict(dict(deps_all=deps, used_by_all=used, tap={n: "homebrew/core" for n in names}, compat={}, built={}), **kw)


def judge(rows, deps=None, svc=(), extra=(), **kw):
    return au.verdict(rows[0], rows, graph([*(r["name"] for r in rows), *extra], deps, **kw), set(svc))


def test_plain_tool_is_safe_and_its_plain_library_too():
    assert judge([row("pandoc", "3.14", "3.15")]) == (True, "safe", [])
    assert judge([row("mycli"), row("libfoo", kind="lib")], {"mycli": ["libfoo"]}) == (True, "safe", ["libfoo"])


@pytest.mark.parametrize(
    "name,why",
    [
        ("postgresql@17", "database"),
        ("mysql@8.4", "database"),
        ("redis", "database"),
        ("php@8.4", "runtime"),
        ("node", "runtime"),
        ("go", "runtime"),
        ("python@3.14", "runtime"),
        ("mise", "runtime"),
        ("rust", "runtime"),
        ("nginx", "network"),
        ("httpd", "network"),
        ("dnsmasq", "network"),
        ("tailscale", "network"),
        ("mihomo", "network"),
        ("cloudflared", "network"),
        ("dnscrypt-proxy", "network"),
        ("colima", "network"),
        ("docker-compose", "network"),
        ("openssl@4", "security"),
        ("ca-certificates", "security"),
        ("mailpit", "service"),
        ("hermes-agent", "runtime"),
    ],
)
def test_sensitive_names_are_never_automatic_even_when_labelled_tool(name, why):
    assert judge([row(name)])[:2] == (False, why)


def test_unknown_service_is_caught_by_the_service_list():
    assert judge([row("barulayanan")], svc=["barulayanan"])[:2] == (False, "service")


def test_shared_library_used_by_a_service_makes_the_tool_unsafe():
    rows = [row("git", "2.56.1", "2.98.0"), row("pcre2", "10.49", "10.50", kind="lib")]
    assert judge(rows, {"git": ["pcre2"], "php": ["pcre2"]}, extra=["php"]) == (False, "shared", ["php"])


def test_tool_with_service_or_runtime_dependent_is_unsafe():
    assert judge([row("alat")], {"nginx": ["alat"]}, extra=["nginx"]) == (False, "shared", ["nginx"])


def test_plan_that_pulls_something_unsafe():
    assert judge([row("mycli"), row("python@3.14", kind="runtime")], {"mycli": ["python@3.14"]}) == (False, "pulls", ["python@3.14"])
    assert judge([row("mycli"), row("cryptography", "50.0", "51.0", kind="lib", skip="major")], {"mycli": ["cryptography"]}) == (False, "pulls", ["cryptography"])
    assert judge([row("mycli"), row("libx", kind="lib", blocked_by=["postgresql@17"], skip="blocked")], {"mycli": ["libx"]})[:2] == (False, "pulls")
    assert judge([row("mycli"), row("libx", kind="lib", check_abi=["postgresql@17"])], {"mycli": ["libx"]})[:2] == (False, "pulls"), "ABI proof is for manual updates only"


@pytest.mark.parametrize(
    "change,why",
    [
        (dict(pinned=True), "pinned"),
        ({"to": "2.0.0", "major": True}, "major"),
        ({"to": "2.0.0", "major": False}, "major"),
        (dict(major=None), "major"),
        (dict(kind="lib"), "library"),
        (dict(kind="hacker"), "unknown"),
        (dict(source="git"), "unknown"),
        (dict(name=None), "unknown"),
        ({"to": "0.9.9; rm -rf /"}, "major"),
        ({"to": "1.0.1; rm -rf /"}, "unknown"),
        ({"to": "1.0.0"}, "unknown"),
        ({"from": "1.0.2"}, "unknown"),
        ({"from": "HEAD-abc", "to": "HEAD-def", "major": False}, "major"),
        (dict(needs=["x"], note="needs"), "needs"),
        (dict(blocked_libs=["krb5"], blocked_by=["postgresql@17"]), "blocked"),
        (dict(kind="cask"), "cask"),
        (dict(kind="panel", source="git"), "panel"),
        (dict(kind="newver"), "newver"),
        (dict(kind="app", source="npm"), "npm"),
        (dict(kind="runtime", source="mise"), "runtime"),
    ],
)
def test_hostile_or_unusual_rows_are_not_safe(change, why):
    r = row("alat", **{k: v for k, v in change.items() if k not in ("from", "to", "major", "kind", "name", "source", "pinned")})
    r.update(change)
    g = graph(["alat"])
    assert au.verdict(r, [r], g, set())[:2] == (False, why)


@pytest.mark.parametrize("r", [None, [], "x", {}, {"kind": "tool"}])
def test_garbage_rows_are_not_safe(r):
    assert au.verdict(r, [], {}, set())[0] is False


def test_unknown_tap_and_missing_graph_are_not_safe():
    assert judge([row("alat")], tap={"alat": "orang/tap"})[:2] == (False, "source")
    assert au.verdict(row("alat"), [row("alat")], {}, set())[0] is False


# ---------------------------------------------------------------- schedule


def test_weekly_slot_and_next(tz):
    tz("Asia/Jakarta")
    now = at("2026-12-23 12:00")  # Wednesday
    assert sched.latest(CFG, now) == ("2026-12-20 04:00", at("2026-12-20 04:00"))
    assert sched.upcoming(CFG, now)[0] == "2026-12-27 04:00"
    assert sched.latest(CFG, at("2026-12-27 04:00"))[0] == "2026-12-27 04:00"
    assert sched.latest(CFG, at("2026-12-27 03:59"))[0] == "2026-12-20 04:00"


def test_turning_on_never_counts_as_missed(tz):
    tz("Asia/Jakarta")
    for hhmm in ("03:59", "04:00", "04:01", "23:59"):
        now = at(f"2026-12-27 {hhmm}")
        assert sched.due(CFG, sched.anchor(CFG, now), now) is None
    st = {}
    assert sched.due(CFG, st, now) is None and st["done_key"], "without a record it should start from now"


def test_many_missed_slots_run_once(tz):
    tz("Asia/Jakarta")
    st = sched.anchor(CFG, at("2026-11-01 12:00"))
    now = at("2026-12-23 12:00")  # off for seven weeks
    key, when = sched.due(CFG, st, now)
    assert key == "2026-12-20 04:00"
    st.update(done_key=key, done_at=when)
    assert sched.due(CFG, st, now) is None and sched.due(CFG, st, at("2026-12-27 03:59")) is None
    assert sched.due(CFG, st, at("2026-12-27 04:03"))[0] == "2026-12-27 04:00"


def simulate(cfg, st, times):
    runs = []
    for now in times:
        s = sched.due(cfg, st, now)
        if s:
            runs.append(s[0])
            st.update(done_key=s[0], done_at=s[1])
    return runs


@pytest.mark.parametrize(
    "zone,start,end",
    [("Europe/Berlin", "2026-10-23 00:00", "2026-10-28 00:00"), ("Europe/Berlin", "2026-03-27 00:00", "2026-04-01 00:00"), ("America/New_York", "2026-10-30 00:00", "2026-11-04 00:00")],
)
@pytest.mark.parametrize("hhmm", ["02:30", "01:30", "04:00"])
def test_daylight_saving_runs_each_day_once(tz, zone, start, end, hhmm):
    tz(zone)
    cfg = dict(DAILY, time=hhmm)
    st = sched.anchor(cfg, at(start))
    runs = simulate(cfg, st, range(at(start), at(end), 300))
    assert len(runs) == 5 and len(set(runs)) == 5


def test_time_zone_change_never_repeats_a_slot(tz):
    tz("Asia/Jakarta")
    now = at("2026-12-27 04:02")
    st = sched.anchor(CFG, at("2026-12-26 12:00"))
    assert simulate(CFG, st, [now]) == ["2026-12-27 04:00"]
    for zone in ("America/Los_Angeles", "Pacific/Auckland", "UTC"):
        tz(zone)
        assert simulate(CFG, st, range(now, now + 5 * 86400, 300)) == [], zone


def test_clock_that_jumped_ahead_and_back_does_not_loop_or_stall(tz):
    tz("Asia/Jakarta")
    now = at("2026-12-23 12:00")
    st = sched.anchor(DAILY, now)
    assert len(simulate(DAILY, st, [at("2031-01-01 12:00"), at("2031-01-01 12:05")])) == 1
    assert simulate(DAILY, st, range(now, now + 600, 300)) == [], "the clock was corrected: it should not catch up"
    assert simulate(DAILY, st, range(now, now + 2 * 86400, 300)) == ["2026-12-24 04:00", "2026-12-25 04:00"]


def test_retries_are_spaced_and_limited():
    st, now, tries = {}, 1000, 0
    while True:
        tries += 1
        if sched.note_wait(st, "k", "network", now):
            break
        assert sched.waiting(st, "k", now + 60) and not sched.waiting(st, "k", now + sched.RETRY) and not sched.waiting(st, "lain", now)
        now += sched.RETRY
    assert tries == sched.MAX_TRIES
    assert not sched.waiting(st, "k", 5), "the clock went far back: it must not wait forever"


@pytest.mark.parametrize(
    "raw",
    [
        None,
        [],
        {"enabled": "true"},
        {"enabled": 1},
        {"enabled": True, "time": "25:00"},
        {"enabled": True, "time": "04:00\n"},
        {"enabled": True, "every": "hourly"},
        {"enabled": True, "day": 0},
        {"enabled": True, "mode": "all"},
    ],
)
def test_broken_settings_never_enable(raw):
    c = sched.clean_config(raw)
    assert c["enabled"] is False and c["time"] == "04:00" and c["mode"] in sched.MODES


# ---------------------------------------------------------------- run


@pytest.fixture
def mac(monkeypatch, tz):
    tz("Asia/Jakarta")
    m = SimpleNamespace(boot=at("2026-12-01 00:00"), busy="", online=True, sick=[], fresh=True, items=[row("aaa"), row("bbb"), row("ccc")], fail={}, installed=[])
    monkeypatch.setattr(au, "boot_time", lambda: m.boot)
    monkeypatch.setattr(au, "busy", lambda: m.busy)
    monkeypatch.setattr(au, "online", lambda: m.online)
    monkeypatch.setattr(au, "sick_services", lambda: m.sick)
    monkeypatch.setattr(au, "backup_fresh", lambda now: m.fresh)

    def survey():
        rows = [dict(r) for r in m.items if r["name"] not in m.installed]
        g = graph([r["name"] for r in rows])
        return au.annotate(rows, g, {"svc"}), []

    monkeypatch.setattr(au, "survey", survey)

    def install(name):
        r = next(x for x in m.items if x["name"] == name)
        if name in m.fail:
            return m.fail[name], r
        m.installed.append(name)
        return "", r

    monkeypatch.setattr(au, "install_one", install)
    m.on = lambda now, **kw: (au._write(au.CONF, dict(CFG, **kw)), au._write(au.STATE, sched.anchor(dict(CFG, **kw), now)))
    m.state = lambda: au._read(au.STATE)
    m.ticks = lambda start, minutes: [au.tick(start + i * 300) for i in range(minutes // 5 + 1)]
    return m


SUN = "2026-12-27 04:00"


def test_off_does_nothing(mac):
    au._write(au.STATE, sched.anchor(CFG, at("2026-11-01 00:00")))
    mac.ticks(at(SUN), 60)
    assert mac.installed == [] and "last" not in mac.state()


def test_runs_once_on_schedule_and_installs_only_safe(mac):
    mac.items.append(row("svc", kind="service"))
    mac.on(at("2026-12-23 12:00"))
    mac.ticks(at("2026-12-27 03:30"), 240)
    last = mac.state()["last"]
    assert mac.installed == ["aaa", "bbb", "ccc"] and last["id"] == 1 and last["late"] is False
    assert [(s["name"], s["reason"]) for s in last["skipped"]] == [("svc", "service")] and last["push"]


def test_powered_off_at_the_slot_catches_up_once_after_settling(mac):
    mac.on(at("2026-12-01 12:00"))
    login = at("2026-12-29 09:00")
    mac.boot = login - 60
    au.tick(login)
    assert mac.installed == [], "the first minutes after login should be left alone"
    mac.ticks(login, 180)
    st = mac.state()
    assert st["seq"] == 1 and st["last"]["late"] is True and st["done_key"] == SUN


def test_sleep_through_the_slot_runs_once_on_wake(mac):
    mac.on(at("2026-12-23 12:00"))
    au.tick(at("2026-12-26 22:00"))
    mac.ticks(at("2026-12-27 10:00"), 60)
    assert mac.state()["seq"] == 1


def test_no_network_waits_retries_then_gives_up_until_next_slot(mac):
    mac.on(at("2026-12-23 12:00"))
    au.tick(at("2026-12-26 12:00"))
    mac.online = False
    mac.ticks(at(SUN), 30)
    d = au.describe(at(SUN) + 1800)
    assert mac.state()["wait"]["why"] == "network" and mac.installed == [] and d["missed"] == at(SUN)
    mac.ticks(at(SUN) + 1800, 24 * 60)
    st = mac.state()
    assert st["last"]["result"] == "gave_up" and st["last"]["why"] == "network" and st["seq"] == 1 and not st.get("hold")
    mac.online = True
    mac.ticks(at("2026-12-28 12:00"), 60)
    assert mac.installed == []
    mac.ticks(at("2027-01-03 04:00"), 10)
    assert mac.installed == ["aaa", "bbb", "ccc"]


def test_network_back_within_limit_runs(mac):
    mac.on(at("2026-12-23 12:00"))
    au.tick(at("2026-12-26 12:00"))
    mac.online = False
    mac.ticks(at(SUN), 60)
    mac.online = True
    mac.ticks(at(SUN) + 3600, 60)
    assert mac.installed == ["aaa", "bbb", "ccc"] and mac.state()["seq"] == 1


@pytest.mark.parametrize("what", ["backup", "panel", "brew"])
def test_other_work_postpones(mac, what):
    mac.on(at("2026-12-23 12:00"))
    au.tick(at("2026-12-26 12:00"))
    mac.busy = what
    mac.ticks(at(SUN), 30)
    assert mac.installed == [] and mac.state()["wait"]["why"] == "busy" and mac.state()["wait"]["names"] == [what]
    mac.busy = ""
    mac.ticks(at(SUN) + 1800, 30)
    assert mac.state()["seq"] == 1 and len(mac.installed) == 3


def test_held_package_lock_postpones_without_touching_state_of_the_run(mac):
    mac.on(at("2026-12-23 12:00"))
    au.tick(at("2026-12-26 12:00"))
    with pkglock.try_hold("update gh"):
        mac.ticks(at(SUN), 10)
    assert mac.installed == [] and mac.state()["wait"]["names"] == ["update gh"]


def test_sick_service_postpones(mac):
    mac.on(at("2026-12-23 12:00"))
    au.tick(at("2026-12-26 12:00"))
    mac.sick = ["nginx"]
    au.tick(at(SUN))
    assert mac.state()["wait"]["why"] == "services" and mac.installed == []


def test_failure_stops_the_rest_and_holds_until_acknowledged(mac):
    mac.fail = {"bbb": "partial"}
    mac.on(at("2026-12-23 12:00"))
    mac.ticks(at("2026-12-27 03:00"), 120)
    st = mac.state()
    assert mac.installed == ["aaa"] and st["last"]["failed"]["name"] == "bbb" and st["last"]["failed"]["why"] == "partial"
    assert [(s["name"], s["reason"]) for s in st["last"]["skipped"]] == [("ccc", "stopped")] and st["hold"]["name"] == "bbb"
    mac.fail = {}
    mac.ticks(at("2027-01-03 04:00"), 30)
    assert mac.installed == ["aaa"] and mac.state()["last"]["why"] == "hold", "it should only notify until the user has seen it"
    au.auto_cmd(SimpleNamespace(auto="ack", json=True))
    mac.ticks(at("2027-01-10 04:00"), 30)
    assert mac.installed == ["aaa", "bbb", "ccc"]


def test_no_recent_backup_only_notifies(mac):
    mac.fresh = False
    mac.on(at("2026-12-23 12:00"))
    mac.ticks(at("2026-12-27 03:30"), 60)
    last = mac.state()["last"]
    assert mac.installed == [] and last["why"] == "backup" and {s["reason"] for s in last["skipped"]} == {"backup"} and last["result"] == "ok"


def test_notify_mode_never_installs_and_does_not_nag(mac):
    mac.on(at("2026-12-23 12:00"), mode="notify")
    mac.ticks(at("2026-12-27 03:30"), 60)
    assert mac.installed == [] and mac.state()["last"]["push"] and mac.state()["last"]["fresh"] == 3
    mac.ticks(at("2027-01-03 03:30"), 60)
    assert mac.state()["seq"] == 2 and not mac.state()["last"]["push"], "the same update must not be announced twice"
    mac.items[0]["to"] = "1.0.2"
    mac.ticks(at("2027-01-10 03:30"), 60)
    assert mac.state()["last"]["push"] and mac.state()["last"]["fresh"] == 1


def test_power_loss_during_install_is_reported_not_repeated(mac):
    mac.on(at("2026-12-23 12:00"))
    st = mac.state()
    st.update(done_key=SUN, done_at=at(SUN), running={"pid": 999999, "at": at(SUN), "key": SUN})
    au._write(au.STATE, st)
    mac.boot = at("2026-12-27 06:00")
    mac.ticks(at("2026-12-27 06:01"), 60)
    st = mac.state()
    assert mac.installed == [] and st["last"]["why"] == "interrupted" and st["hold"] and not st["running"] and st["seq"] == 1


def test_crash_while_checking_is_a_failure_and_not_retried(mac, monkeypatch):
    calls = []
    monkeypatch.setattr(au, "survey", lambda: calls.append(1) or (_ for _ in ()).throw(RuntimeError("x")))
    mac.on(at("2026-12-23 12:00"))
    mac.ticks(at("2026-12-27 03:30"), 120)
    assert len(calls) == 1 and mac.state()["last"]["why"] == "crash"


# ---------------------------------------------------------------- installing one tool


@pytest.fixture
def one(monkeypatch):
    s = SimpleNamespace(rows=[row("aaa")], dry=dict(installs=[]), diff=[], rc=0, ran=[], started=set())
    monkeypatch.setattr(au, "survey", lambda: (au.annotate([dict(r) for r in s.rows], graph([r["name"] for r in s.rows]), set()), []))
    monkeypatch.setattr(update, "brew_graph", lambda: graph([r["name"] for r in s.rows]))
    monkeypatch.setattr(update, "dry_run_read", lambda n: (s.dry, ""))
    monkeypatch.setattr(update, "dry_run_diff", lambda n, e: s.diff)
    monkeypatch.setattr(update, "started_services", lambda: s.started)
    monkeypatch.setattr(update, "_log", lambda x: None)
    monkeypatch.setattr(update, "brew_upgrade", lambda names, co, label="", expected=None: s.ran.append((names, co, expected)) or (s.rc() if callable(s.rc) else s.rc))
    return s


def test_install_one_passes_the_exact_plan(one):
    assert au.install_one("aaa")[0] == "" and one.ran == [(["aaa"], [], ["aaa"])]


@pytest.mark.parametrize("change", [dict(diff=["x akan ikut berubah"]), dict(dry=dict(installs=["libnew"])), dict(rows=[]), dict(rows=[row("aaa", "1.0", "2.0")]), dict(started={"aaa"})])
def test_install_one_stops_when_the_world_changed(one, change):
    vars(one).update(change)
    assert au.install_one("aaa")[0] == "changed" and one.ran == []


def test_install_one_maps_failures(one, monkeypatch):
    def boom():
        raise SystemExit(1)

    for rc, why in ((1, "failed"), (update.EXIT_PARTIAL, "partial"), (boom, "failed")):
        one.rc = rc
        assert au.install_one("aaa")[0] == why
    monkeypatch.setattr(au, "ITEM_TIMEOUT", 1)
    one.rc = lambda: time.sleep(5)
    assert au.install_one("aaa")[0] == "timeout"


# ---------------------------------------------------------------- settings and LaunchAgent


@pytest.fixture
def lc(monkeypatch):
    calls = []
    s = SimpleNamespace(calls=calls, loaded=False, fail=False)

    def run(*a):
        calls.append(a)
        if a[0] == "bootstrap":
            s.loaded = not s.fail
            return SimpleNamespace(returncode=int(s.fail), stdout="", stderr="gagal uji")
        if a[0] == "bootout":
            s.loaded = False
        return SimpleNamespace(returncode=0 if a[0] != "print" or s.loaded else 113, stdout="", stderr="")

    monkeypatch.setattr(au, "_launchctl", run)
    monkeypatch.setattr(au, "backup_fresh", lambda now: True)
    return s


def cmd(act, **kw):
    return SimpleNamespace(**dict(dict(auto=act, json=True, mode=None, every=None, day=None, time=None), **kw))


def test_agent_exists_only_while_on(lc, capsys):
    au.auto_cmd(cmd("status"))
    assert json.loads(capsys.readouterr().out)["state"] == "off" and not au.agent_file().exists()
    au.auto_cmd(cmd("on"))
    d = json.loads(capsys.readouterr().out)
    p = plistlib.loads(au.agent_file().read_bytes())
    assert d["state"] == "on" and d["enabled"] and d["missed"] == 0 and d["next"] > d["now"]
    assert p["Label"] == "com.macminiops.auto-update" and p["RunAtLoad"] and p["ProgramArguments"][-3:] == ["update", "auto", "tick"] and "sudo" not in str(p)
    au.auto_cmd(cmd("off"))
    assert json.loads(capsys.readouterr().out)["state"] == "off" and not au.agent_file().exists() and not lc.loaded


def test_turning_it_off_is_saved_before_the_agent_goes(lc, monkeypatch):
    """ "On" without an agent promises updates that never come. "Off" with an agent that is still there does nothing."""
    au.auto_cmd(cmd("on"))

    def cut_off():
        raise OSError("cut off")

    monkeypatch.setattr(au, "remove_agent", cut_off)
    with pytest.raises(OSError, match="cut off"):
        au.auto_cmd(cmd("off"))
    assert sched.clean_config(au._read(au.CONF))["enabled"] is False


def test_failed_agent_leaves_the_switch_off(lc, capsys, err_code):
    lc.fail = True
    with pytest.raises(SystemExit):
        au.auto_cmd(cmd("on"))
    assert err_code(capsys.readouterr().err)[0] == "err.updates.auto_start_failed"
    assert sched.clean_config(au._read(au.CONF))["enabled"] is False and not au.agent_file().exists()


def test_changing_the_schedule_does_not_trigger_a_missed_run(lc, capsys):
    au.auto_cmd(cmd("on"))
    h = datetime.now()
    au.auto_cmd(cmd("set", every="daily", time=f"{(h.hour - 1) % 24:02d}:00"))
    out = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert out[-1]["missed"] == 0 and out[-1]["every"] == "daily"


def test_missing_agent_is_reported(lc, capsys):
    au.auto_cmd(cmd("on"))
    lc.loaded = False
    capsys.readouterr()
    au.auto_cmd(cmd("status"))
    assert json.loads(capsys.readouterr().out)["state"] == "broken"


@pytest.mark.parametrize("t", ["4:00", "24:00", "04:60", "04:00\n", "٠٤:٠٠", "", "04:00;id"])
def test_invalid_time_is_refused(lc, t):
    with pytest.raises(SystemExit):
        au.auto_cmd(cmd("set", time=t))
    assert not au.CONF.exists()


def test_settings_cannot_change_while_running(lc, capsys, err_code):
    au._write(au.STATE, {"running": {"pid": os.getpid()}})
    with pytest.raises(SystemExit):
        au.auto_cmd(cmd("off"))
    assert err_code(capsys.readouterr().err)[0] == "err.updates.auto_running"


def test_uninstall_removes_the_agent_at_level_one():
    assert au.LABEL in uninstall.PANEL_AGENTS and "macminiops-auto-update.log" in uninstall.LOG_FILES[1]


def test_busy_reads_backup_lock_panel_jobs_and_brew(tmp_path, monkeypatch):
    import sqlite3

    monkeypatch.setattr(au, "ROOT", tmp_path)
    ps = SimpleNamespace(stdout="ruby /opt/homebrew/Library/Homebrew/brew.rb services list\n")
    monkeypatch.setattr(au, "sh", lambda cmd, **kw: ps)
    assert au.busy() == ""
    ps.stdout = "ruby /opt/homebrew/Library/Homebrew/brew.rb install wget\n"
    assert au.busy() == "brew"
    au.PANEL_DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(au.PANEL_DB)
    con.execute("create table jobs(status text)")
    con.execute("insert into jobs values ('ok')")
    con.commit()
    assert au.busy() == "brew"
    con.execute("insert into jobs values ('antre')")
    con.commit()
    con.close()
    assert au.busy() == "panel"
    (tmp_path / "backup/.lock").mkdir(parents=True)
    (tmp_path / "backup/.lock/pid").write_text(str(os.getpid()))
    assert au.busy() == "panel", "a pid that belongs to another program (stale lock) is not a running backup"
    script = tmp_path / "backup.sh"
    script.write_text("sleep 30; :\n")
    p = subprocess.Popen(["/bin/bash", str(script)])
    try:
        (tmp_path / "backup/.lock/pid").write_text(str(p.pid))
        assert au.busy() == "backup"
    finally:
        p.kill()
        p.wait()


def test_backup_window_follows_the_backup_schedule(monkeypatch):
    now = 2_000_000_000
    for last, every, ok in ((0, 1, False), (now - 3600, 1, True), (now - 40 * 3600, 1, False), (now - 40 * 3600, 2, True), (now + 7200, 1, False)):
        monkeypatch.setattr(update, "backup_state", lambda last=last: dict(ok=True, loc="", last=last))
        monkeypatch.setattr(au.backup, "bk_read_sched", lambda every=every: (True, every))
        assert au.backup_fresh(now) is ok
