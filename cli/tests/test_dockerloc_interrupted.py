"""Memindahkan data Docker (`lab docker location move`) yang terputus: mati seketika di setiap langkah, sinyal, dan keluaran yang tertutup.

Tanpa `_disks/colima`, Colima membuat disk data baru yang KOSONG saat dinyalakan, dan LaunchAgent-nya bisa menyalakannya sendiri setelah reboot. Jadi aturannya:
kapan pun perintah ini mati, tautan itu harus ada dan menunjuk ke data yang utuh.

Perintahnya dijalankan di proses anak (fork) di atas folder sementara, supaya "mati" berarti benar-benar mati: tanpa except, tanpa finally.
"""

import argparse
import json
import os
import signal
import sys
import types

import pytest
from labcli import dockerloc as dl

pytestmark = pytest.mark.macos  # RENAME_SWAP (APFS)
GB = 1000**3
EVENTS = {"os.rename", "os.symlink", "os.remove", "os.rmdir", "os.mkdir", "shutil.rmtree", "subprocess.Popen", "open"}


@pytest.fixture
def w(tmp_path, monkeypatch):
    w = types.SimpleNamespace(tmp=tmp_path, disks=tmp_path / "home/_disks", vol={n: tmp_path / "Volumes" / n for n in ("SSD", "Kedua")}, state=tmp_path / "docker.state", data=os.urandom(9000))
    w.link = w.disks / "colima"
    w.link.mkdir(parents=True)
    (w.link / "datadisk").write_bytes(w.data)
    for v in w.vol.values():
        v.mkdir(parents=True)
    w.state.write_text("on")
    disk = lambda name, mount, kind: dict(name=name, mount=str(mount), kind=kind, fs="apfs", free=100 * GB, readonly=False)
    monkeypatch.setattr(dl, "DISKS", w.disks)
    monkeypatch.setattr(dl, "LINK", w.link)
    monkeypatch.setattr(dl, "STATE", tmp_path / "docker-location.json")
    monkeypatch.setattr(dl, "_vols", lambda: [disk("Mac", tmp_path / "home", "internal"), *(disk(n, p, "external") for n, p in w.vol.items())])
    monkeypatch.setattr(dl, "_docker_running", lambda: w.state.read_text() == "on")
    monkeypatch.setattr(dl, "_containers", lambda: ["app"])
    w.calls = []
    monkeypatch.setattr(dl, "_svc", lambda act: w.calls.append(act) or w.state.write_text("on" if act == "start" else "off") and "")
    return w


def move(target):
    dl.move(argparse.Namespace(lact="move", target=str(target)))


def child(fn):
    """Jalankan fn di proses anak; kode keluarnya (negatif = mati oleh sinyal)."""
    pid = os.fork()
    if not pid:
        rc = 0
        try:
            fn()
        except SystemExit as e:
            rc = e.code if isinstance(e.code, int) else 1
        except BaseException:
            rc = 70
        finally:
            os._exit(rc)
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])


def die_at(n):
    """Mati tepat sebelum operasi berkas atau program ke-n."""
    seen = [0]

    def hook(event, args):
        if event in EVENTS and not (event == "open" and "/home/_disks" not in str(args[0]) and "/Volumes/" not in str(args[0]) and "docker" not in str(args[0])):
            seen[0] += 1
            if seen[0] == n:
                os._exit(99)

    sys.addaudithook(hook)


def active_data(w):
    """Data yang dipakai Colima bila dinyalakan sekarang; None bila ia akan membuat disk kosong baru."""
    return (w.link / "datadisk").read_bytes() if os.path.lexists(w.link) else None


def leftovers(w):
    """Salinan setengah jadi. Cadangan yang tercatat bukan sisa: pengguna bisa menghapusnya dari panel."""
    b = json.loads(dl.STATE.read_text()).get("backup") if dl.STATE.exists() else None
    all_ = [p for p in w.disks.iterdir() if p != w.link] + [p for v in w.vol.values() for p in (v / "colima/_disks").glob("*")]
    return [p for p in all_ if (p.is_dir() or p.is_symlink()) and str(p) != b and not (w.link.is_symlink() and p == w.link.resolve())]


@pytest.mark.parametrize("route", [("SSD",), ("SSD", "internal"), ("SSD", "Kedua")], ids="-".join)
def test_dying_at_any_step_never_leaves_docker_without_its_data(w, route, tmp_path):
    *before, last = [w.vol.get(r, r) for r in route]
    for t in before:
        move(t)
        dl.forget_backup(None)
    start = tmp_path / "awal"
    import shutil

    shutil.copytree(tmp_path / "home", start / "home", symlinks=True)
    shutil.copytree(tmp_path / "Volumes", start / "Volumes", symlinks=True)
    n, bad, target = 0, [], str(w.link if last == "internal" else last / dl.EXT_SUBDIR)
    while True:
        n += 1
        rc = child(lambda n=n: (die_at(n), move(last)))
        assert rc in (0, 99), rc
        if rc == 0:
            break
        if active_data(w) != w.data:
            bad.append((n, "Colima akan membuat disk data kosong"))
        else:  # percobaan berikutnya harus bisa jalan sampai selesai tanpa pengguna membersihkan apa pun
            w.state.write_text("on")
            done = dl.current(dl._vols())["path"] == target
            if child(lambda: dl.forget_backup(None) if done else move(last)):  # noqa: B023 - dipanggil saat itu juga
                bad.append((n, "cadangannya tidak tercatat" if done else "percobaan berikutnya ditolak"))
            elif active_data(w) != w.data or leftovers(w):
                bad.append((n, f"sisa: {leftovers(w)}"))
        for d in ("home", "Volumes"):
            shutil.rmtree(tmp_path / d)
            shutil.copytree(start / d, tmp_path / d, symlinks=True)
        dl.STATE.unlink(missing_ok=True)
        w.state.write_text("on")
    assert n > 10, "titik matinya tidak terpasang"
    assert not bad, "\n".join(f"mati sebelum operasi ke-{i}: {why}" for i, why in bad)


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGHUP, signal.SIGINT], ids=lambda s: s.name)
def test_a_signal_during_the_copy_does_not_leave_docker_off(w, monkeypatch, sig):
    """Job panel yang dibatalkan, Terminal yang ditutup, atau Ctrl+C. Dulu Docker tetap mati dan salinan setengah jadinya tertinggal."""
    real = dl.subprocess.run

    def run(cmd, **kw):
        if cmd[0] == "/bin/cp":
            real(cmd, **kw)
            os.kill(os.getpid(), sig)
        return real(cmd, **kw)

    monkeypatch.setattr(dl.subprocess, "run", run)
    child(lambda: move(w.vol["SSD"]))
    assert w.state.read_text() == "on", "Docker dibiarkan mati"
    assert active_data(w) == w.data and leftovers(w) == []


def test_a_closed_output_does_not_stop_the_move(w):
    """Panel yang dimuat ulang menutup pipanya: print berikutnya melempar BrokenPipeError, dan Docker sudah dihentikan."""

    real = dl.subprocess.run

    def run(cmd, **kw):
        if cmd[0] == "/bin/cp":
            r, wr = os.pipe()
            os.close(r)
            sys.stdout = os.fdopen(wr, "w", buffering=1)
        return real(cmd, **kw)

    def go():
        dl.subprocess.run = run
        move(w.vol["SSD"])

    child(go)
    assert w.state.read_text() == "on" and active_data(w) == w.data and leftovers(w) == []


def test_it_says_so_when_docker_stays_off_after_the_rollback(w, monkeypatch, capsys):
    monkeypatch.setattr(dl, "_svc", lambda act: "" if act == "stop" else "gagal start Docker (kode 1)")
    with pytest.raises(SystemExit):
        move(w.vol["SSD"])
    err = capsys.readouterr().err
    assert "dikembalikan ke lokasi lama" in err and "BELUM berjalan" in err
    assert active_data(w) == w.data and not w.link.is_symlink()


def test_a_folder_that_is_not_ours_is_never_removed(w):
    """Folder tujuan yang sudah ada dan tidak tercatat sebagai salinan kita bisa berisi data Docker dari Mac lain."""
    other = w.vol["SSD"] / dl.EXT_SUBDIR
    other.mkdir(parents=True)
    (other / "datadisk").write_bytes(b"punya Mac lain")
    with pytest.raises(SystemExit):
        move(w.vol["SSD"])
    assert (other / "datadisk").read_bytes() == b"punya Mac lain" and w.state.read_text() == "on"


def test_leftovers_are_only_removed_from_the_disk_that_has_them(w):
    """Nama disk bukan identitas: setelah pemindahan terputus, disk LAIN bernama sama bisa berisi data Docker dari Mac lain."""

    def die_after_rename():
        dl._relink = lambda *a: os._exit(99)
        move(w.vol["SSD"])

    assert child(die_after_rename) == 99
    copy = w.vol["SSD"] / dl.EXT_SUBDIR
    assert (copy / "datadisk").read_bytes() == w.data
    w.vol["SSD"].rename(w.tmp / "disk-asli")
    copy.mkdir(parents=True)
    (copy / "datadisk").write_bytes(b"punya Mac lain")
    with pytest.raises(SystemExit):
        move(w.vol["SSD"])
    assert (copy / "datadisk").read_bytes() == b"punya Mac lain"


@pytest.mark.parametrize("boom", [SystemExit(1), OSError(32, "Broken pipe"), dl.subprocess.TimeoutExpired(["colima", "stop"], 150)], ids=lambda e: type(e).__name__)
def test_every_way_the_service_can_fail_is_an_answer(monkeypatch, boom):
    """`colima stop` yang macet melempar TimeoutExpired: dulu menembus ke luar, dan Docker yang setengah berhenti dibiarkan begitu."""
    from labcli import services

    def service(a):
        print("lab: sebabnya", file=sys.stderr)
        raise boom

    monkeypatch.setattr(services, "service", service)
    why = dl._svc("stop")
    assert why.startswith("gagal stop Docker") and ("sebabnya" in why or "Broken pipe" in why or "timed out" in why)


def test_unreadable_data_is_not_measured_as_zero(w):
    """Ukuran 0 berarti "ruangnya cukup" untuk disk mana pun, lalu Docker dihentikan untuk salinan yang pasti gagal."""
    os.chmod(w.link, 0)
    try:
        with pytest.raises(SystemExit):
            move(w.vol["SSD"])
    finally:
        os.chmod(w.link, 0o755)
    assert w.calls == [] and active_data(w) == w.data
