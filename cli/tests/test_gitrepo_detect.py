"""The modules behind site sources, one function at a time and without a network: address rules, fingerprints and limits of git (gitrepo.py),
recognising projects (detect.py), moving deleted folders (sitesrc.py), and which database a Laravel project uses (laravelsetup.py)."""

import errno
import json
import os
import types
from pathlib import Path

import pytest
from labcli import detect, gitrepo, laravelsetup, sitesrc


@pytest.mark.parametrize(
    ("url", "host"),
    [
        ("https://github.com/org/repo.git", "github.com"),
        ("https://GitLab.contoh.example:8443/a/b/c", "gitlab.contoh.example"),
        ("git@github.com:org/repo.git", "github.com"),
        ("git@git.contoh.example:~orang/repo", "git.contoh.example"),
    ],
)
def test_accepted_addresses(url, host):
    assert gitrepo.check_url(url) == host


@pytest.mark.parametrize("url", ["https://a:b@github.com/x/y", "https://tok@github.com/x/y", "https://github.com/x/y#ghp_abc", "ssh://a:b@host/x"])
def test_credentials_are_refused_and_not_echoed(url, capsys):
    with pytest.raises(SystemExit):
        gitrepo.check_url(url)
    err = capsys.readouterr().err
    assert "kunci deploy" in err and "tok@" not in err and "ghp_abc" not in err and "a:b" not in err


@pytest.mark.parametrize("b", ["-x", "--upload-pack=x", "a..b", "a/", "x.lock", "a//b", "a b", "a\n", "", "a" * 101])
def test_bad_branches(b):
    with pytest.raises(SystemExit):
        gitrepo.check_branch(b)


def test_environment_is_cut_off_from_the_owner_account(monkeypatch, tmp_path):
    monkeypatch.setattr(gitrepo, "DIR", tmp_path / "ada spasi")
    monkeypatch.setattr(gitrepo, "KNOWN", tmp_path / "ada spasi/known_hosts")
    monkeypatch.setattr(gitrepo, "ENV", {"PATH": "/usr/bin", "SSH_AUTH_SOCK": "/agen", "GIT_ASKPASS": "x", "GIT_SSH": "y"})
    e = gitrepo.env("toko")
    assert "SSH_AUTH_SOCK" not in e and "GIT_ASKPASS" not in e and "GIT_SSH" not in e
    assert (e["GIT_CONFIG_GLOBAL"], e["GIT_CONFIG_NOSYSTEM"], e["GIT_ALLOW_PROTOCOL"], e["GIT_TERMINAL_PROMPT"]) == ("/dev/null", "1", "https:ssh", "0")
    import shlex

    args = shlex.split(e["GIT_SSH_COMMAND"])
    assert args[args.index("-i") + 1] == str(tmp_path / "ada spasi/id_ed25519") and "StrictHostKeyChecking=yes" in args
    assert f'UserKnownHostsFile="{tmp_path}/ada spasi/known_hosts"' in args
    assert "StrictHostKeyChecking=no" not in args and "accept-new" not in e["GIT_SSH_COMMAND"]


def test_official_fingerprints_are_whole_sha256_digests():
    for fps in gitrepo.OFFICIAL.values():
        assert len(fps) == 3 and all(len(f) == 43 for f in fps)


def scanned(monkeypatch, key):
    monkeypatch.setattr(gitrepo, "known", lambda h: "")
    monkeypatch.setattr(gitrepo, "scan", lambda h: ("ssh-ed25519", key))


def test_wrong_fingerprint_for_a_known_provider_is_called_out(monkeypatch):
    scanned(monkeypatch, "QUFBQQ==")
    assert gitrepo.host_info("github.com")["official"] is False
    assert gitrepo.host_info("git.contoh.example")["official"] is None
    monkeypatch.setitem(gitrepo.OFFICIAL, "github.com", {gitrepo.fingerprint("QUFBQQ==")})
    assert gitrepo.host_info("github.com")["official"] is True


def test_limits_stop_a_clone_that_is_too_big_or_too_slow(tmp_path):
    env = {"PATH": "/usr/bin:/bin"}
    big = tmp_path / "besar"
    big.mkdir()
    grow = ["/bin/sh", "-c", f"dd if=/dev/zero of={big}/x bs=1048576 count=4 2>/dev/null; exec sleep 20"]
    assert "lebih besar dari" in gitrepo.limited(grow, big, env, secs=20, kb=1024, tick=0.05)
    assert "belum selesai" in gitrepo.limited(["/bin/sleep", "20"], None, env, secs=0.2, tick=0.05)
    assert gitrepo.limited(["/bin/sh", "-c", "echo 'fatal: aneh' >&2; exit 1"], None, env, tick=0.05) == "fatal: aneh"
    assert gitrepo.limited(["/usr/bin/true"], None, env, tick=0.05) == ""


@pytest.mark.parametrize(
    ("said", "why"),
    [
        ("git@h: Permission denied (publickey).\nfatal: Could not read from remote repository.", "server menolak kunci deploy"),
        ("fatal: could not read Username for 'https://h': terminal prompts disabled", "privat"),
        ("fatal: Remote branch x not found in upstream origin", "cabang itu tidak ada"),
        ("ERROR: Repository not found.\nfatal: Could not read from remote repository.", "repositori tidak ditemukan"),
        ("fatal: unable to access 'https://h/': Could not resolve host: h", "nama server tidak ditemukan"),
        ("fatal: unable to access 'https://h/': Failed to connect to h port 443", "tidak menjawab"),
        ("error: RPC failed; curl 56\nfatal: early EOF", "terputus di tengah"),
        ("fatal: Not possible to fast-forward, aborting.", "riwayat di folder ini berbeda"),
    ],
)
def test_git_errors_become_a_next_step(said, why):
    assert why in gitrepo.explain(said)


def test_remote_never_carries_credentials(monkeypatch):
    for url, want in {
        "https://orang:RAHASIA@github.com/a/b.git": ("github.com", "a/b.git", False),
        "git@github.com:a/b.git": ("github.com", "a/b.git", True),
        "ssh://git@h.contoh.example:2222/a/b": ("h.contoh.example", "a/b", True),
        "/srv/www/x.git": ("", "", False),
        "": ("", "", False),
    }.items():
        monkeypatch.setattr(gitrepo, "config", lambda d, *a, url=url: type("R", (), {"stdout": url + "\n"}))
        assert gitrepo.remote("/x") == want


# ---------------------------------------------------------------- project kinds


def make(d, files):
    for rel, text in files.items():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_text(text)
    return d


def pkg(**deps):
    return json.dumps({"dependencies": deps, "scripts": {"start": "x"}})


@pytest.mark.parametrize(
    ("files", "want"),
    [
        ({"artisan": "", "public/index.php": "", "package.json": pkg(vite="7")}, ("laravel", "php", "public")),
        ({"wp-config-sample.php": "", "index.php": ""}, ("wordpress", "php", ".")),
        ({"web/index.php": "", "composer.json": "{}"}, ("php", "php", "web")),
        ({"index.php": ""}, ("php", "php", ".")),
        ({"package.json": pkg(vite="7"), "index.html": ""}, ("build", "statis", "dist")),
        ({"package.json": pkg(**{"react-scripts": "5"}), "public/index.html": ""}, ("build", "statis", "build")),
        ({"package.json": pkg(next="15")}, ("app", "", "")),
        ({"index.html": ""}, ("static", "statis", ".")),
        ({"docs/index.html": "", "README.md": ""}, ("unknown", "", "")),
        ({"go.mod": ""}, ("app", "", "")),
        ({"package.json": "[]"}, ("unknown", "", "")),
        ({"package.json": "{rusak", "composer.json": '{"require": []}'}, ("unknown", "", "")),
        ({}, ("empty", "", "")),
    ],
)
def test_project_kind(tmp_path, files, want):
    k = detect.detect(make(tmp_path, files))
    assert (k["kind"], k["mode"], k["root"]) == want


@pytest.mark.parametrize(
    ("need", "ok", "no"),
    [
        ("^8.2", ("8.2", "8.5"), ("9.0",)),
        ("^8.3|^8.4", ("8.3", "8.4", "8.5"), ("8.2",)),
        ("~8.3.0", ("8.3",), ("8.2", "8.4")),
        ("~8.3", ("8.3", "8.5"), ("8.2", "9.0")),
        (">=8.1 <8.4", ("8.2", "8.3"), ("8.4",)),
        (">= 8.1, < 8.4", ("8.3",), ("8.4",)),
        ("8.3.*", ("8.3",), ("8.4",)),
        ("8.2 - 8.4", ("8.2", "8.4"), ("8.5",)),
        ("^7.4 || ^8.0", ("8.4",), ("9.0",)),
        ("*", ("8.2",), ()),
    ],
)
def test_php_constraint(need, ok, no):
    assert all(detect.allows(need, v) for v in ok) and not any(detect.allows(need, v) for v in no)


def test_preferred_version_wins_when_it_fits():
    assert detect.pick_version("^8.2", ["8.2", "8.3", "8.4"], "8.3") == "8.3"
    assert detect.pick_version("~8.2.0", ["8.2", "8.3", "8.4"], "8.3") == "8.2"
    assert detect.pick_version("^9.0", ["8.4"], "8.4") == ""


# ---------------------------------------------------------------- deleting a folder


def test_without_room_for_a_copy_the_folder_is_only_deleted_when_asked(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(sitesrc, "folder_info", lambda name: dict(dir=str(tmp_path), kb=9, ok=True, why="", users=[], keep=False))
    with pytest.raises(SystemExit):
        sitesrc.check_delete("toko", permanent=False)
    assert "tidak ada yang dihapus" in capsys.readouterr().err
    assert sitesrc.check_delete("toko", permanent=True) == (tmp_path, False)


@pytest.mark.parametrize(
    ("env", "away"),
    [
        ("", False),
        ("DB_HOST=127.0.0.1\n", False),
        ("DB_HOST=/tmp/mysql.sock\n", False),
        ("DB_HOST=192.0.2.9\n", True),
        ('DB_HOST="db.contoh.example"\n', True),
        ("DB_HOST=127.0.0.1\nDB_URL=mysql://db.contoh.example:3306/x\n", True),
        ("DB_HOST=db.contoh.example\nDATABASE_URL=postgres://x@localhost/x\n", False),
        ("DB_URL=sqlite:///srv/x.sqlite\n", False),
        ("DB_CONNECTION=sqlite\nDB_HOST=192.0.2.9\n", False),
    ],
)
def test_a_database_on_another_server_is_recognised(env, away):
    assert laravelsetup.elsewhere(env) is away


@pytest.fixture
def other_disk(monkeypatch, tmp_path):
    """A project folder, and a shelf that behaves as if it were on another disk: renaming across fails, renaming on the shelf works."""
    src, dest = tmp_path / "wwwroot/toko", tmp_path / "replaced/toko-20261220-101500"
    (src / "public").mkdir(parents=True)
    (src / "public/a.txt").write_text("isi")
    (src / "public/tautan").symlink_to("a.txt")
    dest.parent.mkdir()
    rename = os.rename

    def across(a, b):
        if Path(a) == src:
            raise OSError(errno.EXDEV, "Cross-device link")
        rename(a, b)

    monkeypatch.setattr(sitesrc.os, "rename", across)
    return src, dest


@pytest.mark.skipif(not Path("/usr/bin/rsync").exists(), reason="needs rsync")
def test_a_folder_moved_to_another_disk_arrives_whole(other_disk):
    src, dest = other_disk
    sitesrc.move(src, dest)
    assert not src.exists() and [p.name for p in dest.parent.iterdir()] == [dest.name]
    assert (dest / "public/a.txt").read_text() == "isi" and os.readlink(dest / "public/tautan") == "a.txt"


def test_a_copy_to_another_disk_that_fails_leaves_the_folder_where_it_was(other_disk, monkeypatch, capsys):
    src, dest = other_disk

    def half(cmd, **kw):
        Path(cmd[-1]).mkdir()
        (Path(cmd[-1]) / "a.txt").write_text("is")
        return types.SimpleNamespace(returncode=11, stdout="", stderr="No space left on device")

    monkeypatch.setattr(sitesrc, "sh", half)
    with pytest.raises(SystemExit):
        sitesrc.move(src, dest)
    assert (src / "public/a.txt").read_text() == "isi" and not list(dest.parent.iterdir())
    assert "No space left" in capsys.readouterr().err
