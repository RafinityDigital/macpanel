"""`lab setup upgrade`: batas tunggu nginx situs panel diganti sekali, bisa diulang, dan dibatalkan bila nginx menolak."""

import subprocess
import types
from pathlib import Path

import pytest
from labcli import setup as S

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def site(tmp_path, monkeypatch):
    ops = tmp_path / "mp/server"
    for d in ("nginx/sites", "nginx/snippets", "panel/nginx/snippets"):
        (ops / d).mkdir(parents=True)
    (ops / "panel/nginx/snippets/panel_proxy.conf").write_text((REPO / "nginx/snippets/panel_proxy.conf").read_text())
    conf = ops / "nginx/sites/panel.conf"
    conf.write_text(
        f"server {{\n    include {ops}/nginx/snippets/panel_devices.conf;\n    location / {{\n        include {ops}/nginx/snippets/proxy.conf;\n        proxy_pass http://127.0.0.1:9100;\n    }}\n}}\n"
    )
    other = ops / "nginx/sites/api.conf"
    other.write_text(f"include {ops}/nginx/snippets/proxy.conf;\n")
    b = types.SimpleNamespace(ops=ops, conf=conf, other=other, calls=[], rc=0)
    monkeypatch.setattr(S, "OPS", ops)

    def sh(cmd, **k):
        b.calls.append(cmd[1:])
        return subprocess.CompletedProcess(cmd, b.rc if cmd[1] == "-t" else 0, "", "nginx: [emerg] rusak")

    monkeypatch.setattr(S, "sh", sh)
    return b


def test_only_the_panel_site_changes_and_repeating_is_a_no_op(site):
    before = site.other.read_text()
    S.panel_site()
    text = site.conf.read_text()
    assert f"include {site.ops}/nginx/snippets/panel_proxy.conf;" in text and "/proxy.conf;" not in text and "panel_devices.conf" in text
    assert site.other.read_text() == before and site.calls == [["-t"], ["-s", "reload"]]
    assert len(list((site.ops / "nginx").glob("panel.conf.bak-*"))) == 1
    site.calls.clear()
    S.panel_site()
    assert site.conf.read_text() == text and not site.calls


def test_a_rejected_change_is_undone(site):
    before, site.rc = site.conf.read_text(), 1
    with pytest.raises(S.SetupError, match="rusak"):
        S.panel_site()
    assert site.conf.read_text() == before and ["-s", "reload"] not in site.calls
    assert [p.name for p in site.conf.parent.iterdir() if p.name.startswith(".")] == []


def test_your_own_panel_config_is_left_alone(site):
    site.conf.write_text("server { location / { proxy_pass http://127.0.0.1:9100; proxy_read_timeout 900s; } }\n")
    before = site.conf.read_text()
    S.panel_site()
    assert site.conf.read_text() == before and not site.calls


def test_the_panel_snippet_differs_from_the_shared_one_only_in_its_timeout():
    def rules(name):
        return [ln.split("#")[0].strip() for ln in (REPO / "nginx/snippets" / name).read_text().splitlines() if ln.split("#")[0].strip()]

    a, b = rules("proxy.conf"), rules("panel_proxy.conf")
    assert set(a) - set(b) == {"proxy_read_timeout 300s;"} and set(b) - set(a) == {"proxy_read_timeout 3600s;"}


@pytest.fixture
def agents(site, tmp_path, monkeypatch):
    """Empat jadwal seperti yang dipasang versi lama, dan biner panel tiruan."""
    import plistlib

    from labcli import autoupdate, backup, backupcatch, backuploc

    panel = site.ops / "panel/panel"
    panel.write_text("")
    panel.chmod(0o755)
    monkeypatch.setattr(S.launchd, "panel_bin", lambda: panel)
    old = {
        "backup": ("com.macminiops.backup", ["/bin/bash", f"{site.ops}/scripts/backup.sh"], (backup, "BK_PLIST")),
        "backup-mount": ("com.macminiops.backup-mount", ["/bin/bash", f"{site.ops}/scripts/backup.sh"], (backuploc, "MOUNT_PLIST")),
        "backup-catchup": ("com.macminiops.backup-catchup", [f"{site.ops}/scripts/lab", "backup", "catchup"], (backupcatch, "PLIST")),
        "auto-update": ("com.macminiops.auto-update", ["/usr/bin/python3", f"{site.ops}/scripts/lab", "update", "auto", "tick"], None),
    }
    files = {}
    for job, (label, args, target) in old.items():
        mod, name = target or (None, "")
        files[job] = tmp_path / f"{label}.plist"
        files[job].write_bytes(plistlib.dumps({"Label": label, "ProgramArguments": args, "StartCalendarInterval": {"Hour": 4, "Minute": 20}}))
        if name:
            monkeypatch.setattr(mod, name, files[job])
    monkeypatch.setattr(autoupdate, "AGENTS", tmp_path)
    b = types.SimpleNamespace(files=files, panel=panel, loaded=[], off=set(), read=lambda job: plistlib.loads(files[job].read_bytes()))
    monkeypatch.setattr(S, "disabled", lambda label: label in b.off)
    monkeypatch.setattr(S.launchd, "reload_job", lambda lc, dom, label, path: b.loaded.append(label) or subprocess.CompletedProcess([], 0, "", ""))
    return b


def test_old_schedules_move_to_the_panel_binary_and_keep_their_time(agents):
    """Regresi 2026-12-24: bash dari launchd ditolak macOS di disk eksternal, jadi backup terjadwal tidak pernah jalan."""
    agents.off = {"com.macminiops.auto-update"}
    S.jobs_via_panel()
    for job in agents.files:
        p = agents.read(job)
        assert p["ProgramArguments"] == [str(agents.panel), "job", job] and p["StartCalendarInterval"] == {"Hour": 4, "Minute": 20}
    assert agents.loaded == ["com.macminiops.backup", "com.macminiops.backup-mount", "com.macminiops.backup-catchup"], "yang dimatikan tetap mati"
    agents.loaded.clear()
    S.jobs_via_panel()
    assert agents.loaded == []


def test_schedules_without_a_panel_binary_or_edited_by_hand_are_left_alone(agents):
    import plistlib

    agents.files["backup"].write_bytes(plistlib.dumps({"Label": "com.macminiops.backup", "ProgramArguments": ["/opt/keys/punya-saya.sh"]}))
    agents.files["backup-mount"].unlink()
    agents.panel.chmod(0o644)
    S.jobs_via_panel()
    assert agents.loaded == []
    agents.panel.chmod(0o755)
    S.jobs_via_panel()
    assert agents.read("backup")["ProgramArguments"] == ["/opt/keys/punya-saya.sh"] and not agents.files["backup-mount"].exists()
