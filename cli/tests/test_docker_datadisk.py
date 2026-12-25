"""Incident 2026-12-20: Docker was started before the SSD with Colima's data disk was mounted, and the failed start left an orphaned `limactl usernet` process
behind. launchd, ps, and kill are replaced by fakes; no real Colima/pkill is run."""

import os
import plistlib
import subprocess

import pytest
from labcli import dockerloc
from labcli import services as sv


class _R:
    def __init__(self, out="", rc=0):
        self.stdout, self.stderr, self.returncode = out, "", rc


@pytest.fixture
def ext(tmp_path, monkeypatch):
    """A data disk on an external disk (name not fixed, with spaces) through a symlink, as on a real machine."""
    vols = tmp_path / "Volumes"
    data = vols / "HDD - RA" / dockerloc.EXT_SUBDIR
    data.mkdir(parents=True)
    link = tmp_path / "disks" / "colima"
    link.parent.mkdir()
    link.symlink_to(data)
    mounted = {str(vols / "HDD - RA"): True}
    monkeypatch.setattr(dockerloc, "VOLUMES", vols)
    monkeypatch.setattr(dockerloc, "LINK", link)
    monkeypatch.setattr(dockerloc.os.path, "ismount", lambda p: mounted.get(str(p), False))
    return {"link": link, "data": data, "mounted": mounted, "vol": vols / "HDD - RA"}


def test_external_disk_mounted_is_ok(ext):
    assert dockerloc.datadisk_problem(ismount=lambda p: True) == ""


def test_external_disk_not_mounted_is_refused_with_disk_name_from_symlink(ext, err_code):
    msg = dockerloc.datadisk_problem(ismount=lambda p: False)
    assert "'HDD - RA'" in msg and "belum terpasang" in msg and "tidak dinyalakan" in msg
    # registered in the error catalog: an English UI shows its translation, not this text
    assert err_code(msg) == ("err.docker.data_disk_not_mounted", {"disk": "HDD - RA", "vol": str(ext["vol"])})


def test_unmounted_volume_with_leftover_folder_is_still_refused(ext):
    # the target exists (a leftover folder in /Volumes on the internal disk) but is not a mount point: still refused
    assert ext["data"].is_dir()
    assert dockerloc.datadisk_problem(ismount=lambda p: False)


def test_dangling_symlink_outside_volumes_is_refused(tmp_path, monkeypatch, err_code):
    link = tmp_path / "colima"
    link.symlink_to(tmp_path / "hilang/colima")
    monkeypatch.setattr(dockerloc, "VOLUMES", tmp_path / "Volumes")
    msg = dockerloc.datadisk_problem(link, ismount=lambda p: True)
    assert "tidak ditemukan" in msg
    assert err_code(msg) == ("err.docker.data_folder_not_found", {"path": str(tmp_path / "hilang/colima")})


def test_internal_or_fresh_install_is_allowed(tmp_path):
    d = tmp_path / "colima"
    assert dockerloc.datadisk_problem(d) == "", "never started before: Colima creates it itself"
    d.mkdir()
    assert dockerloc.datadisk_problem(d) == ""


class Fake:
    """Fake launchctl/colima/ps; records every command."""

    def __init__(self, ps=""):
        self.calls, self.loaded, self.ps, self.killed = [], False, ps, []

    def sh(self, cmd, **kw):
        self.calls.append(list(cmd))
        if cmd[0] == "/bin/ps":
            return _R(self.ps)
        c = cmd[1:] if cmd[0].endswith("launchctl") else None
        if c and c[0] == "print-disabled":
            return _R(f'"{sv.DK_LABEL}" => enabled\n')
        if c and c[0] == "bootstrap":
            self.loaded = True
        if c and c[0] == "bootout":
            self.loaded = False
        if c and c[0] == "print":
            return _R("", 0 if self.loaded else 113)
        return _R()


@pytest.fixture
def fake(monkeypatch, tmp_path):
    f = Fake()
    (tmp_path / f"{sv.DK_LABEL}.plist").write_bytes(plistlib.dumps(sv.dk_plist()))
    monkeypatch.setattr(sv, "LAUNCH", tmp_path)
    monkeypatch.setattr(sv, "sh", f.sh)
    monkeypatch.setattr(sv, "snapshot_one", lambda c: (True,))
    monkeypatch.setattr(sv, "probe", lambda c: f.loaded)
    monkeypatch.setattr(sv.time, "sleep", lambda s: None)
    monkeypatch.setattr(sv.os, "kill", lambda pid, sig: f.killed.append(pid))
    return f


class A:
    def __init__(self, act):
        self.act, self.id, self.value, self.json = act, "docker", None, False


@pytest.mark.parametrize("act", ["start", "restart"])
def test_start_refused_when_data_disk_unmounted_nothing_touched(fake, ext, capsys, act):
    ext["mounted"].clear()
    with pytest.raises(SystemExit) as e:
        sv.service(A(act))
    assert e.value.code == 1
    assert "'HDD - RA'" in capsys.readouterr().err
    assert fake.calls == [], "neither launchctl enable/bootout/bootstrap nor colima may be called"
    assert not fake.loaded


def test_start_proceeds_when_data_disk_mounted(fake, ext):
    sv.service(A("start"))
    assert fake.loaded


def test_launchagent_runs_colima_through_guard():
    args = sv.dk_plist()["ProgramArguments"]
    assert args[:2] == ["/bin/sh", "-c"] and args[2] == sv.DK_GUARD
    assert args[4:6] == ["/opt/homebrew/bin/colima", "start"]


def _guard(home, marker):
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
    return subprocess.run(["/bin/sh", "-c", sv.DK_GUARD, "colima-guard", "/usr/bin/touch", str(marker)], env=env, capture_output=True, text=True)


def test_guard_script_refuses_without_data_disk_and_runs_with_it(tmp_path):
    """The autostart/KeepAlive path: the wrapper script is really run, with `touch` in place of colima."""
    home, marker = tmp_path / "home", tmp_path / "ran"
    link = home / ".colima/_lima/_disks/colima"
    link.parent.mkdir(parents=True)
    target = tmp_path / "Volumes/SSD - Ext/colima/_disks/colima"
    link.symlink_to(target)
    r = _guard(home, marker)
    assert r.returncode == 78 and not marker.exists()
    assert "disk data Docker belum terpasang" in r.stderr and "SSD - Ext" in r.stderr
    target.mkdir(parents=True)
    r = _guard(home, marker)
    assert r.returncode == 0 and marker.exists()


def test_guard_script_allows_internal_disk(tmp_path):
    home, marker = tmp_path / "home", tmp_path / "ran"
    (home / ".colima/_lima/_disks/colima").mkdir(parents=True)
    assert _guard(home, marker).returncode == 0 and marker.exists()


def test_old_plist_is_wrapped_on_start_keeping_its_arguments(fake, tmp_path):
    p = tmp_path / f"{sv.DK_LABEL}.plist"
    old = ["/opt/homebrew/bin/colima", "start", "--foreground", "--cpu", "3"]
    p.write_bytes(plistlib.dumps({"Label": sv.DK_LABEL, "ProgramArguments": old, "KeepAlive": True}))
    sv.service(A("start"))
    d = plistlib.loads(p.read_bytes())
    assert d["ProgramArguments"] == sv.dk_guarded(old) and d["KeepAlive"] is True
    sv.dk_guard_plist()
    assert plistlib.loads(p.read_bytes())["ProgramArguments"] == sv.dk_guarded(old), "it must not be wrapped twice"


NETS = f"{sv.DK_NETS}"
ORPHAN = f"/opt/homebrew/bin/limactl usernet -p {NETS}/user-v2/usernet_user-v2.pid -e {NETS}/user-v2/user-v2_ep.sock --listen-qemu x --listen y"


def ps(*lines):
    return "\n".join(f"  {pid} {cmd}" for pid, cmd in lines) + "\n"


def test_reap_kills_only_own_orphan_usernet_under_colima_networks():
    out = ps(
        (101, ORPHAN),
        (102, ORPHAN),
        (103, "/opt/homebrew/bin/limactl usernet -p /tmp/lain/_networks/user-v2/usernet_user-v2.pid"),
        (104, f"/usr/bin/grep limactl usernet -p {NETS}/x"),
        (105, "/opt/homebrew/bin/limactl list"),
        (106, f"/opt/homebrew/bin/colima daemon start colima --inotify -p {NETS}/x"),
    )
    runs, killed = [], []
    got = sv.dk_reap_usernet(run=lambda cmd, **kw: (runs.append(cmd), _R(out))[1], kill=lambda pid, sig: killed.append((pid, sig)))
    assert got == [101, 102] and [p for p, _ in killed] == [101, 102]
    assert all(s == 15 for _, s in killed)
    assert runs == [["/bin/ps", "-ww", "-U", str(sv.UID), "-o", "pid=,args="]], "only processes that belong to this UID"


@pytest.mark.parametrize(
    "busy",
    [
        "/opt/homebrew/bin/limactl hostagent --pidfile ha.pid --socket ha.sock colima",
        "/opt/homebrew/bin/colima start --foreground --runtime docker",
        "/opt/homebrew/bin/limactl start colima",
    ],
)
def test_reap_does_nothing_while_colima_runs(busy):
    killed = []
    out = ps((101, ORPHAN), (200, busy))
    assert sv.dk_reap_usernet(run=lambda cmd, **kw: _R(out), kill=lambda pid, sig: killed.append(pid)) == []
    assert killed == []


def test_reap_tolerates_ps_failure_and_vanished_process():
    assert sv.dk_reap_usernet(run=lambda cmd, **kw: _R("", 1), kill=lambda *a: pytest.fail("it must not kill")) == []

    def gone(pid, sig):
        raise ProcessLookupError

    assert sv.dk_reap_usernet(run=lambda cmd, **kw: _R(ps((101, ORPHAN))), kill=gone) == []


def test_stop_reaps_orphans_after_colima_stop(fake):
    fake.loaded = True
    fake.ps = ps((101, ORPHAN))
    sv.service(A("stop"))
    names = [c[0] for c in fake.calls]
    assert names.index("/opt/homebrew/bin/colima") < names.index("/bin/ps")
    assert fake.killed == [101]


def test_start_reaps_orphans_before_bootstrap(fake):
    fake.ps = ps((101, ORPHAN))
    sv.service(A("start"))
    i_ps = next(i for i, c in enumerate(fake.calls) if c[0] == "/bin/ps")
    i_bs = next(i for i, c in enumerate(fake.calls) if c[1:2] == ["bootstrap"])
    assert i_ps < i_bs and fake.killed == [101] and fake.loaded


def test_real_pid_never_matches_self():
    out = ps((os.getpid(), ORPHAN))
    assert sv.dk_reap_usernet(run=lambda cmd, **kw: _R(out), kill=lambda *a: pytest.fail("it must not kill itself")) == []
