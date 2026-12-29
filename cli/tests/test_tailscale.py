"""Tailscale: install plan, uninstall level 4, and the safeguard for SSH sessions over the tailnet. All of it on a fake env; sudo is never run."""

import types

import pytest
from labcli import netcheck
from labcli import tailscale as T
from labcli import uninstall as U
from test_uninstall import Rec, make_env


def tsenv(tmp_path, formula=True, daemon=True):
    return T.TsEnv(formula, daemon, home=tmp_path, brew=tmp_path / "brew")


def test_install_plan_complete_when_missing(tmp_path):
    p = T.plan_install(tsenv(tmp_path, False, False))
    assert [s["op"] for s in p] == ["exec", "sudo"]
    assert p[0]["argv"][-2:] == ["install", "tailscale"] and p[1]["argv"][-2:] == ["start", "tailscale"]
    assert all(s["argv"][0].startswith("/") for s in p)  # absolute paths, no shell


def test_install_plan_partial_and_empty(tmp_path):
    assert [s["op"] for s in T.plan_install(tsenv(tmp_path, True, False))] == ["sudo"]
    assert T.plan_install(tsenv(tmp_path, True, True)) == []


def test_install_never_runs_tailscale_up(tmp_path):
    for p in (T.plan_install(tsenv(tmp_path, False, False)), T.plan_install(tsenv(tmp_path, True, False))):
        assert not any("up" in s["argv"] or "login" in s["argv"] for s in p)


def test_level4_only_tailscale(tmp_path):
    env = make_env(tmp_path)
    env.formulas.add("tailscale")
    plan = U.build_plan(env, 4)
    assert [s["op"] for s in plan] == ["sudo", "exec"] and {s["level"] for s in plan} == {4}
    blob = " ".join(" ".join(s["argv"]) for s in plan)
    assert "tailscale" in blob and "nginx" not in blob and "colima" not in blob
    assert not any(s["op"] == "rm" for s in plan)  # /etc/resolver, node data, ~/MacPanel are not touched


def test_level4_empty_when_not_installed(tmp_path):
    assert U.build_plan(make_env(tmp_path), 4) == []


def test_levels_1_to_3_never_include_tailscale(tmp_path):
    env = make_env(tmp_path)
    env.formulas.add("tailscale")
    for lv in (1, 2, 3):
        plan = U.build_plan(env, lv, backup_dir=str(tmp_path / "bk") if lv == 3 else None)
        assert not any("tailscale" in " ".join(s.get("argv", [])) for s in plan), lv


def test_level4_execute_with_recorder(tmp_path):
    env = make_env(tmp_path)
    env.formulas.add("tailscale")
    r = Rec()
    assert U.execute(env, U.build_plan(env, 4), runner=r) == 0
    assert [c[0] for c in r.calls] == [True, False]
    assert r.calls[1][1][-1] == "tailscale"


def test_remote_over_tailnet():
    assert U.remote_over_tailnet({"SSH_CONNECTION": "100.64.0.10 5000 100.64.0.11 22"})
    assert U.remote_over_tailnet({"SSH_CONNECTION": "fd7a:115c:a1e0::1 5000 fd7a:115c:a1e0::2 22"})
    assert U.remote_over_tailnet({"SSH_CONNECTION": "garbage 1 2 3"})  # unreadable = risky
    assert not U.remote_over_tailnet({"SSH_CONNECTION": "192.168.1.5 5000 192.168.1.2 22"})
    assert not U.remote_over_tailnet({})


def args(**kw):
    d = dict(level=4, backup_dir="", apply=True, yes=False, with_docker_tools=False, confirm_host="", allow_remote_cut=False)
    d.update(kw)
    return types.SimpleNamespace(**d)


def test_cmd_level4_refuses_over_tailnet_ssh(tmp_path, monkeypatch, capsys):
    env = make_env(tmp_path)
    env.formulas.add("tailscale")
    monkeypatch.setattr(U, "detect", lambda: env)
    monkeypatch.setattr(U, "execute", lambda *a, **k: (_ for _ in ()).throw(AssertionError("tidak boleh dieksekusi")))
    monkeypatch.setenv("SSH_CONNECTION", "100.64.0.10 1 100.64.0.11 22")
    assert U.uninstall_cmd(args()) == 1
    assert "memutus sesi" in capsys.readouterr().err


def test_cmd_level4_needs_hostname_and_plan_only_changes_nothing(tmp_path, monkeypatch, capsys):
    env = make_env(tmp_path)
    env.formulas.add("tailscale")
    monkeypatch.setattr(U, "detect", lambda: env)
    monkeypatch.setattr(U, "execute", lambda *a, **k: (_ for _ in ()).throw(AssertionError("tidak boleh dieksekusi")))
    monkeypatch.delenv("SSH_CONNECTION", raising=False)
    monkeypatch.setattr(U.os, "geteuid", lambda: 501)
    assert U.uninstall_cmd(args(apply=False)) == 0
    monkeypatch.setattr("sys.stdin", types.SimpleNamespace(isatty=lambda: False))
    assert U.uninstall_cmd(args(confirm_host="salah")) == 1  # wrong machine name
    assert "dibatalkan" in capsys.readouterr().err


def test_cmd_level4_not_installed(tmp_path, monkeypatch, capsys):
    env = make_env(tmp_path)
    monkeypatch.setattr(U, "detect", lambda: env)
    monkeypatch.setattr(U.os, "geteuid", lambda: 501)
    monkeypatch.delenv("SSH_CONNECTION", raising=False)
    assert U.uninstall_cmd(args(apply=False)) == 1
    assert "tidak terpasang" in capsys.readouterr().err


# ---- start / stop / restart / down ----
def _args(act, apply=False, cut=False):
    return types.SimpleNamespace(tact=act, apply=apply, allow_remote_cut=cut)


def test_service_plans_use_absolute_argv_and_never_up(tmp_path):
    env = tsenv(tmp_path)
    for act, op, tail in (
        ("start", "sudo", ["services", "start", "tailscale"]),
        ("stop", "sudo", ["services", "stop", "tailscale"]),
        ("restart", "sudo", ["services", "restart", "tailscale"]),
        ("down", "exec", ["down"]),
    ):
        p = T.plan_service(env, act)
        assert len(p) == 1 and p[0]["op"] == op and p[0]["argv"][-len(tail) :] == tail and p[0]["argv"][0].startswith("/"), act
        assert "up" not in p[0]["argv"] and "login" not in p[0]["argv"]
    assert T.plan_service(tsenv(tmp_path, formula=False), "stop") == []


def test_service_without_apply_runs_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(T, "execute", lambda *a, **k: (_ for _ in ()).throw(AssertionError("dijalankan tanpa --apply")))
    for act in ("start", "stop", "restart", "down"):
        assert T._service_cmd(_args(act), tsenv(tmp_path)) == 0
    assert "HANYA RENCANA" in capsys.readouterr().out


def test_service_not_installed_fails_cleanly(tmp_path, capsys):
    assert T._service_cmd(_args("stop", apply=True), tsenv(tmp_path, formula=False)) == 1
    assert "tidak terpasang" in capsys.readouterr().err


def test_the_tailscale_app_is_not_doubled_with_the_homebrew_package(tmp_path, monkeypatch, capsys):
    """Tailscale.app is already running. Installing the Homebrew package next to it gives this Mac two Tailscales; `lab` itself used to suggest that."""
    app = tmp_path / "Tailscale"
    app.write_text("")
    app.chmod(0o755)
    monkeypatch.setattr(netcheck, "TS_FALLBACK", str(app))
    monkeypatch.setattr(T, "BREW", str(tmp_path / "brew"))
    monkeypatch.setattr(T, "DAEMON_PLIST", tmp_path / "tidak-ada.plist")
    monkeypatch.setattr(T, "execute", lambda *a, **k: pytest.fail("must not install anything"))
    monkeypatch.setattr(T.os, "geteuid", lambda: 501)
    assert T.tailscale_cmd(_args("install", apply=True)) == 0
    out = capsys.readouterr().out
    assert "Tailscale.app" in out and "Rencana" not in out
    for act in ("start", "stop", "restart", "down"):
        assert T.tailscale_cmd(_args(act, apply=True)) == 1
        err = capsys.readouterr().err
        assert "Tailscale.app" in err and "macpanel tailscale install" not in err


def test_stop_and_down_refuse_from_tailnet_ssh_but_start_restart_do_not(tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(T, "execute", lambda env, plan, runner=None, **k: ran.append(plan[0]["argv"][-2:]) or 0)
    monkeypatch.setattr(U, "remote_over_tailnet", lambda environ=None: True)
    monkeypatch.setattr(T.os, "geteuid", lambda: 501)
    for act in ("stop", "down"):
        assert T._service_cmd(_args(act, apply=True), tsenv(tmp_path)) == 1, act
    assert ran == []
    for act in ("start", "restart"):
        assert T._service_cmd(_args(act, apply=True), tsenv(tmp_path)) == 0, act
    assert T._service_cmd(_args("stop", apply=True, cut=True), tsenv(tmp_path)) == 0  # --allow-remote-cut bypasses the guard
    assert len(ran) == 3


def test_status_includes_self_info_from_same_call(monkeypatch):
    raw = '{"BackendState":"Running","Version":"1.9","Self":{"Online":true,"DNSName":"mesin.tailx.ts.net.","TailscaleIPs":["100.64.0.10","fd7a::1"]},"Peer":{}}'
    monkeypatch.setattr(T, "tailscale_status", lambda run: (netcheck.parse_tailscale(run(["x"]).stdout), None))
    monkeypatch.setattr(T, "detect", lambda: T.TsEnv(True, True))
    import subprocess

    monkeypatch.setattr(subprocess, "run", lambda argv, **k: types.SimpleNamespace(stdout=raw, returncode=0))
    s = T.status()
    assert s["tailnet"]["ip"] == "100.64.0.10" and s["tailnet"]["name"] == "mesin.tailx.ts.net" and s["tailnet"]["version"] == "1.9"
    assert s["app"] is False


def test_status_reports_the_tailscale_app_even_when_it_is_closed(monkeypatch):
    # An app that is closed does not answer; without `app` the panel says "not installed" and suggests installing the Homebrew package.
    monkeypatch.setattr(T, "tailscale_status", lambda run: (None, "tidak menjawab"))
    monkeypatch.setattr(T, "detect", lambda: T.TsEnv(False, False, app=True))
    s = T.status()
    assert (s["formula"], s["app"], s["tailnet"]) == (False, True, None)


TS_JSON = """{"BackendState":"Running","Self":{"HostName":"mini","DNSName":"mini.tail1.ts.net.","OS":"macOS","TailscaleIPs":["100.64.0.10","fd7a:115c:a1e0::a"],"Online":true,"PublicKey":"rahasia"},
"Peer":{"k1":{"HostName":"Zeta","DNSName":"zeta.tail1.ts.net.","OS":"linux","TailscaleIPs":["100.64.0.30"],"Online":false},
"k2":{"HostName":"alpha","DNSName":"alpha.tail1.ts.net.","OS":"iOS","TailscaleIPs":["100.64.0.20","fd7a:115c:a1e0::14"],"Online":true},
"k3":{"HostName":"noip","TailscaleIPs":[]}, "k4":"bukan objek"}}"""


def test_parse_devices_self_first_sorted_no_secrets():
    d = T.parse_devices(TS_JSON)
    assert [x["name"] for x in d] == ["mini", "alpha", "Zeta"]
    assert d[0]["self"] and not d[1]["self"]
    assert d[0]["dns"] == "mini.tail1.ts.net" and d[1]["ips"] == ["100.64.0.20", "fd7a:115c:a1e0::14"]
    assert d[2]["online"] is False and d[1]["os"] == "iOS"
    assert "rahasia" not in str(d)


def test_parse_devices_rejects_unknown():
    assert T.parse_devices("bukan json") is None
    assert T.parse_devices('{"x":1}') is None
    assert T.parse_devices('{"BackendState":"Stopped"}') == []


def test_devices_reports_errors_as_json(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda *a, **k: "/bin/tailscale")
    ok = T.devices(run=lambda *a, **k: types.SimpleNamespace(returncode=0, stdout=TS_JSON))
    assert ok["error"] is None and len(ok["devices"]) == 3
    bad = T.devices(run=lambda *a, **k: types.SimpleNamespace(returncode=1, stdout=""))
    assert bad == {"devices": [], "error": "tailscale status gagal atau keluarannya tidak dikenal"}
    monkeypatch.setattr(T, "find_cli", lambda: None)
    assert T.devices()["missing"] is True  # not installed is not a failure: the panel says something else about it
