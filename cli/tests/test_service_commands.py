"""Matrix of service commands: every catalog service x start/stop/restart/autostart through the real `services.service` with a fake `sh`, and the commands
it sends are checked exactly (not only "does not crash").

What is guarded:
- brew services with their own plist (CUSTOM_PLIST) always start/restart with --file; without it Homebrew writes the default plist again and the service
  listens on all interfaces;
- outside services.py there is no plain `brew services start|restart` for an arbitrary formula;
- the service status is read from a port/socket connection, not from what `brew services` or launchd says;
- autostart (launchctl enable/disable) is only for Docker, and its result is read back.
"""

import argparse
import ast
import glob
import os
import subprocess

import pytest
from labcli import public
from labcli import services as sv

PKG = os.path.join(os.path.dirname(__file__), "..", "labcli")


class _R:
    def __init__(self, rc=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = rc, out, err


class Fake:
    def __init__(self):
        self.calls, self.loaded, self.disabled, self.up = [], True, set(), True

    def sh(self, cmd, **kw):
        cmd = [str(x) for x in cmd]
        self.calls.append(cmd)
        if cmd[0].endswith("launchctl"):
            label = cmd[-1].rsplit("/", 1)[-1]
            if cmd[1] == "bootout":
                if not self.loaded:
                    return _R(3, "", "Boot-out failed: 3: No such process")
                self.loaded, self.up = False, False
            elif cmd[1] == "bootstrap":
                self.loaded, self.up = True, True
            elif cmd[1] == "disable":
                self.disabled.add(label)
            elif cmd[1] == "enable":
                self.disabled.discard(label)
            elif cmd[1] == "print-disabled":
                return _R(0, "disabled services = {\n" + "".join(f'\t"{x}" => disabled\n' for x in sorted(self.disabled)) + '\t"com.lain.contoh" => enabled\n}\n')
        if cmd[0] == sv.BREW and cmd[1] == "services":
            self.up = cmd[2] != "stop"
        if cmd[0].endswith("/colima") and cmd[1] == "stop":
            self.up = False
        return _R()


@pytest.fixture
def fake(monkeypatch, tmp_path):
    f = Fake()
    monkeypatch.setattr(sv, "LAUNCH", tmp_path)
    monkeypatch.setattr(sv, "sh", f.sh)
    monkeypatch.setattr(sv, "probe", lambda c: f.up)
    monkeypatch.setattr(sv, "launchd_loaded", lambda name: f.loaded)
    monkeypatch.setattr(sv, "snapshot_one", lambda c: (True,))
    monkeypatch.setattr(sv, "mailpit_plist", lambda: str(tmp_path / "mailpit.plist"))
    monkeypatch.setattr(sv, "httpd_plist", lambda: str(tmp_path / "httpd.plist"))
    monkeypatch.setattr(sv, "dk_guard_plist", lambda: None)
    monkeypatch.setattr(sv, "dk_reap_usernet", lambda *a, **k: [])
    monkeypatch.setattr(sv.time, "sleep", lambda s: None)
    monkeypatch.setattr(public, "off", lambda ns: f.calls.append(["public.off", str(ns.all)]))
    for c in sv.CATALOG:
        (tmp_path / f"{c['name']}.plist").write_text("x")
    return f


def act(sid, action, value=None):
    sv.service(argparse.Namespace(act=action, id=sid, json=False, value=value, n="5"))


BREW_IDS = [c["id"] for c in sv.CATALOG if c["kind"] == "brew" and c["ctl"] and c["id"] != "cloudflared"]
LAUNCHD_IDS = [c["id"] for c in sv.CATALOG if c["kind"] == "launchd" and c["ctl"]]


@pytest.mark.parametrize("action", ["start", "stop", "restart"])
@pytest.mark.parametrize("sid", BREW_IDS)
def test_brew_service_sends_exactly_one_brew_services_command(fake, capsys, sid, action):
    c = sv.BY_ID[sid]
    fake.up = action == "stop"  # start from the opposite state
    act(sid, action)
    brew = [x for x in fake.calls if x[0] == sv.BREW and x[2] != "list"]
    want = [sv.BREW, "services", action, c["name"]]
    if c["name"] in sv.CUSTOM_PLIST and action != "stop":
        want.append(f"--file={sv.LAUNCH / (c['name'] + '.plist')}")
    assert brew == [want]
    assert not [x for x in fake.calls if x[0].endswith("launchctl") and x[1] != "print"], "a brew service must not be touched through launchctl directly"
    assert "OK" in capsys.readouterr().out


@pytest.mark.parametrize("name", sorted(sv.CUSTOM_PLIST))
def test_custom_plist_service_is_never_restarted_plain(fake, name):
    """mailpit/httpd: start and restart MUST use --file (loopback plist). Without it the service is open to all interfaces again."""
    for action in ("start", "restart"):
        argv = sv.brew_service_argv(action, name)
        assert argv[:4] == [sv.BREW, "services", action, name] and argv[4].startswith("--file=") and len(argv) == 5
    assert sv.brew_service_argv("stop", name) == [sv.BREW, "services", "stop", name]
    sv.restart_brew(name)
    assert fake.calls[-1][4].startswith("--file=")
    assert any(c["kind"] == "brew" and c["name"] == name for c in sv.CATALOG), "CUSTOM_PLIST is only for brew services in the catalog"


def test_no_plain_brew_services_start_or_restart_outside_services_module():
    """A `brew services start|restart <formula>` call in another module bypasses the custom plist. Allowed: modules that only handle the formulas of
    databases/PHP/Redis/Tailscale (not services with a custom plist). A new module must go through services.restart_brew."""
    allowed = {"dbcfg.py", "dbcutdrv.py", "php.py", "phpenv.py", "redis.py", "setup.py", "tailscale.py"}
    found = set()
    for f in glob.glob(os.path.join(PKG, "*.py")):
        if os.path.basename(f) == "services.py":
            continue
        for n in ast.walk(ast.parse(open(f).read())):
            if isinstance(n, ast.List) and len(n.elts) >= 3:
                lit = [e.value if isinstance(e, ast.Constant) else None for e in n.elts]
                if "services" in lit and (set(lit) & {"start", "restart"}):
                    found.add(os.path.basename(f))
    assert found <= allowed, f"brew services start/restart polos di {sorted(found - allowed)}: pakai services.restart_brew / brew_service_argv"
    for f in found:  # an allowed module must not mention a service with a custom plist
        src = open(os.path.join(PKG, f)).read()
        assert not any(f'"{n}"' in src and '"services"' in src and f'"restart", "{n}"' in src for n in sv.CUSTOM_PLIST), f


@pytest.mark.parametrize("sid", LAUNCHD_IDS)
def test_launchd_service_start_stop_restart_commands(fake, capsys, sid):
    c = sv.BY_ID[sid]
    tgt, plist = f"gui/{sv.UID}/{c['name']}", str(sv.LAUNCH / f"{c['name']}.plist")
    lc = lambda: [x[1:] for x in fake.calls if x[0].endswith("launchctl") and x[1] not in ("print", "print-disabled", "enable", "disable")]  # noqa: E731

    fake.loaded, fake.up = False, False
    act(sid, "start")
    assert lc() == [["bootstrap", f"gui/{sv.UID}", plist]]

    fake.calls.clear()
    act(sid, "start")  # already loaded: must not bootstrap a second time (the error "already bootstrapped")
    assert lc() == []

    fake.calls.clear()
    act(sid, "restart")
    assert lc() == [["bootout", tgt], ["bootstrap", f"gui/{sv.UID}", plist]], "bootout (SIGTERM), then bootstrap; not kickstart -k (SIGKILL)"
    assert not any("kickstart" in x for x in fake.calls)

    fake.calls.clear()
    act(sid, "stop")
    assert lc() == [["bootout", tgt]]
    assert not [x for x in fake.calls if x[0] == sv.BREW], "a launchd service must not be touched through brew services"

    fake.calls.clear()
    act(sid, "stop")  # already stopped: "No such process" = the goal is already reached
    assert "berhenti" in capsys.readouterr().out.splitlines()[-1]


@pytest.mark.parametrize("sid", [x for x in LAUNCHD_IDS if x != "docker"])
def test_stop_returns_only_after_the_job_is_gone(fake, monkeypatch, capsys, sid):
    """MariaDB closes its port first, then writes its remaining data for a few seconds while its job is still loaded. If stop already reports "stopped" then,
    a start that follows right away sees the job as "still loaded", sends nothing, and the service stays off."""
    lag = {"n": 0}
    real = fake.sh

    def sh(cmd, **kw):
        r = real(cmd, **kw)
        if cmd[0].endswith("launchctl") and cmd[1] == "bootout":
            lag["n"] = 6  # the job is still visible for the next six checks
        return r

    def loaded(name):
        if lag["n"]:
            lag["n"] -= 1
            return True
        return fake.loaded

    monkeypatch.setattr(sv, "sh", sh)
    monkeypatch.setattr(sv, "launchd_loaded", loaded)
    act(sid, "stop")
    assert not loaded(sid), "stopped = the job must be really unloaded"
    act(sid, "start")
    assert fake.up and "berjalan" in capsys.readouterr().out.splitlines()[-1]


def test_start_retries_bootstrap_like_restart_does(fake, monkeypatch, capsys):
    """launchd sometimes answers "Bootstrap failed: 5: Input/output error" right after the old job was unloaded."""
    real, n = fake.sh, {"fail": 2}

    def sh(cmd, **kw):
        if cmd[0].endswith("launchctl") and cmd[1] == "bootstrap" and n["fail"]:
            n["fail"] -= 1
            fake.calls.append([str(x) for x in cmd])
            return _R(5, "", "Bootstrap failed: 5: Input/output error")
        return real(cmd, **kw)

    monkeypatch.setattr(sv, "sh", sh)
    fake.loaded, fake.up = False, False
    act("mariadb", "start")
    assert "OK" in capsys.readouterr().out and len([c for c in fake.calls if "bootstrap" in c]) == 3


@pytest.mark.parametrize("sid", [x for x in LAUNCHD_IDS if x != "docker"])
@pytest.mark.parametrize("action", ["start", "restart"])
def test_start_works_on_a_label_turned_off_in_launchd(fake, monkeypatch, capsys, sid, action):
    """A label marked disabled (launchctl disable, or the Cleanup page) refuses bootstrap with "5: Input/output error" without saying why.
    Restart is only for what is still running; what was stopped with Stop is guarded by test_stop_stays_off.py."""
    real, label = fake.sh, sv.BY_ID[sid]["name"]
    monkeypatch.setattr(sv, "sh", lambda cmd, **kw: _R(5, "", "Bootstrap failed: 5: Input/output error") if "bootstrap" in cmd and label in fake.disabled else real(cmd, **kw))
    fake.disabled.add(label)
    fake.loaded = fake.up = action == "restart"
    act(sid, action)
    assert "OK" in capsys.readouterr().out and label not in fake.disabled


def test_docker_autostart_off_survives_start_and_stop(fake):
    """A switch that is off must stay off: start enables only for the bootstrap and then disables again; stop disables again."""
    label = sv.BY_ID["docker"]["name"]
    fake.disabled.add(label)
    fake.loaded, fake.up = False, False
    act("docker", "start")
    assert label in fake.disabled, "after start, an autostart that was off must stay off"
    order = [x[1] for x in fake.calls if x[0].endswith("launchctl") and x[1] in ("enable", "bootstrap", "disable")]
    assert order == ["enable", "bootstrap", "disable"]
    act("docker", "stop")
    assert label in fake.disabled
    assert any(x[0].endswith("/colima") and x[1] == "stop" for x in fake.calls), "the VM must be shut down, not only its launchd job unloaded"


def test_docker_stop_that_hangs_is_reported_not_a_traceback(fake, monkeypatch, capsys):
    real = fake.sh

    def sh(cmd, **kw):
        if str(cmd[0]).endswith("/colima"):
            raise subprocess.TimeoutExpired(cmd, kw["timeout"])
        return real(cmd, **kw)

    monkeypatch.setattr(sv, "sh", sh)
    with pytest.raises(SystemExit) as e:
        act("docker", "stop")
    assert e.value.code == 1 and "belum berhenti" in capsys.readouterr().err


def test_docker_autostart_on_is_not_disabled_by_start_or_stop(fake):
    label = sv.BY_ID["docker"]["name"]
    fake.loaded, fake.up = False, False
    act("docker", "start")
    act("docker", "stop")
    assert label not in fake.disabled
    assert not [x for x in fake.calls if x[0].endswith("launchctl") and x[1] == "disable"]


@pytest.mark.parametrize("sid", [c["id"] for c in sv.CATALOG])
@pytest.mark.parametrize("value", ["on", "off", "status"])
def test_autostart_matrix(fake, capsys, sid, value):
    if sid != "docker":
        with pytest.raises(SystemExit):
            act(sid, "autostart", value)
        assert "hanya tersedia untuk Docker" in capsys.readouterr().err
        assert not [x for x in fake.calls if x[0].endswith("launchctl") and x[1] in ("enable", "disable")]
        return
    label = sv.BY_ID["docker"]["name"]
    if value == "on":
        fake.disabled.add(label)
    act(sid, "autostart", value)
    out = capsys.readouterr().out.strip()
    assert out == {"on": "on", "off": "off", "status": "on"}[value]
    assert (label in fake.disabled) == (value == "off")
    assert not [x for x in fake.calls if x[1] in ("bootstrap", "bootout")], "autostart must not start or stop the VM"


def test_autostart_reports_failure_when_state_did_not_change(fake, capsys, monkeypatch):
    real = fake.sh
    monkeypatch.setattr(sv, "sh", lambda cmd, **kw: _R() if cmd[1] == "disable" else real(cmd, **kw))  # disable "succeeds" but has no effect
    with pytest.raises(SystemExit):
        act("docker", "autostart", "off")
    assert "tidak berubah" in capsys.readouterr().err


@pytest.mark.parametrize(
    "line,want",
    [('\t"com.macminiops.colima" => disabled', True), ('\t"com.macminiops.colima" => enabled', False), ('\t"com.macminiops.colima" => true', True), ('\t"com.macminiops.colima" => false', False)],
)
def test_launchd_disabled_reads_both_output_formats(monkeypatch, line, want):
    """Old macOS writes `=> true/false`, the new one `=> disabled/enabled`. Reading it wrong = the Docker autostart switch shows on although it is off."""
    monkeypatch.setattr(sv, "sh", lambda cmd, **kw: _R(0, "disabled services = {\n" + line + '\n\t"com.macminiops.colima2" => disabled\n}\n'))
    assert sv.launchd_disabled("com.macminiops.colima") is want


def test_launchd_disabled_does_not_match_label_prefix(monkeypatch):
    monkeypatch.setattr(sv, "sh", lambda cmd, **kw: _R(0, 'disabled services = {\n\t"com.macminiops.colima-lama" => disabled\n}\n'))
    assert sv.launchd_disabled("com.macminiops.colima") is False


# ---------------------------------------------------------------- status from port/socket


def test_brew_that_cannot_be_started_leaves_the_state_unknown(monkeypatch):
    """The installation health goes on with the other checks; it used to stop there without showing anything."""

    def refuse(cmd, **kw):
        raise PermissionError(1, "Operation not permitted", cmd[0])

    monkeypatch.setattr(sv, "sh", refuse)
    assert sv.brew_status() == {}
    assert sv.switched_off(sv.BY_ID["redis"]) is False


def _snap(monkeypatch, tmp_path, up, brew_status="[]", versions="nginx 1.0\nredis 8.0\nmailpit 1.2\n"):
    monkeypatch.setattr(sv, "LAUNCH", tmp_path)
    monkeypatch.setattr(sv, "probe", up)

    def sh(cmd, **kw):
        if cmd[1:3] == ["list", "--versions"]:
            return _R(0, versions)
        if cmd[1:3] == ["services", "list"]:
            return _R(0, brew_status)
        return _R(1)

    monkeypatch.setattr(sv, "sh", sh)
    return {r["id"]: r for r in sv.snapshot()}


def test_state_comes_from_the_socket_not_from_brew_or_launchd(monkeypatch, tmp_path):
    """brew says "started" but the port does not answer = stopped; brew says "none" but the port answers = running."""
    (tmp_path / "com.macminiops.mariadb.plist").write_text("x")
    rows = _snap(monkeypatch, tmp_path, lambda c: c["id"] == "redis", '[{"name":"nginx","status":"started"},{"name":"redis","status":"none"},{"name":"mailpit","status":"error"}]')
    assert rows["nginx"]["state"] == "stopped" and rows["redis"]["state"] == "running" and rows["mailpit"]["state"] == "error"
    assert rows["mariadb"]["state"] == "stopped", "launchd: plist exists but the port is closed = stopped"
    assert rows["memcached"]["state"] == "not_installed" and rows["memcached"]["autostart"] is None


def test_probe_uses_port_then_socket_then_process(monkeypatch):
    seen = []
    monkeypatch.setattr(sv, "tcp_ok", lambda p: seen.append(("tcp", p)) or True)
    monkeypatch.setattr(sv, "unix_ok", lambda p: seen.append(("unix", p)) or True)
    monkeypatch.setattr(sv, "sh", lambda cmd, **kw: seen.append(("proc", cmd[-1])) or _R())
    for c in sv.CATALOG:
        seen.clear()
        assert sv.probe(c) is True
        kind = "tcp" if c["port"] else "unix" if c["sock"] else "proc"
        assert [s[0] for s in seen] == [kind], c["id"]
    assert all(c["port"] or c["sock"] or c["proc"] for c in sv.CATALOG), "every service needs a way to prove that it is alive"


def test_real_socket_probes(tmp_path):
    import socket

    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    port = s.getsockname()[1]
    assert sv.tcp_ok(port) is True
    s.close()
    assert sv.tcp_ok(port) is False
    assert sv.unix_ok(str(tmp_path / "tidak-ada.sock")) is False


def test_uncontrollable_and_unknown_services_are_refused(fake, capsys):
    for sid in ("panel", "dnsmasq"):
        for action in ("start", "stop", "restart"):
            with pytest.raises(SystemExit):
                act(sid, action)
    with pytest.raises(SystemExit):
        act("tidak-ada", "start")
    assert not [x for x in fake.calls if x[0] == sv.BREW or x[1] in ("bootstrap", "bootout")]


def test_not_installed_service_is_refused_before_any_command(fake, monkeypatch):
    monkeypatch.setattr(sv, "snapshot_one", lambda c: (False,))
    for sid in ("nginx", "mariadb", "docker"):
        with pytest.raises(SystemExit):
            act(sid, "start")
    assert fake.calls == []


def test_action_that_does_not_take_effect_is_a_failure(fake, capsys, monkeypatch):
    """The command is accepted but the port never comes up (or never goes down): exits with something other than 0, not "OK"."""
    monkeypatch.setattr(sv, "probe", lambda c: False)
    with pytest.raises(SystemExit) as e:
        act("redis", "start")
    assert e.value.code == 1 and "belum berjalan" in capsys.readouterr().err
    monkeypatch.setattr(sv, "probe", lambda c: True)
    with pytest.raises(SystemExit):
        act("redis", "stop")
    assert "masih berjalan" in capsys.readouterr().err


def test_failed_command_is_reported_with_its_message(fake, capsys, monkeypatch):
    monkeypatch.setattr(sv, "sh", lambda cmd, **kw: _R(1, "", "Error: Formula `redis` is not installed."))
    with pytest.raises(SystemExit):
        act("redis", "restart")
    assert "is not installed" in capsys.readouterr().err


# ---------------------------------------------------------------- a port that belongs to somebody else


def jobs(**pids):
    """What `launchctl print gui/<uid>` looks like, with these jobs."""
    rows = "".join(f"\t\t{pid:8}      - \t{label.replace('__', '.')}\n" for label, pid in pids.items())
    return "gui/501 = {\n\ttype = login\n\tservices = {\n" + rows + "\t}\n\tunmanaged processes = {\n\t\t  4242      - \tsh.brew.redis\n\t}\n}\n"


@pytest.fixture
def held(fake, monkeypatch):
    """The port of every service answers. `held.jobs` = the jobs launchd reports, `held.who` = what lsof says about the port."""
    real, fake.jobs, fake.who = fake.sh, jobs(com__example=1), dict(name="DBngin", cmd="redis-server", pid=42, path="")
    monkeypatch.setattr(sv, "sh", lambda cmd, **kw: _R(0, fake.jobs) if [str(x) for x in cmd] == ["/bin/launchctl", "print", f"gui/{sv.UID}"] else real(cmd, **kw))
    monkeypatch.setattr(sv.preflight, "port_user", lambda port: fake.who)
    fake.up = True
    return fake


@pytest.mark.parametrize("sid, action", [("redis", "start"), ("redis", "restart"), ("mariadb", "start"), ("mailpit", "start")])
def test_a_port_held_by_another_program_is_named_and_nothing_is_started(held, capsys, sid, action):
    with pytest.raises(SystemExit):
        act(sid, action)
    err = capsys.readouterr().err
    assert "DBngin (PID 42)" in err and str(sv.BY_ID[sid]["port"]) in err and "OK" not in err
    assert not [x for x in held.calls if x[-1].endswith(sv.BY_ID[sid]["name"]) and x[1:2] != ["print-disabled"]], "nothing may be started"


def test_a_port_held_by_another_account_says_how_to_find_the_name(held, capsys):
    held.who = dict(name="", cmd="", pid=None, path="")
    with pytest.raises(SystemExit):
        act("redis", "start")
    assert "sudo lsof -nP -iTCP:6379" in capsys.readouterr().err


@pytest.mark.parametrize("label", ["sh__brew__redis", "homebrew__mxcl__redis"])
def test_starting_a_service_that_already_runs_is_still_fine(held, capsys, label):
    held.jobs = jobs(**{label: 1013})
    act("redis", "start")
    assert "OK" in capsys.readouterr().out


def test_the_list_only_calls_a_service_running_when_it_is_its_own_process(held, monkeypatch):
    monkeypatch.setattr(sv, "brew_versions", lambda: {"redis": "8", "mailpit": "1"})
    monkeypatch.setattr(sv, "brew_status", lambda: {})
    held.jobs = jobs(sh__brew__mailpit=997, sh__brew__redis=0)
    state = {r["id"]: r["state"] for r in sv.snapshot()}
    assert state["mailpit"] == "running" and state["redis"] == "stopped"
    held.jobs = ""  # launchd does not answer: no guess
    assert {r["id"]: r["state"] for r in sv.snapshot()}["redis"] == "running"
