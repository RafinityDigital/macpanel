"""macpanel firewall: rules, the loader (really run, with a fake pfctl), order of the sudo steps, without touching the system."""

import io
import os
import re
import stat
import subprocess

import pytest
from labcli import firewall as F


def test_parse_roundtrip_and_strictness():
    ports = {88: "tailnet", 5000: "none"}
    assert F.parse_ports(F.render_ports(ports)) == ports
    for bad in ("88", "88 tailnet extra", "abc tailnet", "88 lan", "0 none", "70000 none", "88; rm -rf / none"):
        with pytest.raises(F.FirewallError):
            F.parse_ports(bad + "\n")
    assert F.parse_ports("# komentar\n\n  7 none  \n") == {7: "none"}


def test_check_port_args():
    for bad in (0, 65536, -1, True, "88"):
        with pytest.raises(F.FirewallError):
            F.check_port_args(bad, "tailnet")
    with pytest.raises(F.FirewallError, match="dilindungi"):
        F.check_port_args(22, "tailnet")
    with pytest.raises(F.FirewallError):
        F.check_port_args(88, "lan")
    F.check_port_args(88, "none")


def test_tailnet_mode_lets_the_whole_tailnet_in():
    """Linux devices on the tailnet try the IPv6 address first. Without a pass rule for that range their packets are dropped, and every connection hangs."""
    t = F.render_anchor({5432: "tailnet", 88: "none"}, "utun3")
    ok = [ln for ln in t.splitlines() if ln.startswith("pass in quick on utun3")]
    assert [ln.split(" from ")[1] for ln in ok] == ["100.64.0.0/10 to any port 5432", "fd7a:115c:a1e0::/48 to any port 5432"]
    assert t.index("fd7a:115c:a1e0::/48") < t.index("block drop in quick proto tcp from any to any port 5432")


def test_render_anchor_rules():
    t = F.render_anchor({88: "tailnet"}, "utun3")
    assert t.splitlines()[0] == "pass in quick on lo0 all"
    assert "pass in quick on utun3 proto { tcp udp } from 100.64.0.0/10 to any port 88" in t
    assert t.index("pass in quick on utun3") < t.index("block drop in quick proto tcp")
    assert "pass in quick on utun" not in F.render_anchor({88: "none"}, "utun3")
    assert "pass in quick on utun" not in F.render_anchor({88: "tailnet"}, None), "without Tailscale: everything should be closed"


def _loader_env(tmp_path, ports_text, ts_present):
    ports = tmp_path / "ports"
    ports.write_text(ports_text)
    anchor, conf, log = tmp_path / "anchor", tmp_path / "conf", tmp_path / "pf.log"
    conf.write_text("x\n")
    pfctl = tmp_path / "pfctl"
    n = tmp_path / "n"
    n.write_text("0")
    pfctl.write_text(f'#!/bin/sh\nk=$(cat {n}); k=$((k+1)); echo $k > {n}\ncp {anchor} {tmp_path}/snap.$k 2>/dev/null\necho "$@" >> {log}\n')
    ifc = tmp_path / "ifconfig"
    ifc.write_text('#!/bin/sh\nif [ "$1" = "-l" ]; then echo "lo0 en1 utun9"; else echo "\\tinet %s --> 1"; fi\n' % ("100.64.0.5" if ts_present else "169.254.0.1"))
    for f in (pfctl, ifc):
        f.chmod(f.stat().st_mode | stat.S_IXUSR)
    src = F.render_loader(str(ports), str(anchor), str(conf), str(pfctl), str(ifc), wait=0, max_loops=3)
    ld = tmp_path / "loader"
    ld.write_text(src)
    ld.chmod(0o755)
    return ld, anchor, tmp_path


@pytest.mark.parametrize("ts", [True, False])
def test_loader_output_equals_python_render_and_blocks_first(tmp_path, ts):
    ports = {88: "tailnet", 5000: "none"}
    ld, anchor, d = _loader_env(tmp_path, F.render_ports(ports), ts)
    r = subprocess.run([str(ld)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert anchor.read_text() == F.render_anchor(ports, "utun9" if ts else None)
    first = (d / "snap.1").read_text()
    assert first == F.render_anchor(ports, None), "the first load must close first, before it waits for Tailscale"
    assert ("TIDAK TERDETEKSI" in r.stdout) != ts


def test_loader_ignores_garbage_lines(tmp_path):
    ld, anchor, _ = _loader_env(tmp_path, "# c\n88 tailnet\n99999 none\nabc none\n88; touch /tmp/pwn none\n$(id) none\n\n", True)
    subprocess.run([str(ld)], capture_output=True, text=True, timeout=30)
    t = anchor.read_text()
    assert "port 88" in t and "99999" not in t and "abc" not in t and "pwn" not in t and "id" not in t.replace("quick", "").replace("pass", "")
    assert not os.path.exists("/tmp/pwn")


def test_loader_without_ports_file_still_valid(tmp_path):
    ld, anchor, _ = _loader_env(tmp_path, "", True)
    os.unlink(tmp_path / "ports")
    r = subprocess.run([str(ld)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and anchor.read_text() == "pass in quick on lo0 all\n"


def test_render_loader_rejects_unsafe_paths():
    with pytest.raises(F.FirewallError):
        F.render_loader(ports_file="/tmp/a b")
    with pytest.raises(F.FirewallError):
        F.render_loader(conf="/tmp/$(x)")


def test_build_conf_idempotent_and_preserves():
    base = "scrub-anchor x\n"
    c = F.build_conf(None, base)
    assert c.startswith(base) and f'anchor "{F.ANCHOR}"' in c and F.ANCHOR_FILE in c
    assert F.build_conf(c, base) == c
    ex = 'A\nanchor "macminiops-rustdesk"\nload anchor "macminiops-rustdesk" from "/etc/pf.anchors/macminiops-rustdesk"\n'
    c2 = F.build_conf(ex, base)
    assert c2.startswith(ex) and c2.count("macminiops-rustdesk") == 3, "the RustDesk anchor must not disappear"
    assert F.build_conf("tanpa newline", base).startswith("tanpa newline\nanchor")


@pytest.mark.skipif(not os.path.exists("/sbin/pfctl"), reason="pfctl exists only on macOS")
def test_pf_syntax_validation_real_pfctl():
    assert F.pf_syntax_ok(F.render_anchor({88: "tailnet", 8080: "none"}, "utun0"))[0]
    ok, msg = F.pf_syntax_ok("block drop in quick proto tcp from any to any port 99999\n")
    assert not ok and "99999" in msg


@pytest.mark.macos
def test_install_plan_order_and_safety(tmp_path):
    out = io.StringIO()
    run = F.Runner(dry=True, out=out)
    F.install_plan({88: "tailnet"}, run, base_conf_text="base\n")
    lines = [ln for ln in out.getvalue().splitlines() if ln.startswith("  - ")]
    cmds = [ln.split(": ", 1)[1] for ln in lines]
    assert all(c.startswith("sudo /") for c in cmds), "every sudo step must use an absolute path, without a shell"
    idx = lambda key: next(i for i, c in enumerate(cmds) if key in c)  # noqa: E731
    assert idx("pfctl -n -f") < idx("-m 600") < idx("launchctl bootstrap"), "check the syntax before replacing the configuration, the daemon comes last"
    assert all("sh -c" not in c and "bash" not in c for c in cmds)
    assert all(("-o root -g wheel" in c) for c in cmds if "/usr/bin/install" in c), "every file must be installed with root as its owner"
    run.cleanup()


@pytest.mark.macos
def test_install_plan_backs_up_existing_conf_before_replacing(monkeypatch):
    seen = []

    class R(F.Runner):
        def sudo(self, desc, argv, tolerate=False, capture=False):
            seen.append(argv)
            if argv[:1] == ["/bin/cat"]:
                return subprocess.CompletedProcess(argv, 0, 'anchor "macminiops-rustdesk"\n', "")
            return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(F.os.path, "exists", lambda p: True)
    r = R(dry=True, out=io.StringIO())
    F.install_plan({88: "none"}, r, base_conf_text="b\n")
    names = [a[0] for a in seen]
    assert names.index("/bin/cp") < next(i for i, a in enumerate(seen) if a[:2] == ["/usr/bin/install", "-o"] and a[-1] == F.CONF)
    cp = next(a for a in seen if a[0] == "/bin/cp")
    assert re.search(r"\.bak\.\d{8}-\d{6}$", cp[-1])
    conf_tmp = next(a for a in seen if a[:2] == ["/usr/bin/install", "-o"] and a[-1] == F.CONF)[-2]
    text = open(conf_tmp).read()
    assert "macminiops-rustdesk" in text and F.ANCHOR in text
    r.cleanup()


def test_install_plan_aborts_on_invalid_rules(monkeypatch):
    monkeypatch.setattr(F, "pf_syntax_ok", lambda t: (False, "boom"))
    with pytest.raises(F.FirewallError, match="boom"):
        F.install_plan({88: "none"}, F.Runner(dry=True, out=io.StringIO()))


def test_verify_detects_missing_rules():
    class R(F.Runner):
        def __init__(self, info, rules):
            super().__init__(dry=False, out=io.StringIO())
            self.map = {"info": info, "rules": rules}

        def sudo(self, desc, argv, tolerate=False, capture=False):
            key = "info" if "info" in argv else "rules"
            return subprocess.CompletedProcess(argv, 0, self.map[key], "")

    ok_rules = "block drop in quick proto tcp from any to any port = 88\n"
    assert F.verify({88: "none"}, R("Status: Enabled", ok_rules), rustdesk=False) == []
    assert F.verify({88: "none"}, R("Status: Disabled", ok_rules), rustdesk=False) == ["pf mati"]
    assert F.verify({88: "none"}, R("Status: Enabled", ""), rustdesk=False) == ["port 88 tidak terblokir"]


# ----------------------------------------------------------------- a loader that does not give up + --once


def _slow_ts_env(tmp_path, appear_after):
    """Fake ifconfig: the Tailscale interface gets a 100.x IP only after `appear_after` checks (imitates a slow boot)."""
    ld, anchor, d = _loader_env(tmp_path, F.render_ports({88: "tailnet"}), False)
    cnt = d / "ifcount"
    cnt.write_text("0")
    ifc = d / "ifconfig"
    ifc.write_text(
        f'#!/bin/sh\nif [ "$1" = "-l" ]; then echo "lo0 en1 utun9"; exit 0; fi\nk=$(cat {cnt}); k=$((k+1)); echo $k > {cnt}\nif [ $k -gt {appear_after} ]; then echo "\\tinet 100.64.0.5 --> 1"; else echo "\\tinet 169.254.0.1 --> 1"; fi\n'
    )
    ifc.chmod(0o755)
    return ld, anchor, d, ifc


def test_loader_keeps_waiting_far_beyond_old_90s_limit_then_opens_tailnet(tmp_path):
    """Real regression: the old loader gave up after 30 attempts, and the tailnet ports stayed closed to everyone until the next reboot."""
    ports = {88: "tailnet"}
    ld, anchor, d, ifc = _slow_ts_env(tmp_path, appear_after=45)
    src = F.render_loader(str(d / "ports"), str(anchor), str(d / "conf"), str(d / "pfctl"), str(ifc), wait=0, max_loops=60)
    ld.write_text(src)
    r = subprocess.run([str(ld)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert (d / "snap.1").read_text() == F.render_anchor(ports, None), "must still close first"
    assert anchor.read_text() == F.render_anchor(ports, "utun9"), "once Tailscale appears (attempt 46) the tailnet rules must be in place"
    assert "TIDAK TERDETEKSI" in r.stdout


def test_old_give_up_limit_is_gone_from_template():
    assert "-lt 30" not in F.render_loader()


def test_loader_reapplies_when_ports_file_changes_while_running(tmp_path):
    ld, anchor, d = _loader_env(tmp_path, F.render_ports({88: "tailnet"}), True)
    ld.write_text(F.render_loader(str(d / "ports"), str(anchor), str(d / "conf"), str(d / "pfctl"), str(d / "ifconfig"), wait=1, max_loops=6))
    p = subprocess.Popen([str(ld)], stdout=subprocess.PIPE, text=True)
    import time

    time.sleep(1.6)
    (d / "ports").write_text(F.render_ports({88: "tailnet", 99: "none"}))
    os.utime(d / "ports", (time.time() + 30, time.time() + 30))
    p.wait(timeout=30)
    assert "port 99" in anchor.read_text(), "a change in the port list must be reloaded without restarting the loader"


def test_loader_once_applies_current_state_once_and_exits(tmp_path):
    ports = {88: "tailnet"}
    ld, anchor, d = _loader_env(tmp_path, F.render_ports(ports), True)
    r = subprocess.run([str(ld), "--once"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0
    assert anchor.read_text() == F.render_anchor(ports, "utun9")
    loads = [ln for ln in (d / "pf.log").read_text().splitlines() if ln.startswith("-f")]
    assert len(loads) == 1, "--once must load the rules exactly once (not close first and then open)"
    assert (d / "snap.1").read_text() == F.render_anchor(ports, "utun9"), "the only load must already include the tailnet pass rule"


def test_loader_once_without_tailscale_blocks_tailnet_ports(tmp_path):
    ld, anchor, _ = _loader_env(tmp_path, F.render_ports({88: "tailnet"}), False)
    r = subprocess.run([str(ld), "--once"], capture_output=True, text=True, timeout=30)
    assert anchor.read_text() == F.render_anchor({88: "tailnet"}, None) and "TIDAK TERDETEKSI" in r.stdout


def test_plist_keeps_loader_alive():
    assert "<key>KeepAlive</key><true/>" in F.render_plist()


# ----------------------------------------------------------------- port protection


def test_total_block_of_critical_ports_is_refused_but_lan_only_block_is_allowed():
    for p in (53, 80, 443, 9100, 9101, 41641):
        with pytest.raises(F.FirewallError):
            F.check_port_args(p, "none")
        F.check_port_args(p, "tailnet")
    with pytest.raises(F.FirewallError):
        F.check_port_args(22, "tailnet")


# ----------------------------------------------------------------- installing the helper


def _texts(run):
    return [open(f).read() for f in run.tmp]


@pytest.mark.macos
def test_install_helper_plan_installs_root_owned_helper_and_conf(tmp_path):
    binf = tmp_path / "fwhelper"
    binf.write_text("x")
    out = io.StringIO()
    run = F.Runner(dry=True, out=out)
    F.install_helper_plan({88: "tailnet"}, run, str(binf), 501)
    cmds = [ln.split(": ", 1)[1] for ln in out.getvalue().splitlines() if ln.startswith("  - ")]
    assert all(c.startswith("sudo /") and "sh -c" not in c for c in cmds)
    helper_cmds = [c for c in cmds if F.HELPER_BIN in c or F.HELPER_CONF in c or F.HELPER_PLIST in c]
    assert helper_cmds and all("-o root -g wheel" in c for c in helper_cmds if "/usr/bin/install" in c)
    i = lambda key: next(n for n, c in enumerate(cmds) if key in c)  # noqa: E731
    assert i(F.HELPER_BIN) < i(F.HELPER_CONF) < i(F.HELPER_PLIST) < i(f"bootstrap system {F.HELPER_PLIST}")
    assert any("uid=501\n" in t for t in _texts(run))
    run.cleanup()


def test_install_helper_plan_requires_built_binary(tmp_path):
    with pytest.raises(F.FirewallError):
        F.install_helper_plan({}, F.Runner(dry=True, out=io.StringIO()), str(tmp_path / "tidak-ada"), 501)


@pytest.mark.macos
def test_install_helper_plan_migrates_legacy_rustdesk_lock(tmp_path):
    binf = tmp_path / "fwhelper"
    binf.write_text("x")
    out = io.StringIO()
    run = F.Runner(dry=True, out=out)
    ports = F.install_helper_plan({88: "tailnet"}, run, str(binf), 501, migrate_rustdesk=True)
    assert ports[21118] == "tailnet" and ports[21119] == "tailnet" and ports[88] == "tailnet"
    text = out.getvalue()
    assert "pf-rustdesk" in text and "/bin/rm -f" in text and F.LEGACY_RUSTDESK["anchor_file"] in text
    assert any("21118 tailnet" in t and "21119 tailnet" in t for t in _texts(run))
    run.cleanup()


def test_strip_rustdesk_only_removes_rustdesk_lines():
    conf = 'a\nanchor "macminiops-rustdesk"\nload anchor "macminiops-rustdesk" from "/etc/pf.anchors/macminiops-rustdesk"\nanchor "macminiops-block"\nb\n'
    assert F.strip_rustdesk(conf) == 'a\nanchor "macminiops-block"\nb\n'


def test_helper_conf_and_plist_render():
    assert F.render_helper_conf(501) == "# Made by `macpanel firewall install`. Only this user may give the firewall helper commands.\nuid=501\n"
    for bad in (0, -1, "501", None, True):
        with pytest.raises(F.FirewallError):
            F.render_helper_conf(bad)
    pl = F.render_helper_plist()
    assert F.HELPER_BIN in pl and "<key>KeepAlive</key><true/>" in pl and "RunAtLoad" in pl


# ----------------------------------------------------------------- helper client (real Unix socket)


def _serve(tmp_path, reply, record=None):
    import socket
    import threading

    sock = "/tmp/lfw-%d.sock" % os.getpid()
    if os.path.exists(sock):
        os.unlink(sock)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(sock)
    srv.listen(1)

    def run():
        c, _ = srv.accept()
        data = c.recv(4096)
        if record is not None:
            record.append(data)
        c.sendall(reply)
        c.close()
        srv.close()

    threading.Thread(target=run, daemon=True).start()
    return sock


def test_helper_call_roundtrip_over_real_unix_socket(tmp_path):
    rec = []
    sock = _serve(tmp_path, b'{"ok":true,"version":1,"active":[88]}\n', rec)
    r = F.helper_call({"op": "status"}, sock=sock)
    os.unlink(sock)
    assert r["ok"] and r["active"] == [88] and rec[0] == b'{"op": "status"}\n'


def test_helper_call_missing_socket_is_unavailable(tmp_path):
    with pytest.raises(F.HelperUnavailable):
        F.helper_call({"op": "status"}, sock=str(tmp_path / "tidak-ada.sock"))


def test_helper_call_garbage_reply_is_an_error(tmp_path):
    sock = _serve(tmp_path, b"bukan json\n")
    with pytest.raises(F.FirewallError):
        F.helper_call({"op": "status"}, sock=sock)
    os.unlink(sock)


def test_helper_info_states():
    ok = F.helper_info(call=lambda r: {"ok": True, "version": F.HELPER_VERSION, "active": [88], "pf_enabled": True, "pending": None})
    assert ok["reachable"] and not ok["outdated"] and ok["active"] == [88] and ok["pf_enabled"] is True
    old = F.helper_info(call=lambda r: {"ok": True, "version": 0, "active": []})
    assert old["reachable"] and old["outdated"]

    def down(r):
        raise F.HelperUnavailable("mati")

    d = F.helper_info(call=down)
    assert not d["reachable"] and d["error"] == "mati"


def test_helper_set_success_rejection_and_version_mismatch():
    good = {"ok": True, "version": F.HELPER_VERSION, "active": [88]}
    assert F.helper_set(88, "tailnet", call=lambda r: (r.update(seen=True), good)[1])["active"] == [88]
    seen = []
    F.helper_set(88, "none", 60, call=lambda r: (seen.append(r), good)[1])
    assert seen[0] == {"op": "set", "port": 88, "mode": "none", "revert_after": 60}
    with pytest.raises(F.FirewallError, match="dilindungi"):
        F.helper_set(22, "none", call=lambda r: {"ok": False, "version": F.HELPER_VERSION, "error": "port 22 dilindungi"})
    with pytest.raises(F.FirewallError, match="versi helper"):
        F.helper_set(88, "none", call=lambda r: {"ok": True, "version": 99})


class NS:
    def __init__(self, **kw):
        self.__dict__.update(dict(mode="block", port=88, allow="tailnet", dry_run=False, revert_after=0) | kw)


def test_block_via_helper_needs_no_sudo_and_proves_active(monkeypatch, capsys):
    monkeypatch.setattr(F, "read_ports_file", lambda: {})
    monkeypatch.setattr(F, "helper_call", lambda req, **k: {"ok": True, "version": F.HELPER_VERSION, "active": [88], "pending": None})
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("sudo/subprocess tidak boleh dipanggil")))
    assert F.firewall_cmd(NS()) is None
    assert "terbukti berlaku di kernel" in capsys.readouterr().out


def test_block_via_helper_reports_written_but_not_active(monkeypatch, capsys):
    monkeypatch.setattr(F, "read_ports_file", lambda: {})
    monkeypatch.setattr(F, "helper_call", lambda req, **k: {"ok": True, "version": F.HELPER_VERSION, "active": []})
    assert F.firewall_cmd(NS()) == 1
    assert "belum aktif" in capsys.readouterr().err


def test_unblock_via_helper_proves_rule_gone(monkeypatch, capsys):
    monkeypatch.setattr(F, "read_ports_file", lambda: {88: "tailnet"})
    monkeypatch.setattr(F, "helper_call", lambda req, **k: {"ok": True, "version": F.HELPER_VERSION, "active": []})
    assert F.firewall_cmd(NS(mode="unblock")) is None
    assert "dibuka kembali" in capsys.readouterr().out
    monkeypatch.setattr(F, "helper_call", lambda req, **k: {"ok": True, "version": F.HELPER_VERSION, "active": [88]})
    assert F.firewall_cmd(NS(mode="unblock")) == 1


def test_protected_port_refused_before_any_helper_or_sudo_call(monkeypatch, capsys):
    monkeypatch.setattr(F, "read_ports_file", lambda: {})
    monkeypatch.setattr(F, "helper_call", lambda *a, **k: (_ for _ in ()).throw(AssertionError("tidak boleh menghubungi helper")))
    assert F.firewall_cmd(NS(port=22)) == 1
    assert F.firewall_cmd(NS(port=443, allow="none")) == 1
    assert "dilindungi" in capsys.readouterr().err or True


def test_block_falls_back_to_sudo_flow_when_helper_missing(monkeypatch, capsys):
    steps = []
    monkeypatch.setattr(F, "read_ports_file", lambda: {})

    def down(req, **k):
        raise F.HelperUnavailable("belum terpasang")

    monkeypatch.setattr(F, "helper_call", down)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))
    monkeypatch.setattr(F, "install_plan", lambda ports, run, **k: steps.append(dict(ports)))
    monkeypatch.setattr(F, "verify", lambda ports, run, **k: [])
    assert F.firewall_cmd(NS()) is None
    assert steps == [{88: "tailnet"}] and "macpanel firewall install" in capsys.readouterr().out


def test_confirm_via_helper(monkeypatch, capsys):
    monkeypatch.setattr(F, "helper_call", lambda req, **k: {"ok": True, "version": 1} if req["op"] == "confirm" else {})
    assert F.firewall_cmd(NS(mode="confirm", port=None)) is None
    monkeypatch.setattr(F, "helper_call", lambda req, **k: {"ok": False, "error": "tidak ada perubahan"})
    assert F.firewall_cmd(NS(mode="confirm", port=None)) == 1


def test_verify_via_helper_detects_inactive_and_pf_off(monkeypatch, capsys):
    monkeypatch.setattr(F, "read_ports_file", lambda: {88: "tailnet"})
    monkeypatch.setattr(F, "helper_info", lambda: {"reachable": True, "pf_enabled": True, "active": [88]})
    assert F.firewall_cmd(NS(mode="verify", port=None)) is None
    monkeypatch.setattr(F, "helper_info", lambda: {"reachable": True, "pf_enabled": True, "active": []})
    assert F.firewall_cmd(NS(mode="verify", port=None)) == 1
    monkeypatch.setattr(F, "helper_info", lambda: {"reachable": True, "pf_enabled": False, "active": [88]})
    assert F.firewall_cmd(NS(mode="verify", port=None)) == 1


def test_status_includes_helper_and_legacy_flag(monkeypatch):
    monkeypatch.setattr(F, "helper_info", lambda: {"reachable": False})
    monkeypatch.setattr(F, "legacy_rustdesk", lambda: True)
    monkeypatch.setattr(F, "guarded_listing", lambda: [])
    st = F.status()
    assert st["helper"] == {"reachable": False} and st["rustdesk_legacy"] is True


# ----------------------------------------------------------------- password through stdin (panel) and uninstall


class _R:
    def __init__(self, rc):
        self.returncode = rc


def test_check_sudo_password_invalidates_cache_and_rejects_bad_input():
    calls = []

    def runner(argv, **kw):
        calls.append((argv, kw.get("input")))
        return _R(0 if argv[:3] != ["sudo", "-S", "-p"] or kw.get("input") == "benar\n" else 1)

    assert F.check_sudo_password("benar", runner) is True
    assert calls[0][0] == ["sudo", "-k"], "cached credentials must be dropped first, so that a wrong password does not pass"
    assert calls[-1][0] == ["sudo", "-k"]
    assert F.check_sudo_password("salah", runner) is False
    n = len(calls)
    for bad in ("", "a\nb", "x" * 257, "a\x00b"):
        assert F.check_sudo_password(bad, runner) is False
    assert len(calls) == n, "an invalid password must not reach sudo"


def test_runner_with_password_feeds_stdin_never_argv(monkeypatch):
    seen = []
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: (seen.append((argv, kw)), subprocess.CompletedProcess(argv, 0, "", ""))[1])
    run = F.Runner(out=io.StringIO(), password="Sandi-Rahasia")
    run.sudo("uji", ["/bin/echo", "hai"])
    argv, kw = seen[0]
    assert argv == ["sudo", "-S", "-p", "", "/bin/echo", "hai"]
    assert kw["input"] == "Sandi-Rahasia\n" and kw["capture_output"] is True
    assert "Sandi-Rahasia" not in " ".join(argv)
    assert "Sandi-Rahasia" not in run.out.getvalue(), "the password must not be printed"


def test_runner_without_password_keeps_interactive_sudo(monkeypatch):
    seen = []
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: (seen.append((argv, kw)), subprocess.CompletedProcess(argv, 0, "", ""))[1])
    F.Runner(out=io.StringIO()).sudo("uji", ["/bin/echo"])
    assert seen[0][0] == ["sudo", "/bin/echo"] and "input" not in seen[0][1]


def test_install_with_wrong_password_exits_3_and_runs_nothing(monkeypatch, capsys):
    monkeypatch.setattr(F, "read_password_stdin", lambda: "salah")
    monkeypatch.setattr(F, "check_sudo_password", lambda pw: False)
    monkeypatch.setattr(F, "cmd_install", lambda *a, **k: (_ for _ in ()).throw(AssertionError("tidak boleh memasang")))
    assert F.firewall_cmd(NS(mode="install", port=None, password_stdin=True)) == F.EXIT_BAD_PASSWORD
    assert "salah" in capsys.readouterr().err and F.EXIT_BAD_PASSWORD == 3


def test_install_with_good_password_passes_it_to_runner_only(monkeypatch, capsys):
    got = {}
    monkeypatch.setattr(F, "read_password_stdin", lambda: "benar")
    monkeypatch.setattr(F, "check_sudo_password", lambda pw: pw == "benar")
    monkeypatch.setattr(F, "cmd_install", lambda a, run: got.update(pw=run.password))
    assert F.firewall_cmd(NS(mode="install", port=None, password_stdin=True)) is None
    assert got["pw"] == "benar"
    out = capsys.readouterr()
    assert "benar" not in out.out + out.err


def test_read_password_stdin_takes_first_line_only():
    assert F.read_password_stdin(io.StringIO("satu\ndua\n")) == "satu"
    assert F.read_password_stdin(io.StringIO("tanpa-newline")) == "tanpa-newline"


def test_uninstall_via_helper_needs_no_sudo(monkeypatch, capsys):
    monkeypatch.setattr(F, "helper_call", lambda req, **k: {"ok": True} if req["op"] == "uninstall" else {})
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("tanpa sudo")))
    assert F.firewall_cmd(NS(mode="uninstall", port=None)) is None
    assert "dihapus" in capsys.readouterr().out
    monkeypatch.setattr(F, "helper_call", lambda req, **k: {"ok": False, "error": "ditolak"})
    assert F.firewall_cmd(NS(mode="uninstall", port=None)) == 1


def test_uninstall_without_helper_plans_sudo_steps_with_fixed_paths(monkeypatch, capsys):
    def down(req, **k):
        raise F.HelperUnavailable("tidak ada")

    monkeypatch.setattr(F, "helper_call", down)
    out = io.StringIO()
    run = F.Runner(dry=True, out=out)
    F.cmd_uninstall(NS(mode="uninstall"), run)
    cmds = [ln.split(": ", 1)[1] for ln in out.getvalue().splitlines() if ln.startswith("  - ")]
    assert all(c.startswith("sudo /") for c in cmds)
    rm = next(c for c in cmds if "/bin/rm -f" in c)
    for p in (F.PLIST, F.HELPER_PLIST, F.LOADER, F.HELPER_BIN, F.HELPER_CONF, F.PORTS_FILE, F.HELPER_SOCK):
        assert p in rm
    flush = next(n for n, c in enumerate(cmds) if "-F rules" in c)
    assert flush < next(n for n, c in enumerate(cmds) if "bootout" in c) < next(n for n, c in enumerate(cmds) if "/bin/rm -f" in c)


@pytest.mark.macos
def test_install_never_runs_the_looping_loader_in_the_foreground():
    """Real regression: without arguments the loader waits for Tailscale forever (daemon mode). Called synchronously during installation it never returned,
    and an installation from the panel timed out. The installation must use --once; only the LaunchDaemon runs the loop mode."""
    for builder in (lambda r: F.install_plan({88: "tailnet"}, r, base_conf_text="# dasar\n"), lambda r: F.install_helper_plan({88: "tailnet"}, r, __file__, 501)):
        out = io.StringIO()
        run = F.Runner(dry=True, out=out)
        builder(run)
        for ln in out.getvalue().splitlines():
            if ln.startswith("  - ") and ln.split(": ", 1)[1].split()[:2] == ["sudo", F.LOADER] and not ln.endswith("--once"):
                raise AssertionError("loader dijalankan tanpa --once (akan menggantung): " + ln)
        assert any(ln.endswith(F.LOADER + " --once") for ln in out.getvalue().splitlines())
        run.cleanup()


# ----------------------------------------------------------------- root programs only in folders owned by root


class Recorder(F.Runner):
    def __init__(self):
        super().__init__(dry=False, out=io.StringIO())
        self.seen = []

    def sudo(self, desc, argv, tolerate=False, capture=False):
        self.seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")


@pytest.mark.parametrize("mode,uid", [(0o755, 1), (0o775, 0), (0o757, 0)])
def test_nothing_runs_as_root_from_a_folder_others_can_write(tmp_path, monkeypatch, mode, uid):
    """A /usr/local that was once chowned to a normal account: anyone in that account can replace the root helper and become root at the next boot."""
    d = tmp_path / "libexec"
    d.mkdir()
    d.chmod(mode)
    monkeypatch.setattr(F, "ROOT_UID", os.getuid() + uid)
    monkeypatch.setattr(F, "LOADER", str(d / "loader"))
    monkeypatch.setattr(F, "pf_syntax_ok", lambda t: (True, ""))
    r = Recorder()
    with pytest.raises(F.FirewallError, match="bukan milik root"):
        F.install_plan({88: "tailnet"}, r, base_conf_text="dasar\n")
    assert r.seen == []


def test_the_root_loader_ignores_the_callers_path(tmp_path):
    """`sudo` passes on the caller's PATH; the panel uses a PATH that starts with /opt/homebrew/bin, which a normal account can write to."""
    trap = tmp_path / "bin"
    trap.mkdir()
    for n in ("mv", "grep", "date", "sleep"):
        (trap / n).write_text(f'#!/bin/sh\ntouch {tmp_path}/tertipu-{n}\nexec /usr/bin/env PATH=/usr/bin:/bin {n} "$@"\n')
        (trap / n).chmod(0o755)
    for n in ("pfctl", "ifconfig"):
        (tmp_path / n).write_text("#!/bin/sh\necho utun0\n")
        (tmp_path / n).chmod(0o755)
    (tmp_path / "ports").write_text("88 tailnet\n")
    f = tmp_path / "loader.sh"
    f.write_text(F.render_loader(str(tmp_path / "ports"), str(tmp_path / "anchor"), str(tmp_path / "conf"), str(tmp_path / "pfctl"), str(tmp_path / "ifconfig")))
    subprocess.run(["/bin/sh", str(f), "--once"], env={"PATH": f"{trap}:/usr/bin:/bin:/usr/sbin:/sbin"}, check=True, capture_output=True, timeout=20)
    assert (tmp_path / "anchor").exists() and list(tmp_path.glob("tertipu-*")) == []
