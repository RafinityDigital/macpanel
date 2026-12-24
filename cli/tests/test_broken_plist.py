"""Satu plist yang rusak (terpotong karena mati listrik atau disk penuh) tidak menghentikan perintah. plistlib melempar ExpatError untuk XML yang
terpotong, dan itu bukan ValueError: `except (OSError, ValueError)` tidak menangkapnya."""

import plistlib
import types

import pytest
from labcli import autoupdate, launchd, worker
from labcli import setup as S

TRUNCATED = b'<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict><key>Lab'
BROKEN = [TRUNCATED, b"", b"\x00bukan plist", b"bplist00\x00\x01", plistlib.dumps(["bukan kamus"])]


@pytest.mark.parametrize("raw", BROKEN)
def test_read_plist_never_raises(tmp_path, raw):
    f = tmp_path / "a.plist"
    f.write_bytes(raw)
    assert launchd.read_plist(f) == {} and launchd.read_plist(tmp_path / "tidak-ada.plist") == {}


@pytest.fixture
def box(tmp_path, monkeypatch):
    calls = []

    def lc(*a):
        calls.append(a)
        return types.SimpleNamespace(returncode=1 if a[0] == "print" else 0, stdout="", stderr="")

    for n in ("LAUNCH", "LOGS", "SAVED", "OPS"):
        monkeypatch.setattr(S, n, tmp_path / n.lower())
        (tmp_path / n.lower()).mkdir()
    monkeypatch.setattr(S, "lc", lc)
    return types.SimpleNamespace(tmp=tmp_path, calls=calls)


def test_setup_agents_replaces_a_truncated_plist(box):
    label = "com.macminiops.logrotate"
    f = S.LAUNCH / f"{label}.plist"
    f.write_bytes(TRUNCATED)
    S.ensure_agent(label, {"Label": label, "ProgramArguments": ["/bin/bash", "/bin/ls"]})
    assert launchd.read_plist(f)["Label"] == label and len(list(S.LAUNCH.glob("*.bak-*"))) == 1
    assert any(c[0] == "bootstrap" for c in box.calls)


def test_setup_upgrade_and_workers_skip_a_truncated_plist(box, monkeypatch, capsys):
    from labcli import backup, backupcatch, backuploc

    f = box.tmp / "com.macminiops.backup.plist"
    f.write_bytes(TRUNCATED)
    for mod, name in ((backup, "BK_PLIST"), (backuploc, "MOUNT_PLIST"), (backupcatch, "PLIST")):
        monkeypatch.setattr(mod, name, f)
    monkeypatch.setattr(autoupdate, "AGENTS", box.tmp)
    S.jobs_via_panel()
    (S.SAVED / "com.lab.worker.x.plist").write_bytes(TRUNCATED)
    S.workers()
    assert "dilewati (rusak): com.lab.worker.x.plist" in capsys.readouterr().out and f.read_bytes() == TRUNCATED


def test_removing_a_worker_survives_a_truncated_neighbour(tmp_path, monkeypatch):
    for n in ("AGENTS", "DISABLED", "SCRIPTS"):
        monkeypatch.setattr(worker, n, tmp_path / n.lower())
        (tmp_path / n.lower()).mkdir()
    (worker.AGENTS / "com.lab.worker.rusak.plist").write_bytes(TRUNCATED)
    script = worker.SCRIPTS / "api.sh"
    script.write_text("echo\n")
    worker._drop_script({"LabScript": str(script), "Label": "com.lab.worker.api"})
    assert not script.exists()


@pytest.mark.parametrize("raw", BROKEN)
def test_auto_update_reads_macos_updates_from_a_broken_file_as_none(tmp_path, monkeypatch, raw):
    f = tmp_path / "su.plist"
    f.write_bytes(raw)
    monkeypatch.setattr(autoupdate, "SU_PLIST", f)
    monkeypatch.setattr(autoupdate, "sh", lambda *a, **k: types.SimpleNamespace(returncode=0, stdout='{"casks": []}', stderr=""))
    assert autoupdate.outside_items() == []
