"""Matriks aksi layanan: setiap layanan di katalog x start/stop/restart dijalankan dengan launchctl/brew tiruan.

Tujuan: jalur kode per jenis layanan (brew, launchd, Docker, Cloudflare) tidak boleh crash. Bug nyata yang memicu tes ini:
restart MySQL/PHP (brew) gagal 'UnboundLocalError: manual' karena variabel khusus Docker hanya dibuat di cabang launchd,
dan baik pyright maupun pylint tidak menangkapnya. Tidak ada perintah sistem asli yang dijalankan.
"""

import argparse

import pytest
from labcli import public
from labcli import services as sv


class _R:
    def __init__(self, rc=0, out=""):
        self.returncode, self.stdout, self.stderr = rc, out, ""


class Fake:
    def __init__(self):
        self.calls = []
        self.loaded = True

    def sh(self, cmd, **kw):
        cmd = list(cmd)
        self.calls.append(cmd)
        if cmd[0].endswith("launchctl"):
            if cmd[1] == "bootout":
                self.loaded = False
            elif cmd[1] == "bootstrap":
                self.loaded = True
            elif cmd[1] == "print-disabled":
                return _R(0, "disabled services = {\n}\n")
        return _R()


@pytest.fixture
def fake(monkeypatch, tmp_path):
    f = Fake()
    want = {"up": True}
    monkeypatch.setattr(sv, "LAUNCH", tmp_path)
    monkeypatch.setattr(sv, "sh", f.sh)
    monkeypatch.setattr(sv, "probe", lambda c: want["up"])
    monkeypatch.setattr(sv, "launchd_loaded", lambda name: f.loaded)
    monkeypatch.setattr(sv, "snapshot_one", lambda c: (True, ""))
    monkeypatch.setattr(sv, "mailpit_plist", lambda: str(tmp_path / "mailpit.plist"))
    monkeypatch.setattr(sv, "httpd_plist", lambda: str(tmp_path / "httpd.plist"))
    monkeypatch.setattr(sv.time, "sleep", lambda s: None)
    monkeypatch.setattr(public, "off", lambda ns: None)
    for c in sv.CATALOG:
        (tmp_path / f"{c['name']}.plist").write_text("x")
    f.want = want
    return f


IDS = [c["id"] for c in sv.CATALOG]


@pytest.mark.parametrize("act", ["start", "stop", "restart"])
@pytest.mark.parametrize("sid", IDS)
def test_every_service_action_runs_without_crashing(fake, capsys, sid, act):
    c = sv.BY_ID[sid]
    fake.want["up"] = act != "stop"
    if not c["ctl"]:  # sengaja ditolak (dnsmasq root, panel sendiri): harus pesan terkendali, bukan crash
        with pytest.raises(SystemExit):
            sv.service(argparse.Namespace(act=act, id=sid, json=False, value=None))
        assert "tidak bisa dikendalikan" in capsys.readouterr().err
        return
    try:
        sv.service(argparse.Namespace(act=act, id=sid, json=False, value=None))
    except SystemExit as e:  # die(): pesan galat terkendali, bukan crash Python
        pytest.fail(f"{sid} {act}: die({capsys.readouterr().err.strip()}) code={e.code}")
    out = capsys.readouterr().out
    if sid == "cloudflared" and act != "start":  # stop = matikan akses publik semua situs (public.off ditiru, tanpa keluaran)
        return
    assert "OK" in out, f"{sid} {act}: keluaran tanpa OK: {out!r}"


def test_matrix_covers_every_kind():
    kinds = {c["kind"] for c in sv.CATALOG}
    assert kinds <= {"brew", "launchd"}, f"jenis layanan baru {kinds}: tambahkan tiruannya di tes ini"
