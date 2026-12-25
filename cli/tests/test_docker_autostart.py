"""The autostart switch of Colima. launchd is replaced by a fake; how `disable` behaves on a running job was proven on the real launchd."""

import pytest
from labcli import services as sv


class _R:
    def __init__(self, out="", rc=0):
        self.stdout, self.stderr, self.returncode = out, "", rc


class Launchd:
    """Fake launchd: disabled persists, bootstrap is refused while disabled, disable does not stop a job that is already running."""

    def __init__(self, disabled=True):
        self.disabled, self.loaded, self.calls = disabled, False, []

    def sh(self, cmd, **kw):
        self.calls.append(list(cmd))
        c = cmd[1:] if cmd[0].endswith("launchctl") else None
        if cmd[0] == "/opt/homebrew/bin/colima":
            self.loaded = False if cmd[1] == "stop" else self.loaded
            return _R()
        if c and c[0] == "print-disabled":
            return _R(f'disabled services = {{\n\t"{sv.DK_LABEL}" => {"disabled" if self.disabled else "enabled"}\n}}\n')
        if c and c[0] in ("enable", "disable"):
            self.disabled = c[0] == "disable"
            return _R()
        if c and c[0] == "bootstrap":
            if self.disabled:
                return _R("", 5)
            self.loaded = True
            return _R()
        if c and c[0] == "bootout":
            self.loaded = False
            return _R()
        if c and c[0] == "print":
            return _R("", 0 if self.loaded else 113)
        return _R("", 1)


@pytest.fixture
def ld(monkeypatch, tmp_path):
    ld = Launchd()
    (tmp_path / f"{sv.DK_LABEL}.plist").write_text("x")
    monkeypatch.setattr(sv, "LAUNCH", tmp_path)
    monkeypatch.setattr(sv, "sh", ld.sh)
    monkeypatch.setattr(sv, "snapshot_one", lambda c: (True, ""))
    monkeypatch.setattr(sv, "probe", lambda c: ld.loaded)
    monkeypatch.setattr(sv.time, "sleep", lambda s: None)
    return ld


class A:
    def __init__(self, act, id="docker", value=None):
        self.act, self.id, self.value, self.json = act, id, value, False


def test_autostart_off_start_leaves_job_running_but_disabled_for_next_reboot(ld):
    assert ld.disabled
    sv.service(A("start"))
    assert ld.loaded, "Colima must be running after start"
    assert ld.disabled, "autostart off: after start it should stay disabled so that it does not come up by itself at reboot"


def test_autostart_on_start_and_stop_never_disable(ld):
    ld.disabled = False
    sv.service(A("start"))
    assert ld.loaded and not ld.disabled
    sv.service(A("stop"))
    assert not ld.loaded and not ld.disabled, "autostart on: stop should only turn it off for now, not remove autostart"


def test_autostart_off_stop_keeps_it_disabled(ld):
    sv.service(A("start"))
    sv.service(A("stop"))
    assert not ld.loaded and ld.disabled


def test_restart_respects_autostart_both_ways(ld):
    sv.service(A("start"))
    sv.service(A("restart"))
    assert ld.loaded and ld.disabled
    ld.disabled = False
    sv.service(A("restart"))
    assert ld.loaded and not ld.disabled


def test_failed_bootstrap_still_restores_disabled(ld, monkeypatch):
    orig = ld.sh

    def failing(cmd, **kw):
        if cmd[0].endswith("launchctl") and cmd[1] == "bootstrap":
            ld.calls.append(list(cmd))
            return _R("", 5)
        return orig(cmd, **kw)

    monkeypatch.setattr(sv, "sh", failing)
    with pytest.raises(SystemExit):
        sv.service(A("start"))
    assert ld.disabled, "a failed start must not leave autostart on"


@pytest.mark.parametrize("value,want", [("on", False), ("off", True)])
def test_autostart_command_toggles_without_touching_the_vm(ld, value, want, capsys):
    ld.disabled = not want
    ld.loaded = True
    sv.service(A("autostart", value="on" if value == "on" else "off"))
    assert ld.disabled is want and ld.loaded, "only the switch should change; the VM must not be stopped or started"
    assert capsys.readouterr().out.strip() == value
    assert not [c for c in ld.calls if c[1:2] in (["bootstrap"], ["bootout"]) or c[0].endswith("colima")]


def test_autostart_status_reads_only(ld, capsys):
    sv.service(A("autostart", value="status"))
    assert capsys.readouterr().out.strip() == "off"
    assert not [c for c in ld.calls if c[1:2] in (["enable"], ["disable"])]


def test_autostart_refused_for_other_services_and_when_not_installed(ld, monkeypatch, tmp_path):
    with pytest.raises(SystemExit):
        sv.service(A("autostart", id="redis", value="on"))
    (tmp_path / f"{sv.DK_LABEL}.plist").unlink()
    monkeypatch.setattr(sv, "snapshot_one", lambda c: (False, ""))
    with pytest.raises(SystemExit):
        sv.service(A("autostart", value="on"))


def test_failed_toggle_is_reported_not_hidden(ld, monkeypatch):
    monkeypatch.setattr(sv, "sh", lambda cmd, **kw: _R('disabled services = {\n\t"%s" => disabled\n}\n' % sv.DK_LABEL) if cmd[1] == "print-disabled" else _R())
    with pytest.raises(SystemExit):
        sv.service(A("autostart", value="on"))


def test_row_exposes_autostart_only_for_docker(ld, monkeypatch):
    monkeypatch.setattr(sv, "brew_versions", lambda: {})
    rows = {r["id"]: r for r in sv.snapshot()}
    assert rows["docker"]["autostart"] is False
    assert all(r["autostart"] is None for k, r in rows.items() if k != "docker")
    ld.disabled = False
    assert {r["id"]: r for r in sv.snapshot()}["docker"]["autostart"] is True


def test_launchd_disabled_parses_missing_as_enabled(monkeypatch):
    monkeypatch.setattr(sv, "sh", lambda cmd, **kw: _R('disabled services = {\n\t"other" => disabled\n}\n'))
    assert sv.launchd_disabled(sv.DK_LABEL) is False


@pytest.mark.parametrize("act", ["restart", "start", "stop"])
def test_brew_service_actions_do_not_touch_docker_autostart_logic(monkeypatch, act):
    """Regression: brew services (MySQL etc.) used to fail with 'UnboundLocalError: manual' because the Docker variable was set only in the launchd branch."""
    calls = []
    up = act != "stop"
    monkeypatch.setattr(sv, "sh", lambda cmd, **kw: calls.append(list(cmd)) or _R())
    monkeypatch.setattr(sv, "snapshot_one", lambda c: (True, ""))
    monkeypatch.setattr(sv, "probe", lambda c: up)
    monkeypatch.setattr(sv.time, "sleep", lambda s: None)
    brew = next(c for c in sv.CATALOG if c["kind"] == "brew" and c["id"].startswith("mysql"))
    sv.service(A(act, id=brew["id"]))
    calls = [c for c in calls if c[2] != "list" and c[1] != "print"]  # what only reads: is it stopped, and whose process is it
    assert calls and calls[0][1:3] == ["services", act]
    assert not any("launchctl" in c[0] for c in calls)
