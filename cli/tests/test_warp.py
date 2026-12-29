"""Tests for `macpanel warp`: parsing, safe modes, system proxy (saved, then put back exactly), guard, IP check. Fake system: no real WARP or network is touched."""

import inspect
import re
import socket
import subprocess
from pathlib import Path

import pytest
from labcli import proxysrc, securedns
from labcli import warp as W


class FakeSys:
    """Imitates warp-cli and networksetup. Keeps the state so that a test can prove that everything is 'back exactly as it was'."""

    def __init__(self, mode="WarpProxy on port 40000", state="Connected", registered=True, services=("Wi-Fi", "Ethernet")):
        self.mode, self.state, self.registered = mode, state, registered
        self.svc = {s: {"on": False, "server": "", "port": 0, "bypass": ["*.local", "169.254/16"]} for s in services}
        self.calls = []
        self.fail_set_on = None  # name of the service that cannot be set
        self.off = set()  # services that are disabled in Network Settings
        self.other = {"Dimatikan": {"on": False, "server": "", "port": 0, "bypass": []}}  # disabled from the start: never touched

    def __call__(self, argv, timeout=20):
        self.calls.append(argv)
        exe, a = argv[0], argv[1:]
        ok = lambda out="": subprocess.CompletedProcess(argv, 0, out, "")  # noqa: E731
        if exe.endswith("warp-cli"):
            if a[:1] == ["status"]:
                return ok(f"Status update: {self.state}\n")
            if a[:1] == ["settings"]:
                return ok(f"(consumer overrides)\tMode: {self.mode}\n")
            if a[:2] == ["registration", "show"]:
                return ok("Account type: Free\n") if self.registered else subprocess.CompletedProcess(argv, 1, "", "no")
            if a[:1] == ["mode"]:
                self.mode = {"proxy": "WarpProxy on port 40000", "doh": "DnsOverHttps", "dot": "DnsOverTls"}.get(a[1], "Warp")
                self.state = "Disconnected"
                return ok("Success\n")
            if a[:1] == ["connect"]:
                self.state = "Connected"
                return ok("Success\n")
            if a[:1] == ["disconnect"]:
                self.state = "Disconnected"
                return ok("Success\n")
        if exe.endswith("networksetup"):
            if a[0] == "-listallnetworkservices":
                return ok("An asterisk (*) denotes that a network service is disabled.\n" + "\n".join("*" * (s in self.off) + s for s in self.svc) + "\n*Dimatikan\n")
            s = (self.svc.get(a[1]) or self.other.get(a[1])) if len(a) > 1 else None
            assert not (a[1:] and a[1] in self.other and a[0].startswith("-set")), "a disabled service the panel never configured must not be changed"
            if a[0] == "-getsocksfirewallproxy":
                return ok(f"Enabled: {'Yes' if s['on'] else 'No'}\nServer: {s['server']}\nPort: {s['port']}\nAuthenticated Proxy Enabled: 0\n")
            if a[0] == "-setsocksfirewallproxy":
                if a[1] == self.fail_set_on:
                    return subprocess.CompletedProcess(argv, 1, "", "ditolak")
                s["server"], s["port"] = a[2], int(a[3])
                s["on"] = True  # real macOS: setting the address also turns the proxy ON (proven on a real Mac)
                return ok()
            if a[0] == "-setsocksfirewallproxystate":
                s["on"] = a[2] == "on"
                return ok()
            if a[0] == "-getproxybypassdomains":
                return ok("\n".join(s["bypass"]) + "\n" if s["bypass"] else "There aren't any bypass domains set on Wi-Fi.\n")
            if a[0] == "-setproxybypassdomains":
                s["bypass"] = [] if a[2:] == ["Empty"] else list(a[2:])
                return ok()
        raise AssertionError(f"perintah tak terduga: {argv}")


@pytest.fixture()
def env(tmp_path, monkeypatch):
    f = FakeSys()
    monkeypatch.setattr(W, "cli_path", lambda: "/fake/warp-cli")
    monkeypatch.setattr(W, "proxy_alive", lambda *a, **k: f.state == "Connected" and "Proxy" in f.mode)
    monkeypatch.setattr(W, "PLIST", tmp_path / "guard.plist")
    monkeypatch.setattr(W, "STATE", tmp_path / "state.json")
    guard = {"installed": 0, "removed": 0}
    monkeypatch.setattr(W, "install_guard", lambda: guard.update(installed=guard["installed"] + 1) or W.PLIST.write_text("x"))
    monkeypatch.setattr(W, "remove_guard", lambda: guard.update(removed=guard["removed"] + 1) or W.PLIST.unlink(missing_ok=True))
    monkeypatch.setattr(W.time, "sleep", lambda s: None)
    return f, tmp_path / "state.json", guard


# ----------------------------------------------------------------- parsing


@pytest.mark.parametrize(
    "raw,mode,safe",
    [
        ("WarpProxy on port 40000", "proxy", True),
        ("DnsOverHttps", "doh", True),
        ("DnsOverTls", "dot", True),
        ("Warp", "warp", False),
        ("WarpWithDnsOverHttps", "warp+dns", False),
        ("TunnelOnly", "tunnel_only", False),
        ("SesuatuBaru", "unknown", False),
    ],
)
def test_parse_mode_and_safety(raw, mode, safe):
    m, r = W.parse_mode(f"(x)\tMode: {raw}\n")
    assert (m, W.mode_is_safe(m)) == (mode, safe) and r == raw


def test_unknown_or_missing_mode_is_never_considered_safe():
    assert W.parse_mode("") == ("unknown", "") and not W.mode_is_safe("unknown")


def test_parse_state():
    assert W.parse_state("Status update: Connected\nNetwork: healthy\n")[0] == "connected"
    assert W.parse_state("Status update: Disconnected\nReason: Settings Changed\n") == ("disconnected", "Settings Changed")
    assert W.parse_state("Status update: Connecting\n")[0] == "connecting"
    assert W.parse_state("Unable to connect to the CloudflareWARP daemon")[0] == "unavailable"
    assert W.parse_state("")[0] == "unavailable"


def test_mask_ip_never_returns_a_full_address():
    assert W.mask_ip("203.0.113.31") == "203.0.*.*"
    assert W.mask_ip("2606:4700:4700::1111") == "2606:4700::*"
    for junk in ("", None, "abc", "1.2.3", "999"):
        assert "." not in W.mask_ip(junk) or W.mask_ip(junk).endswith("*.*")
    assert "113" not in W.mask_ip("203.0.113.31") and "31" not in W.mask_ip("203.0.113.31")


def test_bypass_covers_everything_that_must_not_go_through_warp():
    for must in ("*.lab", "100.64.0.0/10", "192.168.0.0/16", "localhost", "127.0.0.1", "*.local", "10.0.0.0/8"):
        assert must in W.bypass_list()
    assert W.merge_bypass(["korp.example", "*.lab"])[0] == "korp.example"
    assert len(set(W.merge_bypass(["*.lab"]))) == len(W.merge_bypass(["*.lab"]))


def test_parse_services_skips_header_and_disabled():
    assert W.parse_services("An asterisk (*) denotes ...\nWi-Fi\n*Thunderbolt\nEthernet\n") == ["Wi-Fi", "Ethernet"]


# ----------------------------------------------------------------- mode aman


@pytest.mark.parametrize("bad", ["warp", "warp+doh", "warp+dot", "tunnel_only", "", "PROXY", "proxy; rm -rf /", "../x"])
def test_unsafe_modes_are_refused_without_touching_warp(env, bad):
    f, _, _ = env
    with pytest.raises(W.WarpError, match="Tailscale"):
        W.warp_set_mode(bad, run=f)
    assert not [c for c in f.calls if c[1:2] == ["mode"]], "a dangerous mode must never reach warp-cli"


def test_set_mode_proxy_reconnects_when_it_was_connected(env):
    f, _, _ = env
    f.mode = "DnsOverHttps"
    W.warp_set_mode("proxy", run=f)
    assert "Proxy" in f.mode and f.state == "Connected"


def test_set_mode_away_from_proxy_turns_system_proxy_off_first(env):
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    assert W.sysproxy_info(f)["enabled"]
    W.warp_set_mode("doh", run=f)
    assert not W.sysproxy_info(f)["enabled"], "the system proxy must not point to a proxy that is gone"


def test_connect_refuses_unsafe_mode_and_unregistered(env):
    f, _, _ = env
    f.mode, f.state = "Warp", "Disconnected"
    with pytest.raises(W.WarpError, match="tidak aman"):
        W.warp_connect(run=f)
    assert not [c for c in f.calls if c[1:2] == ["connect"]]
    f.mode, f.registered = "WarpProxy on port 40000", False
    with pytest.raises(W.WarpError, match="terdaftar"):
        W.warp_connect(run=f)


# ----------------------------------------------------------------- proxy sistem


def test_sysproxy_on_requires_connected_proxy_mode_and_live_proxy(env, monkeypatch):
    f, st, _ = env
    f.state = "Disconnected"
    with pytest.raises(W.WarpError, match="tersambung"):
        W.sysproxy_on(run=f, state_path=st)
    f.state, f.mode = "Connected", "DnsOverHttps"
    with pytest.raises(W.WarpError, match="mode 'proxy'"):
        W.sysproxy_on(run=f, state_path=st)
    f.mode = "WarpProxy on port 40000"
    monkeypatch.setattr(W, "proxy_alive", lambda *a, **k: False)
    with pytest.raises(W.WarpError, match="belum menjawab"):
        W.sysproxy_on(run=f, state_path=st)
    assert all(not s["on"] for s in f.svc.values()), "no proxy may be on when a requirement is not met"


def test_sysproxy_on_sets_proxy_and_bypass_on_every_enabled_service(env):
    f, st, g = env
    done = W.sysproxy_on(run=f, state_path=st)
    assert sorted(done) == ["Ethernet", "Wi-Fi"] and g["installed"] == 1
    for s in f.svc.values():
        assert s["on"] and (s["server"], s["port"]) == ("127.0.0.1", 40000)
        assert {"*.lab", "100.64.0.0/10", "*.local", "169.254/16"} <= set(s["bypass"]), "old bypass entries must be kept and the required ones added"


def test_sysproxy_off_restores_exactly_what_was_there_before(env):
    f, st, g = env
    f.svc["Wi-Fi"].update(on=True, server="proxy.kantor", port=8080, bypass=["*.kantor", "10.1.0.0/16"])
    W.sysproxy_on(run=f, state_path=st)
    assert f.svc["Wi-Fi"]["server"] == "127.0.0.1"
    W.sysproxy_off(run=f, state_path=st)
    assert f.svc["Wi-Fi"] == {"on": True, "server": "proxy.kantor", "port": 8080, "bypass": ["*.kantor", "10.1.0.0/16"]}, "the user's proxy must return intact"
    assert f.svc["Ethernet"] == {"on": False, "server": "", "port": 0, "bypass": ["*.local", "169.254/16"]}, (
        "a service that was empty before must be empty and off again, not left with 127.0.0.1:40000"
    )
    assert g["removed"] >= 1 and W.load_state(st)["services"] == {}


def test_sysproxy_on_twice_does_not_overwrite_the_saved_originals(env):
    f, st, _ = env
    f.svc["Wi-Fi"].update(on=True, server="proxy.kantor", port=8080)
    W.sysproxy_on(run=f, state_path=st)
    W.sysproxy_on(run=f, state_path=st)
    assert W.load_state(st)["services"]["Wi-Fi"]["prev_server"] == "proxy.kantor", "turning on twice must not save the panel's own proxy as 'the original'"
    W.sysproxy_off(run=f, state_path=st)
    assert f.svc["Wi-Fi"]["server"] == "proxy.kantor"


def test_sysproxy_off_is_idempotent_and_safe_without_state(env):
    f, st, _ = env
    assert W.sysproxy_off(run=f, state_path=st) == []
    f.svc["Wi-Fi"].update(on=True, server="127.0.0.1", port=40000)  # the record is gone, but that proxy is the panel's own
    assert W.sysproxy_off(run=f, state_path=st) == ["Wi-Fi"] and not f.svc["Wi-Fi"]["on"]
    assert (f.svc["Wi-Fi"]["server"], f.svc["Wi-Fi"]["port"]) == ("", 0)
    f.svc["Ethernet"].update(on=True, server="proxy.lain", port=3128)  # not the panel's: leave it alone
    W.sysproxy_off(run=f, state_path=st)
    assert f.svc["Ethernet"]["on"] is True


def test_failure_midway_rolls_back_the_services_already_changed(env):
    f, st, _ = env
    f.svc["Wi-Fi"].update(on=True, server="proxy.kantor", port=8080, bypass=["*.kantor"])
    f.fail_set_on = "Ethernet"  # the SECOND service fails: Wi-Fi was already changed and must come back exactly
    with pytest.raises(W.WarpError, match="gagal mengatur"):
        W.sysproxy_on(run=f, state_path=st)
    assert f.svc["Wi-Fi"] == {"on": True, "server": "proxy.kantor", "port": 8080, "bypass": ["*.kantor"]}
    assert not f.svc["Ethernet"]["on"]


def test_second_on_after_a_foreign_change_keeps_the_very_first_originals(env):
    f, st, _ = env
    f.svc["Wi-Fi"].update(on=True, server="proxy.kantor", port=8080)
    W.sysproxy_on(run=f, state_path=st)
    f.svc["Wi-Fi"].update(server="proxy.lain", port=3128)  # someone else overwrites the panel's proxy
    W.sysproxy_on(run=f, state_path=st)
    assert W.load_state(st)["services"]["Wi-Fi"]["prev_server"] == "proxy.kantor", "what is saved must stay the state BEFORE the panel, not a temporary proxy"
    W.sysproxy_off(run=f, state_path=st)
    assert f.svc["Wi-Fi"]["server"] == "proxy.kantor"


def test_disconnect_turns_system_proxy_off_before_dropping_warp(env):
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    W.warp_disconnect(run=f)
    order = [c[1] if c[0].endswith("warp-cli") else "ns" for c in f.calls]
    assert f.state == "Disconnected" and not W.sysproxy_info(f)["enabled"]
    assert order.index("disconnect") > max(i for i, c in enumerate(f.calls) if c[0].endswith("networksetup") and c[1] == "-setsocksfirewallproxystate"), (
        "the system proxy must be turned off BEFORE WARP is disconnected"
    )


# ----------------------------------------------------------------- guard

T0 = 1_000_000.0


def _down(f, st, t, n=1):
    """WARP stops serving; run the guard n times, GUARD_INTERVAL apart, starting at t. Returns the last result."""
    f.state = "Disconnected"
    r = None
    for k in range(n):
        r = W.guard_once(run=f, state_path=st, now=t + k * W.GUARD_INTERVAL)
    return r


def _gstate(st):
    import json

    return json.loads(st.read_text()).get("guard", {})


def test_guard_waits_out_the_grace_period_then_disables_and_stays_alive(env, capsys):
    f, st, g = env
    W.sysproxy_on(run=f, state_path=st)
    assert W.guard_once(run=f, state_path=st, now=T0) == "ok"
    f.state = "Disconnected"
    assert W.guard_once(run=f, state_path=st, now=T0) == "waiting"
    assert W.guard_once(run=f, state_path=st, now=T0 + W.GUARD_GRACE - 1) == "waiting"
    assert any(s["on"] for s in f.svc.values()), "still within the grace period: the system proxy must stay on"
    assert W.guard_once(run=f, state_path=st, now=T0 + W.GUARD_GRACE) == "disabled"
    assert all(not s["on"] for s in f.svc.values())
    assert g["removed"] == 0, "the guard must stay alive to turn it back on"
    assert W.sysproxy_info(f)["auto_off"] == {"at": T0 + W.GUARD_GRACE}
    out = capsys.readouterr().out
    assert "dimatikan sementara" in out, "the event must be in the log (the guard used to remove itself before it could write)"


def test_guard_survives_a_blip_shorter_than_the_grace_period(env, capsys):
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    assert _down(f, st, T0, n=2) == "waiting"  # 0 s and 15 s
    f.state = "Connected"
    assert W.guard_once(run=f, state_path=st, now=T0 + 2 * W.GUARD_INTERVAL) == "ok"
    assert any(s["on"] for s in f.svc.values()) and W.sysproxy_info(f)["auto_off"] is None
    assert "fail_since" not in _gstate(st)
    assert "tidak ada tindakan" in capsys.readouterr().out, "a recovery within the grace period must be logged, so that the pattern of WARP drops shows"


def test_guard_blip_counter_restarts_after_each_recovery(env):
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    _down(f, st, T0, n=3)  # 0, 15, 30 s: not 45 yet
    f.state = "Connected"
    W.guard_once(run=f, state_path=st, now=T0 + 45)
    assert _down(f, st, T0 + 60) == "waiting", "a new failure must count from the start, not from the failure before the recovery"
    assert any(s["on"] for s in f.svc.values())


def test_guard_turns_the_proxy_back_on_after_warp_is_stable(env, capsys):
    f, st, g = env
    W.sysproxy_on(run=f, state_path=st)
    _down(f, st, T0, n=4)  # 0..45: turned off
    assert W.sysproxy_info(f)["auto_off"] is not None
    f.state = "Connected"
    t = T0 + 100
    assert W.guard_once(run=f, state_path=st, now=t) == "waiting"
    assert W.guard_once(run=f, state_path=st, now=t + W.GUARD_RESTORE_STABLE - 1) == "waiting"
    assert not any(s["on"] for s in f.svc.values()), "not stable yet: must not turn it on"
    assert W.guard_once(run=f, state_path=st, now=t + W.GUARD_RESTORE_STABLE) == "restored"
    assert all(s["on"] for s in f.svc.values())
    assert W.sysproxy_info(f)["auto_off"] is None and _gstate(st) == {}
    assert "dinyalakan lagi otomatis" in capsys.readouterr().out
    assert W.guard_once(run=f, state_path=st, now=t + 60) == "ok"


def test_guard_restore_timer_resets_if_warp_flaps(env):
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    _down(f, st, T0, n=4)
    f.state = "Connected"
    t = T0 + 100
    W.guard_once(run=f, state_path=st, now=t)
    f.state = "Disconnected"
    assert W.guard_once(run=f, state_path=st, now=t + 20) == "waiting"
    f.state = "Connected"
    assert W.guard_once(run=f, state_path=st, now=t + 40) == "waiting"
    assert W.guard_once(run=f, state_path=st, now=t + 40 + W.GUARD_RESTORE_STABLE - 1) == "waiting", "dropped halfway: the stable count must start again"
    assert not any(s["on"] for s in f.svc.values())


def test_failed_automatic_restore_keeps_the_plan_and_the_guard(env, capsys):
    f, st, g = env
    W.sysproxy_on(run=f, state_path=st)
    _down(f, st, T0, n=4)
    f.state = "Connected"
    f.fail_set_on = next(iter(f.svc))  # macOS refuses to set the proxy for this service
    t = T0 + 100
    W.guard_once(run=f, state_path=st, now=t)
    installed = g["installed"]
    assert W.guard_once(run=f, state_path=st, now=t + W.GUARD_RESTORE_STABLE) == "waiting"
    assert "gagal menyalakan lagi" in capsys.readouterr().out
    gs = _gstate(st)
    assert "auto_off" in gs and "ok_since" not in gs, "the plan to turn it back on must stay, and the stable count must start over"
    assert g["installed"] == installed and g["removed"] == 0 and W.PLIST.exists(), "a rollback must not remove or reload the guard"
    f.fail_set_on = None
    assert W.guard_once(run=f, state_path=st, now=t + 100) == "waiting"
    assert W.guard_once(run=f, state_path=st, now=t + 100 + W.GUARD_RESTORE_STABLE) == "restored"


def test_manual_off_cancels_the_automatic_restore(env):
    f, st, g = env
    W.sysproxy_on(run=f, state_path=st)
    _down(f, st, T0, n=4)
    W.sysproxy_off(run=f, state_path=st)  # you turn it off yourself
    assert W.sysproxy_info(f)["auto_off"] is None and g["removed"] == 1
    f.state = "Connected"
    assert W.guard_once(run=f, state_path=st, now=T0 + 500) == "idle"
    assert not any(s["on"] for s in f.svc.values()), "turned off on purpose: must not be turned back on silently"


def test_manual_on_clears_the_pending_restore(env):
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    _down(f, st, T0, n=4)
    f.state = "Connected"
    W.sysproxy_on(run=f, state_path=st)
    assert W.sysproxy_info(f)["auto_off"] is None and _gstate(st) == {}


def test_guard_gives_up_after_the_maximum_and_removes_itself(env, capsys):
    f, st, g = env
    W.sysproxy_on(run=f, state_path=st)
    _down(f, st, T0, n=4)
    assert W.guard_once(run=f, state_path=st, now=T0 + W.GUARD_GRACE + W.GUARD_AUTO_MAX - 1) == "waiting"
    assert W.guard_once(run=f, state_path=st, now=T0 + W.GUARD_GRACE + W.GUARD_AUTO_MAX + 1) == "gave-up"
    assert g["removed"] == 1 and W.sysproxy_info(f)["auto_off"] is None
    assert "menyerah" in capsys.readouterr().out


def test_guard_is_idle_and_removes_itself_when_nothing_to_guard(env):
    f, st, g = env
    assert W.guard_once(run=f, state_path=st) == "idle" and g["removed"] == 1


def test_guard_keeps_other_state_when_saving(env):
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    _down(f, st, T0)
    assert set(W.load_state(st)["services"]) == set(f.svc), "the record of the old settings must not be lost when the guard state is saved"


def test_guard_command_writes_nothing_to_the_log_when_everything_is_fine(env, capsys, monkeypatch):
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    monkeypatch.setattr(W, "_run", f)
    import types

    W.warp_cmd(types.SimpleNamespace(act="guard"))
    assert capsys.readouterr().out == "", "the guard log used to hold 'ok' every 15 s (10 thousand lines) and hid the real events"


# ----------------------------------------------------------------- IP check


def test_ip_check_hidden_only_when_ips_differ_and_warp_is_on(monkeypatch):
    monkeypatch.setattr(W, "RETRY_PAUSE_S", 0)

    def run(argv, timeout=16):
        proxied = "--socks5-hostname" in argv
        t = "ip=104.28.1.2\ncolo=SIN\nwarp=on\n" if proxied else "ip=203.0.113.31\ncolo=SIN\nwarp=off\n"
        return subprocess.CompletedProcess(argv, 0, t, "")

    r = W.ip_check(run)
    assert r["hidden"] is True and r["direct"]["ip"] == "203.0.*.*" and r["proxy"]["ip"] == "104.28.*.*"
    shown = str(r["direct"]) + str(r["proxy"])  # only the IP fields; the `at` timestamp can contain those digits by chance
    assert "232" not in shown and "156" not in shown and "1.2" not in shown, "the full address must not get out"

    same = lambda argv, timeout=16: subprocess.CompletedProcess(argv, 0, "ip=203.0.113.31\nwarp=off\n", "")  # noqa: E731
    assert W.ip_check(same)["hidden"] is False, "same IP = not hidden"

    fail = lambda argv, timeout=16: subprocess.CompletedProcess(argv, 28, "", "")  # noqa: E731
    r = W.ip_check(fail)
    assert r["hidden"] is False and r["unknown"] is True
    assert r["proxy"]["error"] == "waktu habis (curl 28)" and r["direct"]["error"] == "waktu habis (curl 28)"


def test_trace_pauses_before_retry():
    naps = []
    fail = lambda argv, timeout=16: subprocess.CompletedProcess(argv, 97, "", "")  # noqa: E731
    d, err = W._trace(40000, fail, sleep=naps.append)
    assert err == "proxy menolak sambungan (curl 97)" and naps == [W.RETRY_PAUSE_S] and W.RETRY_PAUSE_S >= 1
    ok = lambda argv, timeout=16: subprocess.CompletedProcess(argv, 0, "ip=1.2.3.4\n", "")  # noqa: E731
    naps.clear()
    W._trace(40000, ok, sleep=naps.append)
    assert naps == [], "no pause when the first attempt succeeds"


def test_ip_check_retries_once_per_route(monkeypatch):
    """Regression: one short hiccup in the WARP network made the IP check fail; one retry covers it."""
    monkeypatch.setattr(W, "RETRY_PAUSE_S", 0)
    monkeypatch.setattr(W, "cli_path", lambda: None)  # only the curl calls are counted
    import threading

    calls = {"proxy": 0, "direct": 0}
    lock = threading.Lock()

    def flaky(argv, timeout=16):
        k = "proxy" if "--socks5-hostname" in argv else "direct"
        with lock:
            calls[k] += 1
            n = calls[k]
        if k == "proxy" and n == 1:
            return subprocess.CompletedProcess(argv, 56, "", "")
        t = "ip=104.28.1.2\nwarp=on\n" if k == "proxy" else "ip=203.0.113.31\nwarp=off\n"
        return subprocess.CompletedProcess(argv, 0, t, "")

    r = W.ip_check(flaky)
    assert r["hidden"] is True and r["unknown"] is False and r["proxy"]["error"] == ""
    assert calls == {"proxy": 2, "direct": 1}, "retry only the route that failed, and only once"

    calls.update(proxy=0, direct=0)
    down = lambda argv, timeout=16: (
        (calls.__setitem__("proxy", calls["proxy"] + 1) or subprocess.CompletedProcess(argv, 97, "", ""))
        if "--socks5-hostname" in argv
        else subprocess.CompletedProcess(argv, 0, "ip=203.0.113.31\nwarp=off\n", "")
    )  # noqa: E731
    r = W.ip_check(down)
    assert calls["proxy"] == 2 and r["unknown"] is True and r["hidden"] is False
    assert r["proxy"]["error"] == "proxy menolak sambungan (curl 97)" and r["direct"]["ip"] == "203.0.*.*"


def test_ip_check_hidden_requires_both_different_ips_and_warp_on():
    def mk(direct_ip, proxy_ip, proxy_warp):
        def run(argv, timeout=16):
            proxied = "--socks5-hostname" in argv
            t = f"ip={proxy_ip}\nwarp={proxy_warp}\n" if proxied else f"ip={direct_ip}\nwarp=off\n"
            return subprocess.CompletedProcess(argv, 0, t, "")

        return run

    assert W.ip_check(mk("1.2.3.4", "5.6.7.8", "on"))["hidden"] is True
    assert W.ip_check(mk("1.2.3.4", "1.2.3.4", "on"))["hidden"] is False, "same IP = not hidden, even with the flag warp=on"
    assert W.ip_check(mk("1.2.3.4", "5.6.7.8", "off"))["hidden"] is False, "different IP but not through WARP = must not be reported as hidden"


def test_ip_check_goes_through_the_chosen_connection_not_always_warp():
    from labcli import proxysrc as P

    seen = []

    def run(argv, timeout=16):
        if "--socks5-hostname" in argv:
            seen.append(argv[argv.index("--socks5-hostname") + 1])
        return subprocess.CompletedProcess(argv, 0, "ip=203.0.113.9\nwarp=off\n" if "--socks5-hostname" in argv else "ip=198.51.100.7\nwarp=off\n", "")

    P.save({"active": "vps", "sources": {"vps": {"kind": "custom", "port": 40200}}})
    r = W.ip_check(run)
    assert seen == ["127.0.0.1:40200"] and r["source"] == "vps" and r["hidden"] is True, "not WARP: a different IP is enough"
    P.save({"active": None, "sources": {}})
    r = W.ip_check(run)
    assert len(seen) == 1 and r["source"] is None and r["direct"]["ip"] == "198.51.*.*" and r["proxy"]["ip"] == "" and r["hidden"] is False


def test_status_shape(env):
    f, _, _ = env
    s = W.status(f)
    assert s["state"] == "connected" and s["mode"] == "proxy" and s["mode_safe"] and s["registered"]
    assert s["docker_proxy_url"] == "socks5://host.docker.internal:40000" and s["proxy_url"] == "socks5://127.0.0.1:40000"
    assert s["safe_modes"] == ["proxy", "doh", "dot"]


# ----------------------------------------------------------------- install and remove


class FakeRunner:
    """Stands in for firewall.Runner: records the sudo steps and runs their side effects (e.g. the app appears or disappears)."""

    def __init__(self, dry=False, effects=None):
        self.dry, self.password, self.said, self.sudo_calls = dry, "x", [], []
        self.effects = effects or {}

    def say(self, *a):
        self.said.append(" ".join(map(str, a)))

    def sudo(self, desc, argv, tolerate=False, capture=False):
        self.sudo_calls.append(argv)
        self.effects.get(argv[0], lambda: None)()
        return subprocess.CompletedProcess(argv, 0, "", "")

    def cleanup(self):
        pass


SIGNED = """Package "Cloudflare_WARP_1.pkg":
   Status: signed by a developer certificate issued by Apple for distribution
   Notarization: trusted by the Apple notary service
   Certificate Chain:
    1. Developer ID Installer: {}
       Expires: 2027-02-01 22:12:15 +0000
"""


@pytest.fixture()
def inst(tmp_path, monkeypatch):
    """A fake world: WARP is not installed; the installer makes it exist."""
    world = {"pkg": None, "installed": False, "registered": False, "daemon": True, "reg_ok": True, "calls": [], "mode": "Warp", "pkg_ok": True, "sig_ok": True, "fetch_rc": 0}
    pkg = tmp_path / "Cloudflare_WARP_1.pkg"
    pkg.write_bytes(b"x" * 2_000_000)
    world["pkg"] = pkg
    monkeypatch.setattr(W, "is_installed", lambda: world["installed"])
    monkeypatch.setattr(W, "cli_path", lambda: "/fake/warp-cli" if world["installed"] else None)
    monkeypatch.setattr(W, "remove_guard", lambda: None)

    def run(argv, timeout=20):
        world["calls"].append(argv)
        exe, a = argv[0], argv[1:]
        ok = lambda out="", rc=0: subprocess.CompletedProcess(argv, rc, out, "")  # noqa: E731
        if exe == W.BREW_BIN and a[:1] == ["fetch"]:
            return ok("", world["fetch_rc"])
        if exe == W.BREW_BIN and a[:1] == ["--cache"]:
            return ok(str(pkg) if world["pkg_ok"] else "/tidak/ada.pkg")
        if exe == W.PKGUTIL:
            return ok(SIGNED.format("Cloudflare Inc. (68WVV388M8)") if world["sig_ok"] else "Status: no signature", 0 if world["sig_ok"] else 1)
        if exe.endswith("warp-cli"):
            if a[:1] == ["status"]:
                return ok("Status update: Disconnected\n") if world["daemon"] else ok("Unable to connect to the CloudflareWARP daemon", 1)
            if a[:2] == ["registration", "show"]:
                return ok("Account type: Free\n") if world["registered"] and world["daemon"] else ok("", 1)
            if a[:3] == ["--accept-tos", "registration", "new"]:
                if not world["reg_ok"]:
                    return subprocess.CompletedProcess(argv, 1, "", "network unreachable")
                world["registered"] = True
                return ok("Success")
            if a[:1] == ["settings"]:
                return ok(f"Mode: {world['mode']}\n")
            if a[:1] == ["mode"]:
                world["mode"] = "WarpProxy on port 40000"
                return ok("Success")
            if a[:1] in (["disconnect"], ["connect"]):
                return ok("Success")
            if a[:2] == ["registration", "delete"]:
                world["registered"] = False
                return ok("Success")
        raise AssertionError(f"perintah tak terduga: {argv}")

    def installer():
        world["installed"] = True

    return world, run, FakeRunner(effects={W.INSTALLER: installer}), monkeypatch


def test_install_refuses_when_already_installed_and_runs_nothing(inst):
    world, run, runner, _ = inst
    world["installed"] = world["registered"] = True
    with pytest.raises(W.WarpError, match="sudah terpasang"):
        W.warp_install(runner, run=run)
    assert runner.sudo_calls == [] and all(c[0].endswith("warp-cli") and c[1:] in (["status"], ["settings"], ["registration", "show"]) for c in world["calls"]), "only reads the state"


@pytest.mark.parametrize("broken,why", [("daemon", "daemon belum menjawab"), ("reg_ok", "pendaftaran gagal")])
def test_an_install_that_stopped_halfway_can_be_finished(inst, broken, why):
    """The message says "try again", but trying again used to be refused with "WARP is already installed; remove it first". The only other way was to open the
    WARP app on the screen of the Mac, which defaults to a full tunnel."""
    world, run, runner, _ = inst
    world[broken] = False
    with pytest.raises(W.WarpError, match=why):
        W.warp_install(runner, run=run, sleep=lambda s: None, tries=2)
    assert world["installed"] and not world["registered"]
    world[broken] = True
    world["calls"].clear()
    dry = FakeRunner(dry=True)
    assert W.warp_install(dry, run=run) == ["dry-run"] and dry.sudo_calls == [] and not world["registered"]
    assert W.warp_install(runner, run=run, sleep=lambda s: None) == ["daftar", "mode proxy"]
    assert world["registered"] and "Proxy" in world["mode"] and len(runner.sudo_calls) == 1 and not [c for c in world["calls"] if c[0] == W.BREW_BIN]


def test_installing_over_a_warp_whose_daemon_is_down_never_changes_its_mode(inst):
    """While its daemon is down, a WARP that has long been in use also reads as not registered."""
    world, run, runner, _ = inst
    world.update(installed=True, registered=True, daemon=False)
    with pytest.raises(W.WarpError, match="sudah terpasang"):
        W.warp_install(runner, run=run, sleep=lambda s: world.update(daemon=True))
    assert world["mode"] == "Warp" and runner.sudo_calls == [] and not [c for c in world["calls"] if c[1:2] in (["mode"], ["disconnect"], ["--accept-tos"])]


@pytest.mark.parametrize(
    "file,call,step",
    [
        ("doh.go", r'"doh_on", .*?(\d+)\*time\.Second', lambda: securedns.ensure_binary),
        ("warp.go", r'ss, "install", (\d+)\*time\.Second', lambda: W._put_package),
        ("egress.go", r'"install-tool", .*?(\d+)\*time\.Second', lambda: proxysrc.install_tool),
    ],
)
def test_the_panel_waits_longer_than_the_slowest_step(file, call, step):
    """If the panel gives up first, `lab` is killed in the middle of the installation and the reason for the failure never arrives."""
    go = (Path(__file__).parents[2] / "internal/warp" / file).read_text()
    slowest = max(int(x) for x in re.findall(r"timeout=(\d+)", inspect.getsource(step())))
    assert slowest >= 600, "the download step has moved to another function; point this test there"
    assert int(re.search(call, go)[1]) >= slowest + 60


def test_install_happy_path_order_and_never_connects(inst):
    world, run, runner, _ = inst
    steps = W.warp_install(runner, run=run, sleep=lambda s: None)
    kinds = [(c[0].rsplit("/", 1)[-1], c[1] if len(c) > 1 else "") for c in world["calls"]]
    order = [k for k in kinds if k[0] in ("brew", "pkgutil") or k[1] in ("--accept-tos", "mode", "disconnect")]
    assert order[0] == ("brew", "fetch") and ("pkgutil", "--check-signature") in order
    assert order.index(("pkgutil", "--check-signature")) < len(order) and runner.sudo_calls[0][0] == W.INSTALLER and runner.sudo_calls[0][1] == "-pkg"
    assert runner.sudo_calls[0][-2:] == ["-target", "/"] and len(runner.sudo_calls) == 1, "the installer must be the only sudo step"
    assert world["registered"] and "Proxy" in world["mode"] and steps[-1] == "mode proxy"
    assert not [c for c in world["calls"] if c[1:2] == ["connect"]], "the installation must not connect WARP (the default mode cuts off Tailscale)"
    mode_i = next(i for i, c in enumerate(world["calls"]) if c[1:2] == ["mode"])
    assert all(c[1:2] != ["connect"] for c in world["calls"][: mode_i + 1])


def test_install_signature_is_checked_before_any_sudo(inst):
    world, run, runner, _ = inst
    world["sig_ok"] = False
    with pytest.raises(W.WarpError, match="Cloudflare"):
        W.warp_install(runner, run=run, sleep=lambda s: None)
    assert runner.sudo_calls == [], "invalid signature: the installer must not run"


def test_a_package_signed_by_someone_else_is_refused(inst):
    """pkgutil prints the file name, which always contains "Cloudflare": only the Team ID in the certificate proves who the publisher is."""
    world, run, runner, _ = inst

    def other(argv, timeout=20):
        return subprocess.CompletedProcess(argv, 0, SIGNED.format("Cloudflare Tools (ABCDE12345)"), "") if argv[0] == W.PKGUTIL else run(argv, timeout)

    with pytest.raises(W.WarpError, match="tanda tangan"):
        W.warp_install(runner, run=other, sleep=lambda s: None)
    assert runner.sudo_calls == []


def test_install_rejects_missing_or_tiny_package_and_failed_download(inst):
    world, run, runner, _ = inst
    world["pkg_ok"] = False
    with pytest.raises(W.WarpError, match="paket"):
        W.warp_install(runner, run=run, sleep=lambda s: None)
    world["pkg_ok"], world["fetch_rc"] = True, 1
    with pytest.raises(W.WarpError, match="unduhan gagal"):
        W.warp_install(runner, run=run, sleep=lambda s: None)
    assert runner.sudo_calls == []


def test_install_reports_daemon_that_never_answers(inst):
    world, run, runner, _ = inst
    world["daemon"] = False
    with pytest.raises(W.WarpError, match="daemon belum menjawab"):
        W.warp_install(runner, run=run, sleep=lambda s: None, tries=3)
    assert not world["registered"]


def test_install_dry_run_touches_nothing(inst):
    world, run, _, _ = inst
    runner = FakeRunner(dry=True)
    assert W.warp_install(runner, run=run) == ["dry-run"] and world["calls"] == []
    assert runner.sudo_calls and runner.sudo_calls[0][0] == W.INSTALLER


def test_uninstall_is_refused_while_the_system_proxy_runs_through_warp(inst, err_code):
    world, run, runner, mp = inst
    world["installed"], world["registered"] = True, True
    mp.setattr(W, "sysproxy_info", lambda r=None: {"enabled": True, "services": [{"enabled": True, "port": 40000}]})
    mp.setattr(W, "sysproxy_off", lambda *a, **k: pytest.fail("the system proxy must not be turned off silently"))
    with pytest.raises(W.WarpError) as e:
        W.warp_uninstall(runner, run=run)
    assert err_code(str(e.value))[0] == "err.vps.source_carries_proxy" and runner.sudo_calls == [] and world["registered"]


@pytest.mark.parametrize("chosen", ["warp", "vps"])
def test_uninstall_order_and_what_stays_chosen(inst, tmp_path, chosen):
    from labcli import proxysrc as P

    P.save({"active": chosen, "sources": {"vps": {"kind": "custom", "port": 40200}}})
    world, run, _, mp = inst
    world["installed"], world["registered"] = True, True
    seq = []
    mp.setattr(W, "sysproxy_info", lambda r=None: {"enabled": chosen == "vps", "services": [{"enabled": chosen == "vps", "port": 40200}]})
    mp.setattr(W, "sysproxy_off", lambda r=None, *a, **k: seq.append("batalkan rencana penjaga"))
    mp.setattr(W, "UPDATER", str(tmp_path / "warp-updater"))
    (tmp_path / "warp-updater").write_text("x")
    mp.setattr(W, "APP", str(tmp_path / "app-yang-tidak-ada"))
    runner = FakeRunner(effects={W.UPDATER: lambda: seq.append("teardown")})

    def run2(argv, timeout=20):
        if argv[1:3] in (["disconnect"], ["registration", "delete"]):
            seq.append(" ".join(argv[1:3]))
        return run(argv, timeout)

    steps = W.warp_uninstall(runner, run=run2)
    assert seq == ["disconnect", "registration delete", "teardown"] + (["batalkan rencana penjaga"] if chosen == "warp" else [])
    assert P.active_id() == (None if chosen == "warp" else "vps"), "removing the chosen WARP: nothing is chosen anymore; other connections are untouched"
    assert runner.sudo_calls == [[W.UPDATER, "--uninstall-teardown"]] and steps[-1] == "copot"
    assert not world["registered"]


def test_uninstall_refuses_when_not_installed_or_updater_missing(inst, tmp_path):
    world, run, runner, mp = inst
    with pytest.raises(W.WarpError, match="tidak terpasang"):
        W.warp_uninstall(runner, run=run)
    world["installed"] = True
    mp.setattr(W, "sysproxy_info", lambda r=None: {"enabled": False})
    mp.setattr(W, "UPDATER", str(tmp_path / "tidak-ada"))
    with pytest.raises(W.WarpError, match="penghapus resmi tidak ditemukan"):
        W.warp_uninstall(runner, run=run)
    assert runner.sudo_calls == []


def test_uninstall_reports_app_left_behind(inst, tmp_path):
    world, run, _, mp = inst
    world["installed"] = True
    app = tmp_path / "Cloudflare WARP.app"
    app.mkdir()
    (tmp_path / "u").write_text("x")
    mp.setattr(W, "APP", str(app))
    mp.setattr(W, "UPDATER", str(tmp_path / "u"))
    mp.setattr(W, "sysproxy_info", lambda r=None: {"enabled": False})
    mp.setattr(W.time, "sleep", lambda s: None)
    with pytest.raises(W.WarpError, match="masih ada"):
        W.warp_uninstall(FakeRunner(), run=run)


def test_install_cmd_wrong_password_exits_3_and_runs_nothing(monkeypatch, capsys):
    import io

    import labcli.firewall as F

    class A:
        act, password_stdin, dry_run = "install", True, False

    monkeypatch.setattr(F, "read_password_stdin", lambda stream=None: "salah")
    monkeypatch.setattr(F, "check_sudo_password", lambda pw, runner=None: False)
    monkeypatch.setattr(W, "warp_install", lambda *a, **k: (_ for _ in ()).throw(AssertionError("tidak boleh memasang")))
    assert W._install_cmd(A()) == 3 and "salah" in capsys.readouterr().err
    _ = io


def test_install_rejects_an_existing_but_tiny_package(inst):
    world, run, runner, _ = inst
    world["pkg"].write_bytes(b"x" * 10)  # the file exists but is clearly not the WARP package
    with pytest.raises(W.WarpError, match="tidak masuk akal"):
        W.warp_install(runner, run=run, sleep=lambda s: None)
    assert runner.sudo_calls == []


# ----------------------------------------------------------------- the active proxy source is not WARP (Tor/custom)


@pytest.fixture()
def tor_active(env, monkeypatch):
    """The source 'tor' is registered (port 40010) and active; its listener is alive. WARP is disconnected on purpose: it must not be a requirement."""
    from labcli import proxysrc as P

    f, st, g = env
    reg = {"active": "tor", "sources": {"tor": {"kind": "tor", "port": 40010}}}
    P.save(reg)
    f.state = "Disconnected"
    live = {40010: True}
    monkeypatch.setattr(W, "proxy_alive", lambda host="127.0.0.1", port=40000, timeout=2.0: live.get(port, f.state == "Connected" and "Proxy" in f.mode))
    return f, st, g, live


def test_sysproxy_on_follows_active_source_port_and_does_not_need_warp(tor_active):
    f, st, g, _ = tor_active
    done = W.sysproxy_on(run=f, state_path=st)
    assert sorted(done) == ["Ethernet", "Wi-Fi"]
    for s in f.svc.values():
        assert s["on"] and (s["server"], s["port"]) == ("127.0.0.1", 40010), "must point to the port of the active source, not 40000"


def test_sysproxy_on_refuses_when_active_source_is_not_listening(tor_active):
    f, st, g, live = tor_active
    live[40010] = False
    with pytest.raises(W.WarpError, match="'tor' belum menjawab"):
        W.sysproxy_on(run=f, state_path=st)
    assert all(not s["on"] for s in f.svc.values()) and g["installed"] == 0


def test_switching_active_source_repoints_system_proxy_and_still_restores_the_original(env, monkeypatch):
    from labcli import proxysrc as P

    f, st, g = env
    f.svc["Wi-Fi"].update(on=True, server="proxy.kantor", port=8080, bypass=["*.kantor"])
    P.save({"active": "warp", "sources": {"tor": {"kind": "tor", "port": 40010}}})
    W.sysproxy_on(run=f, state_path=st)
    assert f.svc["Wi-Fi"]["port"] == 40000
    monkeypatch.setattr(W, "proxy_alive", lambda host="127.0.0.1", port=40000, timeout=2.0: True)
    P.save({"active": "tor", "sources": {"tor": {"kind": "tor", "port": 40010}}})
    W.sysproxy_on(run=f, state_path=st)  # called again by `macpanel egress use`
    assert f.svc["Wi-Fi"]["port"] == 40010 and f.svc["Ethernet"]["port"] == 40010
    W.sysproxy_off(run=f, state_path=st)
    assert f.svc["Wi-Fi"] == {"on": True, "server": "proxy.kantor", "port": 8080, "bypass": ["*.kantor"]}, "the user's proxy must return after a source switch"


def test_is_ours_recognises_every_registered_source_port_but_not_strangers(env):
    from labcli import proxysrc as P

    P.save({"active": "warp", "sources": {"tor": {"kind": "tor", "port": 40010}}})
    mk = lambda port: {"enabled": True, "server": "127.0.0.1", "port": port}  # noqa: E731
    assert W.is_ours(mk(40000)) and W.is_ours(mk(40010))
    assert not W.is_ours(mk(8080)) and not W.is_ours({"enabled": True, "server": "10.0.0.1", "port": 40010}) and not W.is_ours({"enabled": False, "server": "127.0.0.1", "port": 40010})


def test_guard_turns_system_proxy_off_when_the_ACTIVE_non_warp_source_dies(tor_active):
    f, st, g, live = tor_active
    W.sysproxy_on(run=f, state_path=st)
    assert W.guard_once(run=f, state_path=st) == "ok"
    live[40010] = False
    f.state = "Connected"  # a healthy WARP must not save an active source that is dead
    assert W.guard_once(run=f, state_path=st, now=T0) == "waiting"
    assert W.guard_once(run=f, state_path=st, now=T0 + W.GUARD_GRACE) == "disabled"
    assert all(not s["on"] for s in f.svc.values())


def test_egress_info_reports_the_active_sources_port_and_liveness(tor_active):
    f, st, g, live = tor_active
    assert W.egress_info(f) == {"proxy_port": 40010, "proxy_alive": True, "source": "tor"}
    live[40010] = False
    assert W.egress_info(f)["proxy_alive"] is False


def test_egress_info_for_warp_uses_warp_status(env):
    f, st, g = env
    r = W.egress_info(f)
    assert r["source"] == "warp" and r["proxy_port"] == 40000 and r["proxy_alive"] is True


def test_warp_actions_leave_a_system_proxy_on_another_connection_alone(tor_active):
    f, st, _, _ = tor_active
    f.state = "Connected"
    W.sysproxy_on(run=f, state_path=st)
    assert W.warp_disconnect(run=f, state_path=st) == [] and f.state == "Disconnected"
    W.warp_set_mode("doh", run=f)
    assert all(s["on"] and s["port"] == 40010 for s in f.svc.values())


def test_status_reports_the_system_proxy_even_without_warp(tor_active, monkeypatch):
    f, st, _, _ = tor_active
    W.sysproxy_on(run=f, state_path=st)
    monkeypatch.setattr(W, "cli_path", lambda: None)
    s = W.status(f)
    assert s["cli"] is False and s["sysproxy"]["enabled"] is True


def test_guard_log_names_the_chosen_connection(tor_active, capsys):
    f, st, _, live = tor_active
    W.sysproxy_on(run=f, state_path=st)
    live[40010] = False
    for dt in (0, W.GUARD_GRACE):
        W.guard_once(run=f, state_path=st, now=T0 + dt)
    live[40010] = True
    for dt in (100, 100 + W.GUARD_RESTORE_STABLE):
        W.guard_once(run=f, state_path=st, now=T0 + dt)
    out = capsys.readouterr().out
    assert out.count("koneksi Tor") == 3 and "WARP" not in out


# ----------------------------------------------------------------- no connection chosen


@pytest.fixture()
def none_chosen(env):
    from labcli import proxysrc as P

    f, st, g = env  # WARP is connected and healthy: it still must not be used silently
    P.save({"active": None, "sources": {}})
    return f, st, g


def test_nothing_chosen_never_falls_back_to_a_healthy_warp(none_chosen, err_code):
    f, st, g = none_chosen
    with pytest.raises(W.WarpError) as e:
        W.sysproxy_on(run=f, state_path=st)
    assert err_code(str(e.value))[0] == "err.vps.none_chosen" and not any(s["on"] for s in f.svc.values()) and g["installed"] == 0
    assert W.egress_info(f) == {"proxy_port": 0, "proxy_alive": False, "source": None}


def test_guard_with_nothing_chosen_drops_the_restore_plan(env):
    from labcli import proxysrc as P

    f, st, g = env
    W.sysproxy_on(run=f, state_path=st)
    _down(f, st, T0, n=4)
    P.save({"active": None, "sources": {}})
    f.state = "Connected"
    assert W.guard_once(run=f, state_path=st, now=T0 + 600) == "idle" and g["removed"] == 1
    assert W.load_state(st) == {"services": {}} and not any(s["on"] for s in f.svc.values())


def test_guard_turns_off_a_system_proxy_left_without_a_connection(none_chosen):
    f, st, _ = none_chosen
    f.svc["Wi-Fi"].update(on=True, server=W.PROXY_HOST, port=W.PROXY_PORT)
    assert W.guard_once(run=f, state_path=st, now=T0) == "waiting"
    assert W.guard_once(run=f, state_path=st, now=T0 + W.GUARD_GRACE) == "disabled" and not f.svc["Wi-Fi"]["on"]


# ----------------------------------------------------------------- off/on record (last_off)


def _last(st):
    import json

    return json.loads(st.read_text()).get("last_off")


def test_guard_records_how_long_the_proxy_was_off_and_says_to_restart_apps(env, capsys):
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    _down(f, st, T0, n=4)
    off = T0 + W.GUARD_GRACE
    assert _last(st) == {"off_at": off} and W.sysproxy_info(f)["last_off"] == {"off_at": off, "on_at": None}
    f.state = "Connected"
    t = T0 + 3600
    W.guard_once(run=f, state_path=st, now=t)
    assert W.guard_once(run=f, state_path=st, now=t + W.GUARD_RESTORE_STABLE) == "restored"
    assert _last(st) == {"off_at": off}, "must be closed only in the next round, when the proxy is proven to be on"
    capsys.readouterr()
    on = t + W.GUARD_RESTORE_STABLE + W.GUARD_INTERVAL
    assert W.guard_once(run=f, state_path=st, now=on) == "ok"
    assert W.sysproxy_info(f)["last_off"] == {"off_at": off, "on_at": on}
    out = capsys.readouterr().out
    assert "menyala lagi setelah mati 60 menit" in out and "dimulai ulang" in out and "di luar penjaga" not in out
    W.guard_once(run=f, state_path=st, now=on + 15)
    assert capsys.readouterr().out == "", "must be logged only once"
    assert W.sysproxy_info(f)["last_off"]["on_at"] == on


def test_proxy_turned_on_outside_the_guard_is_logged_and_clears_the_pending_restore(env, capsys):
    """Turned on in macOS Settings while the guard is still waiting: log it, and do not leave a stale auto_off behind."""
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    _down(f, st, T0, n=4)
    for s in f.svc.values():  # the user turns it on, without lab
        s.update(on=True, server=W.PROXY_HOST, port=W.PROXY_PORT)
    f.state = "Connected"
    capsys.readouterr()
    assert W.guard_once(run=f, state_path=st, now=T0 + 600) == "ok"
    assert "di luar penjaga" in capsys.readouterr().out
    assert W.sysproxy_info(f)["auto_off"] is None and W.sysproxy_info(f)["last_off"]["on_at"] == T0 + 600


def test_turning_the_proxy_off_on_purpose_forgets_the_outage_record(env):
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    _down(f, st, T0, n=4)
    assert _last(st) is not None
    W.sysproxy_off(run=f, state_path=st)
    assert _last(st) is None and W.sysproxy_info(f)["last_off"] is None


@pytest.mark.parametrize("bad", ["x", 5, {"off_at": "kemarin"}, {"off_at": True}, {"on_at": 3}])
def test_malformed_outage_record_is_reported_as_none(env, bad):
    import json

    f, st, _ = env
    st.write_text(json.dumps({"services": {}, "last_off": bad}))
    assert W.sysproxy_info(f)["last_off"] is None


def test_stale_pending_restore_from_an_older_state_file_is_dropped_once_the_proxy_is_on(env):
    """A state file from an older version: it has auto_off but no last_off, and the proxy is already on. Do not leave it behind."""
    import json

    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    d = json.loads(st.read_text())
    d["guard"] = {"auto_off": {"at": T0}}
    st.write_text(json.dumps(d))
    assert W.guard_once(run=f, state_path=st, now=T0 + 60) == "ok"
    assert _gstate(st) == {} and W.sysproxy_info(f)["auto_off"] is None


def test_disconnect_after_guard_auto_off_cancels_the_restore_plan_and_the_alert(env):
    """Regression 2026-12-15: the guard had already turned the system proxy off (WARP stopped serving), then you disconnected WARP on purpose. The step that
    cancels the guard's plan used to be skipped because the proxy was already off: the alert stayed behind and the system proxy came on by itself as soon
    as WARP was connected again."""
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    assert _down(f, st, T0, n=5) == "disabled" or W.sysproxy_info(f)["auto_off"]
    assert W.load_state(st).get("last_off"), "precondition: the guard records last_off"
    W.warp_disconnect(run=f, state_path=st)
    s = W.load_state(st)
    assert "guard" not in s and "last_off" not in s
    f.state = "Connected"
    assert W.guard_once(run=f, state_path=st, now=T0 + 10_000) == "idle", "must not turn the system proxy back on after a deliberate disconnect"
    assert all(not v["on"] for v in f.svc.values())


# ----------------------------------------------------------------- All apps through WARP: no proxy port


@pytest.fixture
def tunnel(env, monkeypatch):
    """The system proxy was on, and then All apps coverage made WARP a full tunnel: connected, but nothing listens on its proxy port."""
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    f.mode = "Warp"
    monkeypatch.setattr(W, "_full_is_ours", lambda: True)
    return env


@pytest.mark.parametrize("strict", [False, True])
def test_guard_does_not_take_the_full_tunnel_for_a_dead_connection(tunnel, capsys, strict):
    """2026-12-25: 45 seconds after moving to WARP it recorded an outage, and the alert stayed for hours although every app went through WARP."""
    f, st, g = tunnel
    W.set_strict(strict, st)
    assert W.guard_once(run=f, state_path=st, now=T0) == "idle"
    assert all(not s["on"] for s in f.svc.values()), "a proxy without a port cuts off the browser, in strict mode for good"
    assert W.load_state(st) == {"services": {}, "strict": strict} and g["removed"] == 1
    assert "proxy sistem tidak dipakai" in capsys.readouterr().out
    assert W.guard_once(run=f, state_path=st, now=T0 + 3600) == "idle" and capsys.readouterr().out == ""


def test_guard_clears_the_false_outage_an_older_version_left_behind(tunnel, capsys):
    f, st, g = tunnel
    W.sysproxy_off(run=f, state_path=st)
    st.write_text('{"services": {}, "strict": false, "guard": {"auto_off": {"at": %d}}, "last_off": {"off_at": %d}}' % (T0, T0))
    g["removed"] = 0
    assert W.guard_once(run=f, state_path=st, now=T0 + 3600) == "idle"
    assert W.load_state(st) == {"services": {}, "strict": False} and g["removed"] == 1 and capsys.readouterr().out == ""


def test_guard_tries_again_when_the_proxy_without_a_port_cannot_be_turned_off(tunnel, capsys):
    f, st, g = tunnel
    bad = _broken(f, "-setsocksfirewallproxy", "-setsocksfirewallproxystate")
    assert W.guard_once(run=bad, state_path=st, now=T0) == "waiting" and g["removed"] == 0
    assert "gagal mematikan proxy sistem" in capsys.readouterr().out
    assert W.guard_once(run=f, state_path=st, now=T0 + 15) == "idle" and all(not s["on"] for s in f.svc.values())


def test_a_full_tunnel_that_is_not_ours_is_still_guarded(tunnel, monkeypatch):
    """Turned on in the WARP app: All apps coverage does not manage it, so the usual rules stay."""
    f, st, _ = tunnel
    monkeypatch.setattr(W, "_full_is_ours", lambda: False)
    assert W.guard_once(run=f, state_path=st, now=T0) == "waiting"


# ----------------------------------------------------------------- strict mode


def test_strict_mode_holds_traffic_instead_of_opening_the_home_ip(tor_active, capsys):
    f, st, g, live = tor_active
    W.set_strict(True, st)
    W.sysproxy_on(run=f, state_path=st)
    before = {k: dict(v) for k, v in f.svc.items()}
    live[40010] = False
    assert [W.guard_once(f, st, now=t) for t in (1000, 1015, 1050, 99999)] == ["waiting", "waiting", "held", "held"]
    assert f.svc == before, "the system proxy and the bypass list must not be touched"
    assert set(W.bypass_list()) <= set(f.svc["Wi-Fi"]["bypass"])
    s = W.load_state(st)
    assert s["held"] == {"at": 1000} and "last_off" not in s and "auto_off" not in s["guard"] and g["removed"] == 0
    assert capsys.readouterr().out.count("mode ketat menahan") == 1, "must be logged once, not every 15 seconds"
    live[40010] = True
    assert W.guard_once(f, st, now=100000) == "ok" and "held" not in W.load_state(st) and "tidak ditahan lagi" in capsys.readouterr().out


def test_strict_mode_survives_reboot_and_guard_restart(tor_active):
    """The macOS proxy, the state file and the LaunchAgent survive; the connection is not ready yet at login."""
    f, st, _, live = tor_active
    W.set_strict(True, st)
    W.sysproxy_on(run=f, state_path=st)
    live[40010] = False
    assert W.guard_once(f, st, now=1) == "waiting" and W.guard_once(f, st, now=5000) == "held"
    assert W.guard_plist()["RunAtLoad"] is True and all(s["on"] for s in f.svc.values()) and W.is_strict(st)


def test_strict_off_while_held_returns_to_the_normal_guard(tor_active):
    f, st, _, live = tor_active
    W.set_strict(True, st)
    W.sysproxy_on(run=f, state_path=st)
    live[40010] = False
    W.guard_once(f, st, now=1000)
    assert W.guard_once(f, st, now=1050) == "held"
    W.set_strict(False, st)
    assert "held" not in W.load_state(st) and W.guard_once(f, st, now=1065) == "disabled" and not any(s["on"] for s in f.svc.values())


def test_turning_the_proxy_off_always_works_and_keeps_the_strict_setting(tor_active):
    f, st, g, live = tor_active
    W.set_strict(True, st)
    W.sysproxy_on(run=f, state_path=st)
    live[40010] = False
    W.guard_once(f, st, now=1000)
    W.guard_once(f, st, now=1050)
    W.sysproxy_off(f, st)
    assert not any(s["on"] for s in f.svc.values()) and g["removed"] == 1
    assert W.load_state(st) == {"services": {}, "strict": True} and W.guard_once(f, st, now=2000) == "idle"


def test_strict_without_a_chosen_connection_still_holds(tor_active):
    from labcli import proxysrc as P

    f, st, _, _ = tor_active
    W.set_strict(True, st)
    W.sysproxy_on(run=f, state_path=st)
    P.save({**P.load(), "active": None})
    W.guard_once(f, st, now=1000)
    assert W.guard_once(f, st, now=1050) == "held" and all(s["on"] for s in f.svc.values())


def test_strict_disconnecting_or_changing_warp_holds_too(env):
    f, st, _ = env
    W.set_strict(True)
    W.sysproxy_on(run=f, state_path=st)
    assert W.warp_disconnect(f, st) == [] and all(s["on"] for s in f.svc.values()) and f.state == "Disconnected"
    f.state = "Connected"
    W.warp_set_mode("doh", f)
    assert all(s["on"] for s in f.svc.values())


def test_strict_switching_to_a_live_connection_frees_the_traffic(tor_active):
    from labcli import proxysrc as P

    f, st, _, live = tor_active
    W.set_strict(True, st)
    W.sysproxy_on(run=f, state_path=st)
    live[40010] = False
    W.guard_once(f, st, now=1000)
    W.guard_once(f, st, now=1050)
    reg = P.load()
    reg["sources"]["kantor"] = {"kind": "custom", "port": 40200}
    P.save({**reg, "active": "kantor"})
    live[40200] = True
    W.sysproxy_on(run=f, state_path=st)
    assert {s["port"] for s in f.svc.values()} == {40200} and "held" not in W.load_state(st) and W.guard_once(f, st, now=1065) == "ok"


def test_failed_switch_keeps_the_old_connection_and_never_goes_direct(tor_active, monkeypatch):
    from labcli import proxysrc as P

    f, st, _, live = tor_active
    W.sysproxy_on(run=f)
    P.save({**P.load(), "sources": {**P.load()["sources"], "kantor": {"kind": "custom", "port": 40200}}})
    live[40200] = True
    monkeypatch.setattr(W, "_run", f)
    monkeypatch.setattr(P, "alive", lambda port, timeout=2.0: True)
    f.fail_set_on = "Ethernet"
    with pytest.raises(W.WarpError):
        P.switch_to("kantor")
    f.fail_set_on = None
    assert P.active_id() == "tor" and all(s["on"] and s["port"] == 40010 for s in f.svc.values())
    assert P.switch_to("kantor") is True and {s["port"] for s in f.svc.values()} == {40200}


@pytest.fixture
def office(tor_active, monkeypatch):
    """The custom proxy `kantor`: its local forwarder (gost) always listens; its target server is a real loopback socket that can be shut down."""
    from labcli import proxysrc as P

    f, st, _, live = tor_active
    live[40200] = True
    srv = socket.create_server(("127.0.0.1", 0))
    P.save({**P.load(), "sources": {**P.load()["sources"], "kantor": {"kind": "custom", "port": 40200, "scheme": "http", "host": "127.0.0.1", "up_port": srv.getsockname()[1], "user": ""}}})
    monkeypatch.setattr(W, "_run", f)
    monkeypatch.setattr(P, "alive", lambda port, timeout=2.0: True)
    yield f, st, P, srv
    srv.close()


@pytest.mark.parametrize("strict,want", [(False, "disabled"), (True, "held")])
def test_guard_notices_a_custom_proxy_whose_server_is_gone(office, strict, want):
    """Only the forwarder on this Mac used to be checked, so all apps lost the internet indefinitely while the panel kept saying it was on."""
    f, st, P, srv = office
    P.save({**P.load(), "active": "kantor"})
    W.set_strict(strict, st)
    W.sysproxy_on(run=f, state_path=st)
    assert W.guard_once(f, st, now=1000) == "ok"
    srv.close()
    assert W.guard_once(f, st, now=1015) == "waiting"
    assert W.guard_once(f, st, now=1015 + W.GUARD_GRACE) == want


def test_a_name_our_dns_cannot_find_is_no_proof_that_the_proxy_is_gone(office, monkeypatch):
    """gost looks that name up with its own DNS."""
    f, st, P, _ = office
    reg = P.load()
    reg["sources"]["kantor"]["host"] = "tidak-ada.invalid"
    P.save({**reg, "active": "kantor"})
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: (_ for _ in ()).throw(socket.gaierror(8, "tidak dikenal")))
    W.sysproxy_on(run=f, state_path=st)
    assert W.guard_once(f, st, now=1000) == "ok"


def test_moving_to_a_dead_custom_proxy_is_refused(office, err_code):
    """The guide: "If that fails, it stays on the old one"."""
    f, st, P, srv = office
    W.sysproxy_on(run=f)
    srv.close()
    with pytest.raises(W.WarpError) as e:
        P.switch_to("kantor")
    assert err_code(str(e.value))[0] == "err.px.switch_dead"
    assert P.active_id() == "tor" and all(s["on"] and s["port"] == 40010 for s in f.svc.values())


def test_turning_on_through_a_dead_custom_proxy_is_refused(office):
    f, st, P, srv = office
    P.save({**P.load(), "active": "kantor"})
    srv.close()
    with pytest.raises(W.WarpError, match="belum menjawab"):
        W.sysproxy_on(run=f, state_path=st)
    assert not any(s["on"] for s in f.svc.values())


def test_turning_on_without_a_working_guard_is_undone(office, monkeypatch):
    """Without the guard, a connection that dies later cuts the internet indefinitely. The error used to be shown, but the system proxy stayed on."""
    f, st, P, _ = office
    guard = W.install_guard

    def broken():
        raise W.WarpError("penjaga proxy gagal dipasang: Bootstrap failed: 5")

    monkeypatch.setattr(W, "install_guard", broken)
    with pytest.raises(W.WarpError, match="penjaga proxy"):
        W.sysproxy_on(run=f, state_path=st)
    assert not any(s["on"] for s in f.svc.values()) and W.load_state(st)["services"] == {}
    monkeypatch.setattr(W, "install_guard", guard)
    W.sysproxy_on(run=f, state_path=st)  # through tor
    P.save({**P.load(), "active": "kantor"})
    monkeypatch.setattr(W, "install_guard", broken)
    with pytest.raises(W.WarpError, match="penjaga proxy"):
        W.sysproxy_on(run=f, state_path=st)
    assert all(s["on"] and s["port"] == 40010 for s in f.svc.values()), "a failed switch must not let apps go out without a proxy"


def test_check_ip_result_is_shared_with_the_connection_row(tor_active, monkeypatch):
    from labcli import proxystat

    monkeypatch.setattr(W, "_trace", lambda port, run=None: ({"ip": "203.0.113.5"}, ""))
    assert W.ip_check()["hidden"] is False
    c = proxystat.read("check", "tor")
    assert c["different"] is False and c["via"] == "203.0.*.*"


# ----------------------------------------------------------------- the guard must not kill itself


class Killed(BaseException):
    """launchd sends SIGTERM to the guard process as soon as its label is booted out from inside."""


@pytest.fixture()
def inside_guard(env, monkeypatch):
    """The guard runs as a launchd job: a bootout of its own label stops this process at once."""
    import importlib.util

    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    spec = importlib.util.find_spec("labcli.warp")
    fresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh)
    for name in ("install_guard", "remove_guard"):  # the real functions, but they read the faked PLIST and _launchctl of W
        fn = getattr(fresh, name)
        monkeypatch.setattr(W, name, type(fn)(fn.__code__, vars(W), name))
    monkeypatch.setattr(W, "LOG", st.parent / "guard.log")

    def launchctl(*a):
        if a[0] == "bootout":
            raise Killed
        return subprocess.CompletedProcess(list(a), 0, "", "")

    monkeypatch.setattr(W, "_launchctl", launchctl)
    return f, st


def test_automatic_restore_does_not_reload_the_guard_from_inside(inside_guard, capsys):
    f, st = inside_guard
    _down(f, st, T0, n=4)
    f.state = "Connected"
    t = T0 + 100
    W.guard_once(run=f, state_path=st, now=t)
    assert W.guard_once(run=f, state_path=st, now=t + W.GUARD_RESTORE_STABLE) == "restored"
    assert "dinyalakan lagi otomatis" in capsys.readouterr().out


def test_failed_restore_does_not_reload_the_guard_from_inside(inside_guard):
    f, st = inside_guard
    _down(f, st, T0, n=4)
    f.state = "Connected"
    f.fail_set_on = next(iter(f.svc))
    t = T0 + 100
    W.guard_once(run=f, state_path=st, now=t)
    assert W.guard_once(run=f, state_path=st, now=t + W.GUARD_RESTORE_STABLE) == "waiting"
    assert "auto_off" in _gstate(st)


def test_giving_up_is_logged_and_the_agent_file_is_gone_before_the_guard_dies(inside_guard, capsys):
    f, st = inside_guard
    _down(f, st, T0, n=4)
    with pytest.raises(Killed):
        W.guard_once(run=f, state_path=st, now=T0 + W.GUARD_GRACE + W.GUARD_AUTO_MAX + 1)
    assert "menyerah" in capsys.readouterr().out
    assert not W.PLIST.exists(), "a leftover plist loads the guard again at every login"


# ----------------------------------------------------------------- changes while the guard checks the connection


def _during_check(f, act):
    """Run `act` once, exactly while the guard is checking its connection. On a real Mac that check can take more than ten seconds."""
    todo = [act]

    def run(argv, timeout=20):
        if argv[1:] == ["status"] and todo:
            todo.pop()()
        return f(argv, timeout)

    return run


def test_strict_mode_turned_on_during_a_guard_check_is_kept_and_obeyed(env):
    """Regression 2026-12-24: the guard saved the copy of the state that it had read before checking, so strict mode that had just been turned on was lost and
    apps went out without a proxy."""
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    _down(f, st, T0)
    r = W.guard_once(run=_during_check(f, lambda: W.set_strict(True, st)), state_path=st, now=T0 + W.GUARD_GRACE)
    assert W.is_strict(st), "the user's choice must not be overwritten by an old copy"
    assert r == "held" and all(s["on"] for s in f.svc.values())


def test_strict_mode_turned_off_during_a_guard_check_is_not_turned_on_again(env):
    f, st, _ = env
    W.set_strict(True, st)
    W.sysproxy_on(run=f, state_path=st)
    f.state = "Disconnected"
    W.guard_once(run=_during_check(f, lambda: W.set_strict(False, st)), state_path=st, now=T0)
    assert not W.is_strict(st)


@pytest.mark.parametrize("already_off", [False, True])
def test_turning_the_proxy_off_during_a_guard_check_cancels_every_plan(env, already_off):
    """Both while it is on and after the guard has turned it off and waits to turn it back on."""
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    _down(f, st, T0, n=4 if already_off else 1)
    f.state = "Connected" if already_off else "Disconnected"
    t = T0 + 500
    if already_off:
        assert W.guard_once(run=f, state_path=st, now=t - W.GUARD_RESTORE_STABLE) == "waiting"
    assert W.guard_once(run=_during_check(f, lambda: W.sysproxy_off(run=f, state_path=st)), state_path=st, now=t) == "idle"
    assert W.load_state(st) == {"services": {}}, "no plan to turn it back on and no alert may come back to life"
    assert not any(s["on"] for s in f.svc.values())


def test_switching_connection_during_a_guard_check_is_not_judged_by_the_old_one(tor_active):
    from labcli import proxysrc as P

    f, st, _, live = tor_active
    P.save({"active": "tor", "sources": {**P.load()["sources"], "kantor": {"kind": "custom", "port": 40200}}})
    W.sysproxy_on(run=f, state_path=st)
    live[40010], live[40200] = False, True
    W.guard_once(run=f, state_path=st, now=T0)

    def probe(host="127.0.0.1", port=40000, timeout=2.0):
        if port == 40010 and P.active_id() == "tor":
            P.save({**P.load(), "active": "kantor"})
            W.sysproxy_on(run=f, state_path=st)
        return live.get(port, False)

    old, W.proxy_alive = W.proxy_alive, probe
    try:
        W.guard_once(run=f, state_path=st, now=T0 + W.GUARD_GRACE)
    finally:
        W.proxy_alive = old
    assert all(s["on"] and s["port"] == 40200 for s in f.svc.values())
    assert _gstate(st) == {} and _last(st) is None


def test_held_note_goes_away_when_the_proxy_was_turned_off_in_macos_settings(tor_active):
    """The panel reads the alert "Strict mode is holding traffic" from this file; without the system proxy nothing is being held anymore."""
    f, st, _, live = tor_active
    W.set_strict(True, st)
    W.sysproxy_on(run=f, state_path=st)
    live[40010] = False
    W.guard_once(f, st, now=1000)
    assert W.guard_once(f, st, now=1050) == "held"
    for s in f.svc.values():  # in System Settings, without lab
        s["on"] = False
    assert W.guard_once(f, st, now=1065) == "idle"
    assert "held" not in W.load_state(st) and W.is_strict(st)


# ----------------------------------------------------------------- a failed networksetup is not "none" and not "OK"


def _broken(f, *verbs, svc=None):
    def run(argv, timeout=20):
        if len(argv) > 1 and argv[1] in verbs and svc in (None, *argv[2:3]):
            return subprocess.CompletedProcess(argv, 124, "", "timeout")
        return f(argv, timeout)

    return run


def test_turning_on_without_any_network_service_is_an_error(env, err_code):
    f, st, g = env
    for run in (_broken(f, "-listallnetworkservices"), FakeSys(services=())):
        with pytest.raises(W.WarpError) as e:
            W.sysproxy_on(run=run, state_path=st)
        assert err_code(str(e.value))[0], e.value
    assert g["installed"] == 0


def test_turning_off_reports_the_proxy_that_is_still_on(env, err_code):
    f, st, g = env
    W.sysproxy_on(run=f, state_path=st)
    for run in (_broken(f, "-listallnetworkservices"), _broken(f, "-setsocksfirewallproxy", "-setsocksfirewallproxystate")):
        with pytest.raises(W.WarpError) as e:
            W.sysproxy_off(run=run, state_path=st)
        assert err_code(str(e.value))[0], e.value
        assert all(s["on"] for s in f.svc.values()) and g["removed"] == 0
        assert set(W.load_state(st)["services"]) == set(f.svc), "the record of the old settings is still needed for the next attempt"
    assert sorted(W.sysproxy_off(run=f, state_path=st)) == ["Ethernet", "Wi-Fi"] and not any(s["on"] for s in f.svc.values())


def test_disconnect_is_refused_while_the_proxy_cannot_be_turned_off(env):
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    with pytest.raises(W.WarpError):
        W.warp_disconnect(run=_broken(f, "-setsocksfirewallproxy", "-setsocksfirewallproxystate"), state_path=st)
    assert f.state == "Connected", "a system proxy that points to a dead WARP cuts off the internet"


@pytest.mark.parametrize("svc", [None, "Ethernet"])  # all services, or just one
def test_guard_that_cannot_turn_the_proxy_off_tries_again_and_makes_no_false_record(env, capsys, svc):
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    _down(f, st, T0)
    bad = _broken(f, "-setsocksfirewallproxy", "-setsocksfirewallproxystate", svc=svc)
    assert W.guard_once(run=bad, state_path=st, now=T0 + W.GUARD_GRACE) == "waiting"
    assert _last(st) is None and "auto_off" not in _gstate(st)
    assert W.guard_once(run=f, state_path=st, now=T0 + W.GUARD_GRACE + W.GUARD_INTERVAL) == "disabled"
    assert not any(s["on"] for s in f.svc.values()) and capsys.readouterr().out.count("dimatikan sementara") == 1


def test_our_own_proxy_is_never_recorded_as_the_original_setting(env):
    """The state file is lost, or the network service is renamed, while the proxy is on: turning it off must really turn it off."""
    f, st, _ = env
    W.sysproxy_on(run=f, state_path=st)
    f.svc["Wi-Fi kantor"] = f.svc.pop("Wi-Fi")
    W.sysproxy_on(run=f, state_path=st)
    W.sysproxy_off(run=f, state_path=st)
    assert not any(s["on"] for s in f.svc.values())
    assert f.svc["Wi-Fi kantor"]["bypass"] == ["*.local", "169.254/16"], "the exceptions made by the panel must be cleaned up as well"


def test_a_service_disabled_after_turning_on_is_restored_too(env):
    """A disabled network service keeps its proxy; once it is enabled again, its apps would go to a port that is already dead."""
    f, st, g = env
    W.sysproxy_on(run=f, state_path=st)
    f.off = {"Ethernet"}
    W.sysproxy_off(run=f, state_path=st)
    assert not f.svc["Ethernet"]["on"] and W.load_state(st)["services"] == {} and g["removed"] == 1


def test_a_service_that_no_longer_exists_does_not_keep_the_guard_forever(env):
    f, st, g = env
    W.sysproxy_on(run=f, state_path=st)
    del f.svc["Ethernet"]
    W.sysproxy_off(run=f, state_path=st)
    assert W.load_state(st)["services"] == {} and g["removed"] == 1
