import os
from types import SimpleNamespace

import pytest
from labcli import clean, cleanopt

NOW = 2_000_000_000.0
DAY = 86400


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    (h / "Library/Saved Application State").mkdir(parents=True)
    return h


def saved(home, bid, age=60, files=2):
    d = home / "Library/Saved Application State" / f"{bid}.savedState"
    d.mkdir()
    for i in range(files):
        (d / f"f{i}.data").write_text("x" * 100)
    old = NOW - age * DAY
    for p in list(d.iterdir()) + [d]:
        os.utime(p, (old, old))
    return d


def names(*n, ok=True):
    return lambda: ({x.lower() for x in n}, ok)


def test_scan_counts_only_old_not_running_and_reports_skipped(home, tmp_path):
    saved(home, "com.example.Old", 60)
    saved(home, "com.example.Fresh", 5)
    saved(home, "com.apple.Safari", 90)
    r = cleanopt.scan(home, NOW, names_fn=names("Safari"), ql_dir=tmp_path / "ql")
    t = {x["id"]: x for x in r["tasks"]}
    assert t["op:saved-state"]["count"] == 1 and t["op:saved-state"]["skipped"] == 1 and t["op:saved-state"]["bytes"] == 200
    assert t["op:ql-cache"]["count"] == 0 and t["op:ql-cache"]["bytes"] == 0


def test_boundary_exactly_30_days_included_29_not(home):
    saved(home, "com.example.A", 30)
    saved(home, "com.example.B", 29)
    cands, _ = cleanopt.saved_candidates(home, NOW, names())
    assert [c[0].name for c in cands] == ["com.example.A.savedState"]


def test_preview_deletes_nothing_apply_removes_only_old_and_records(home, tmp_path):
    old = saved(home, "com.example.Old", 60)
    fresh = saved(home, "com.example.Fresh", 5)
    h = tmp_path / "h.jsonl"
    res = cleanopt.run(["op:saved-state"], False, home=home, now=NOW, names_fn=names(), history_path=h)
    assert res["dry_run"] and old.exists() and res["bytes"] == 200 and not h.exists()
    res = cleanopt.run(["op:saved-state"], True, home=home, now=NOW, names_fn=names(), history_path=h)
    assert not old.exists() and fresh.exists() and res["bytes"] == 200 and res["items"][0]["error"] is None and h.exists()


def test_running_app_and_unknown_process_list_are_skipped_never_deleted(home, tmp_path):
    d = saved(home, "com.apple.Safari", 90)
    res = cleanopt.run(["op:saved-state"], True, home=home, now=NOW, names_fn=names("Safari"), history_path=tmp_path / "h")
    assert d.exists() and res["skipped"][0]["code"] == "running" and res["bytes"] == 0
    res = cleanopt.run(["op:saved-state"], True, home=home, now=NOW, names_fn=names(ok=False), history_path=tmp_path / "h")
    assert d.exists() and res["skipped"][0]["code"] == "procs" and res["items"] == []


def test_nothing_to_do_is_recorded_honestly_as_zero(home, tmp_path):
    res = cleanopt.run(["op:saved-state"], True, home=home, now=NOW, names_fn=names(), history_path=tmp_path / "h")
    assert res["items"][0]["bytes"] == 0 and res["bytes"] == 0 and res["items"][0]["error"] is None


def test_symlink_and_odd_names_are_ignored(home, tmp_path):
    base = home / "Library/Saved Application State"
    outside = tmp_path / "luar"
    outside.mkdir()
    (outside / "keep").write_text("jangan")
    (base / "evil.savedState").symlink_to(outside)
    (base / "bad name!.savedState").mkdir()
    (base / "file.savedState.txt").write_text("x")
    res = cleanopt.run(["op:saved-state"], True, home=home, now=NOW, names_fn=names(), history_path=tmp_path / "h")
    assert (outside / "keep").exists() and (base / "bad name!.savedState").exists() and res["bytes"] == 0


def test_swapped_for_symlink_after_listing_is_skipped(home, tmp_path, monkeypatch):
    d = saved(home, "com.example.Old", 60)
    outside = tmp_path / "luar"
    outside.mkdir()
    (outside / "keep").write_text("jangan")
    real = cleanopt.saved_candidates

    def swap(*a, **k):
        r = real(*a, **k)
        import shutil

        shutil.rmtree(d)
        d.symlink_to(outside)
        return r

    monkeypatch.setattr(cleanopt, "saved_candidates", swap)
    res = cleanopt.run(["op:saved-state"], True, home=home, now=NOW, names_fn=names(), history_path=tmp_path / "h")
    assert (outside / "keep").exists() and res["skipped"][0]["code"] == "changed"


def test_ql_cache_reports_real_difference_and_errors(tmp_path):
    ql = tmp_path / "ql"
    ql.mkdir()
    (ql / "a").write_text("x" * 500)
    calls = []

    def clear(a):
        calls.append(a)
        (ql / "a").unlink()
        return SimpleNamespace(returncode=0)

    h = tmp_path / "h"
    pv = cleanopt.run(["op:ql-cache"], False, ql_dir=ql, runner=clear, history_path=h)
    assert pv["items"][0]["bytes"] == 500 and calls == [] and (ql / "a").exists()
    res = cleanopt.run(["op:ql-cache"], True, ql_dir=ql, runner=clear, history_path=h)
    assert calls == [["/usr/bin/qlmanage", "-r", "cache"]] and res["bytes"] == 500
    (ql / "b").write_text("y" * 300)
    res = cleanopt.run(["op:ql-cache"], True, ql_dir=ql, runner=lambda a: SimpleNamespace(returncode=0), history_path=h)
    assert res["bytes"] == 0 and res["items"][0]["error"] is None  # nothing changed, and that is recorded as it is
    res = cleanopt.run(["op:ql-cache"], True, ql_dir=ql, runner=lambda a: SimpleNamespace(returncode=1), history_path=h)
    assert res["items"][0]["error"] and res["bytes"] == 0

    def boom(a):
        raise FileNotFoundError

    assert cleanopt.run(["op:ql-cache"], True, ql_dir=ql, runner=boom, history_path=h)["items"][0]["error"]


def test_unknown_duplicate_and_empty_ids(home, tmp_path):
    res = cleanopt.run(["op:evil", "../x", "op:saved-state", "op:saved-state", None], False, home=home, now=NOW, names_fn=names(), ql_dir=tmp_path / "q")
    assert [s["code"] for s in res["skipped"]] == ["bad_id"] * 4 and len(res["items"]) == 1
    with pytest.raises(clean.CleanError):
        cleanopt.run([], True)


def test_running_names_parses_ps_and_fails_closed(monkeypatch):
    import subprocess as sp

    R = lambda rc, out: SimpleNamespace(returncode=rc, stdout=out)  # noqa: E731
    monkeypatch.setattr(sp, "run", lambda *a, **k: R(0, "/Applications/Safari.app/Contents/MacOS/Safari\n/usr/bin/zsh\n"))
    assert cleanopt.running_names() == ({"safari", "zsh"}, True)
    monkeypatch.setattr(sp, "run", lambda *a, **k: R(1, "x"))
    assert cleanopt.running_names() == (set(), False)
    monkeypatch.setattr(sp, "run", lambda *a, **k: R(0, ""))
    assert cleanopt.running_names()[1] is False

    def boom(*a, **k):
        raise FileNotFoundError

    monkeypatch.setattr(sp, "run", boom)
    assert cleanopt.running_names() == (set(), False)


def test_app_running_heuristic_is_cautious_but_ignores_tiny_names():
    assert cleanopt._app_running("com.apple.Safari", {"safari"})
    assert cleanopt._app_running("com.google.Chrome", {"chrome helper"}) is True  # process name prefix
    assert not cleanopt._app_running("com.example.ab", {"abc"})
    assert not cleanopt._app_running("com.example.Notes", {"safari"})


def test_scan_with_unreadable_process_list_counts_nothing_as_removable(home, tmp_path):
    saved(home, "com.example.Old", 60)
    r = cleanopt.scan(home, NOW, names_fn=names(ok=False), ql_dir=tmp_path / "ql")
    t = {x["id"]: x for x in r["tasks"]}["op:saved-state"]
    assert t["count"] == 0 and t["bytes"] == 0 and t["skipped"] == 1 and t["procs_ok"] is False


def test_old_symlinked_savedstate_pointing_outside_is_not_listed(home, tmp_path):
    outside = tmp_path / "luar"
    outside.mkdir()
    (outside / "keep").write_text("jangan")
    old = NOW - 90 * DAY
    os.utime(outside / "keep", (old, old))
    os.utime(outside, (old, old))
    (home / "Library/Saved Application State/evil.savedState").symlink_to(outside)
    assert cleanopt.saved_candidates(home, NOW, names())[0] == []
