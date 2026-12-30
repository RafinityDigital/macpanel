"""The guard in conftest.py that keeps tests away from the real folders of the machine they run on."""

import sqlite3
from pathlib import Path

import conftest
import pytest

pytestmark = pytest.mark.skipif(conftest.LIVE, reason="live tests may write")

AGENT = Path.home() / "Library/LaunchAgents/com.macminiops.guard-test.plist"


@pytest.mark.parametrize(
    "write",
    [
        lambda tmp: AGENT.write_text(""),
        lambda tmp: AGENT.open("ab"),
        lambda tmp: AGENT.unlink(),
        lambda tmp: (tmp / "a").rename(AGENT),
        lambda tmp: AGENT.symlink_to(tmp / "a"),
        lambda tmp: (Path.home() / ".config/macminiops/guard-test").mkdir(),
        lambda tmp: sqlite3.connect(Path.home() / ".config/macminiops/guard-test.db"),
        lambda tmp: (Path.home() / "MacPanel/guard-test").touch(),
    ],
    ids=["write", "append", "delete", "rename", "symlink", "mkdir", "sqlite", "touch"],
)
def test_a_write_to_a_real_folder_is_refused(tmp_path, write):
    (tmp_path / "a").write_text("a")
    with pytest.raises(PermissionError, match="patch the path to tmp_path"):
        write(tmp_path)
    assert len(conftest._real_writes) == 1
    conftest._real_writes.clear()  # expected here; anywhere else it fails the test
    assert (tmp_path / "a").read_text() == "a"


def test_reading_real_folders_and_writing_elsewhere_stay_possible(tmp_path):
    AGENT.parent.exists()
    (tmp_path / "Library/LaunchAgents").mkdir(parents=True)
    (tmp_path / "Library/LaunchAgents/x.plist").write_text("x")
    assert conftest._real_writes == []


NGINX = "/opt/homebrew/bin/nginx"


@pytest.mark.parametrize(
    ("cmd", "found", "real"),
    [
        (["nginx", "-s", "reload"], NGINX, True),
        ([NGINX, "-s", "stop"], NGINX, True),
        (["nginx", "-t"], NGINX, False),
        (["nginx", "-s", "stop", "-c", "/tmp/x/nginx.conf"], NGINX, False),
        (["nginx", "-s", "reload"], "/tmp/x/bin/nginx", False),
        (["nginx", "-s", "reload"], None, False),
        (["redis-cli", "-s", "x"], "/opt/homebrew/bin/redis-cli", False),
    ],
)
def test_the_nginx_of_this_mac_is_not_signalled(monkeypatch, cmd, found, real):
    """Only the decision is tested: with a guard that does not work, trying it would reload the real one."""
    monkeypatch.setattr(conftest.shutil, "which", lambda name, path=None: found)
    monkeypatch.setattr(conftest.os.path, "realpath", lambda p: p)
    assert conftest._signals_real_nginx(cmd, None) is real
