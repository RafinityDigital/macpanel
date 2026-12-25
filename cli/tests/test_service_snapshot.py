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


def test_versions_dibaca_sekali_dan_brew_services_dilewati_bila_semua_hidup(monkeypatch):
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


def test_brew_services_dibaca_sekali_saja_bila_ada_layanan_mati(monkeypatch):
    calls = []
    monkeypatch.setattr(services, "sh", _fake(calls, '[{"name":"nginx","status":"error"}]'))
    monkeypatch.setattr(services, "probe", lambda c: False)
    rows = services.snapshot()
    assert len(_brew(calls, "services", "list")) == 1
    assert next(r for r in rows if r["id"] == "nginx")["state"] == "error"
