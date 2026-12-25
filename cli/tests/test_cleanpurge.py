import json
import os
from pathlib import Path

import pytest
from labcli import clean, cleanpurge

DAY = 86400
NOW = 2_000_000_000.0


def mk(home, rel, node=True, lock=True, age_days=60, git=False, nm_files=3):
    """A project with node_modules (or vendor) and a given age. Returns the project folder."""
    proj = home / rel
    proj.mkdir(parents=True, exist_ok=True)
    dep = "node_modules" if node else "vendor"
    (proj / ("package.json" if node else "composer.json")).write_text("{}")
    if lock:
        (proj / ("package-lock.json" if node else "composer.lock")).write_text("{}")
    (proj / "src").mkdir(exist_ok=True)
    (proj / "src/app.js").write_text("x")
    (proj / dep / "pkg").mkdir(parents=True)
    for i in range(nm_files):
        (proj / dep / "pkg" / f"f{i}.js").write_text("data" * 100)
    if git:
        (proj / ".git/logs").mkdir(parents=True)
        for f in ("HEAD", "index", "logs/HEAD"):
            (proj / ".git" / f).write_text("x")
    old = NOW - age_days * DAY
    for p in [proj / dep / "pkg" / f"f{i}.js" for i in range(nm_files)] + [proj / dep / "pkg", proj / dep]:
        os.utime(p, (old, old))
    for p in list(proj.rglob("*")) + [proj]:
        if dep in p.parts[len(proj.parts) :]:
            continue
        os.utime(p, (old, old), follow_symlinks=False)
    return proj


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    return h


def fns(served=(), served_ok=True, procs=(), procs_ok=True):
    return dict(served_fn=lambda: (list(served), served_ok), procs_fn=lambda: (set(procs), procs_ok))


def by_project(res):
    return {r["project"]: r for r in res["rows"]}


def sc(home, **kw):
    return cleanpurge.scan(home, now=NOW, **{**fns(), **kw})


def test_old_project_with_lockfile_is_ok_and_reports_kind_size_idle_and_relative_project(home):
    mk(home, "work/old-node", node=True, age_days=60)
    mk(home, "work/old-php", node=False, age_days=45)
    res = sc(home)
    rows = by_project(res)
    assert set(rows) == {"~/work/old-node", "~/work/old-php"}
    assert rows["~/work/old-node"]["kind"] == "node" and rows["~/work/old-php"]["kind"] == "php"
    assert all(r["state"] == "ok" and r["bytes"] > 0 and r["id"].startswith("pg:") for r in rows.values())
    assert rows["~/work/old-node"]["idle_days"] == 60
    assert res["ok_total"] == res["total"] > 0 and res["complete"] and res["procs_ok"] and res["nginx_ok"] and res["days"] == 30
    assert all("/" not in r["id"] and str(home) not in json.dumps(r) for r in res["rows"])


def test_recent_project_is_listed_but_not_ok_boundary_at_exactly_30_days(home):
    mk(home, "p29", age_days=29)
    mk(home, "p30", age_days=30)
    rows = by_project(sc(home))
    assert rows["~/p29"]["state"] == "recent" and rows["~/p30"]["state"] == "ok"


def test_recent_git_activity_or_source_edit_keeps_project_active(home):
    p = mk(home, "g", age_days=90, git=True)
    for f in ("HEAD", "index", "logs/HEAD"):
        os.utime(p / ".git" / f, (NOW - 2 * DAY, NOW - 2 * DAY))
        assert by_project(sc(home))["~/g"]["state"] == "recent", f
        os.utime(p / ".git" / f, (NOW - 90 * DAY, NOW - 90 * DAY))
    assert by_project(sc(home))["~/g"]["state"] == "ok"
    os.utime(p / "src/app.js", (NOW - DAY, NOW - DAY))
    mk(home, "toplevel", age_days=90)
    (home / "toplevel/README.md").write_text("baru")
    os.utime(home / "toplevel/README.md", (NOW - DAY, NOW - DAY))
    assert by_project(sc(home))["~/toplevel"]["state"] == "recent"
    lock = mk(home, "lockfresh", age_days=90) / "package-lock.json"
    os.utime(lock, (NOW - DAY, NOW - DAY))
    assert by_project(sc(home))["~/lockfresh"]["state"] == "recent"


def test_dependency_dir_changes_do_not_make_project_active(home):
    p = mk(home, "dep-touch", age_days=90)
    os.utime(p / "node_modules", (NOW, NOW))
    os.utime(p / "node_modules/pkg", (NOW, NOW))
    assert by_project(sc(home))["~/dep-touch"]["state"] == "ok"


def test_without_lockfile_it_is_visible_but_never_ok(home):
    mk(home, "nolock", lock=False)
    mk(home, "nolockphp", node=False, lock=False)
    rows = by_project(sc(home))
    assert rows["~/nolock"]["state"] == "nolock" and rows["~/nolockphp"]["state"] == "nolock"


def test_each_lockfile_kind_counts(home):
    for i, lf in enumerate(("package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb", "bun.lock")):
        p = mk(home, f"l{i}", lock=False)
        (p / lf).write_text("x")
        os.utime(p / lf, (NOW - 90 * DAY, NOW - 90 * DAY))
    assert {r["state"] for r in sc(home)["rows"]} == {"ok"}


def test_dirs_named_vendor_or_node_modules_without_manifest_are_ignored(home):
    (home / "site/resources/views/vendor").mkdir(parents=True)
    (home / "site/public/vendor").mkdir(parents=True)
    (home / "site/composer.json").write_text("{}")  # manifest at the root, vendor in a subfolder
    (home / "lonely/node_modules").mkdir(parents=True)
    assert sc(home)["rows"] == []


def test_nested_node_modules_are_not_listed_separately(home):
    p = mk(home, "outer", age_days=90)
    (p / "node_modules/inner").mkdir()
    (p / "node_modules/inner/package.json").write_text("{}")
    (p / "node_modules/inner/node_modules").mkdir()
    rows = sc(home)["rows"]
    assert len(rows) == 1 and rows[0]["project"] == "~/outer"


def test_served_by_nginx_is_never_ok_including_subdir_root_and_unreadable_config(home):
    a = mk(home, "web/a", age_days=90)
    b = mk(home, "web/b", age_days=90)
    c = mk(home, "web/c", age_days=90)
    rows = by_project(sc(home, **fns(served=[os.path.realpath(a), os.path.realpath(b / "public")])))
    assert rows["~/web/a"]["state"] == "served" and rows["~/web/b"]["state"] == "served" and rows["~/web/c"]["state"] == "ok"
    res = sc(home, **fns(served_ok=False))
    assert {r["state"] for r in res["rows"]} == {"served"} and res["nginx_ok"] is False
    assert c.exists()


def test_running_process_inside_project_blocks_and_unknown_process_list_blocks_everything(home):
    a = mk(home, "a", age_days=90)
    mk(home, "b", age_days=90)
    rows = by_project(sc(home, **fns(procs={os.path.realpath(a / "src")})))
    assert rows["~/a"]["state"] == "running" and rows["~/b"]["state"] == "ok"
    res = sc(home, **fns(procs_ok=False))
    assert {r["state"] for r in res["rows"]} == {"procs"} and res["procs_ok"] is False


def test_process_with_cwd_at_an_ancestor_does_not_block_but_cwd_inside_does(home):
    a = mk(home, "work/a", age_days=90)
    mk(home, "work/b", age_days=90)
    for ancestor in ("/", str(home), os.path.realpath(home / "work")):
        rows = by_project(sc(home, **fns(procs={ancestor})))
        assert {r["state"] for r in rows.values()} == {"ok"}, ancestor
    rows = by_project(sc(home, **fns(procs={os.path.realpath(a), os.path.realpath(a / "src")})))
    assert rows["~/work/a"]["state"] == "running" and rows["~/work/b"]["state"] == "ok"


def test_process_cwd_with_same_name_prefix_but_different_folder_does_not_block(home):
    mk(home, "proj", age_days=90)
    mk(home, "proj-extra", age_days=90)
    rows = by_project(sc(home, **fns(procs={os.path.realpath(home / "proj-extra")})))
    assert rows["~/proj"]["state"] == "ok" and rows["~/proj-extra"]["state"] == "running"


def test_nginx_root_that_is_an_ancestor_of_the_project_serves_it(home):
    mk(home, "web/a", age_days=90)
    mk(home, "other/b", age_days=90)
    rows = by_project(sc(home, **fns(served=[os.path.realpath(home / "web")])))
    assert rows["~/web/a"]["state"] == "served" and rows["~/other/b"]["state"] == "ok"
    rows = by_project(sc(home, **fns(served=[os.path.realpath(home / "web-lain")])))
    assert rows["~/web/a"]["state"] == "ok"  # a name prefix without a separator is not a relation


def test_served_roots_parses_nginx_conf_including_disabled_and_root_alias_and_infra_root(tmp_path):
    ng = tmp_path / "server/nginx/sites"
    ng.mkdir(parents=True)
    (ng / "a.conf").write_text("server {\n  root /srv/site-a/public;\n  # root /srv/komentar;\n}\n")
    (ng / "b.conf.disabled").write_text('location /x { alias "/srv/site-b/"; }\n')
    (ng / "c.conf").write_text("root html;\nproxy_pass http://127.0.0.1:1;\n")
    roots, ok = cleanpurge.served_roots(root=tmp_path)
    assert ok and os.path.realpath(tmp_path) in roots
    assert os.path.realpath("/srv/site-a/public") in roots and os.path.realpath("/srv/site-b/") in roots
    (ng / "d.conf").write_text("location / { root /srv/site-d; }\nfastcgi_param DOCUMENT_ROOT $document_root;\nset $x root;\n")
    roots, _ = cleanpurge.served_roots(root=tmp_path)
    assert os.path.realpath("/srv/site-d") in roots and len(roots) == 4, roots
    (ng / "e.conf").write_text("set $site_root /srv/only-var;\n")
    assert os.path.realpath("/srv/only-var") not in cleanpurge.served_roots(root=tmp_path)[0]
    assert os.path.realpath("/srv/komentar") not in roots and not any(r.endswith("/html") for r in roots)
    assert cleanpurge.served_roots(root=tmp_path / "kosong") == ([os.path.realpath(tmp_path / "kosong")], True)


def test_served_roots_unreadable_config_is_reported_not_ok(tmp_path, monkeypatch):
    ng = tmp_path / "server/nginx"
    ng.mkdir(parents=True)
    (ng / "a.conf").write_text("root /x;")
    real = Path.read_text

    def boom(self, *a, **k):
        if self.name == "a.conf":
            raise PermissionError(1, "denied")
        return real(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", boom)
    assert cleanpurge.served_roots(root=tmp_path)[1] is False


def test_infra_root_is_not_scanned_hidden_library_and_symlinks_are_skipped(home, tmp_path, monkeypatch):
    infra = home / "MacPanel"
    mk(home, "MacPanel/wwwroot/site", age_days=90)
    monkeypatch.setattr(cleanpurge, "ROOT", infra)
    mk(home, ".hidden/p", age_days=90)
    mk(home, "Library/p", age_days=90)
    outside = mk(tmp_path, "outside", age_days=90)
    (home / "link").symlink_to(outside)
    mk(home, "ok-one", age_days=90)
    assert [r["project"] for r in sc(home)["rows"]] == ["~/ok-one"]


def test_depth_limit_and_time_limit_and_unreadable(home, monkeypatch):
    mk(home, "a/b/c/d/e/f", age_days=90)  # depth 6 -> still read
    mk(home, "a/b/c/d/e/f/g/too-deep", age_days=90)
    assert [r["project"] for r in sc(home)["rows"]] == ["~/a/b/c/d/e/f"]
    ticks = iter([0.0] + [100.0] * 100)
    res = cleanpurge.scan(home, now=NOW, limit=60, clock=lambda: next(ticks), **fns())
    assert res["complete"] is False
    (home / "denied").mkdir()
    real = os.scandir

    def deny(p):
        if str(p).endswith("denied"):
            raise PermissionError(1, "x")
        return real(p)

    monkeypatch.setattr(os, "scandir", deny)
    assert sc(home)["unreadable"] == ["denied"]


def test_rows_capped_sorted_and_flagged_truncated(home, monkeypatch):
    monkeypatch.setattr(cleanpurge, "MAX_ROWS", 2)
    for i in range(4):
        mk(home, f"p{i}", age_days=90, nm_files=i + 1)
    res = sc(home, size_fn=lambda p: sum(f.stat().st_size for f in Path(p).rglob("*") if f.is_file()))
    assert len(res["rows"]) == 2 and res["truncated"] is True
    assert res["rows"][0]["bytes"] >= res["rows"][1]["bytes"]


# ---------- deletion ----------
def ids_of(home, **kw):
    return {r["project"]: r["id"] for r in cleanpurge.scan(home, now=NOW, **{**fns(), **kw})["rows"]}


def run(home, ids, apply, tmp_path, **kw):
    return cleanpurge.purge(ids, apply, home=home, now=NOW, history_path=tmp_path / "h.jsonl", purge_path=tmp_path / "pg.json", **{**fns(), **kw})


def test_preview_deletes_nothing_apply_deletes_only_selected_dependency_dir(home, tmp_path):
    a = mk(home, "a", age_days=90)
    b = mk(home, "b", age_days=90)
    ids = ids_of(home)
    res = run(home, [ids["~/a"]], False, tmp_path)
    assert res["dry_run"] is True and res["bytes"] > 0 and (a / "node_modules").exists()
    assert not (tmp_path / "h.jsonl").exists()
    res = run(home, [ids["~/a"]], True, tmp_path)
    assert res["dry_run"] is False and res["items"][0]["error"] is None and res["bytes"] == res["items"][0]["bytes"] > 0
    assert not (a / "node_modules").exists()
    assert (a / "package.json").exists() and (a / "package-lock.json").exists() and (a / "src/app.js").exists()
    assert (b / "node_modules/pkg/f0.js").exists()
    hist = json.loads((tmp_path / "h.jsonl").read_text().splitlines()[-1])
    assert str(home) not in json.dumps(hist) and hist["bytes"] == res["bytes"]


@pytest.mark.parametrize(
    "setup,state",
    [
        (dict(age_days=5), "recent"),
        (dict(lock=False), "nolock"),
    ],
)
def test_ineligible_states_are_skipped_with_code_and_never_deleted(home, tmp_path, setup, state):
    p = mk(home, "x", **{"age_days": 90, **setup})
    rid = ids_of(home)["~/x"]
    res = run(home, [rid], True, tmp_path)
    assert res["items"] == [] and res["skipped"][0]["code"] == state and (p / "node_modules").exists()


def test_served_and_running_and_unknown_are_skipped_with_apply(home, tmp_path):
    p = mk(home, "s", age_days=90)
    rid = ids_of(home)["~/s"]
    for kw, code in ((fns(served=[os.path.realpath(p)]), "served"), (fns(procs={os.path.realpath(p)}), "running"), (fns(procs_ok=False), "procs"), (fns(served_ok=False), "served")):
        res = run(home, [rid], True, tmp_path, **kw)
        assert res["items"] == [] and res["skipped"][0]["code"] == code and (p / "node_modules").exists(), code


def test_bad_unknown_and_empty_ids(home, tmp_path):
    p = mk(home, "a", age_days=90)
    for bad in ("../etc", "pg:XYZ", "pg:0123456789ab\n", "", "pg:" + "a" * 13, "in:0123456789ab", None):
        res = run(home, [bad], True, tmp_path)
        assert res["items"] == [] and res["skipped"][0]["code"] == "bad_id", bad
    res = run(home, ["pg:000000000000"], True, tmp_path)
    assert res["skipped"][0]["code"] == "gone" and (p / "node_modules").exists()
    with pytest.raises(clean.CleanError):
        cleanpurge.purge([], True, home=home)


def test_dependency_dir_replaced_by_symlink_after_listing_is_not_followed(home, tmp_path, monkeypatch):
    p = mk(home, "a", age_days=90)
    target = tmp_path / "precious"
    (target / "keep").mkdir(parents=True)
    (target / "keep/data").write_text("penting")
    rid = ids_of(home)["~/a"]
    real = cleanpurge._scan

    def swap(*a, **k):
        r = real(*a, **k)
        shutil_rm(p / "node_modules")
        (p / "node_modules").symlink_to(target)
        return r

    def shutil_rm(x):
        import shutil

        shutil.rmtree(x)

    monkeypatch.setattr(cleanpurge, "_scan", swap)
    res = run(home, [rid], True, tmp_path)
    assert res["items"] == [] and res["skipped"][0]["code"] == "changed"
    assert (target / "keep/data").read_text() == "penting" and (p / "node_modules").is_symlink()


def test_lockfile_removed_between_scan_and_delete_is_not_deleted(home, tmp_path, monkeypatch):
    p = mk(home, "a", age_days=90)
    rid = ids_of(home)["~/a"]
    real = cleanpurge._scan

    def drop(*a, **k):
        r = real(*a, **k)
        (p / "package-lock.json").unlink()
        return r

    monkeypatch.setattr(cleanpurge, "_scan", drop)
    res = run(home, [rid], True, tmp_path)
    assert res["items"] == [] and res["skipped"][0]["code"] == "changed" and (p / "node_modules").exists()


def test_symlink_inside_dependency_dir_removes_link_not_target(home, tmp_path):
    p = mk(home, "a", age_days=90)
    target = tmp_path / "elsewhere"
    target.mkdir()
    (target / "f").write_text("jangan hapus")
    (p / "node_modules/.bin-link").symlink_to(target)
    res = run(home, [ids_of(home)["~/a"]], True, tmp_path)
    assert res["items"][0]["error"] is None and not (p / "node_modules").exists()
    assert (target / "f").read_text() == "jangan hapus"


def test_readonly_dependency_subdir_is_removed_or_error_reported(home, tmp_path):
    p = mk(home, "a", age_days=90)
    os.chmod(p / "node_modules/pkg", 0o500)
    res = run(home, [ids_of(home)["~/a"]], True, tmp_path)
    if res["items"][0]["error"] is None:
        assert not (p / "node_modules").exists()
    else:
        assert res["bytes"] == 0 and isinstance(res["items"][0]["error"], str)
        os.chmod(p / "node_modules/pkg", 0o700)


def test_partial_failure_is_reported_per_item_and_totals_exclude_failed(home, tmp_path, monkeypatch):
    a = mk(home, "a", age_days=90)
    b = mk(home, "b", age_days=90)
    ids = ids_of(home)
    real = cleanpurge._rmtree
    monkeypatch.setattr(cleanpurge, "_rmtree", lambda p: "ditolak" if p.parent.name == "a" else real(p))
    res = run(home, [ids["~/a"], ids["~/b"]], True, tmp_path)
    errs = {i["label"]: i["error"] for i in res["items"]}
    assert errs == {"~/a/node_modules": "ditolak", "~/b/node_modules": None}
    assert res["bytes"] == next(i["bytes"] for i in res["items"] if i["error"] is None)
    assert (a / "node_modules").exists() and not (b / "node_modules").exists()


def test_php_vendor_is_deleted_with_composer_lock_present(home, tmp_path):
    p = mk(home, "lar", node=False, age_days=90)
    res = run(home, [ids_of(home)["~/lar"]], True, tmp_path)
    assert res["items"][0]["label"] == "~/lar/vendor" and not (p / "vendor").exists() and (p / "composer.lock").exists()


def test_control_characters_in_project_names_are_neutralised_and_still_deletable_safely(home, tmp_path):
    p = mk(home, "baris\nbaru", age_days=90)
    rows = sc(home)["rows"]
    assert rows[0]["project"] == "~/baris?baru"
    res = run(home, [rows[0]["id"]], True, tmp_path)
    assert res["items"][0]["error"] is None and not (p / "node_modules").exists()


def test_save_load_roundtrip_permissions_and_corruption(tmp_path):
    p = tmp_path / "c/purge.json"
    data = dict(at=1, rows=[dict(id="pg:0123456789ab", project="~/a", bytes=5, state="ok")], total=5)
    cleanpurge.save(data, p)
    assert cleanpurge.load(p) == data and oct(p.stat().st_mode & 0o777) == "0o600"
    assert cleanpurge.load(tmp_path / "x.json") is None
    for bad in (
        "{x",
        "[]",
        "null",
        '{"rows": "x"}',
        '{"rows": [1]}',
        '{"rows": [{"id": 1}]}',
        '{"rows": [{"id": "a", "project": "b", "bytes": 1, "state": 1}]}',
        '{"rows": [{"id":"a","project":"b","bytes":"1","state":"ok"}]}',
    ):
        p.write_text(bad)
        assert cleanpurge.load(p) is None, bad


def test_running_cwds_parses_lsof_and_fails_closed(monkeypatch):
    import subprocess as sp

    class R:
        def __init__(self, rc, out):
            self.returncode, self.stdout = rc, out

    monkeypatch.setattr(sp, "run", lambda *a, **k: R(0, "p1\nn/tmp\np2\nn/opt/keys/proj\nn(deleted)\n"))
    cwds, ok = cleanpurge.running_cwds()
    assert ok and os.path.realpath("/tmp") in cwds and os.path.realpath("/opt/keys/proj") in cwds
    monkeypatch.setattr(sp, "run", lambda *a, **k: R(2, "x"))
    assert cleanpurge.running_cwds() == (set(), False)
    monkeypatch.setattr(sp, "run", lambda *a, **k: R(0, ""))
    assert cleanpurge.running_cwds()[1] is False

    def boom(*a, **k):
        raise FileNotFoundError

    monkeypatch.setattr(sp, "run", boom)
    assert cleanpurge.running_cwds() == (set(), False)


def test_cli_purge_scan_last_run_roundtrip(home, tmp_path, monkeypatch, capsys):
    import types

    mk(home, "p", age_days=90)
    monkeypatch.setattr(cleanpurge, "PURGE_FILE", tmp_path / "pg.json")
    real = cleanpurge.scan
    monkeypatch.setattr(cleanpurge, "scan", lambda: real(home, now=NOW, **fns()))
    realp = cleanpurge.purge
    monkeypatch.setattr(cleanpurge, "purge", lambda ids, apply: realp(ids, apply, home=home, now=NOW, history_path=tmp_path / "h.jsonl", **fns()))
    ns = lambda **k: types.SimpleNamespace(cact="purge", **k)  # noqa: E731
    assert clean.clean_cmd(ns(pact="last")) is None and json.loads(capsys.readouterr().out) is None
    clean.clean_cmd(ns(pact="scan"))
    out = json.loads(capsys.readouterr().out)
    clean.clean_cmd(ns(pact="last"))
    assert json.loads(capsys.readouterr().out) == out
    rid = out["rows"][0]["id"]
    clean.clean_cmd(ns(pact="run", ids=[rid], apply=False))
    assert json.loads(capsys.readouterr().out)["dry_run"] is True
    clean.clean_cmd(ns(pact="run", ids=[rid], apply=True))
    assert json.loads(capsys.readouterr().out)["bytes"] > 0
    assert clean.clean_cmd(ns(pact="run", ids=[], apply=True)) == 1


def test_apply_removes_deleted_ids_from_saved_scan_and_recomputes_totals_but_preview_and_failures_do_not(home, tmp_path, monkeypatch):
    mk(home, "a", age_days=90)
    mk(home, "b", age_days=90)
    mk(home, "recent", age_days=2)
    cleanpurge.save(cleanpurge.scan(home, now=NOW, **fns()), tmp_path / "pg.json")
    ids = ids_of(home)
    before = cleanpurge.load(tmp_path / "pg.json")
    run(home, [ids["~/a"]], False, tmp_path)
    assert cleanpurge.load(tmp_path / "pg.json") == before  # a preview changes nothing
    real = cleanpurge._rmtree
    monkeypatch.setattr(cleanpurge, "_rmtree", lambda p: "ditolak" if p.parent.name == "b" else real(p))
    run(home, [ids["~/a"], ids["~/b"]], True, tmp_path)
    after = cleanpurge.load(tmp_path / "pg.json")
    left = {r["project"] for r in after["rows"]}
    assert left == {"~/b", "~/recent"}, left  # a was deleted and is crossed off; b failed and stays
    assert after["total"] == sum(r["bytes"] for r in after["rows"]) and after["ok_total"] == next(r["bytes"] for r in after["rows"] if r["project"] == "~/b")
    assert after["complete"] is True and after["days"] == 30  # other fields intact


def test_forget_is_safe_without_saved_scan_corrupt_file_or_empty_ids(tmp_path):
    cleanpurge.forget(["pg:0123456789ab"], path=tmp_path / "tidak-ada.json")
    assert not (tmp_path / "tidak-ada.json").exists()
    p = tmp_path / "rusak.json"
    p.write_text("{rusak")
    cleanpurge.forget(["pg:0123456789ab"], path=p)
    assert p.read_text() == "{rusak"
    cleanpurge.save(dict(at=1, rows=[dict(id="pg:0123456789ab", project="~/a", bytes=5, state="ok")], total=5, ok_total=5), tmp_path / "ok.json")
    cleanpurge.forget([], path=tmp_path / "ok.json")
    assert len(cleanpurge.load(tmp_path / "ok.json")["rows"]) == 1
