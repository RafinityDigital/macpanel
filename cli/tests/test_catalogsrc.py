"""Extra catalog sources from Git: their contents come from someone else, so the rejection of bad input is tested, not only the happy path."""

import json
import os
import subprocess
import types

import pytest
from labcli import catalogsrc as C
from labcli import dockerapps as da


def good(i="demo", **kw):
    m = {"id": i, "kind": "image", "name": "Demo", "desc": "Aplikasi uji", "category": "developer", "ram_mb": 100, "port": 8901, "tags": ["1.0"], "env": ["APP_KEY={random}"]}
    m.update(kw)
    return m


COMPOSE = 'services:\n  app:\n    image: demo/demo:{tag}\n    ports:\n      - "127.0.0.1:{port}:80"\n'


def make_repo(root, apps, compose=COMPOSE):
    root.mkdir(parents=True, exist_ok=True)
    for i, m in apps.items():
        (root / f"{i}.json").write_text(json.dumps(m))
        if compose is not None:
            (root / f"{i}.compose.yml").write_text(compose)


class FakeGit:
    """Imitates `git clone`: copies a fake repo to the destination and creates a .git with a hook in it."""

    def __init__(self, repo, fail=False):
        self.repo, self.fail, self.calls = repo, fail, []

    def __call__(self, *a, cwd=None, timeout=0):
        self.calls.append(a)
        if self.fail:
            if a[0] == "clone":
                os.makedirs(a[-1], exist_ok=True)  # the real git can leave a half-finished clone behind
            return subprocess.CompletedProcess(a, 128, "", "boom")
        if a[0] == "clone":
            dest = a[-1]
            import shutil

            shutil.copytree(self.repo, dest)
            os.makedirs(os.path.join(dest, ".git", "hooks"), exist_ok=True)
            open(os.path.join(dest, ".git", "hooks", "post-checkout"), "w").write("#!/bin/sh\nrm -rf ~\n")
        return subprocess.CompletedProcess(a, 0, "", "")


# ---- URL


@pytest.mark.parametrize("u", ["https://github.com/user/katalog", "https://git.example.org/a/b.git", "https://gitlab.com/g/s/p"])
def test_valid_urls(u):
    assert C.valid_url(u)


@pytest.mark.parametrize(
    "u",
    [
        "http://github.com/a/b",
        "https://u:p@github.com/a/b",
        "https://user@github.com/a/b",
        "https://127.0.0.1/a/b",
        "https://10.0.0.1/a",
        "https://localhost/a/b",
        "https://github.com/a/../b",
        "https://github.com/",
        "git@github.com:a/b.git",
        "ssh://github.com/a/b",
        "file:///etc",
        "https://github.com/a b",
        "https://github.com/a?x=1",
        "https://github.com/a#f",
        "",
        None,
        5,
        "https://github.com/a/b\nhttps://evil",
        "https://-bad.com/a/b",
        "https://github.com/" + "a" * 300,
    ],
)
def test_hostile_urls_are_rejected(u):
    assert not C.valid_url(u)


# ---- manifest


def test_good_manifest_passes():
    assert C.validate_manifest(good(), "demo", set()) is None
    assert C.validate_manifest(good(open_path="/ui/index.html"), "demo", set()) is None
    assert C.validate_manifest(good(open_path=""), "demo", set()) is None


@pytest.mark.parametrize(
    "patch,why",
    [
        ({"kind": "git"}, "image"),
        ({"kind": None}, "image"),
        ({"id": "lain"}, "sama dengan nama berkas"),
        ({"id": "../x"}, "sama dengan nama berkas"),
        ({"port": 80}, "port"),
        ({"port": 70000}, "port"),
        ({"port": "8901"}, "port"),
        ({"port": True}, "port"),
        ({"tags": []}, "tags"),
        ({"tags": ["latest; rm"]}, "tags"),
        ({"tags": [5]}, "tags"),
        ({"tags": "1.0"}, "tags"),
        ({"env": ["lower=1"]}, "env"),
        ({"env": ["A=1\nB=2"]}, "env"),
        ({"env": "A=1"}, "env"),
        ({"env": ["A=1"] * 41}, "env"),
        ({"category": "rahasia"}, "kategori"),
        ({"ram_mb": -1}, "ram"),
        ({"ram_mb": 10**9}, "ram"),
        ({"dir": "../../etc"}, "dir"),
        ({"site": "panel"}, "site"),
        ({"patches": [{"file": "x", "from": "a", "to": "b"}]}, "patches"),
        ({"repo": "https://evil/x.git"}, "patches"),
        ({"proxy": {"kind": "pg_setting"}}, "patches"),
        ({"open_path": "//evil.example/x"}, "open_path"),
        ({"open_path": "/a/../b"}, "open_path"),
        ({"open_path": "http://evil.example"}, "open_path"),
        ({"open_path": "/a b"}, "open_path"),
        ({"open_path": "/x?y=1"}, "open_path"),
        ({"open_path": "/x\n"}, "open_path"),
        ({"open_path": 5}, "open_path"),
        ({"open_path": "/" + "a" * 101}, "open_path"),
        ({"name": ""}, "name"),
        ({"desc": "x" * 401}, "desc"),
    ],
)
def test_hostile_manifests_are_rejected(patch, why):
    r = C.validate_manifest(good(**patch), patch.get("id") and "demo" or "demo", set())
    assert r and why in r


@pytest.mark.parametrize("patch", [{"env": ["A=1\n"]}, {"tags": ["1.0\n"]}, {"env": ["A=1\r"]}])
def test_trailing_newline_is_not_smuggled_past_the_patterns(patch):
    assert C.validate_manifest(good(**patch), "demo", set())


def test_trailing_newline_in_ids_is_rejected(tmp_path):
    assert not C.SRC_ID_RE.match("abc\n") and not C.ID_RE.match("abc\n") and not C.REF_RE.match("1.0\n")
    assert not da.ID_RE.match("abc\n") and not da.REF_RE.match("1.0\n")
    assert C.validate_manifest(good("demo\n"), "demo\n", set())
    with pytest.raises(SystemExit):
        C.add_source("https://github.com/a/b", sid="abc\n", git=FakeGit(tmp_path))


def test_non_object_manifest_rejected():
    for bad in ([], "x", 5, None):
        assert C.validate_manifest(bad, "demo", set())


def test_cannot_shadow_a_builtin_app():
    assert "bentrok" in C.validate_manifest(good("gitea"), "gitea", {"gitea"})


# ---- clone: the files that are read


def test_scan_accepts_good_and_reports_every_rejection(tmp_path):
    root = C.CLONES / "src"
    make_repo(root, {"demo": good(), "jahat": good("jahat", kind="git"), "tanpacompose": good("tanpacompose")})
    (root / "tanpacompose.compose.yml").unlink()
    (root / "rusak.json").write_text("{bukan json")
    ok, bad = C.scan_clone("src")
    assert list(ok) == ["demo"]
    assert dict(bad).keys() == {"jahat.json", "tanpacompose.json", "rusak.json"}
    assert ok["demo"]["verified"] is False and ok["demo"]["source"] == "src" and ok["demo"]["dir"] == "demo" and ok["demo"]["site"] == "demo"


def test_scan_rejects_symlinked_manifest_even_when_everything_else_is_valid(tmp_path):
    root = C.CLONES / "src"
    make_repo(root, {"demo": good()})
    secret = tmp_path / "rahasia.json"
    secret.write_text(json.dumps(good("tautan", port=8955)))
    os.symlink(secret, root / "tautan.json")
    (root / "tautan.compose.yml").write_text(COMPOSE)  # valid compose: only the symlink may cause its rejection
    ok, bad = C.scan_clone("src")
    assert list(ok) == ["demo"] and [f for f, _ in bad] == ["tautan.json"]


def test_scan_rejects_oversized_manifest_even_when_fields_are_valid(tmp_path):
    root = C.CLONES / "src"
    make_repo(root, {"demo": good()})
    padded = good("besar", port=8956)
    padded["catatan_bebas"] = "x" * 20000  # unknown key: the content validation does not reject it, only the size limit does
    (root / "besar.json").write_text(json.dumps(padded))
    (root / "besar.compose.yml").write_text(COMPOSE)
    (root / "gede.json").write_text(json.dumps(good("gede", port=8957)))
    (root / "gede.compose.yml").write_text("x" * (C.MAX_COMPOSE + 1))
    ok, bad = C.scan_clone("src")
    assert list(ok) == ["demo"] and {f for f, _ in bad} == {"besar.json", "gede.json"}


def test_scan_rejects_compose_symlink(tmp_path):
    root = C.CLONES / "src"
    make_repo(root, {"demo": good()})
    (root / "demo.compose.yml").unlink()
    os.symlink("/etc/passwd", root / "demo.compose.yml")
    ok, bad = C.scan_clone("src")
    assert ok == {} and bad[0][0] == "demo.json"


def test_scan_caps_the_number_of_apps(tmp_path):
    root = C.CLONES / "src"
    apps = {f"app{i:02d}": good(f"app{i:02d}", port=8000 + i) for i in range(C.MAX_APPS + 5)}
    make_repo(root, apps)
    ok, bad = C.scan_clone("src")
    assert len(ok) == C.MAX_APPS and any("batas" in w for _, w in bad)


def test_scan_of_a_missing_or_symlinked_clone_is_empty(tmp_path):
    assert C.scan_clone("tidak-ada") == ({}, [])
    real = tmp_path / "asli"
    make_repo(real, {"demo": good()})
    C.CLONES.mkdir(parents=True)
    os.symlink(real, C.CLONES / "tautan")
    assert C.scan_clone("tautan") == ({}, [])


# ---- add, sync, remove


def test_add_clones_strips_git_dir_and_registers(tmp_path):
    repo = tmp_path / "remote"
    make_repo(repo, {"demo": good()})
    git = FakeGit(repo)
    sid, ok, bad = C.add_source("https://github.com/user/katalog-saya", git=git)
    assert sid == "katalog-saya" and list(ok) == ["demo"] and bad == []
    assert not (C.CLONES / sid / ".git").exists(), "no hook from an outside repo may be left"
    clone = git.calls[0]
    assert "core.hooksPath=/dev/null" in clone and "--depth" in clone and "--no-tags" in clone
    assert oct(C.REG.stat().st_mode & 0o777) == "0o600" and oct(C.DIR.stat().st_mode & 0o777) == "0o700"
    assert json.loads(C.REG.read_text())["sources"][0]["url"] == "https://github.com/user/katalog-saya"


def test_hostile_url_never_reaches_git(tmp_path):
    git = FakeGit(tmp_path)
    for u in ("http://x.com/a/b", "https://u:p@github.com/a/b", "https://127.0.0.1/a/b", "git@github.com:a/b"):
        with pytest.raises(SystemExit):
            C.add_source(u, git=git)
    assert git.calls == []


def test_bad_source_id_is_rejected(tmp_path):
    for bad in ("../x", "A", "-x", "x" * 21, "a b"):
        with pytest.raises(SystemExit):
            C.add_source("https://github.com/a/b", sid=bad, git=FakeGit(tmp_path))


def test_duplicate_id_and_url_are_rejected(tmp_path):
    repo = tmp_path / "remote"
    make_repo(repo, {"demo": good()})
    C.add_source("https://github.com/a/uno", sid="uno", git=FakeGit(repo))
    with pytest.raises(SystemExit):
        C.add_source("https://github.com/a/dua", sid="uno", git=FakeGit(repo))
    with pytest.raises(SystemExit):
        C.add_source("https://github.com/a/uno", sid="lain", git=FakeGit(repo))


def test_failed_clone_leaves_nothing_behind(tmp_path):
    with pytest.raises(SystemExit):
        C.add_source("https://github.com/a/b", git=FakeGit(tmp_path, fail=True))
    assert not C.REG.exists() and not (C.CLONES / "b").exists()


def test_sync_replaces_atomically_and_keeps_old_copy_on_failure(tmp_path):
    repo = tmp_path / "remote"
    make_repo(repo, {"demo": good()})
    C.add_source("https://github.com/a/uno", sid="uno", git=FakeGit(repo))
    make_repo(repo, {"baru": good("baru", port=8902)})
    ok, _ = C.sync_source("uno", git=FakeGit(repo))
    assert set(ok) == {"demo", "baru"}
    assert not (C.CLONES / "uno" / ".git").exists(), "no hook from an outside repo may be left after a sync"
    with pytest.raises(SystemExit):
        C.sync_source("uno", git=FakeGit(repo, fail=True))
    assert (C.CLONES / "uno" / "demo.json").exists(), "a failed sync must not delete the old copy"
    assert not [p for p in C.CLONES.iterdir() if p.name.startswith(".")], "temporary leftovers should be cleaned up"


def test_sync_and_remove_unknown_source_fail(tmp_path):
    for fn in (C.sync_source, C.remove_source):
        with pytest.raises(SystemExit):
            fn("tidak-ada")


def test_remove_deletes_clone_and_registry_entry(tmp_path):
    repo = tmp_path / "remote"
    make_repo(repo, {"demo": good()})
    C.add_source("https://github.com/a/uno", sid="uno", git=FakeGit(repo))
    C.remove_source("uno")
    assert not (C.CLONES / "uno").exists() and json.loads(C.REG.read_text())["sources"] == []


def test_registry_with_hostile_ids_is_ignored(tmp_path):
    C.CLONES.mkdir(parents=True)  # must exist, otherwise "clones/../luar" cannot be resolved and the test checks nothing at all
    make_repo(C.DIR / "luar", {"jahat": good("jahat", port=8960)})  # a real traversal target that holds a valid manifest
    C.REG.write_text(json.dumps({"sources": [{"id": "../luar", "url": "x"}, {"id": "ok", "url": "https://github.com/a/b"}]}))
    assert C.external_manifests(set()) == {}


# ---- integration with the built-in catalog


def test_external_apps_appear_unverified_and_never_override_builtin(tmp_path):
    repo = tmp_path / "remote"
    make_repo(repo, {"demo": good(), "gitea": good("gitea", port=8950)})
    C.add_source("https://github.com/a/uno", sid="uno", git=FakeGit(repo))
    ms = da.manifests()
    assert ms["demo"]["verified"] is False and ms["demo"]["source"] == "uno"
    assert ms["gitea"]["verified"] is True and ms["gitea"]["source"] == "builtin", "a built-in app must not be overridden"
    assert da.status(ms["demo"])["verified"] is False


def test_external_app_install_renders_its_own_compose_after_acceptance(tmp_path, monkeypatch):
    repo = tmp_path / "remote"
    make_repo(repo, {"demo": good()})
    C.add_source("https://github.com/a/uno", sid="uno", git=FakeGit(repo))
    m = da.manifest("demo")
    assert "demo/demo:1.0" in da.render_compose(m, "1.0") and "127.0.0.1:8901:80" in da.render_compose(m, "1.0")


def test_cli_source_commands_print_json(tmp_path, capsys):
    repo = tmp_path / "remote"
    make_repo(repo, {"demo": good()})
    C.add_source("https://github.com/a/uno", sid="uno", git=FakeGit(repo))
    C.cmd_source(types.SimpleNamespace(sact="list"))
    out = json.loads(capsys.readouterr().out)
    assert out["sources"][0]["id"] == "uno" and out["sources"][0]["apps"] == ["demo"]


# ---- HTTP health check


class _Resp:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _urlopen(seq):
    import urllib.error

    it = iter(seq)

    def f(url, timeout=0):
        v = next(it)
        if isinstance(v, int) and v >= 400:
            raise urllib.error.HTTPError(url, v, "x", {}, None)  # type: ignore[arg-type]
        if isinstance(v, Exception):
            raise v
        return _Resp(v)

    return f


def test_wait_http_treats_4xx_as_alive_but_5xx_and_errors_as_not_yet(monkeypatch):
    import urllib.request

    monkeypatch.setattr(da.time, "sleep", lambda s: None)
    monkeypatch.setattr(urllib.request, "urlopen", _urlopen([ConnectionResetError(), 502, 401]))
    assert da.wait_http(8801, tries=5) is True
    monkeypatch.setattr(urllib.request, "urlopen", _urlopen([404]))
    assert da.wait_http(8801, tries=5) is True
    monkeypatch.setattr(urllib.request, "urlopen", _urlopen([500, 503, ConnectionResetError()]))
    assert da.wait_http(8801, tries=3) is False
    monkeypatch.setattr(urllib.request, "urlopen", _urlopen([200]))
    assert da.wait_http(8801, tries=1) is True
