"""The service list opens every time the Apps page loads, so the number of `brew` subprocesses decides how long that takes."""

from labcli import services


class _R:
    def __init__(self, out="", rc=0):
        self.stdout, self.returncode = out, rc


def _fake(calls, status_out="[]"):
    def sh(cmd, **kw):
        calls.append(list(cmd))
        if cmd[1:3] == ["list", "--versions"]:
            return _R("nginx 1.0\nmariadb@11.8 11.8.1\ndocker 29.0\n")
        if cmd[1:3] == ["services", "list"]:
            return _R(status_out)
        return _R("", 1)

    return sh


def _brew(calls, *what):
    return [c for c in calls if c[1:3] == list(what)]


def test_versions_are_read_once_and_brew_services_is_skipped_when_everything_runs(monkeypatch):
    calls = []
    monkeypatch.setattr(services, "sh", _fake(calls))
    monkeypatch.setattr(services, "probe", lambda c: True)
    monkeypatch.setattr(services, "launchd_loaded", lambda label: True)
    rows = services.snapshot()
    assert rows and all(r["state"] in ("running", "not_installed") for r in rows)
    assert len(_brew(calls, "list", "--versions")) == 1, "brew list was called more than once (mariadb/docker calls it again)"
    assert _brew(calls, "services", "list") == [], "brew services was read although all services respond"


def test_a_locked_dnsmasq_is_shown_with_its_own_version_even_without_the_package(monkeypatch):
    """What runs is the copy in the root folder, so Homebrew says nothing about it. Found by its port: another resolver may be called dnsmasq too."""
    monkeypatch.setattr(services, "sh", _fake([]))
    monkeypatch.setattr(services, "probe", lambda c: c["port"] == 53)

    def row():
        r = next(r for r in services.snapshot() if r["id"] == "dnsmasq")
        return r["state"], r["version"], r["ctl"]

    assert row() == ("not_installed", "", False)
    folder = services.dnslock.DIR
    folder.mkdir(parents=True)
    (folder / "apply.sh").write_text("")
    (folder / "dnsmasq.version").write_text("2.93\n")
    assert row() == ("running", "2.93", False)


def test_brew_services_is_read_only_once_when_a_service_is_down(monkeypatch):
    calls = []
    monkeypatch.setattr(services, "sh", _fake(calls, '[{"name":"nginx","status":"error"}]'))
    monkeypatch.setattr(services, "probe", lambda c: False)
    rows = services.snapshot()
    assert len(_brew(calls, "services", "list")) == 1
    assert next(r for r in rows if r["id"] == "nginx")["state"] == "error"


def test_only_a_service_that_stop_turned_off_is_off(monkeypatch, tmp_path):
    """The panel raises an alert for a core service that is down, unless its owner turned it off."""
    brew = '[{"name":"nginx","status":"none"},{"name":"redis","status":"started"},{"name":"postgresql@17","status":"error"},{"name":"dnsmasq","status":"none"}]'
    kegs = "nginx 1.0\nredis 8.0\npostgresql@17 17.1\ndnsmasq 2.93\nmariadb@11.8 11.8.1\nmysql@8.4 8.4.1\n"

    def sh(cmd, **kw):
        if cmd[1:3] == ["list", "--versions"]:
            return _R(kegs)
        if cmd[1:3] == ["services", "list"]:
            return _R(brew)
        if cmd[1:2] == ["print-disabled"]:
            return _R(f'\t"{label["mariadb"]}" => disabled\n\t"{label["mysql"]}" => enabled\n')
        return _R("", 1)

    label = {c["id"]: c["name"] for c in services.CATALOG}
    monkeypatch.setattr(services, "sh", sh)
    monkeypatch.setattr(services, "launchd_loaded", lambda name: False)
    monkeypatch.setattr(services, "LAUNCH", tmp_path)
    for en in ("mariadb", "mysql"):
        (tmp_path / f"{label[en]}.plist").write_text("")

    monkeypatch.setattr(services, "probe", lambda c: False)
    rows = {r["id"]: r for r in services.snapshot()}
    assert {i: (rows[i]["state"], rows[i]["off"]) for i in ("nginx", "redis", "mariadb", "mysql", "dnsmasq")} == {
        "nginx": ("stopped", True),  # Stop in Homebrew
        "redis": ("stopped", False),  # Homebrew started it, but it does not answer
        "mariadb": ("stopped", True),  # Stop in launchd
        "mysql": ("stopped", False),  # not loaded, although nobody turned it off
        "dnsmasq": ("stopped", False),  # the panel has no Stop for it, so nobody turned it off here
    }
    assert [r["off"] for r in rows.values() if r["state"] in ("error", "not_installed")].count(True) == 0

    monkeypatch.setattr(services, "probe", lambda c: True)
    monkeypatch.setattr(services, "foreign", lambda c, pids: None)
    assert not any(r["off"] for r in services.snapshot()), "a service that runs is not off"
