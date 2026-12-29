"""`macpanel app install menubar` and `remove`: only our own app is ever touched, and the choices of the user survive an update."""

import argparse
import plistlib
import subprocess

import pytest
from labcli import launchd, menubar, services, setup, updatecheck


def make_app(path, ident=menubar.LABEL, version="v1.10.0", text="new"):
    (path / "Contents/MacOS").mkdir(parents=True)
    (path / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": ident, "MacPanelVersion": version}))
    (path / "Contents/MacOS/MacPanel").write_text(text)
    return path


@pytest.fixture
def mac(tmp_path, monkeypatch):
    """A home folder, a launchd that remembers its calls, and a builder that fails unless a test allows it."""
    m = argparse.Namespace(home=tmp_path, calls=[], loaded=False, running=False, bootstrap=0, build=None)
    monkeypatch.setattr(menubar, "APP", tmp_path / "Applications/MacPanel.app")
    monkeypatch.setattr(menubar, "AGENT", tmp_path / "Library/LaunchAgents/com.macminiops.menubar.plist")
    monkeypatch.setattr(menubar, "CONFIG", tmp_path / ".config/macminiops")
    monkeypatch.setattr(menubar, "OFFERED", tmp_path / ".config/macminiops/menubar-offered")
    monkeypatch.setattr(menubar, "OWN_FILES", (tmp_path / ".config/macminiops/menubar.json", tmp_path / "Library/Preferences/com.macminiops.menubar.plist"))
    monkeypatch.setattr(menubar, "REPO", tmp_path / "repo")
    monkeypatch.setattr(menubar, "READY", tmp_path / "repo/MacPanel.app")
    monkeypatch.setattr(updatecheck, "read_version", lambda *a: "v1.10.0")
    monkeypatch.setattr(menubar, "signed", lambda app: True)

    def lc(*a):
        m.calls.append(a[0])
        if a[0] == "print":
            return subprocess.CompletedProcess(a, 0 if m.loaded else 113, "state = running\n" if m.running else "state = not running\n", "")
        if a[0] == "bootout":
            m.loaded = m.running = False
        if a[0] == "bootstrap":
            assert plistlib.loads(menubar.AGENT.read_bytes())["Label"] == menubar.LABEL
            m.loaded = not m.bootstrap
            return subprocess.CompletedProcess(a, m.bootstrap, "", "no GUI session")
        return subprocess.CompletedProcess(a, 0, "", "")

    def run(cmd, **k):
        assert cmd[1].endswith("build-menubar.sh"), cmd
        if not m.build:
            return subprocess.CompletedProcess(cmd, 1, "", "swiftc: SDK is broken")
        make_app(menubar.Path(cmd[2]) / "MacPanel.app", text="built")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(menubar, "lc", lc)
    monkeypatch.setattr(menubar.subprocess, "run", run)
    make_app(menubar.READY)
    return m


def text():
    return (menubar.APP / "Contents/MacOS/MacPanel").read_text()


def agent():
    return plistlib.loads(menubar.AGENT.read_bytes())


def test_install_from_the_package(mac, capsys):
    menubar.install()
    assert text() == "new"
    assert agent()["ProgramArguments"] == [str(menubar.APP / "Contents/MacOS/MacPanel")]
    assert agent()["RunAtLoad"] is True and "KeepAlive" not in agent(), "Quit has to stay quit"
    assert mac.calls[-1] == "bootstrap" and menubar.OFFERED.exists()
    assert "OK: aplikasi menu bar v1.10.0 terpasang" in capsys.readouterr().out
    assert [p.name for p in menubar.APP.parent.iterdir()] == ["MacPanel.app"], "no copies stay behind"


def test_replacing_unloads_first(mac):
    menubar.install()
    make_app(mac.home / "x", text="newer")
    menubar.shutil.rmtree(menubar.READY)
    (mac.home / "x").rename(menubar.READY)
    mac.calls.clear()
    mac.running = True
    order = []
    real = menubar.put_in_place
    menubar.put_in_place, saved = (lambda app: (order.extend(mac.calls), real(app))), menubar.put_in_place
    try:
        menubar.install()
    finally:
        menubar.put_in_place = saved
    assert "bootout" in order and "bootstrap" not in order, "macOS kills a program that was replaced under a loaded agent"
    assert text() == "newer"


@pytest.mark.parametrize("kind", ["app", "folder", "file", "link"])
def test_an_app_of_somebody_else_is_never_touched(mac, capsys, kind):
    menubar.APP.parent.mkdir()
    other = mac.home / "elsewhere"
    if kind == "app":
        make_app(menubar.APP, ident="com.example.macpanel", text="theirs")
    elif kind == "folder":
        menubar.APP.mkdir()
    elif kind == "file":
        menubar.APP.write_text("theirs")
    else:
        make_app(other, text="theirs")
        menubar.APP.symlink_to(other)
    before = menubar.APP.lstat()
    for act in ("install", "remove"):
        with pytest.raises(SystemExit):
            menubar.app(act)
        assert "milik aplikasi lain" in capsys.readouterr().err
    after = menubar.APP.lstat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    assert not menubar.AGENT.exists() and mac.calls == []
    assert menubar.refresh() == "" and mac.calls == [], "an update leaves it alone as well"
    if kind in ("app", "link"):
        assert text() == "theirs"


def test_built_here_when_there_is_no_package(mac, capsys):
    menubar.shutil.rmtree(menubar.READY)
    with pytest.raises(SystemExit) as e:
        menubar.app("install")
    err = capsys.readouterr().err
    assert e.value.code == 1 and "Panel tetap berjalan" in err and "xcode-select --install" in err and "SDK is broken" in err
    assert not menubar.APP.exists() and not menubar.AGENT.exists() and mac.calls == [], "a build that failed changes nothing"
    mac.build = True
    menubar.install()
    assert text() == "built"


@pytest.mark.parametrize("wrong", ["version", "id", "signature"])
def test_an_app_next_to_the_panel_that_is_not_right_is_not_used(mac, monkeypatch, wrong):
    menubar.shutil.rmtree(menubar.READY)
    make_app(menubar.READY, ident="com.example.x" if wrong == "id" else menubar.LABEL, version="v1.9.9" if wrong == "version" else "v1.10.0")
    if wrong == "signature":
        monkeypatch.setattr(menubar, "signed", lambda app: app != menubar.READY)
    mac.build = True
    menubar.install()
    assert text() == "built"


def test_without_a_screen_it_is_installed_for_the_next_login(mac, capsys):
    mac.bootstrap = 5
    menubar.install()
    assert text() == "new" and "setelah Anda login lagi" in capsys.readouterr().out


def test_remove_takes_everything_of_ours(mac, capsys):
    menubar.install()
    for f in menubar.OWN_FILES:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x")
    menubar.remove()
    assert not menubar.APP.exists() and not menubar.AGENT.exists() and not any(f.exists() for f in menubar.OWN_FILES)
    assert not mac.loaded and menubar.OFFERED.exists(), "removed on purpose: the panel does not offer it again"
    menubar.remove()
    assert "belum terpasang" in capsys.readouterr().out


def set_version(v):
    p = menubar.APP / "Contents/Info.plist"
    p.write_bytes(plistlib.dumps({**plistlib.loads(p.read_bytes()), "MacPanelVersion": v}))


def test_an_update_only_updates_what_is_there(mac):
    assert menubar.refresh() == "" and not menubar.APP.exists() and mac.calls == [], "never installed by itself"
    menubar.install()
    mac.calls.clear()
    assert menubar.refresh() == "" and mac.calls == [], "the same version"
    set_version("v1.9.9")
    assert menubar.refresh() == ""
    assert menubar.info(menubar.APP)["MacPanelVersion"] == "v1.10.0"


def test_an_update_keeps_open_at_login(mac):
    menubar.install()
    menubar.AGENT.write_bytes(plistlib.dumps({**agent(), "RunAtLoad": False}))
    for running in (True, False):
        set_version("v1.9.9")
        mac.calls.clear()
        mac.running, mac.loaded = running, True
        menubar.refresh()
        assert agent()["RunAtLoad"] is False
        assert ("kickstart" in mac.calls) is running, "opened again only when it was open"


def test_an_update_that_cannot_build_it_goes_on(mac, monkeypatch, capsys):
    menubar.install()
    menubar.shutil.rmtree(menubar.READY)
    set_version("v1.9.9")
    (menubar.APP / "Contents/MacOS/MacPanel").write_text("old")
    for name in ("panel_site", "jobs_via_panel", "refresh_panel_jobs", "ensure_agent"):
        monkeypatch.setattr(setup, name, lambda *a: None)
    setup.upgrade()
    assert "aplikasi menu bar tetap versi lama" in capsys.readouterr().out
    assert text() == "old" and agent()["RunAtLoad"] is True


def test_lab_app_reaches_it(mac, monkeypatch, capsys):
    monkeypatch.setattr(services, "snapshot", lambda: [])
    services.app(argparse.Namespace(act="list"))
    services.app(argparse.Namespace(act="install", id="menubar"))
    services.app(argparse.Namespace(act="list"))
    out = capsys.readouterr().out.splitlines()
    assert out[0].split() == ["menubar", "belum"] and out[-1].split() == ["menubar", "terpasang", "v1.10.0"]
    assert launchd.read_plist(menubar.AGENT)["Label"] == menubar.LABEL
