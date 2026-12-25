import json
import os
import plistlib

import pytest
from labcli import clean, cleanapps


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "Library").mkdir(parents=True)
    apps = tmp_path / "Applications"
    apps.mkdir()
    monkeypatch.setattr(cleanapps, "CASKROOM", tmp_path / "Caskroom")
    return home, apps


def cask(tmp_path, token, app, sub="1.0"):
    """What a cask installation leaves: a symlink in Caskroom/<cask>/<version>/ that points to its app."""
    d = tmp_path / "Caskroom" / token / sub
    d.mkdir(parents=True)
    (d / app.name).symlink_to(app)


def mkapp(apps, name, bid, ver="1.0", plist=True, size=2000):
    app = apps / f"{name}.app"
    (app / "Contents/MacOS").mkdir(parents=True)
    if plist:
        (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": bid, "CFBundleName": name, "CFBundleShortVersionString": ver}))
    (app / "Contents/MacOS" / name).write_bytes(b"x" * size)
    return app


def lib(home, base, name, size=500, is_dir=True):
    p = home / "Library" / base / name
    p.parent.mkdir(parents=True, exist_ok=True)
    if is_dir:
        p.mkdir(exist_ok=True)
        (p / "f").write_bytes(b"y" * size)
    else:
        p.write_bytes(b"y" * size)
    return p


def procs(*running, ok=True):
    return lambda: (list(running), ok)


def sc(home, apps, **kw):
    return cleanapps.scan(home, dirs=[str(apps)], **{"procs_fn": procs(), **kw})


def rows(res):
    return {r["name"]: r for r in res["rows"]}


def rm(ids, apply, home, apps, tmp_path, **kw):
    return cleanapps.remove(ids, apply, home=home, dirs=[str(apps)], history_path=tmp_path / "h.jsonl", apps_path=tmp_path / "apps.json", **{"procs_fn": procs(), **kw})


def test_states_ok_unknown_protected_root_running_and_unreadable_process_list(env):
    home, apps = env
    mkapp(apps, "Good", "com.example.good")
    mkapp(apps, "Broken", "x", plist=False)
    mkapp(apps, "Safari", "com.apple.Safari")
    for n, b in (("Hermes", "com.nousresearch.hermes.setup"), ("RustDesk", "com.carriez.rustdesk"), ("Tailscale", "io.tailscale.ipn.macos"), ("WARP", "com.cloudflare.1dot1dot1dot1.macos")):
        mkapp(apps, n, b)
    mkapp(apps, "Busy", "com.example.busy")
    r = rows(sc(home, apps, procs_fn=procs(str(apps / "Busy.app/Contents/MacOS/Busy"))))
    assert {k: v["state"] for k, v in r.items()} == {
        "Good": "ok",
        "Broken": "unknown",
        "Safari": "protected",
        "Hermes": "protected",
        "RustDesk": "protected",
        "Tailscale": "protected",
        "WARP": "protected",
        "Busy": "running",
    }
    assert {v["state"] for v in rows(sc(home, apps, procs_fn=procs(ok=False))).values() if v["name"] in ("Good", "Busy")} == {"procs"}
    assert rows(sc(home, apps, uid=os.getuid() + 1))["Good"]["state"] == "root"


def test_not_writable_parent_is_root_state_even_if_owned(env):
    home, apps = env
    mkapp(apps, "Good", "com.example.good")
    os.chmod(apps, 0o500)
    try:
        assert rows(sc(home, apps))["Good"]["state"] == "root"
    finally:
        os.chmod(apps, 0o700)


def test_process_prefix_must_be_the_app_folder_not_a_name_prefix(env):
    home, apps = env
    mkapp(apps, "Foo", "com.example.foo")
    mkapp(apps, "Foo Pro", "com.example.foopro")
    r = rows(sc(home, apps, procs_fn=procs(str(apps / "Foo Pro.app/Contents/MacOS/Foo Pro"))))
    assert r["Foo"]["state"] == "ok" and r["Foo Pro"]["state"] == "running"


def test_leftovers_split_into_trash_and_keep_and_sizes(env):
    home, apps = env
    mkapp(apps, "Good", "com.example.good")
    lib(home, "Caches", "com.example.good", 700)
    lib(home, "Saved Application State", "com.example.good.savedState", 300)
    lib(home, "HTTPStorages", "com.example.good", 100)
    lib(home, "WebKit", "com.example.good", 50)
    lib(home, "Application Support", "Good", 900)
    lib(home, "Application Support", "com.example.good", 80)
    lib(home, "Preferences", "com.example.good.plist", 20, is_dir=False)
    lib(home, "Containers", "com.example.good", 40)
    lib(home, "LaunchAgents", "com.example.good.helper.plist", 10, is_dir=False)
    lib(home, "Caches", "com.example.other", 999)
    r = rows(sc(home, apps))["Good"]
    acts = {x["kind"]: x["action"] for x in r["leftovers"]}
    assert acts == {
        "caches": "trash",
        "saved_state": "trash",
        "http_storage": "trash",
        "webkit": "trash",
        "app_support_id": "keep",
        "app_support_name": "keep",
        "preferences": "keep",
        "containers": "keep",
        "launch_agent": "keep",
    }
    assert r["trash_bytes"] == sum(x["bytes"] for x in r["leftovers"] if x["action"] == "trash") and r["trash_bytes"] > 0
    assert all(x["path"].startswith("~/Library/") for x in r["leftovers"]) and str(home) not in json.dumps(r)


def test_symlinked_leftover_and_name_with_separator_are_ignored(env, tmp_path):
    home, apps = env
    mkapp(apps, "Good", "com.example.good")
    outside = tmp_path / "luar"
    outside.mkdir()
    (home / "Library/Caches").mkdir()
    (home / "Library/Caches/com.example.good").symlink_to(outside)
    app = apps / "Slash.app"
    (app / "Contents").mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "com.example.slash", "CFBundleName": "A/B"}))
    r = rows(sc(home, apps))
    assert r["Good"]["leftovers"] == [] and r["A/B"]["leftovers"] == []


def test_bundle_id_must_match_safe_pattern(env):
    home, apps = env
    for i, bid in enumerate(("../../etc", "a", "bad id", "x/y.z", "")):
        mkapp(apps, f"B{i}", bid)
    assert {v["state"] for v in sc(home, apps)["rows"]} == {"unknown"}


def test_preview_changes_nothing_and_apply_moves_app_and_safe_leftovers_only(env, tmp_path):
    home, apps = env
    app = mkapp(apps, "Good", "com.example.good")
    other = mkapp(apps, "Other", "com.example.other")
    cache = lib(home, "Caches", "com.example.good", 700)
    state = lib(home, "Saved Application State", "com.example.good.savedState", 300)
    support = lib(home, "Application Support", "Good", 900)
    pref = lib(home, "Preferences", "com.example.good.plist", 20, is_dir=False)
    cont = lib(home, "Containers", "com.example.good", 40)
    other_cache = lib(home, "Caches", "com.example.other", 10)
    rid = rows(sc(home, apps))["Good"]["id"]
    pv = rm([rid], False, home, apps, tmp_path)
    assert pv["dry_run"] and app.exists() and cache.exists() and not (tmp_path / "h.jsonl").exists() and pv["bytes"] > 0
    res = rm([rid], True, home, apps, tmp_path)
    assert res["items"][0]["error"] is None and res["bytes"] == res["items"][0]["bytes"] > 0
    trash = home / ".Trash"
    assert not app.exists() and not cache.exists() and not state.exists() and (trash / "Good.app").exists() and (trash / "com.example.good").exists()
    assert support.exists() and pref.exists() and cont.exists() and other.exists() and other_cache.exists()
    assert (tmp_path / "h.jsonl").exists()


def test_apps_installed_by_homebrew_are_locked_with_the_way_to_remove_them(env, tmp_path):
    """If it were thrown away here, Homebrew would still list it as installed and `brew upgrade` would stop: "It seems the App source ... is not there"."""
    home, apps = env
    made = {n: mkapp(apps, n, f"com.example.{n.lower()}") for n in ("iTerm", "Nested", "Own", "Gone")}
    cask(tmp_path, "iterm2", made["iTerm"])
    cask(tmp_path, "nested", made["Nested"], "2.0/Nested 2.0")
    cask(tmp_path, "old", tmp_path / "elsewhere/Own.app")  # moved or deleted by a person: not an app in this list
    staged = tmp_path / "Caskroom/staged/1.0/Gone.app"  # a real folder, not the trace of an installation
    staged.mkdir(parents=True)
    busy = procs(str(apps / "iTerm.app/Contents/MacOS/iTerm"))
    r = rows(sc(home, apps, procs_fn=busy))
    assert {n: r[n]["state"] for n in made} == {"iTerm": "cask", "Nested": "cask", "Own": "ok", "Gone": "ok"}, "closing the app must not unlock it"
    for name in ("iTerm", "Nested"):
        res = rm([r[name]["id"]], True, home, apps, tmp_path)
        assert res["items"] == [] and made[name].exists()
        assert res["skipped"][0]["code"] == "app_cask" and res["skipped"][0]["reason"] == "dipasang lewat Homebrew; hapus di Sistem > Paket"


def test_an_unreadable_caskroom_offers_nothing(env, tmp_path):
    home, apps = env
    mkapp(apps, "Good", "com.example.good")
    (tmp_path / "Caskroom").mkdir(mode=0)
    try:
        assert rows(sc(home, apps))["Good"]["state"] == "unknown"
    finally:
        os.chmod(tmp_path / "Caskroom", 0o700)


def test_every_guard_blocks_apply(env, tmp_path):
    home, apps = env
    apps_ = {n: mkapp(apps, n, b) for n, b in (("Run", "com.example.run"), ("Safari", "com.apple.Safari"), ("Hermes", "com.nousresearch.hermes.x"), ("Broken", "z"))}
    (apps_["Broken"] / "Contents/Info.plist").unlink()
    r = rows(sc(home, apps, procs_fn=procs(str(apps / "Run.app/Contents/MacOS/Run"))))
    want = {"Run": "app_running", "Safari": "app_protected", "Hermes": "app_protected", "Broken": "app_unknown"}
    for name, code in want.items():
        res = rm([r[name]["id"]], True, home, apps, tmp_path, procs_fn=procs(str(apps / "Run.app/Contents/MacOS/Run")))
        assert res["items"] == [] and res["skipped"][0]["code"] == code and apps_[name].exists(), name
    root = rm([r["Run"]["id"]], True, home, apps, tmp_path, uid=os.getuid() + 1)
    assert root["skipped"][0]["code"] == "app_root" and apps_["Run"].exists()
    unk = rm([r["Run"]["id"]], True, home, apps, tmp_path, procs_fn=procs(ok=False))
    assert unk["skipped"][0]["code"] == "app_procs" and apps_["Run"].exists()


def test_bad_ids_duplicates_gone_and_empty(env, tmp_path):
    home, apps = env
    app = mkapp(apps, "Good", "com.example.good")
    rid = rows(sc(home, apps))["Good"]["id"]
    for bad in ("../x", "ap:XYZ", "ap:0123456789ab\n", "", None, "la:0123456789ab"):
        assert rm([bad], True, home, apps, tmp_path)["skipped"][0]["code"] == "bad_id", bad
    assert rm(["ap:000000000000"], True, home, apps, tmp_path)["skipped"][0]["code"] == "gone"
    res = rm([rid, rid], False, home, apps, tmp_path)
    assert len(res["items"]) == 1 and res["skipped"][0]["code"] == "bad_id" and app.exists()
    with pytest.raises(clean.CleanError):
        cleanapps.remove([], True, home=home)


def test_app_replaced_by_symlink_or_other_bundle_or_started_after_listing_is_not_moved(env, tmp_path, monkeypatch):
    home, apps = env
    app = mkapp(apps, "Good", "com.example.good")
    rid = rows(sc(home, apps))["Good"]["id"]
    real = cleanapps.scan
    outside = mkapp(tmp_path, "Elsewhere", "com.example.good")

    def swap_symlink(*a, **k):
        r = real(*a, **k)
        import shutil

        shutil.rmtree(app)
        app.symlink_to(outside)
        return r

    monkeypatch.setattr(cleanapps, "scan", swap_symlink)
    res = rm([rid], True, home, apps, tmp_path)
    assert res["items"] == [] and res["skipped"][0]["code"] == "changed" and outside.exists() and app.is_symlink()
    app.unlink()
    app2 = mkapp(apps, "Good", "com.example.good")

    def swap_bundle(*a, **k):
        r = real(*a, **k)
        (app2 / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "com.example.different"}))
        return r

    monkeypatch.setattr(cleanapps, "scan", swap_bundle)
    assert rm([rid], True, home, apps, tmp_path)["skipped"][0]["code"] == "changed" and app2.exists()
    monkeypatch.setattr(cleanapps, "scan", real)
    (app2 / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "com.example.good"}))
    calls = iter([([], True), ([str(app2 / "Contents/MacOS/Good")], True)])
    res = rm([rid], True, home, apps, tmp_path, procs_fn=lambda: next(calls))
    assert res["items"] == [] and res["skipped"][0]["code"] == "changed" and app2.exists()


def test_leftover_whose_parent_changed_is_not_moved(env, tmp_path, monkeypatch):
    home, apps = env
    mkapp(apps, "Good", "com.example.good")
    cache = lib(home, "Caches", "com.example.good", 100)
    rid = rows(sc(home, apps))["Good"]["id"]
    real = cleanapps.scan

    def link_parent(*a, **k):
        r = real(*a, **k)
        for row in r["rows"]:
            for lf in row["leftovers"]:
                if lf["kind"] == "caches":
                    lf["path"] = "~/Library/Elsewhere/com.example.good"
        return r

    (home / "Library/Elsewhere/com.example.good").mkdir(parents=True)
    (home / "Library/Elsewhere/com.example.good/f").write_text("x")
    monkeypatch.setattr(cleanapps, "scan", link_parent)
    res = rm([rid], True, home, apps, tmp_path)
    assert res["items"][0]["error"] is None and cache.exists() and (home / "Library/Elsewhere/com.example.good/f").exists()


def test_rename_failure_is_reported_and_leftovers_stay(env, tmp_path, monkeypatch):
    home, apps = env
    app = mkapp(apps, "Good", "com.example.good")
    cache = lib(home, "Caches", "com.example.good", 100)
    rid = rows(sc(home, apps))["Good"]["id"]
    monkeypatch.setattr(os, "rename", lambda a, b: (_ for _ in ()).throw(PermissionError(1, "ditolak")))
    res = rm([rid], True, home, apps, tmp_path)
    assert res["items"][0]["error"] == "ditolak" and res["bytes"] == 0 and app.exists() and cache.exists()


def test_trash_name_collision_gets_unique_name(env, tmp_path):
    home, apps = env
    mkapp(apps, "Good", "com.example.good")
    (home / ".Trash").mkdir()
    (home / ".Trash/Good.app").mkdir()
    rid = rows(sc(home, apps))["Good"]["id"]
    rm([rid], True, home, apps, tmp_path)
    names = sorted(p.name for p in (home / ".Trash").iterdir())
    assert len(names) == 2 and "Good.app" in names


def test_removed_app_is_struck_from_saved_scan_but_preview_and_failure_are_not(env, tmp_path, monkeypatch):
    home, apps = env
    mkapp(apps, "A", "com.example.a")
    mkapp(apps, "B", "com.example.b")
    cleanapps.save(sc(home, apps), tmp_path / "apps.json")
    ids = {r["name"]: r["id"] for r in cleanapps.load(tmp_path / "apps.json")["rows"]}
    before = cleanapps.load(tmp_path / "apps.json")
    rm([ids["A"]], False, home, apps, tmp_path)
    assert cleanapps.load(tmp_path / "apps.json") == before
    real = os.rename
    monkeypatch.setattr(os, "rename", lambda a, b: (_ for _ in ()).throw(PermissionError(1, "x")) if str(a).endswith("B.app") else real(a, b))
    rm([ids["A"], ids["B"]], True, home, apps, tmp_path)
    left = {r["name"] for r in cleanapps.load(tmp_path / "apps.json")["rows"]}
    assert left == {"B"}


def test_save_load_forget_roundtrip_permissions_and_corruption(tmp_path):
    p = tmp_path / "c/apps.json"
    d = dict(at=1, rows=[dict(id="ap:0123456789ab", name="A", bytes=5, state="ok", leftovers=[])], total=1, procs_ok=True)
    cleanapps.save(d, p)
    assert cleanapps.load(p) == d and oct(p.stat().st_mode & 0o777) == "0o600"
    assert cleanapps.load(tmp_path / "x.json") is None
    for bad in (
        "{x",
        "[]",
        "null",
        '{"rows":"x"}',
        '{"rows":[1]}',
        '{"rows":[{"id":1}]}',
        '{"rows":[{"id":"a","name":"b","bytes":"1","state":"ok","leftovers":[]}]}',
        '{"rows":[{"id":"a","name":"b","bytes":1,"state":1,"leftovers":[]}]}',
        '{"rows":[{"id":"a","name":"b","bytes":1,"state":"ok","leftovers":{}}]}',
    ):
        p.write_text(bad)
        assert cleanapps.load(p) is None, bad
    cleanapps.forget(["ap:0123456789ab"], tmp_path / "tidak-ada.json")
    assert not (tmp_path / "tidak-ada.json").exists()


def test_running_apps_parses_ps_and_fails_closed(monkeypatch):
    import subprocess as sp
    from types import SimpleNamespace as N

    monkeypatch.setattr(sp, "run", lambda *a, **k: N(returncode=0, stdout="/Applications/X.app/Contents/MacOS/X\n/usr/bin/zsh\n"))
    assert cleanapps.running_apps() == (["/Applications/X.app/Contents/MacOS/X", "/usr/bin/zsh"], True)
    monkeypatch.setattr(sp, "run", lambda *a, **k: N(returncode=1, stdout="x"))
    assert cleanapps.running_apps() == ([], False)
    monkeypatch.setattr(sp, "run", lambda *a, **k: N(returncode=0, stdout=""))
    assert cleanapps.running_apps()[1] is False

    def boom(*a, **k):
        raise FileNotFoundError

    monkeypatch.setattr(sp, "run", boom)
    assert cleanapps.running_apps() == ([], False)


def test_rows_sorted_by_size_capped_and_control_chars_neutralised(env, monkeypatch):
    home, apps = env
    mkapp(apps, "Small", "com.example.small", size=100)
    mkapp(apps, "Big", "com.example.big", size=90000)
    mkapp(apps, "Line\nBreak", "com.example.nl", size=500)
    r = sc(home, apps)
    assert [x["name"] for x in r["rows"]][0] == "Big" and "Line?Break" in [x["name"] for x in r["rows"]]
    monkeypatch.setattr(cleanapps, "MAX_ROWS", 2)
    r = sc(home, apps)
    assert len(r["rows"]) == 2 and r["total"] == 3


def test_cli_apps_scan_last_remove(env, tmp_path, monkeypatch, capsys):
    import types

    home, apps = env
    mkapp(apps, "Good", "com.example.good")
    monkeypatch.setattr(cleanapps, "APPS_FILE", tmp_path / "a.json")
    monkeypatch.setattr(cleanapps, "HOME", home)
    monkeypatch.setattr(cleanapps, "APP_DIRS", (str(apps),))
    for fn in (cleanapps.scan, cleanapps.remove):
        d = list(fn.__defaults__)
        d[[i for i, v in enumerate(d) if getattr(v, "__name__", "") == "running_apps"][0]] = procs()
        monkeypatch.setattr(fn, "__defaults__", tuple(d))
    monkeypatch.setattr(clean, "HISTORY_FILE", tmp_path / "h")
    ns = lambda **k: types.SimpleNamespace(cact="apps", **k)  # noqa: E731
    assert clean.clean_cmd(ns(aact="last")) is None and json.loads(capsys.readouterr().out) is None
    clean.clean_cmd(ns(aact="scan"))
    out = json.loads(capsys.readouterr().out)
    clean.clean_cmd(ns(aact="last"))
    assert json.loads(capsys.readouterr().out) == out
    rid = out["rows"][0]["id"]
    clean.clean_cmd(ns(aact="remove", ids=[rid], apply=False))
    assert json.loads(capsys.readouterr().out)["dry_run"] is True
    clean.clean_cmd(ns(aact="remove", ids=[rid], apply=True))
    assert json.loads(capsys.readouterr().out)["bytes"] > 0
    assert clean.clean_cmd(ns(aact="remove", ids=[], apply=True)) == 1


def test_bundle_id_with_trailing_newline_is_unknown(env):
    home, apps = env
    mkapp(apps, "Nl", "com.example.nl\n")
    assert rows(sc(home, apps))["Nl"]["state"] == "unknown"


def test_app_name_with_slash_never_lists_a_nested_support_path(env):
    home, apps = env
    app = apps / "Slash.app"
    (app / "Contents").mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "com.example.slash", "CFBundleName": "A/B"}))
    lib(home, "Application Support", "A/B", 100)
    assert rows(sc(home, apps))["A/B"]["leftovers"] == []


def test_name_equal_to_bundle_id_lists_support_folder_once(env):
    home, apps = env
    app = apps / "Same.app"
    (app / "Contents").mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "com.example.same", "CFBundleName": "com.example.same"}))
    lib(home, "Application Support", "com.example.same", 100)
    assert [x["kind"] for x in rows(sc(home, apps))["com.example.same"]["leftovers"]] == ["app_support_id"]


def test_leftover_swapped_for_symlink_after_scan_is_not_moved_and_move_failure_lowers_total(env, tmp_path, monkeypatch):
    home, apps = env
    mkapp(apps, "Good", "com.example.good")
    cache = lib(home, "Caches", "com.example.good", 100)
    state = lib(home, "Saved Application State", "com.example.good.savedState", 100)
    outside = tmp_path / "luar"
    outside.mkdir()
    (outside / "keep").write_text("jangan")
    rid = rows(sc(home, apps))["Good"]["id"]
    real = cleanapps.scan

    def swap(*a, **k):
        r = real(*a, **k)
        import shutil

        shutil.rmtree(cache)
        cache.symlink_to(outside)
        return r

    monkeypatch.setattr(cleanapps, "scan", swap)
    res = rm([rid], True, home, apps, tmp_path)
    assert (outside / "keep").exists() and cache.is_symlink() and not state.exists()
    assert res["items"][0]["error"] is None


def test_failed_leftover_move_is_excluded_from_reported_bytes_and_failed_app_move_reports_zero(env, tmp_path, monkeypatch):
    home, apps = env
    app = mkapp(apps, "Good", "com.example.good", size=3000)
    lib(home, "Caches", "com.example.good", 800)
    lib(home, "WebKit", "com.example.good", 400)
    r = rows(sc(home, apps))["Good"]
    full = r["bytes"] + r["trash_bytes"]
    webkit = next(x["bytes"] for x in r["leftovers"] if x["kind"] == "webkit")
    real = os.rename
    monkeypatch.setattr(os, "rename", lambda a, b: (_ for _ in ()).throw(PermissionError(1, "x")) if str(a).endswith("WebKit/com.example.good") else real(a, b))
    res = rm([r["id"]], True, home, apps, tmp_path)
    assert res["items"][0]["bytes"] == full - webkit and res["bytes"] == full - webkit
    app2 = mkapp(apps, "Other", "com.example.other")
    monkeypatch.setattr(os, "rename", lambda a, b: (_ for _ in ()).throw(PermissionError(1, "ditolak")))
    rid2 = rows(sc(home, apps))["Other"]["id"]
    res = rm([rid2], True, home, apps, tmp_path)
    assert res["items"][0]["bytes"] == 0 and res["items"][0]["error"] == "ditolak" and app2.exists() and app.parent.exists()
