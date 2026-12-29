import os
import time
from pathlib import Path

import pytest
from labcli import clean


def mk(tmp_path):
    h = tmp_path / "home"
    r = h / "MacPanel"
    for d in (
        "Library/Caches/go-build/a",
        "Library/Caches/Homebrew",
        ".npm/_cacache",
        "Library/Logs",
        "MacPanel/backup/staging",
        "MacPanel/backup/migrasi-x-bot",
        "MacPanel/backup/unduh-mac",
        "MacPanel/backup/rutin-penting",
        "Documents",
        ".hermes",
        "MacPanel/wwwroot",
    ):
        (h / d).mkdir(parents=True, exist_ok=True)
    (h / "Library/Caches/go-build/a/f.bin").write_bytes(b"x" * 5000)
    (h / "Library/Caches/Homebrew/b").write_bytes(b"y" * 3000)
    (h / "Documents/penting.txt").write_text("jangan hapus")
    (h / ".hermes/state.db").write_text("jangan hapus")
    (h / "MacPanel/backup/migrasi-x-bot/k.db").write_text("z")
    (h / "MacPanel/backup/unduh-mac/z.dmg").write_text("z")
    (h / "MacPanel/backup/rutin-penting/x").write_text("rutin")
    (h / "MacPanel/backup/staging/s").write_text("s")
    return h, r


@pytest.fixture
def env(tmp_path, monkeypatch):
    h, r = mk(tmp_path)
    monkeypatch.setattr(clean, "running", lambda names: [])
    return h, r, clean.catalog(h, r)


def test_catalog_tiers(env):
    h, r, cat = env
    by = {e["id"]: e for e in cat}
    assert by["go-build"]["tier"] == "safe" and by["bk:migrasi-x-bot"]["tier"] == "careful" and by["bk:unduh-mac"]["tier"] == "careful"
    assert "bk:rutin-penting" not in by and "bk:staging" not in by  # a folder that does not match the pattern never gets in
    for i in ("hermes", "documents", "wwwroot", "backup-routine", "database-data"):
        assert by[i]["tier"] == "show"


def test_dry_run_deletes_nothing(env):
    h, r, cat = env
    res = clean.run(["go-build", "homebrew-cache"], False, False, cat)
    assert res["dry_run"] and res["bytes"] >= 8000
    assert (h / "Library/Caches/go-build/a/f.bin").exists()


def test_apply_safe_removes_contents_keeps_dir(env):
    h, r, cat = env
    res = clean.run(["go-build"], True, False, cat)
    assert res["items"][0]["bytes"] >= 5000 and not res["skipped"]
    assert (h / "Library/Caches/go-build").is_dir() and not list((h / "Library/Caches/go-build").iterdir())
    assert (h / "Library/Caches/Homebrew/b").exists()  # other entries are untouched


def test_careful_needs_confirm(env):
    h, r, cat = env
    res = clean.run(["bk:migrasi-x-bot"], True, False, cat)
    assert res["skipped"][0]["reason"].startswith("tingkat Hati-hati") and (h / "MacPanel/backup/migrasi-x-bot/k.db").exists()
    res = clean.run(["bk:migrasi-x-bot"], True, True, cat)
    assert not (h / "MacPanel/backup/migrasi-x-bot").exists() and (h / "MacPanel/backup/unduh-mac/z.dmg").exists()


@pytest.mark.parametrize("bad", ["hermes", "documents", "wwwroot", "backup-routine", "database-data", "colima-data", "../../etc", "/etc", "bk:rutin-penting", "bk:../staging", "", "nonexistent"])
def test_never_deletes_outside_catalog(env, bad):
    h, r, cat = env
    if bad == "":
        with pytest.raises(clean.CleanError):
            clean.run([], True, True, cat)
        return
    res = clean.run([bad], True, True, cat)
    assert res["items"] == [] and res["skipped"], bad
    assert (h / "Documents/penting.txt").exists() and (h / ".hermes/state.db").exists() and (h / "MacPanel/backup/rutin-penting/x").exists()


def test_busy_process_skips(tmp_path, monkeypatch):
    h, r = mk(tmp_path)
    monkeypatch.setattr(clean, "running", lambda names: ["go"] if "go" in names else [])
    res = clean.run(["go-build"], True, False, clean.catalog(h, r))
    assert "go" in res["skipped"][0]["reason"] and (h / "Library/Caches/go-build/a/f.bin").exists()


def test_symlink_not_followed(env, tmp_path):
    h, r, cat = env
    outside = tmp_path / "luar"
    outside.mkdir()
    (outside / "rahasia").write_text("jangan")
    (h / "Library/Caches/go-build/tautan").symlink_to(outside)
    clean.run(["go-build"], True, False, cat)
    assert (outside / "rahasia").exists() and not (h / "Library/Caches/go-build/tautan").exists()


def test_entry_dir_itself_symlink_ignored(tmp_path, monkeypatch):
    h, r = mk(tmp_path)
    monkeypatch.setattr(clean, "running", lambda names: [])
    outside = tmp_path / "luar2"
    outside.mkdir()
    (outside / "rahasia").write_text("jangan")
    import shutil as sh

    sh.rmtree(h / "Library/Caches/Homebrew")
    (h / "Library/Caches/Homebrew").symlink_to(outside)
    res = clean.run(["homebrew-cache"], True, False, clean.catalog(h, r))
    assert (outside / "rahasia").exists()
    assert res["bytes"] == 0


def test_old_logs_only_rotated(tmp_path):
    d = tmp_path
    old = time.time() - 40 * 86400
    for n in ("a.log.1", "b.gz", "aktif.log", "c.log.2024-01-01"):
        (d / n).write_text("x")
        os.utime(d / n, (old, old))
    (d / "baru.gz").write_text("x")
    names = {f.name for f in clean.old_logs(d)}
    assert names == {"a.log.1", "b.gz", "c.log.2024-01-01"}


def test_scan_leaves_out_what_this_mac_never_had(env, monkeypatch):
    h, r, cat = env
    monkeypatch.setattr(clean.shutil, "which", lambda n: None)
    ids = {x["id"] for x in clean.scan(cat)["rows"]}
    assert {"go-build", "homebrew-cache"} <= ids
    assert not ids & {"hermes-pnpm", "hermes-uv", "composer-cache", "docker-prune", "docker-build-all", "colima-cache", "colima-data"}


def test_scan_reports_unreadable_and_free(env, monkeypatch):
    h, r, cat = env
    monkeypatch.setattr(clean.shutil, "which", lambda n: "/opt/homebrew/bin/" + n)
    monkeypatch.setattr(clean, "docker_ready", lambda: False)
    real = clean.du_bytes
    monkeypatch.setattr(clean, "du_bytes", lambda p, timeout=180: (0, False) if "Homebrew" in str(p) else real(p, timeout))
    d = clean.scan(cat)
    row = next(x for x in d["rows"] if x["id"] == "homebrew-cache")
    assert row["complete"] is False and d["disk_free"] > 0 and d["safe_bytes"] >= 5000
    carefuls = [x for x in d["rows"] if x["tier"] == "careful"]
    assert all(("items" in x) == ("age_days" in x) for x in carefuls), "items and age_days must always come as a pair"
    folder = [x for x in carefuls if x["id"].startswith(("bk:", "cx:"))]
    assert all("items" in x and "age_days" in x for x in folder)
    assert "items" not in next(x for x in carefuls if x["id"] == "docker-build-all")


def test_scan_saved_private(tmp_path):
    p = tmp_path / "s.json"
    clean.save_scan({"a": 1}, p)
    assert oct(p.stat().st_mode & 0o777) == "0o600" and clean.load_scan(p) == {"a": 1}
    assert clean.load_scan(tmp_path / "tidak-ada") is None


def test_label_and_group():
    rows = [(2048000, 1, "/opt/homebrew/opt/php@8.3/sbin/php-fpm --nodaemonize"), (500000, 2, "php-fpm: pool dev"), (100, 3, "/usr/bin/foo bar")]
    g = clean.group_procs(rows)
    assert g[0]["label"] == "PHP-FPM" and g[0]["procs"] == 2 and g[0]["mb"] == round((2048000 + 500000) / 1024)
    assert clean.label_of("/usr/bin/foo bar") == "foo"


def mk_nginx(tmp_path, sites, snippets=None):
    n = tmp_path / "nginx"
    (n / "sites").mkdir(parents=True)
    (n / "snippets").mkdir()
    for k, v in sites.items():
        (n / "sites" / k).write_text(v)
    for k, v in (snippets or {}).items():
        (n / "snippets" / k).write_text(v)
    return n


def test_php_use_maps_pool_sockets_to_versions(tmp_path):
    etc = tmp_path / "etc"
    (etc / "8.5/php-fpm.d").mkdir(parents=True)
    (etc / "8.5/php-fpm.d/adminer.conf").write_text("[adminer]\nlisten = /opt/homebrew/var/run/php-fpm-adminer.sock\n")
    (etc / "8.3/php-fpm.d").mkdir(parents=True)
    n = mk_nginx(tmp_path, {"a.conf": "fastcgi_pass unix:/opt/homebrew/var/run/php-fpm-dev-8.4.sock;"}, {"adminer.conf": "fastcgi_pass unix:/opt/homebrew/var/run/php-fpm-adminer.sock;"})
    assert clean.used_php_versions(n, etc) == {"8.4", "8.5"}


def test_php_use_unknown_socket_blocks_php_suggestions(tmp_path):
    etc = tmp_path / "etc"
    etc.mkdir()
    n = mk_nginx(tmp_path, {"a.conf": "fastcgi_pass unix:/tmp/aneh.sock;"})
    used = clean.used_php_versions(n, etc)
    assert any(u.startswith("?") for u in used)
    svcs = [dict(id="php-8.3", label="PHP 8.3", installed=True, state="running")]
    assert clean.suggestions(svcs, [], used) == []


def test_suggestions_never_stop_php_in_use(tmp_path):
    n = mk_nginx(tmp_path, {"a.conf": "fastcgi_pass unix:/opt/homebrew/var/run/php-fpm-dev-8.4.sock;"})
    used = clean.used_php_versions(n, tmp_path / "kosong")
    svcs = [
        dict(id="php-8.3", label="PHP 8.3", installed=True, state="running"),
        dict(id="php-8.4", label="PHP 8.4", installed=True, state="running"),
        dict(id="docker", label="Docker", installed=True, state="running", optional=True),
        dict(id="netdata", label="Netdata", installed=True, state="stopped", optional=True),
    ]
    out = clean.suggestions(svcs, [dict(label="Docker (Colima VM)", mb=4000)], used)
    ids = [s["id"] for s in out]
    assert "php-8.3" in ids and "php-8.4" not in ids and "netdata" not in ids and out[0]["id"] == "docker" and out[0]["mb"] == 4000
    assert {s["id"]: s["code"] for s in out} == {"php-8.3": "php_unused", "docker": "optional"}, "the UI translates through this code"


def test_cli_exit_and_dry_default(env, monkeypatch, capsys):
    h, r, cat = env
    monkeypatch.setattr(clean, "catalog", lambda *a, **k: cat)
    import types

    a = types.SimpleNamespace(cact="run", ids=["go-build"], apply=False, confirm_careful=False, confirm_review=False)
    assert clean.clean_cmd(a) is None
    assert (h / "Library/Caches/go-build/a/f.bin").exists()
    a = types.SimpleNamespace(cact="run", ids=[], apply=True, confirm_careful=False, confirm_review=False)
    assert clean.clean_cmd(a) == 1


def test_clean_entry_guards_standalone(env, tmp_path):
    h, r, cat = env
    by = {e["id"]: e for e in cat}
    with pytest.raises(clean.CleanError):
        clean.clean_entry(by["documents"], True)
    outside = tmp_path / "luar3"
    outside.mkdir()
    (outside / "rahasia").write_text("jangan")
    link = h / "MacPanel/backup/migrasi-link"
    link.symlink_to(outside)
    e = clean.E("bk:migrasi-link", "x", "careful", [link], "", "", [], kind="tree")
    with pytest.raises(clean.CleanError):
        clean.clean_entry(e, True)
    assert (outside / "rahasia").exists()


def test_mem_top_reads_service_list_as_json(monkeypatch, tmp_path):
    """Regression: `macpanel service list` without --json is not JSON, so the saving suggestions were silently empty."""
    import json as _json
    import subprocess as sp

    calls = []

    def fake_run(cmd, *a, **k):
        calls.append(list(cmd))
        if "service" in cmd:
            ok = "--json" in cmd
            out = _json.dumps([dict(id="docker", label="Docker", installed=True, state="running", optional=True)]) if ok else "tabel teks bukan json"
            return sp.CompletedProcess(cmd, 0, out, "")
        if cmd[0].endswith("ps"):
            return sp.CompletedProcess(cmd, 0, "  204800 11 /usr/bin/limactl hostagent\n", "")
        return sp.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(clean.subprocess, "run", fake_run)
    monkeypatch.setattr(clean, "ROOT", tmp_path)
    res = clean.mem_top()
    assert any(c[-3:] == ["service", "list", "--json"] for c in calls)
    assert [x["id"] for x in res["suggestions"]] == ["docker"]
    assert res["groups"][0]["label"] == "Docker (Colima VM)"


def test_extra_caches_and_hermes_backups(env):
    h, r, cat = env
    (h / ".hermes/backups").mkdir(parents=True, exist_ok=True)
    (h / ".hermes/backups/config.bak").write_text("x")
    (h / ".hermes/cache/pnpm").mkdir(parents=True)
    (h / ".hermes/cache/pnpm/a").write_text("x" * 100)
    (h / "Library/Caches/Google").mkdir(parents=True)
    cat = clean.catalog(h, r)
    by = {e["id"]: e for e in cat}
    assert by["chrome-cache"]["tier"] == "safe" and "Google Chrome" in by["chrome-cache"]["busy"]
    assert by["hermes-pnpm"]["tier"] == "safe" and by["cx:hermes-backups"]["tier"] == "careful"
    assert clean.run(["cx:hermes-backups"], True, False, cat)["skipped"], "a careful entry needs confirmation"
    assert (h / ".hermes/backups/config.bak").exists()
    clean.run(["hermes-pnpm"], True, False, cat)
    assert not (h / ".hermes/cache/pnpm/a").exists() and (h / ".hermes/cache").is_dir()
    assert (h / ".hermes/state.db").exists()


def _docker_entry():
    return next(e for e in clean.catalog() if e["id"] == "docker-prune")


class _R:
    def __init__(self, out="", rc=0):
        self.stdout, self.stderr, self.returncode = out, "", rc


def _fake_docker(monkeypatch, up=True, dangling=("sha256:aa", "sha256:bb")):
    calls = []

    def fake(cmd, **k):
        calls.append(list(cmd))
        if cmd[:2] == ["docker", "info"]:
            return _R("29.0", 0 if up else 1)
        if cmd[:3] == ["docker", "image", "ls"]:
            return _R("\n".join(dangling))
        if cmd[:3] == ["docker", "image", "inspect"]:
            return _R("\n".join("1000" for _ in cmd[5:]))
        return _R("")

    monkeypatch.setattr(clean, "sh", fake)
    monkeypatch.setattr(clean, "running", lambda names: [])
    return calls


def test_docker_prune_is_safe_tier_and_reports_dangling_size(monkeypatch):
    _fake_docker(monkeypatch)
    e = _docker_entry()
    assert e["tier"] == "safe" and e["kind"] == "docker"
    assert clean.entry_size(e) == (2000, True)


def test_docker_prune_dry_run_changes_nothing(monkeypatch):
    calls = _fake_docker(monkeypatch)
    size, err = clean.clean_entry(_docker_entry(), apply=False)
    assert size == 2000 and err is None
    assert not [c for c in calls if "prune" in c], "a dry run must not run prune"


def test_docker_prune_never_touches_volumes_or_used_images(monkeypatch):
    calls = _fake_docker(monkeypatch)
    clean.clean_entry(_docker_entry(), apply=True)
    prunes = [c for c in calls if "prune" in c]
    assert prunes == [["docker", "image", "prune", "-f"], ["docker", "builder", "prune", "-f", "--filter", "until=168h"]]
    flat = " ".join(" ".join(c) for c in calls)
    assert "-a" not in flat and "volume" not in flat and "system" not in flat and "--all" not in flat


def test_docker_prune_refuses_when_docker_is_down(monkeypatch):
    calls = _fake_docker(monkeypatch, up=False)
    assert clean.entry_size(_docker_entry()) == (0, False)
    with pytest.raises(clean.CleanError):
        clean.clean_entry(_docker_entry(), apply=True)
    assert not [c for c in calls if "prune" in c]


# ---------------------------------------------------------------- the docker-build-all and homebrew-old entries


class _Cp:
    def __init__(self, out="", err="", rc=0):
        self.stdout, self.stderr, self.returncode = out, err, rc


@pytest.mark.parametrize(
    "txt,want",
    [
        ("5.224GB", 5_224_000_000),
        ("306.6MB", 306_600_000),
        ("12,345 bytes", None),
        ("1,5KB", 15_000),
        ("0B", 0),
        ("75.2kB", 75_200),
        ("", None),
        (None, None),
        ("abc", None),
        ("3.5 GB", 3_500_000_000),
    ],
)
def test_parse_size(txt, want):
    got = clean.parse_size(txt)
    assert got == want, (txt, got)


def _entry(cat, id_):
    return next(e for e in cat if e["id"] == id_)


def test_new_entries_tiers_and_kinds(env):
    h, r, cat = env
    d, b = _entry(cat, "docker-build-all"), _entry(cat, "homebrew-old")
    assert (d["tier"], d["kind"]) == ("careful", "docker-all") and not d["items"]
    assert (b["tier"], b["kind"], b["busy"]) == ("safe", "brew", ["brew"])
    assert _entry(cat, "docker-prune")["kind"] == "docker", "the old 7-day entry should still exist and be separate"


def test_docker_all_preview_measures_but_never_prunes(env, monkeypatch):
    h, r, cat = env
    calls = []
    monkeypatch.setattr(clean, "docker_ready", lambda: True)

    def fake(cmd, **kw):
        calls.append(cmd)
        if cmd[:3] == ["docker", "system", "df"]:
            return _Cp('{"Type":"Images","Reclaimable":"1GB (7%)"}\n{"Type":"Build Cache","Reclaimable":"5.224GB"}\n')
        raise AssertionError("pratinjau tidak boleh menjalankan " + " ".join(cmd))

    monkeypatch.setattr(clean, "sh", fake)
    res = clean.run(["docker-build-all"], False, False, cat)
    it = res["items"][0]
    assert it["bytes"] == 5_224_000_000 and not it.get("error"), res
    assert all(c[1] != "builder" for c in calls)


def test_docker_all_needs_confirm_careful_and_runs_exact_command(env, monkeypatch):
    h, r, cat = env
    calls = []
    monkeypatch.setattr(clean, "docker_ready", lambda: True)
    monkeypatch.setattr(clean, "sh", lambda cmd, **kw: (calls.append(cmd), _Cp('{"Type":"Build Cache","Reclaimable":"2GB"}\n') if cmd[:3] == ["docker", "system", "df"] else _Cp())[1])
    res = clean.run(["docker-build-all"], True, False, cat)
    assert res["skipped"] and "confirm-careful" in res["skipped"][0]["reason"]
    assert ["docker", "builder", "prune", "-a", "-f"] not in calls
    clean.run(["docker-build-all"], True, True, cat)
    assert ["docker", "builder", "prune", "-a", "-f"] in calls
    assert not any(c[:2] in (["docker", "volume"], ["docker", "system"]) and "prune" in c for c in calls), "volume and system prune must never be used"
    assert not any(c[:2] == ["docker", "image"] and "prune" in c for c in calls)


def test_docker_all_refuses_when_docker_down(env, monkeypatch):
    h, r, cat = env
    monkeypatch.setattr(clean, "docker_ready", lambda: False)
    monkeypatch.setattr(clean, "sh", lambda cmd, **kw: (_ for _ in ()).throw(AssertionError("tidak boleh menjalankan " + " ".join(cmd))))
    res = clean.run(["docker-build-all"], True, True, cat)
    assert res["items"] == [] and "Docker tidak berjalan" in res["skipped"][0]["reason"]


def test_docker_all_reports_prune_failure(env, monkeypatch):
    h, r, cat = env
    monkeypatch.setattr(clean, "docker_ready", lambda: True)
    monkeypatch.setattr(clean, "sh", lambda cmd, **kw: _Cp("", "boom: gagal", 1) if cmd[1] == "builder" else _Cp('{"Type":"Build Cache","Reclaimable":"1GB"}\n'))
    res = clean.run(["docker-build-all"], True, True, cat)
    assert "boom" in (res["items"][0].get("error") or "")


def test_brew_preview_parses_size_and_apply_runs_cleanup_only(env, monkeypatch):
    h, r, cat = env
    calls = []
    monkeypatch.setattr(clean, "running", lambda names: [])

    def fake(cmd, **kw):
        calls.append(cmd)
        if cmd[-2:] == ["cleanup", "-n"]:
            return _Cp("Would remove: /opt/homebrew/Cellar/x/1 (1 files, 1KB)\n==> This operation would free approximately 306.6MB of disk space.\n")
        return _Cp()

    monkeypatch.setattr(clean, "sh", fake)
    assert clean.run(["homebrew-old"], False, False, cat)["items"][0]["bytes"] == 306_600_000
    assert calls == [["/opt/homebrew/bin/brew", "cleanup", "-n"]]
    calls.clear()
    clean.run(["homebrew-old"], True, False, cat)
    assert ["/opt/homebrew/bin/brew", "cleanup"] in calls
    assert not any("--prune" in c or "autoremove" in c or "uninstall" in c for c in calls), "only the default cleanup, no autoremove/uninstall/--prune=all"


def test_brew_busy_and_nothing_to_clean_and_failure(env, monkeypatch):
    h, r, cat = env
    monkeypatch.setattr(clean, "running", lambda names: ["brew"] if "brew" in names else [])
    monkeypatch.setattr(clean, "sh", lambda cmd, **kw: (_ for _ in ()).throw(AssertionError("tidak boleh jalan saat brew sibuk")))
    res = clean.run(["homebrew-old"], True, False, cat)
    assert res["items"] == [] and "sedang berjalan" in res["skipped"][0]["reason"]
    monkeypatch.setattr(clean, "running", lambda names: [])
    monkeypatch.setattr(clean, "sh", lambda cmd, **kw: _Cp("", "", 0))
    assert clean.entry_size(_entry(cat, "homebrew-old")) == (0, True), "nothing was cleaned: 0 bytes, still complete"
    monkeypatch.setattr(clean, "sh", lambda cmd, **kw: _Cp("", "brew rusak", 1))
    assert clean.entry_size(_entry(cat, "homebrew-old")) == (0, False), "measuring failed: it should be marked uncertain, not a trusted 0"


# ---------------------------------------------------------------- protection list (whitelist)


def _wl(tmp_path, body):
    p = tmp_path / "wl.json"
    p.write_text(body)
    return p


def test_whitelist_missing_is_empty_and_valid_roundtrip(tmp_path):
    assert clean.load_whitelist(tmp_path / "tidak-ada.json") == []
    p = tmp_path / "wl.json"
    clean.save_whitelist(["b", "a", "a"], p)
    assert clean.load_whitelist(p) == ["a", "b"]
    assert oct(p.stat().st_mode & 0o777) == "0o600"


@pytest.mark.parametrize(
    "body",
    [
        "{rusak",
        "[]",
        "null",
        '"teks"',
        '{"ids": "go-build"}',
        '{"ids": [1]}',
        '{"ids": ["../etc"]}',
        '{"ids": ["a/b"]}',
        '{"ids": ["-x"]}',
        '{"ids": ["a b"]}',
        '{"ids": ["x"]}'.replace('"x"', '"' + "a" * 91 + '"'),
        '{"ids": [' + ",".join(f'"id{i}"' for i in range(201)) + "]}",
    ],
)
def test_whitelist_corrupt_or_invalid_fails_closed(tmp_path, body):
    with pytest.raises(clean.CleanError, match="daftar perlindungan"):
        clean.load_whitelist(_wl(tmp_path, body))


def test_whitelist_unreadable_fails_closed(tmp_path):
    p = _wl(tmp_path, '{"ids": []}')
    os.chmod(p, 0)
    try:
        if os.access(p, os.R_OK):
            pytest.skip("running as root: permissions are not enforced")
        with pytest.raises(clean.CleanError, match="tidak terbaca"):
            clean.load_whitelist(p)
    finally:
        os.chmod(p, 0o600)


def test_run_skips_whitelisted_in_preview_and_apply_and_still_cleans_others(env, tmp_path):
    h, r, cat = env
    wl = tmp_path / "wl.json"
    clean.save_whitelist(["go-build"], wl)
    for apply in (False, True):
        res = clean.run(["go-build", "homebrew-cache"], apply, False, cat, wl_path=wl, history_path=tmp_path / "hi.jsonl")
        assert [x["id"] for x in res["skipped"]] == ["go-build"] and "dilindungi" in res["skipped"][0]["reason"]
        assert [x["id"] for x in res["items"]] == ["homebrew-cache"]
    assert (h / "Library/Caches/go-build/a").exists(), "what is protected must not be touched"
    assert not (h / "Library/Caches/Homebrew/b").exists(), "what is not protected should still be cleaned"


def test_run_with_corrupt_whitelist_stops_before_touching_anything(env, tmp_path):
    h, r, cat = env
    wl = _wl(tmp_path, "{rusak")
    with pytest.raises(clean.CleanError, match="dihentikan"):
        clean.run(["go-build", "homebrew-cache"], True, False, cat, wl_path=wl, history_path=tmp_path / "hi.jsonl")
    assert (h / "Library/Caches/go-build/a").exists() and (h / "Library/Caches/Homebrew/b").exists()
    assert not (tmp_path / "hi.jsonl").exists()


def test_whitelist_add_remove_rules(env, tmp_path):
    h, r, cat = env
    wl = tmp_path / "wl.json"
    assert clean.whitelist_add("go-build", cat, wl) == ["go-build"]
    assert clean.whitelist_add("go-build", cat, wl) == ["go-build"], "a duplicate must not add anything"
    assert clean.whitelist_add("lc:com.acme.tool", cat, wl) == ["go-build", "lc:com.acme.tool"]
    for bad, msg in (("wwwroot", "hanya ditampilkan"), ("tidak-ada", "tidak ada di katalog"), ("../etc", "tidak sah"), ("", "tidak sah"), ("a/b", "tidak sah"), ("lc:../x", "tidak sah")):
        with pytest.raises(clean.CleanError, match=msg):
            clean.whitelist_add(bad, cat, wl)
    assert clean.whitelist_remove("go-build", wl) == ["lc:com.acme.tool"]
    with pytest.raises(clean.CleanError, match="tidak ada di daftar"):
        clean.whitelist_remove("go-build", wl)


def test_whitelist_add_limit(env, tmp_path):
    h, r, cat = env
    wl = tmp_path / "wl.json"
    clean.save_whitelist([f"lc:app{i}" for i in range(clean.WL_MAX)], wl)
    with pytest.raises(clean.CleanError, match="penuh"):
        clean.whitelist_add("go-build", cat, wl)


def test_scan_marks_protected_and_excludes_them_from_totals(env, monkeypatch, tmp_path):
    h, r, cat = env
    wl = tmp_path / "w.json"
    clean.save_whitelist(["go-build"], wl)
    monkeypatch.setattr(clean, "WHITELIST_FILE", wl)
    d = clean.scan(cat)
    row = {x["id"]: x for x in d["rows"]}
    assert row["go-build"]["protected"] is True and row["homebrew-cache"]["protected"] is False
    assert d["whitelist_error"] == ""
    safe_all = sum(x["bytes"] for x in d["rows"] if x["tier"] == "safe")
    assert d["safe_bytes"] == safe_all - row["go-build"]["bytes"] and row["go-build"]["bytes"] > 0


def test_scan_with_corrupt_whitelist_reports_error_and_does_not_crash(env, monkeypatch, tmp_path):
    h, r, cat = env
    monkeypatch.setattr(clean, "WHITELIST_FILE", _wl(tmp_path, "{rusak"))
    d = clean.scan(cat)
    assert "daftar perlindungan" in d["whitelist_error"] and all(x["protected"] is False for x in d["rows"])


# ---------------------------------------------------------------- history


def test_history_records_only_real_runs_with_bytes_and_skips(env, tmp_path):
    h, r, cat = env
    hp = tmp_path / "hi.jsonl"
    clean.run(["go-build"], False, False, cat, wl_path=tmp_path / "x.json", history_path=hp)
    assert not hp.exists(), "a preview must not be recorded"
    res = clean.run(["go-build", "bk:migrasi-x-bot", "tidak-ada"], True, False, cat, wl_path=tmp_path / "x.json", history_path=hp)
    hist = clean.load_history(path=hp)
    assert hist["runs"] == 1 and hist["total_freed"] == res["bytes"] > 0
    e = hist["entries"][0]
    assert e["ids"] == ["go-build", "bk:migrasi-x-bot", "tidak-ada"] and [i["id"] for i in e["items"]] == ["go-build"]
    assert {s["id"] for s in e["skipped"]} == {"bk:migrasi-x-bot", "tidak-ada"}
    assert oct(hp.stat().st_mode & 0o777) == "0o600"
    assert str(h) not in hp.read_text(), "the history must not contain the home path"


def test_history_excludes_failed_items_from_freed_total(tmp_path):
    hp = tmp_path / "hi.jsonl"
    res = dict(items=[dict(id="a", bytes=100, error=None), dict(id="b", bytes=900, error="gagal")], skipped=[])
    assert clean.record_history(res, ["a", "b"], now=1000, path=hp)
    assert clean.load_history(path=hp)["total_freed"] == 100


def test_history_rotation_order_limit_and_corrupt_lines(tmp_path):
    hp = tmp_path / "hi.jsonl"
    for i in range(clean.HISTORY_KEEP + 30):
        clean.record_history(dict(items=[dict(id="a", bytes=1, error=None)], skipped=[]), ["a"], now=i, path=hp)
    h = clean.load_history(path=hp)
    assert h["runs"] == clean.HISTORY_KEEP and h["entries"][0]["at"] == clean.HISTORY_KEEP + 29, "newest first, old ones should be dropped"
    assert len(clean.load_history(3, path=hp)["entries"]) == 3
    assert len(clean.load_history(10**6, path=hp)["entries"]) == clean.HISTORY_KEEP
    assert len(clean.load_history(-5, path=hp)["entries"]) == 1
    with hp.open("a") as f:
        f.write("{rusak\n[1]\n" + '{"at": "x", "bytes": 1}\n')
    assert clean.load_history(path=hp)["runs"] == clean.HISTORY_KEEP, "damaged/invalid lines should be skipped"
    assert clean.load_history(path=tmp_path / "tidak-ada")["runs"] == 0


def test_history_write_failure_does_not_fail_the_cleanup(env, tmp_path):
    h, r, cat = env
    blocker = tmp_path / "file"
    blocker.write_text("x")
    res = clean.run(["go-build"], True, False, cat, wl_path=tmp_path / "x.json", history_path=blocker / "hi.jsonl")
    assert res["bytes"] > 0 and not (h / "Library/Caches/go-build/a").exists()
    assert clean.record_history(res, ["go-build"], path=blocker / "hi.jsonl") is False


# ---------------------------------------------------------------- deletion safeguards


def test_forbidden_roots(tmp_path, monkeypatch):
    monkeypatch.setattr(clean, "HOME", tmp_path / "a" / "b" / "home")
    (tmp_path / "a" / "b" / "home").mkdir(parents=True)
    assert clean._forbidden_root(Path("/")) and clean._forbidden_root(Path("/Users")) and clean._forbidden_root(Path("/Users/x"))
    assert clean._forbidden_root(tmp_path / "a" / "b" / "home")
    assert not clean._forbidden_root(tmp_path / "a" / "b" / "home" / "Library" / "Caches" / "go-build")


def test_entry_pointing_at_home_or_root_is_refused_before_anything_is_touched(env, monkeypatch):
    h, r, cat = env
    monkeypatch.setattr(clean, "HOME", h)
    (h / "keep.txt").write_text("penting")
    monkeypatch.setattr(clean, "entry_size", lambda e: pytest.fail("the size must not be calculated for a forbidden path"))
    for kind in ("dirs", "tree", "logs"):
        for bad in (h, Path("/")):
            e = clean.E("zz", "ZZ", "safe", [bad], "x", "", [])
            e["kind"] = kind
            for apply in (False, True):  # even the preview is refused
                with pytest.raises(clean.CleanError, match="terlalu dekat ke akar"):
                    clean.clean_entry(e, apply)
    assert (h / "keep.txt").read_text() == "penting"


def test_safe_child_checks(env, tmp_path):
    h, r, cat = env
    d = h / "Library/Caches/go-build"
    assert clean._safe_child(d, d / "a")
    other = tmp_path / "lain"
    other.mkdir()
    (other / "x").write_text("x")
    assert not clean._safe_child(d, other / "x")
    link = d / "tautan"
    link.symlink_to(other)
    assert clean._safe_child(d, link), "a child symlink should be deleted as a link"
    clean.clean_entry(clean.E("zz", "ZZ", "safe", [d], "x", "", []), True)
    assert (other / "x").exists() and not link.exists() and not (d / "a").exists()


def test_child_outside_entry_dir_is_skipped_not_deleted(env, tmp_path, monkeypatch):
    h, r, cat = env
    d = h / "Library/Caches/go-build"
    other = tmp_path / "lain"
    other.mkdir()
    (other / "x").write_text("jangan hapus")
    real = Path.iterdir
    monkeypatch.setattr(Path, "iterdir", lambda self: iter([other / "x"]) if self == d else real(self))
    size, err = clean.clean_entry(clean.E("zz", "ZZ", "safe", [d], "x", "", []), True)
    assert (other / "x").read_text() == "jangan hapus"
    assert err and "bukan langsung di bawah folder entri" in err


def test_history_never_stores_raw_invalid_ids_or_paths(tmp_path):
    hp = tmp_path / "hi.jsonl"
    bad = ["/path/to/Downloads/rahasia.dmg", "../../etc/passwd", "bk:../staging", "a b", "x\ny", "", "a" * 200, "a..b"]
    good = ["go-build", "bk:migrasi-x", "in:0123456789ab", "lc:com.acme.app", "pg:0123456789ab", "la:0123456789ab", "ap:0123456789ab", "op:saved-state"]
    res = dict(items=[dict(id=i, bytes=1, error=None) for i in bad + good], skipped=[dict(id=i, reason="r", code="gone") for i in bad])
    assert clean.record_history(res, bad + good, now=1, path=hp)
    txt = hp.read_text()
    for frag in ("rahasia", "/path/to", "passwd", "staging", "a b"):
        assert frag not in txt, frag
    e = clean.load_history(path=hp)["entries"][0]
    assert e["ids"][-8:] == good and e["ids"][:8] == ["(id tidak sah)"] * 8
    assert [i["id"] for i in e["items"]][-8:] == good and {s["id"] for s in e["skipped"]} == {"(id tidak sah)"}
    assert e["bytes"] == 16


def test_missing_homebrew_or_docker_is_an_unmeasured_row_not_a_crash(monkeypatch):
    def gone(*a, **k):
        raise FileNotFoundError(a[0][0])

    monkeypatch.setattr(clean, "sh", gone)
    assert clean.brew_cleanup_bytes() == (0, False) and clean.docker_ready() is False
