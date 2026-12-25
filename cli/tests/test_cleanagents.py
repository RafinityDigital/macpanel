import os
import plistlib

import pytest
from labcli import clean, cleanagents


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    (h / "Library/LaunchAgents").mkdir(parents=True)
    return h


def agent(home, name, label=None, prog="/nonexistent/prog", args=None, key="ProgramArguments", raw=None):
    p = home / "Library/LaunchAgents" / name
    if raw is not None:
        p.write_bytes(raw)
        return p
    d = {"Label": label or name[:-6]}
    if prog is not None:
        d[key] = [prog] + (args or []) if key == "ProgramArguments" else prog
    p.write_bytes(plistlib.dumps(d))
    return p


class Rec:
    def __init__(self):
        self.calls = []

    def __call__(self, a):
        self.calls.append(a)


def states(home):
    return {r["label"]: r["state"] for r in cleanagents.scan(home)["rows"]}


def test_classification_ok_orphan_unknown_protected_and_rows_exclude_ok(home, tmp_path):
    real = tmp_path / "real-bin"
    real.write_text("x")
    agent(home, "a.ok.plist", prog=str(real))
    agent(home, "b.orphan.plist", prog="/nonexistent/x")
    agent(home, "c.prog.plist", prog="/nonexistent/y", key="Program")
    agent(home, "d.norprog.plist", prog=None)
    agent(home, "e.relative.plist", prog="bin/relative")
    agent(home, "f.broken.plist", raw=b"bukan plist")
    agent(home, "com.macminiops.panel.plist", prog="/nonexistent/z")
    agent(home, "com.apple.thing.plist", prog="/nonexistent/z")
    (home / "Library/LaunchAgents/g.txt").write_text("x")
    agent(home, "h.old.plist.disabled", prog="/nonexistent/q")
    assert states(home) == {
        "b.orphan": "orphan",
        "c.prog": "orphan",
        "d.norprog": "unknown",
        "e.relative": "unknown",
        "f.broken": "unknown",
        "com.macminiops.panel": "protected",
        "com.apple.thing": "protected",
    }
    assert cleanagents.scan(home)["total"] == 8 and cleanagents.scan(home)["unreadable"] is False


def test_symlinked_plist_missing_dir_and_label_must_be_string(home, tmp_path):
    t = agent(home, "t.target.plist")
    (home / "Library/LaunchAgents/link.plist").symlink_to(t)
    assert list(states(home)) == ["t.target"]
    agent(home, "n.plist", raw=plistlib.dumps({"Label": 5, "Program": "/nonexistent"}))
    assert states(home)["n"] == "unknown"
    assert cleanagents.scan(tmp_path / "kosong") == dict(at=cleanagents.scan(tmp_path / "kosong")["at"], rows=[], total=0, unreadable=False)


def ids(home):
    return {r["label"]: r["id"] for r in cleanagents.scan(home)["rows"]}


def do(action, home, i, apply, tmp_path, rec=None):
    return cleanagents.act(action, i, apply, home=home, runner=rec or Rec(), history_path=tmp_path / "h.jsonl")


def test_preview_changes_nothing_and_never_calls_launchctl(home, tmp_path):
    p = agent(home, "x.orphan.plist")
    rec = Rec()
    for act in ("disable", "trash"):
        res = do(act, home, [ids(home)["x.orphan"]], False, tmp_path, rec)
        assert res["dry_run"] is True and res["items"][0]["label"] == "x.orphan" and p.exists()
    assert rec.calls == [] and not (tmp_path / "h.jsonl").exists()


def test_disable_boots_out_then_renames_and_is_reversible(home, tmp_path):
    p = agent(home, "x.orphan.plist")
    rec = Rec()
    res = do("disable", home, [ids(home)["x.orphan"]], True, tmp_path, rec)
    assert res["items"][0]["error"] is None and not p.exists() and (p.parent / "x.orphan.plist.disabled").exists()
    assert rec.calls == [["/bin/launchctl", "bootout", f"gui/{os.getuid()}/x.orphan"]]
    assert "x.orphan" not in states(home)
    os.rename(p.parent / "x.orphan.plist.disabled", p)
    assert states(home) == {"x.orphan": "orphan"}
    assert (tmp_path / "h.jsonl").exists()


def test_trash_moves_to_trash_with_unique_name(home, tmp_path):
    (home / ".Trash").mkdir()
    (home / ".Trash/x.orphan.plist").write_text("lama")
    p = agent(home, "x.orphan.plist")
    res = do("trash", home, [ids(home)["x.orphan"]], True, tmp_path)
    assert res["items"][0]["error"] is None and not p.exists()
    assert (home / ".Trash/x.orphan.plist").read_text() == "lama" and len(list((home / ".Trash").iterdir())) == 2


@pytest.mark.parametrize(
    "name,kw,code", [("a.unknown.plist", dict(prog=None), "agent_unknown"), ("com.macminiops.x.plist", dict(), "agent_protected"), ("com.apple.y.plist", dict(), "agent_protected")]
)
def test_non_orphans_are_never_touched_even_if_id_is_known(home, tmp_path, name, kw, code):
    p = agent(home, name, **kw)
    label = next(r["label"] for r in cleanagents.scan(home)["rows"])
    rec = Rec()
    for act in ("disable", "trash"):
        res = do(act, home, [cleanagents._id(label)], True, tmp_path, rec)
        assert res["items"] == [] and res["skipped"][0]["code"] == code and p.exists()
    assert rec.calls == []


def test_ok_agent_is_gone_for_the_action_and_bad_ids_rejected(home, tmp_path):
    real = tmp_path / "bin"
    real.write_text("x")
    p = agent(home, "fine.plist", prog=str(real))
    for bad in ("../x", "la:XYZ", "la:0123456789ab\n", "", None, "in:0123456789ab"):
        assert do("disable", home, [bad], True, tmp_path)["skipped"][0]["code"] == "bad_id", bad
    assert do("trash", home, [cleanagents._id("fine")], True, tmp_path)["skipped"][0]["code"] == "gone" and p.exists()
    with pytest.raises(clean.CleanError):
        cleanagents.act("disable", [], True, home=home)
    with pytest.raises(clean.CleanError):
        cleanagents.act("delete", ["la:0123456789ab"], True, home=home)


def test_program_reappears_between_scan_and_action_is_not_touched(home, tmp_path, monkeypatch):
    prog = tmp_path / "later-bin"
    p = agent(home, "x.orphan.plist", prog=str(prog))
    rid = ids(home)["x.orphan"]
    real = cleanagents.scan

    def late(*a, **k):
        r = real(*a, **k)
        prog.write_text("x")
        return r

    monkeypatch.setattr(cleanagents, "scan", late)
    res = do("disable", home, [rid], True, tmp_path, Rec())
    assert res["items"] == [] and res["skipped"][0]["code"] == "changed" and p.exists()


def test_plist_replaced_by_symlink_between_scan_and_action_is_not_touched(home, tmp_path, monkeypatch):
    p = agent(home, "x.orphan.plist")
    other = tmp_path / "elsewhere.plist"
    other.write_bytes(p.read_bytes())
    rid = ids(home)["x.orphan"]
    real = cleanagents.scan

    def swap(*a, **k):
        r = real(*a, **k)
        p.unlink()
        p.symlink_to(other)
        return r

    monkeypatch.setattr(cleanagents, "scan", swap)
    res = do("trash", home, [rid], True, tmp_path, Rec())
    assert res["items"] == [] and res["skipped"][0]["code"] == "changed" and other.exists() and p.is_symlink()


def test_rename_failure_is_reported_per_item(home, tmp_path, monkeypatch):
    p = agent(home, "x.orphan.plist")
    monkeypatch.setattr(os, "rename", lambda a, b: (_ for _ in ()).throw(PermissionError(1, "ditolak")))
    res = do("disable", home, [ids(home)["x.orphan"]], True, tmp_path)
    assert res["items"][0]["error"] == "ditolak" and p.exists()


def test_launchctl_failure_does_not_block_file_handling(home, tmp_path):
    agent(home, "x.orphan.plist")

    def boom(a):
        raise FileNotFoundError

    res = cleanagents.act("disable", [ids(home)["x.orphan"]], True, home=home, runner=boom, history_path=tmp_path / "h.jsonl")
    assert res["items"][0]["error"] is None


def test_symlinked_plist_with_its_own_label_is_never_listed(home, tmp_path):
    outside = tmp_path / "luar.plist"
    outside.write_bytes(plistlib.dumps({"Label": "luar.orphan", "Program": "/nonexistent/x"}))
    (home / "Library/LaunchAgents/luar.plist").symlink_to(outside)
    assert states(home) == {}


def test_program_that_is_a_dangling_symlink_counts_as_present_conservatively(home, tmp_path):
    link = tmp_path / "prog-link"
    link.symlink_to(tmp_path / "tidak-ada")
    agent(home, "x.dangling.plist", prog=str(link))
    assert states(home) == {}


def test_program_on_an_unmounted_disk_or_behind_a_refusal_is_not_an_orphan(home, tmp_path):
    """An external SSD that is disconnected right now, or a folder that may not be viewed: the program is not proven gone, so do not offer to throw it away."""
    agent(home, "com.acme.ssd.plist", prog="/Volumes/Disk yang tidak terpasang/bin/x")
    locked = tmp_path / "terkunci"
    (locked / "bin").mkdir(parents=True)
    agent(home, "com.acme.locked.plist", prog=str(locked / "bin/x"))
    agent(home, "com.acme.hilang.plist", prog=str(tmp_path / "tidak/ada"))
    locked.chmod(0)
    try:
        assert states(home) == {"com.acme.ssd": "unknown", "com.acme.locked": "unknown", "com.acme.hilang": "orphan"}
        rec = Rec()
        res = cleanagents.act("trash", [cleanagents._id("com.acme.ssd")], True, home=home, runner=rec, history_path=tmp_path / "h.json")
        assert not res["items"] and rec.calls == [] and (home / "Library/LaunchAgents/com.acme.ssd.plist").exists()
    finally:
        locked.chmod(0o700)
