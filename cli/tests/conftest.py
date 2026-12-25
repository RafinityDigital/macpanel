import json
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

import pytest

CLI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CLI_DIR))
os.environ["COLUMNS"] = "100"  # lebar tetap supaya teks bantuan argparse deterministik

LIVE = os.environ.get("MACPANEL_LIVE") == "1"
MACOS = sys.platform == "darwin"


def pytest_configure(config):
    config.addinivalue_line("markers", "live: menyentuh mesin nyata (database, docker); butuh MACPANEL_LIVE=1")
    config.addinivalue_line("markers", "macos: menjalankan alat yang hanya ada di macOS (launchctl, pfctl, plutil, stat -f, sandbox-exec); dilewati di Linux")


def pytest_collection_modifyitems(config, items):
    if not MACOS:
        nomac = pytest.mark.skip(reason="butuh macOS: memakai alat atau folder yang tidak ada di sistem ini")
        for it in items:
            if "macos" in it.keywords:
                it.add_marker(nomac)
    if LIVE:
        return
    skip = pytest.mark.skip(reason="tes live: set MACPANEL_LIVE=1 untuk menjalankan")
    for it in items:
        if "live" in it.keywords:
            it.add_marker(skip)


@pytest.fixture
def golden():
    return json.loads((Path(__file__).parent / "golden" / "help.json").read_text())


ERRTEXTS = CLI_DIR.parent / "internal" / "core" / "errtexts.go"
_ENTRY = re.compile(r'^\t\{"(err\.[a-z0-9]+\.[a-z0-9_]+)", ("(?:[^"\\]|\\.)*")\},$', re.M)


def _err_index():
    exact, pats = {}, []
    for code, lit in _ENTRY.findall(ERRTEXTS.read_text()):
        msg = json.loads(lit)
        names = re.findall(r"\{(\w+)\}", msg)
        if not names:
            exact[msg] = code
            continue
        parts = re.split(r"\{\w+\}", msg)
        src = "([\\s\\S]*?)".join(re.escape(p) for p in parts)
        pats.append((sum(map(len, parts)), code, re.compile(f"^{src}$"), names))
    pats.sort(key=lambda p: -p[0])  # pola paling spesifik dulu, sama dengan core.ErrCode dan UI
    return exact, pats


@pytest.fixture
def err_code():
    """Kode katalog galat (internal/core/errtexts.go) untuk pesan lab, dicocokkan seperti core.ErrCode dan UI.
    Pesan CLI yang terdaftar diterjemahkan UI; mengubah teksnya tanpa katalog membuat bahasa Inggris kembali Indonesia."""
    exact, pats = _err_index()

    def code(msg):
        msg = msg.strip().removeprefix("lab: ")
        if msg in exact:
            return exact[msg], {}
        for _n, c, rx, names in pats:
            m = rx.match(msg)
            if m:
                return c, dict(zip(names, m.groups()))
        return None, {}

    return code


@pytest.fixture(autouse=True)
def _process_state():
    """Kode `lab` boleh mengabaikan sinyal atau pindah folder sampai prosesnya selesai. Di sini satu proses dipakai ribuan tes: tanpa dikembalikan, semua proses
    anak sesudahnya mewarisi SIGTERM yang diabaikan, sehingga tidak bisa dihentikan."""
    cwd, handlers = os.getcwd(), {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
    yield
    os.chdir(cwd)
    for s, h in handlers.items():
        signal.signal(s, h)


@pytest.fixture(autouse=True)
def _isolate_proxy_registry(tmp_path, monkeypatch):
    """Tes tidak boleh membaca atau menulis registry sumber proxy milik mesin ini."""
    from labcli import proxysrc, proxystat

    monkeypatch.setattr(proxystat, "STATE", tmp_path / "px-state")
    monkeypatch.setattr(proxysrc, "HOME", tmp_path / "px-home")  # kunci khusus panel ada di HOME/.ssh: jangan pernah ~/.ssh yang asli
    monkeypatch.setattr(proxysrc, "LOGDIR", tmp_path / "px-logs")
    monkeypatch.setattr(proxysrc, "AGENTS", tmp_path / "px-agents")
    monkeypatch.setattr(proxysrc, "DIR", tmp_path / "px")
    monkeypatch.setattr(proxysrc, "REG", tmp_path / "px" / "sources.json")
    monkeypatch.setattr(proxysrc, "SECRETS", tmp_path / "px" / "secrets")
    real = proxysrc._run
    # Tes tidak boleh menanyai atau mengubah launchd mesin ini; perintah lain tetap jalan.
    monkeypatch.setattr(proxysrc, "_run", lambda argv, *a, **k: subprocess.CompletedProcess(argv, 1, "", "diblokir di tes") if argv[0] == "/bin/launchctl" else real(argv, *a, **k))
    from labcli import mihomo

    # Tes tidak boleh menyentuh LaunchAgent mihomo milik mesin ini; tes integrasi menjalankan prosesnya sendiri.
    monkeypatch.setattr(mihomo, "_lc", lambda *a: subprocess.CompletedProcess(a, 1, "", "diblokir di tes"))


@pytest.fixture(autouse=True)
def _isolate_system_proxy(tmp_path, monkeypatch):
    """Menghapus koneksi bisa sampai ke sysproxy_off(): tes tidak boleh menyentuh networksetup, launchctl, atau catatan proxy sistem mesin ini."""
    import subprocess

    from labcli import warp

    monkeypatch.setattr(warp, "STATE", tmp_path / "wp" / "state.json")
    monkeypatch.setattr(warp, "PLIST", tmp_path / "wp" / "guard.plist")
    monkeypatch.setattr(warp, "LOG", tmp_path / "wp" / "guard.log")
    # Tanpa layanan jaringan sama sekali: pembacaannya berhasil (yang gagal kini galat), tetapi tidak ada yang bisa diubah.
    monkeypatch.setattr(warp, "_run", lambda argv, timeout=20: subprocess.CompletedProcess(argv, int("-listallnetworkservices" not in argv), "", "diblokir di tes"))
    monkeypatch.setattr(warp, "_launchctl", lambda *a: subprocess.CompletedProcess(a, 0, "", ""))


@pytest.fixture(autouse=True)
def _isolate_panel_binary(tmp_path, monkeypatch):
    """Tes tidak boleh bergantung pada ada tidaknya biner panel di mesin ini."""
    from labcli import launchd

    monkeypatch.setattr(launchd, "panel_bin", lambda: tmp_path / "tidak-ada" / "panel")


@pytest.fixture(autouse=True)
def _isolate_tun(tmp_path, monkeypatch):
    """Tes tidak boleh membaca keadaan atau menulis permintaan ke bagian root cakupan "Semua aplikasi" yang mungkin terpasang di mesin ini."""
    from labcli import tun, warpfull

    monkeypatch.setattr(tun, "DIR", tmp_path / "Library" / "MacPanelTun")
    monkeypatch.setattr(tun, "NOTE", tmp_path / "wf" / "tun-setup.json")
    monkeypatch.setattr(warpfull, "REC", tmp_path / "wf" / "warp-full.json")
    monkeypatch.setattr(warpfull, "PLIST", tmp_path / "wf" / "guard.plist")
    monkeypatch.setattr(warpfull, "LOG", tmp_path / "wf" / "guard.log")
    monkeypatch.setattr(warpfull, "_ask", lambda *a, **k: {})


@pytest.fixture(autouse=True)
def _isolate_dns_lock(tmp_path, monkeypatch):
    """dnsmasq on this machine may already be locked. Tests always start unlocked and never read the real /Library or Tailscale address."""
    from labcli import dnslock

    monkeypatch.setattr(dnslock, "DIR", tmp_path / "Library" / "MacPanelDNS")
    monkeypatch.setattr(dnslock, "DAEMONS", tmp_path / "Library" / "LaunchDaemons")
    monkeypatch.setattr(dnslock, "TS_EXES", ())


@pytest.fixture(autouse=True)
def _isolate_catalog(tmp_path, monkeypatch):
    """Tes tidak boleh membaca atau menulis sumber katalog Docker milik mesin ini."""
    from labcli import catalogsrc

    monkeypatch.setattr(catalogsrc, "DIR", tmp_path / "cat")
    monkeypatch.setattr(catalogsrc, "REG", tmp_path / "cat" / "sources.json")
    monkeypatch.setattr(catalogsrc, "CLONES", tmp_path / "cat" / "clones")


@pytest.fixture(autouse=True)
def _isolate_clean_state(tmp_path, monkeypatch):
    """Tes tidak boleh membaca atau menulis hasil analisis, daftar perlindungan, riwayat, hasil file besar, atau hasil Purge milik mesin ini."""
    from labcli import clean

    monkeypatch.setattr(clean, "SCAN_FILE", tmp_path / "cl" / "scan.json")
    monkeypatch.setattr(clean, "WHITELIST_FILE", tmp_path / "cl" / "whitelist.json")
    monkeypatch.setattr(clean, "HISTORY_FILE", tmp_path / "cl" / "history.jsonl")
    from labcli import cleanapps, cleanlarge, cleanpurge

    monkeypatch.setattr(cleanlarge, "LARGE_FILE", tmp_path / "cl" / "large.json")
    monkeypatch.setattr(cleanpurge, "PURGE_FILE", tmp_path / "cl" / "purge.json")
    monkeypatch.setattr(cleanapps, "APPS_FILE", tmp_path / "cl" / "apps.json")


@pytest.fixture(autouse=True)
def _isolate_docker_datadisk(tmp_path, monkeypatch):
    """Penjaga start Docker membaca symlink disk data Colima; tes tidak boleh bergantung pada disk eksternal mesin ini."""
    from labcli import dockerloc

    monkeypatch.setattr(dockerloc, "LINK", tmp_path / "dk-disks" / "colima")


@pytest.fixture(autouse=True)
def _no_real_launchctl(request, monkeypatch):
    """Di Linux /bin/launchctl tidak ada; di Mac dibuat terasa sama. Tanpa ini tes yang lupa menggantinya lulus di Mac
    sambil menanyai, atau lebih buruk mengubah, layanan mesin ini, dan baru merah di CI."""
    if request.node.get_closest_marker("macos") or request.node.get_closest_marker("live"):
        return
    real = subprocess.Popen

    class Popen(real):
        def __init__(self, args, *a, **k):
            first = args if isinstance(args, (str, bytes)) else next(iter(args), "")
            if str(first) == "/bin/launchctl":
                raise FileNotFoundError(2, "No such file or directory", "/bin/launchctl")
            super().__init__(args, *a, **k)

    monkeypatch.setattr(subprocess, "Popen", Popen)


@pytest.fixture(autouse=True)
def _no_launchd_wait(monkeypatch):
    """Helper muat-ulang LaunchAgent menunggu/mengulang dengan jeda nyata; di tes jeda ditiadakan supaya tetap cepat."""
    from labcli import launchd

    monkeypatch.setattr(launchd, "_sleep", lambda s: None)


@pytest.fixture(autouse=True)
def _isolate_backup_catchup(tmp_path, monkeypatch):
    """Tes tidak boleh menulis catatan atau memasang LaunchAgent pengejar backup milik mesin ini."""
    from labcli import backupcatch

    monkeypatch.setattr(backupcatch, "STATE", tmp_path / "bc" / "catchup.json")
    monkeypatch.setattr(backupcatch, "ATTEMPT", tmp_path / "bc" / "attempt")
    monkeypatch.setattr(backupcatch, "PLIST", tmp_path / "bc" / "agent.plist")


@pytest.fixture(autouse=True)
def _isolate_auto_update(tmp_path, monkeypatch):
    """Tes tidak boleh memegang kunci paket, membaca setelan, atau memasang LaunchAgent pembaruan otomatis milik mesin ini."""
    from labcli import autoupdate, pkglock

    d = tmp_path / "au"
    monkeypatch.setattr(pkglock, "PATH", d / "update.lock")
    monkeypatch.setattr(autoupdate, "CONF", d / "auto-update.json")
    monkeypatch.setattr(autoupdate, "STATE", d / "auto-update-state.json")
    monkeypatch.setattr(autoupdate, "AGENTS", d / "agents")
    monkeypatch.setattr(autoupdate, "LOG", d / "auto-update.log")
    monkeypatch.setattr(autoupdate, "PANEL_DB", d / "panel.db")
    monkeypatch.setattr(autoupdate, "SU_PLIST", d / "su.plist")
    monkeypatch.setattr(autoupdate, "_launchctl", lambda *a: subprocess.CompletedProcess(a, 1, "", "diblokir di tes"))
