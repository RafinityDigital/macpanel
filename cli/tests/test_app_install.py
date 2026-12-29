"""`macpanel app install|remove`: an installation that fails halfway must be repeatable, a removal that fails must not end in "OK", and the messages must match what
was really removed. Every command is faked; no real package, VM, or LaunchAgent is touched."""

import argparse
import contextlib
from types import SimpleNamespace

import pytest
from labcli import dockerloc, pkglock
from labcli import services as sv


class Mesin:
    def __init__(self, tmp):
        self.tmp = tmp
        self.calls, self.gagal = [], set()  # `gagal`: pieces of argv that exit 1
        self.terpasang = {}

    def rc(self, c):
        return 1 if any(g in " ".join(c) for g in self.gagal) else 0

    def sh(self, cmd, **kw):
        c = [str(x) for x in cmd]
        self.calls.append(c)
        rc = self.rc(c)
        if c[1:2] == ["delete"] and not rc:  # like colima 0.10: the VM is deleted, the data disk is NOT (needs --data)
            for d in (sv.DK_VM / "x", sv.DK_VM):
                d.unlink(missing_ok=True) if d.name == "x" else d.exists() and d.rmdir()
        return SimpleNamespace(returncode=rc, stdout="", stderr="galat tiruan" if rc else "")

    def stream(self, cmd, **kw):
        c = [str(x) for x in cmd]
        self.calls.append(c)
        rc = self.rc(c)
        if "--prefix" in c and not rc:
            cli = sv.NR_DIR / "node_modules/9router/cli.js"
            cli.parent.mkdir(parents=True, exist_ok=True)
            cli.write_text("x")
        if c[0].endswith("addsite.sh") and not rc:
            conf = sv.SITES_DIR / "9router.conf"
            conf.unlink(missing_ok=True) if "--remove" in c else conf.write_text("x")
        if c[1:2] == ["install"] and "--prefix" not in c and not rc:
            self.terpasang.update({n: "1.0" for n in c[2:]})
        if c[1:2] == ["uninstall"] and not rc:
            for n in c[2:]:
                self.terpasang.pop(n, None)
        return rc

    def n(self, *frag):
        return [c for c in self.calls if all(f in c for f in frag)]


@pytest.fixture
def mesin(tmp_path, monkeypatch):
    m = Mesin(tmp_path)
    root = tmp_path / "MacPanel"
    for k, v in {
        "HOME": tmp_path,
        "ROOT": root,
        "LAUNCH": tmp_path / "agents",
        "SITES_DIR": tmp_path / "sites",
        "NR_DIR": root / "server/apps/9router",
        "NR_NODE": tmp_path / "node",
        "NR_NPM": tmp_path / "npm",
        "DK_COLIMA": tmp_path / "bin/colima",
        "DK_VM": tmp_path / ".colima/_lima/colima",
    }.items():
        monkeypatch.setattr(sv, k, v)
    for d in ("agents", "sites", "bin", ".colima/_lima/_disks"):
        (tmp_path / d).mkdir(parents=True)
    for f in ("node", "npm", "bin/colima"):
        (tmp_path / f).write_text("x")
    monkeypatch.setattr(sv, "sh", m.sh)
    monkeypatch.setattr(sv, "stream", m.stream)
    monkeypatch.setattr(sv, "brew_versions", lambda: dict(m.terpasang))
    monkeypatch.setattr(sv, "tld", lambda: "contoh")
    monkeypatch.setattr(dockerloc, "LINK", tmp_path / ".colima/_lima/_disks/colima")
    monkeypatch.setattr(pkglock, "PATH", tmp_path / "update.lock")
    return m


def app(act, sid):
    sv.app(argparse.Namespace(act=act, id=sid))


BREW_APPS = [c["id"] for c in sv.CATALOG if c["optional"] and c["kind"] == "brew" and c["id"] != "cloudflared"]


@pytest.mark.parametrize("sid", BREW_APPS)
def test_brew_app_install_and_remove(mesin, capsys, sid):
    name = sv.BY_ID[sid]["name"]
    app("install", sid)
    assert name in mesin.terpasang
    n = len(mesin.calls)
    app("install", sid)
    assert len(mesin.calls) == n and "sudah terpasang" in capsys.readouterr().out
    app("remove", sid)
    assert name not in mesin.terpasang
    tail = mesin.calls[-2:]
    assert tail[0][1:] == ["services", "stop", name] and tail[1][1:] == ["uninstall", name], "it should be stopped first, only then removed"
    app("remove", sid)
    assert "belum terpasang" in capsys.readouterr().out


@pytest.mark.parametrize("sid", [*BREW_APPS, "docker"])
@pytest.mark.parametrize("act", ["install", "remove"])
def test_failed_brew_command_is_a_failure(mesin, sid, act):
    mesin.gagal.add("brew install" if act == "install" else "brew uninstall")
    if act == "remove":
        mesin.terpasang.update({sv.BY_ID[sid]["name"]: "1.0", "colima": "1.0"})
    with pytest.raises(SystemExit) as e:
        app(act, sid)
    assert e.value.code == 1


def test_unknown_app_is_refused(mesin):
    for sid in ("nginx", "redis", "../x"):
        with pytest.raises(SystemExit):
            app("remove", sid)
    assert mesin.calls == [], "a core service is not an optional app"


@pytest.mark.parametrize("act,sid", [("install", "memcached"), ("remove", "memcached"), ("install", "docker"), ("remove", "docker")])
def test_package_changes_share_one_lock_with_updates(mesin, act, sid, capsys):
    """Automatic updates and `macpanel update apply` hold the same lock; a brew that runs at the same time would upset their plans."""
    mesin.terpasang.update({"colima": "1.0"} if act == "remove" else {})
    if act == "remove":
        mesin.terpasang["memcached"] = "1.0"
    with pkglock.hold("update wget"), pytest.raises(SystemExit):
        app(act, sid)
    assert "pekerjaan paket lain sedang berjalan (update wget)" in capsys.readouterr().err
    assert mesin.calls == []


# ---------------------------------------------------------------- 9Router


def test_9router_failed_site_does_not_block_the_next_attempt(mesin, capsys):
    mesin.gagal.add("addsite.sh")
    with pytest.raises(SystemExit):
        app("install", "9router")
    plist = sv.LAUNCH / f"{sv.NR_LABEL}.plist"
    assert not plist.exists(), "plist = the 'installed' mark: it must not exist while the installation is not finished"
    mesin.gagal.clear()
    app("install", "9router")
    out = capsys.readouterr().out
    assert plist.exists() and (sv.SITES_DIR / "9router.conf").exists() and "OK: 9Router terpasang" in out
    assert "https://9router.contoh" in out and "9router.lab" not in out, "the domain suffix should be read from the machine"


def test_9router_installed_before_without_a_site_gets_its_site(mesin):
    app("install", "9router")
    (sv.SITES_DIR / "9router.conf").unlink()  # the state an old version left behind: the plist exists, the site does not
    app("install", "9router")
    assert (sv.SITES_DIR / "9router.conf").exists()


def test_9router_paused_site_counts_as_present(mesin, capsys):
    app("install", "9router")
    (sv.SITES_DIR / "9router.conf").rename(sv.SITES_DIR / "9router.conf.disabled")
    n = len(mesin.calls)
    app("install", "9router")
    assert len(mesin.calls) == n and "sudah terpasang" in capsys.readouterr().out


def test_9router_remove_reports_a_site_that_could_not_be_removed(mesin, capsys):
    app("install", "9router")
    mesin.gagal.add("--remove")
    with pytest.raises(SystemExit) as e:
        app("remove", "9router")
    o = capsys.readouterr()
    assert e.value.code == 1 and "situs 9router.contoh" in o.err and "OK: 9Router dihapus" not in o.out


def test_9router_remove_leaves_nothing_behind_except_account_data(mesin, capsys):
    app("install", "9router")
    app("remove", "9router")
    assert not sv.NR_DIR.exists() and not list(sv.LAUNCH.iterdir()) and not list(sv.SITES_DIR.iterdir())
    assert (mesin.tmp / ".9router").is_dir() and "TIDAK dihapus" in capsys.readouterr().out


# ---------------------------------------------------------------- Docker (Colima)


@pytest.fixture
def docker(mesin):
    mesin.terpasang.update(colima="0.10.3", docker="29", **{"docker-compose": "2"})
    (sv.LAUNCH / f"{sv.DK_LABEL}.plist").write_text("x")
    sv.DK_VM.mkdir(parents=True)
    (sv.DK_VM / "x").write_text("x")
    return mesin


def test_docker_remove_says_that_container_data_is_kept(docker, capsys):
    """colima >= 0.9: `colima delete` without --data leaves the data disk (images, volumes). The old message claimed that everything was deleted."""
    ext = docker.tmp / "Volumes/SSD/colima/_disks/colima"
    ext.mkdir(parents=True)
    dockerloc.LINK.symlink_to(ext)
    app("remove", "docker")
    out = capsys.readouterr().out
    assert "semua container/image di dalamnya" not in out
    assert str(ext) in out and "TIDAK dihapus" in out
    assert ext.is_dir() and not docker.terpasang


def test_docker_remove_without_data_disk_keeps_the_known_message(docker, capsys):
    app("remove", "docker")
    assert "OK: Docker (Colima) dihapus, termasuk VM dan semua container/image di dalamnya." in capsys.readouterr().out


def test_docker_remove_stops_when_the_vm_could_not_be_deleted(docker, capsys):
    docker.gagal.add("delete --force")
    with pytest.raises(SystemExit) as e:
        app("remove", "docker")
    o = capsys.readouterr()
    assert e.value.code == 1 and "VM Docker gagal dihapus" in o.err and "OK" not in o.out
    assert docker.terpasang and not docker.n("uninstall"), "without the colima binary the VM can no longer be deleted"
    assert (sv.LAUNCH / f"{sv.DK_LABEL}.plist").exists(), "it should still be shown as installed so that it can be tried again"
    docker.gagal.clear()
    with contextlib.suppress(SystemExit):
        app("remove", "docker")
    assert not docker.terpasang
