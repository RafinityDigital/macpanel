"""logrotate.sh asli di HOME palsu: log agen panel yang terus tumbuh ikut dirotasi."""

import os
import subprocess

import pytest

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "logrotate.sh")


@pytest.mark.macos
def test_agent_logs_are_rotated_but_the_tor_progress_log_is_kept(tmp_path):
    logs = tmp_path / "Library/Logs"
    (logs / "macminiops").mkdir(parents=True)
    big = [logs / n for n in ("macminiops-doh.log", "macminiops-warp-guard.log", "macminiops/proxy-tor.log")]
    tor = logs / "macminiops/proxy-tor-notice.log"
    for f in [*big, tor]:
        f.write_bytes(b"x" * 3 * 1024 * 1024)
    # Hanya berkas di HOME palsu yang boleh tersentuh: jalur Homebrew mesin ini diganti ke folder kosong.
    text = open(SCRIPT).read().replace("/opt/homebrew", str(tmp_path / "brew"))
    text = text.replace("pgrep -f 'nginx: master'", "false")
    r = subprocess.run(["/bin/bash", "-c", text], env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "LIMIT_KB": "2048"}, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    for f in big:
        assert f.stat().st_size == 0 and len(list(f.parent.glob(f.name + ".*.gz"))) == 1, f.name
    assert tor.stat().st_size == 3 * 1024 * 1024
