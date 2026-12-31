"""The real logrotate.sh in a fake HOME: the panel's agent logs, which keep growing, are rotated too."""

import glob
import gzip
import os
import re
import subprocess

import pytest

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "logrotate.sh")


def rotate(tmp_path, **env):
    # Only files in the fake HOME may be touched: this machine's Homebrew path is replaced with a folder in tmp_path.
    text = open(SCRIPT).read().replace("/opt/homebrew", str(tmp_path / "brew")).replace("pgrep -f 'nginx: master'", "false")
    r = subprocess.run(["/bin/bash", "-c", text], env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "LIMIT_KB": "64", **env}, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and not r.stderr, r.stderr
    return r.stdout


def lines(n, width=100):
    return "".join(f"{i:08d} {'x' * (width - 10)}\n" for i in range(n))


@pytest.mark.macos
def test_site_access_logs_are_rotated_and_keep_their_tail(tmp_path):
    """Access logs per site (created when site settings are saved in the panel) were never rotated before and grew without limit. The Traffic and Logs pages
    read their tail, so that tail is kept."""
    d = tmp_path / "brew/var/log/nginx/sites"
    d.mkdir(parents=True)
    f = d / "toko.log"
    f.write_text(lines(3000))
    small = d / "kecil.log"
    small.write_text(lines(10))
    out = rotate(tmp_path, SITE_LIMIT_KB="200", SITE_KEEP_KB="50")
    left = f.read_text().splitlines()
    assert "toko.log" in out and small.read_text() == lines(10)
    assert 0 < f.stat().st_size <= 50 * 1024 and left[-1].startswith("00002999"), "the newest line must still be there"
    gz = list(d.glob("toko.log.*.gz"))
    assert len(gz) == 1
    old = gzip.decompress(gz[0].read_bytes()).decode()
    assert old + f.read_text() == lines(3000), "no line may be lost or recorded twice"
    rotate(tmp_path, SITE_LIMIT_KB="200", SITE_KEEP_KB="50")
    assert len(list(d.glob("toko.log.*.gz"))) == 1, "not large again yet: must not be rotated again"


@pytest.mark.macos
def test_every_log_the_code_writes_is_covered(tmp_path):
    names = [
        "brew/var/log/httpd/error.log",
        "brew/var/log/httpd/access.log",
        "brew/var/log/httpd/launchd.log",
        "brew/var/log/mailpit.log",
        "brew/var/mysql/mac.err",
        "brew/var/mysql/macpanel-slow.log",
        "brew/var/mariadb/macpanel-slow.log",
        "brew/var/mariadb/mac.err",
        "Library/Logs/mysql.log",
        "Library/Logs/mariadb.log",
        "Library/Logs/colima.log",
        "Library/Logs/lab/api.log",
    ]
    # MacPanel's own LaunchAgents: their log names are read from the code so that a new agent is not forgotten.
    src = "".join(open(p).read() for p in glob.glob(os.path.join(os.path.dirname(__file__), "..", "labcli", "*.py")))
    agents = sorted(set(re.findall(r"\b(macminiops-[a-z-]+\.log)\b", src)) - {"macminiops-pf-block.log", "macminiops-fw-helper.log", "macminiops-pf-rustdesk.log"})  # /var/log, root-owned
    assert len(agents) >= 6
    for n in names + [f"Library/Logs/{a}" for a in agents]:
        f = tmp_path / n
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(lines(1000))
    rotate(tmp_path)
    fat = [n for n in names + [f"Library/Logs/{a}" for a in agents] if (tmp_path / n).stat().st_size]
    assert fat == [], "these logs grow without limit"


@pytest.mark.macos
def test_logs_of_other_programs_are_left_alone(tmp_path):
    """This script is installed on anybody's Mac: cutting or deleting logs of programs that are not MacPanel's is none of its business."""
    logs = tmp_path / "Library/Logs"
    (logs / "RustDesk").mkdir(parents=True)
    other = [logs / n for n in ("RustDesk/RustDesk_r2026-01-01_00-00-00.log", "hermes-dashboard.log", "portal-build.log")]
    for f in other:
        f.write_text(lines(1000))
        os.utime(f, (1_000_000, 1_000_000))  # far older than 14 days
    out = rotate(tmp_path)
    assert all(f.exists() and f.read_text() == lines(1000) for f in other) and not list(logs.rglob("*.gz"))
    assert "RustDesk" not in out


@pytest.mark.macos
def test_only_the_newest_copies_are_kept(tmp_path):
    f = tmp_path / "Library/Logs/lab/api.log"
    f.parent.mkdir(parents=True)
    for i in range(7):
        g = f.with_name(f"api.log.2026010{i}-000000.gz")
        g.write_bytes(b"x")
        os.utime(g, (1000 + i, 1000 + i))
    f.with_name("api.log-lain.log").write_text("bukan salinannya")
    f.write_text(lines(1000))
    rotate(tmp_path)
    assert len(list(f.parent.glob("api.log.*.gz"))) == 5 and (f.parent / "api.log-lain.log").exists()


@pytest.mark.macos
def test_the_visits_are_kept_as_long_as_the_panel_was_told(tmp_path):
    """The panel offers 14 and 30 days and looks up a request number that far back, but a busy site had only its last five days left."""
    d = tmp_path / "brew/var/log/nginx"
    (d / "sites").mkdir(parents=True)
    for f in (d / "macpanel-sites.log", d / "macpanel-forms.log", d / "sites/toko.log"):
        for i in range(33):
            g = f.with_name(f"{f.name}.202601{i:02}-031000.gz")
            g.write_bytes(b"x")
            os.utime(g, (1000 + i, 1000 + i))
        f.write_text(lines(1000))
    rotate(tmp_path, SITE_LIMIT_KB="64", SITE_KEEP_KB="10")
    assert [len(list(d.glob(x))) for x in ("macpanel-sites.log.*.gz", "macpanel-forms.log.*.gz", "sites/toko.log.*.gz")] == [31, 31, 31]
    assert (d / "macpanel-forms.log").read_text().endswith(lines(1000)[-101:]), "`macpanel waf body found` still has the last ones"


@pytest.mark.macos
def test_agent_logs_are_rotated_but_the_tor_progress_log_is_kept(tmp_path):
    logs = tmp_path / "Library/Logs"
    (logs / "macminiops").mkdir(parents=True)
    big = [logs / n for n in ("macminiops-doh.log", "macminiops-warp-guard.log", "macminiops/proxy-tor.log")]
    tor = logs / "macminiops/proxy-tor-notice.log"
    for f in [*big, tor]:
        f.write_bytes(b"x" * 3 * 1024 * 1024)
    # Only files in the fake HOME may be touched: this machine's Homebrew path is replaced with an empty folder.
    text = open(SCRIPT).read().replace("/opt/homebrew", str(tmp_path / "brew"))
    text = text.replace("pgrep -f 'nginx: master'", "false")
    r = subprocess.run(["/bin/bash", "-c", text], env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "LIMIT_KB": "2048"}, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    for f in big:
        assert f.stat().st_size == 0 and len(list(f.parent.glob(f.name + ".*.gz"))) == 1, f.name
    assert tor.stat().st_size == 3 * 1024 * 1024


@pytest.mark.macos
def test_an_archive_is_only_for_the_owner(tmp_path):
    """A slow query log holds values from the databases, and /opt/homebrew/var/mariadb can be opened by every account of the Mac."""
    d = tmp_path / "brew/var/mariadb"
    d.mkdir(parents=True)
    log, before = d / "macpanel-slow.log", d / "macpanel-slow.log.20260101-000000.gz"
    log.write_text(lines(1000))
    log.chmod(0o660)  # as MariaDB makes it
    before.write_bytes(b"x")
    before.chmod(0o644)
    rotate(tmp_path)
    archives = list(d.glob("*.gz"))
    assert len(archives) == 2 and log.stat().st_size == 0
    assert [oct(f.stat().st_mode & 0o777) for f in (log, *archives)] == ["0o600"] * 3
