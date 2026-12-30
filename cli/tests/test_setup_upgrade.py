"""`macpanel setup upgrade`: the nginx timeout of the panel site is replaced once, can be repeated, and is undone when nginx refuses."""

import plistlib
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


def rules(name):
    return [ln.split("#")[0].strip() for ln in (REPO / "nginx/snippets" / name).read_text().splitlines() if ln.split("#")[0].strip()]


def test_the_panel_snippet_differs_from_the_shared_one_only_in_its_limits_and_compression():
    a, b = set(rules("proxy.conf")), set(rules("panel_proxy.conf"))
    extra = {x for x in b - a if not x.startswith("gzip")}
    assert a - b == {"proxy_read_timeout 300s;"} and extra == {"proxy_read_timeout 3600s;", "client_max_body_size 260m;"}


def test_api_answers_are_never_compressed():
    """A secret compressed together with input from outside can be guessed from its size (BREACH)."""
    kinds = next(x for x in rules("panel_proxy.conf") if x.startswith("gzip_types"))
    assert "json" not in kinds and "*" not in kinds


@pytest.fixture
def released(site):
    """An old installation: the panel snippet has exactly the content of an earlier release, and the panel repo knows that release."""
    site.snip = site.ops / "nginx/snippets/panel_proxy.conf"
    site.old = "proxy_read_timeout 3600s;\n"
    site.snip.write_text(site.old)
    site.new = (site.ops / "panel/nginx/snippets/panel_proxy.conf").read_text()
    plain = S.sh

    def sh(cmd, **k):
        if cmd[0] != "git":
            return plain(cmd, **k)
        return subprocess.CompletedProcess(cmd, 0, "baru\nlama\n" if "log" in cmd else {"baru": site.new, "lama": site.old}[cmd[-1].split(":")[0]], "")

    S.sh = sh  # put back by the monkeypatch of `site`
    return site


def test_an_untouched_panel_snippet_follows_the_release(released):
    S.panel_site()
    assert released.snip.read_text() == released.new and [["-t"], ["-s", "reload"]] == released.calls[:2]
    assert [p.read_text() for p in (released.ops / "nginx").glob("panel_proxy.conf.bak-*")] == [released.old]
    released.calls.clear()
    S.panel_site()
    assert not released.calls


def test_a_panel_snippet_you_edited_is_kept(released):
    released.snip.write_text("proxy_read_timeout 7200s;\n")
    S.panel_site()
    assert released.snip.read_text() == "proxy_read_timeout 7200s;\n"


def test_a_rejected_panel_snippet_is_restored(released):
    released.rc = 1
    with pytest.raises(S.SetupError, match="rusak"):
        S.panel_site()
    assert released.snip.read_text() == released.old and ["-s", "reload"] not in released.calls


@pytest.fixture
def agents(site, tmp_path, monkeypatch):
    """Four schedules as they were installed while there was no panel binary: three by an old version, one by 1.10.0. And a fake binary."""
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
        "auto-update": ("com.macminiops.auto-update", ["/usr/bin/python3", f"{site.ops}/scripts/macpanel", "update", "auto", "tick"], None),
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
    """Regression 2026-12-24: macOS refuses bash from launchd on an external disk, so the scheduled backups never ran."""
    agents.off = {"com.macminiops.auto-update"}
    S.jobs_via_panel()
    for job in agents.files:
        p = agents.read(job)
        assert p["ProgramArguments"] == [str(agents.panel), "job", job] and p["StartCalendarInterval"] == {"Hour": 4, "Minute": 20}
    assert agents.loaded == ["com.macminiops.backup", "com.macminiops.backup-mount", "com.macminiops.backup-catchup"], "what was turned off must stay off"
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


@pytest.fixture
def jobs(tmp_path, monkeypatch):
    """Fake LaunchAgents. `state` = the answer of `launchctl print` per label: None = not loaded."""
    la, panel = tmp_path / "LaunchAgents", tmp_path / "mp/server/panel/panel"
    la.mkdir()
    b = types.SimpleNamespace(state={}, calls=[], fail=set(), panel=str(panel))

    def add(label, argv, state):
        (la / f"{label}.plist").write_bytes(plistlib.dumps({"Label": label, "ProgramArguments": argv}))
        b.state[label] = state

    def lc(verb, target, *rest):
        label = Path(rest[0]).stem if rest else target.rsplit("/", 1)[-1]
        b.calls.append((verb, label))
        now = b.state[label]
        if isinstance(now, list):
            now = now.pop(0) if len(now) > 1 else now[0]
        gone = verb == "print" and (now is None or ("bootout", label) in b.calls)
        rc = 1 if gone or (verb == "bootstrap" and label in b.fail) else 0
        return subprocess.CompletedProcess([], rc, f"gui/501/{label} = {{\n\tstate = {now}\n\tjob state = exited\n}}", "Bootstrap failed: 5")

    b.add, b.did = add, lambda label: [v for v, name in b.calls if name == label and v != "print"]
    monkeypatch.setattr(S, "LAUNCH", la)
    monkeypatch.setattr(S, "lc", lc)
    monkeypatch.setattr(S.launchd, "panel_bin", lambda: panel)
    return b


def test_schedules_that_run_the_panel_are_reloaded_after_its_binary_changes(jobs):
    """macOS kills the first run of a schedule whose binary was replaced after it was loaded: the nightly backup after a release was silently skipped."""
    jobs.add("com.macminiops.backup", [jobs.panel, "job", "backup"], "not running")
    jobs.add("com.macminiops.panel", [jobs.panel, "serve"], "running")
    jobs.add("com.macminiops.logrotate", ["/bin/bash", "/x/logrotate.sh"], "not running")
    jobs.add("com.macminiops.backup-mount", [jobs.panel, "job", "backup-mount"], None)
    S.refresh_panel_jobs()
    assert jobs.did("com.macminiops.backup") == ["bootout", "bootstrap"]
    assert not jobs.did("com.macminiops.panel") and not jobs.did("com.macminiops.logrotate")
    assert not jobs.did("com.macminiops.backup-mount"), "what was turned off on purpose must not be turned on"


def test_a_running_backup_is_waited_for_and_never_cut_off(jobs, capsys):
    jobs.add("com.macminiops.backup", [jobs.panel, "job", "backup"], ["running", "running", "not running"])
    jobs.add("com.macminiops.backup-catchup", [jobs.panel, "job", "backup-catchup"], "running")
    S.refresh_panel_jobs()
    assert jobs.did("com.macminiops.backup") == ["bootout", "bootstrap"]
    assert not jobs.did("com.macminiops.backup-catchup") and "com.macminiops.backup-catchup" in capsys.readouterr().out


def test_one_schedule_that_fails_to_reload_does_not_stop_the_others(jobs):
    jobs.add("com.macminiops.auto-update", [jobs.panel, "job", "auto-update"], "not running")
    jobs.add("com.macminiops.backup", [jobs.panel, "job", "backup"], "not running")
    jobs.fail.add("com.macminiops.auto-update")
    with pytest.raises(S.SetupError, match="auto-update"):
        S.refresh_panel_jobs()
    assert jobs.did("com.macminiops.backup") == ["bootout", "bootstrap"]


def test_a_release_reloads_the_schedules(monkeypatch, tmp_path):
    done = []
    for name in ("panel_site", "jobs_via_panel", "refresh_panel_jobs"):
        monkeypatch.setattr(S, name, lambda name=name: done.append(name))
    monkeypatch.setattr(S.backup, "BK_PLIST", tmp_path / "tidak-ada")
    S.upgrade()
    assert done.index("jobs_via_panel") < done.index("refresh_panel_jobs")


def test_a_release_starts_test_copies_of_older_rules_again(monkeypatch, tmp_path):
    ran = []
    for name in ("panel_site", "jobs_via_panel", "refresh_panel_jobs"):
        monkeypatch.setattr(S, name, lambda: None)
    monkeypatch.setattr(S.backup, "BK_PLIST", tmp_path / "tidak-ada")
    monkeypatch.setattr(S, "stream", lambda cmd, **kw: ran.append(cmd[1:]))
    monkeypatch.setattr(S.previewrec, "DIR", tmp_path)
    S.upgrade()
    assert ["preview", "_renew"] not in ran, "nobody has made a copy here"
    (tmp_path / "preview.json").write_text("{}")
    S.upgrade()
    assert ran.count(["preview", "_renew"]) == 1
