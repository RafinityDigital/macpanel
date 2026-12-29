"""scripts/fetch-package.sh: only the package of exactly this release, whole and unchanged, is handed over. Real git, curl, tar and gzip; the release page is a
server on 127.0.0.1. Also scripts/package.sh and third-party.py, as far as they go without building."""

import gzip
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
from types import SimpleNamespace

import pytest
from pkgbox import PANEL, REPO, Page, cut, endless, entry, menubar, package
from test_panel_channel import commit, git

V = "v1.2.3"


@pytest.fixture
def box(tmp_path):
    src = tmp_path / "a clone"
    (src / "scripts").mkdir(parents=True)
    shutil.copy2(REPO / "scripts/fetch-package.sh", src / "scripts")
    git(tmp_path, "init", "-q", "-b", "stable", str(src))
    git(src, "add", ".")
    commit(src, "release")
    git(src, "tag", "-am", "r", V)
    page = Page()
    out = tmp_path / "the package"
    b = SimpleNamespace(src=src, page=page, out=out, tmp=tmp_path, commit=git(src, "rev-parse", "HEAD"))

    def run(*args, url=page.url, **env):
        env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "TMPDIR": str(tmp_path), "MACPANEL_RETRY_DELAY": "0", **({"MACPANEL_DOWNLOAD_URL": url} if url else {}), **env}
        r = subprocess.run(["/bin/bash", str(src / "scripts/fetch-package.sh"), *(args or [str(out)])], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=120)
        b.said = r.stderr.strip().split("\n")[-1]
        b.printed = r.stdout.strip()
        return r.returncode

    b.run = run
    yield b
    page.stop()


def nothing_left(b):
    assert sorted(p.name for p in b.tmp.iterdir()) == ["a clone"], "neither the package nor a temporary folder may stay behind"


def test_a_good_package_is_handed_over(box):
    box.page.put(V, package(V, box.commit))
    assert box.run() == 0, box.said
    assert (box.out / "ui/dist/index.html").read_text() == f"ui {V}\n" and os.access(box.out / "panel", os.X_OK) and os.access(box.out / "fwhelper", os.X_OK)
    assert time.time() - (box.out / "panel").stat().st_mtime < 60, "the panel shows this as the time of the installation"
    assert sorted(p.name for p in box.tmp.iterdir()) == ["a clone", "the package"]
    assert box.run() == 2, "never into a folder that exists"


@pytest.mark.macos
def test_the_menu_bar_app_is_handed_over_whole(box):
    box.page.put(V, package(V, box.commit, *menubar(V)))
    assert box.run() == 0, box.said
    app = box.out / "MacPanel.app"
    assert os.access(app / "Contents/MacOS/MacPanel", os.X_OK) and subprocess.run(["/usr/bin/codesign", "--verify", "--strict", app]).returncode == 0


BAD_APP = {
    "another version": (lambda: menubar("v1.2.2"), "says it is something else: v1.2.2"),
    "another program": (lambda: menubar(V, ident="com.example.x"), "is not complete"),
    "for Intel": (lambda: menubar(V, arch="x86_64"), "not made for Apple Silicon"),
    "changed after it was signed": (lambda: menubar(V, spoil=True), "signature of the menu bar app"),
    "without its program": (lambda: [e for e in menubar(V) if not e[0].name.endswith("MacOS/MacPanel")], "is not complete"),
    "something more in it": (lambda: [*menubar(V), entry("MacPanel.app/Contents/Resources/x")], "does not belong there"),
    "a link in it": (
        lambda: [e for e in menubar(V) if not e[0].name.endswith("MacOS/MacPanel")] + [entry("MacPanel.app/Contents/MacOS/MacPanel", kind=tarfile.SYMTYPE, link="/bin/ls")],
        "a link or a special file",
    ),
}


@pytest.mark.macos
@pytest.mark.parametrize("what", BAD_APP)
def test_a_wrong_menu_bar_app_is_refused(box, what):
    make, why = BAD_APP[what]
    box.page.put(V, package(V, box.commit, *make()))
    assert box.run() == 22 and why in box.said, box.said
    nothing_left(box)


def test_which_never_uses_the_network(box):
    assert box.run("--which") == 0 and box.printed == V
    assert box.run("--which", url="http://127.0.0.1:1") == 0
    assert box.page.asked == []


def test_a_commit_that_is_not_exactly_a_release_has_no_package(box):
    (box.src / "scripts/fetch-package.sh").open("a").write("# mine\n")
    assert box.run("--which") == 20 and f"{V}-dirty" in box.said
    git(box.src, "commit", "-qam", "two")
    assert box.run("--which") == 20 and f"{V}-1-g" in box.said
    assert box.run() == 20 and box.page.asked == []
    for name in ("v2.0.0-rc1", "v2", "work"):
        git(box.src, "tag", "-am", "r", name)
        assert box.run("--which") == 20, name
    nothing_left(box)


def test_a_clone_without_tags_or_history_or_from_elsewhere(box):
    bare = box.tmp / "x/origin.git"
    git(box.tmp, "clone", "-q", "--bare", str(box.src), str(bare))
    shutil.rmtree(box.src)
    git(box.tmp, "clone", "-q", "--depth", "1", "-b", "stable", bare.as_uri(), str(box.src))
    assert box.run("--which") == 0, "a shallow clone brings the tag of its commit"
    git(box.src, "tag", "-d", V)
    assert box.run("--which") == 20 and "git fetch --tags" in box.said
    git(box.src, "fetch", "-q", "--tags")
    assert box.run("--which") == 0
    assert box.run("--which", url=None) == 20 and "does not come from GitHub" in box.said
    for origin in ("https://github.com/o/r.git", "https://github.com/o/r/", "git@github.com:o/r.git", "ssh://git@github.com/o/r"):
        git(box.src, "remote", "set-url", "origin", origin)
        assert box.run("--which", url=None) == 0, origin
    for origin in ("https://github.com.example.com/o/r", "https://example.com/github.com/o/r", "https://github.com/o/r/x"):
        git(box.src, "remote", "set-url", "origin", origin)
        assert box.run("--which", url=None) == 20, origin
    shutil.rmtree(box.src / ".git")
    assert box.run("--which") == 20 and "no git history" in box.said


@pytest.mark.parametrize(
    "url", ["http://example.com/x", "http://127.0.0.1.example.com", "http://127.0.0.1@example.com", "http://127.0.0.1:80@example.com/", "ftp://127.0.0.1", "file:///tmp", "https://a b"]
)
def test_the_test_address_is_https_or_this_machine(box, url):
    assert box.run(url=url) == 2 and box.run("--which", url=url) == 2 and "MACPANEL_DOWNLOAD_URL" in box.said
    assert box.run("--which", url="https://mirror.example.com/x") == 0


def other(b):
    return "0123456789" * 4


BAD = {
    "another commit": (lambda b: package(V, b.commit, commit_file=other(b)), "another commit"),
    "no commit": (lambda b: package(V, b.commit, without=("COMMIT",)), "another commit"),
    "another version": (lambda b: package(V, b.commit, panel=PANEL % ("v1.2.4", b.commit[:7])), "says it is something else"),
    "a longer version": (lambda b: package(V, b.commit, panel=PANEL % (V + "-1-gabc", b.commit[:7])), "says it is something else"),
    "a program of another commit": (lambda b: package(V, b.commit, panel=PANEL % (V, "0000000")), "says it is something else"),
    "a program that does not start": (lambda b: package(V, b.commit, panel="#!/bin/bash\necho Killed >&2; exit 137\n"), "does not start: Killed"),
    "a foreign name": (lambda b: package(V, b.commit, entry("install.sh")), "does not belong there: install.sh"),
    "a hidden file": (lambda b: package(V, b.commit, entry("ui/dist/.htaccess")), "does not belong there"),
    "a line break in a name": (lambda b: package(V, b.commit, entry("ui/dist/a\nCOMMIT")), "does not belong there"),
    "a way out": (lambda b: package(V, b.commit, entry("ui/dist/../../../../out")), "does not belong there"),
    "an absolute path": (lambda b: package(V, b.commit, entry(f"{b.tmp}/out")), "does not belong there"),
    "a symlink": (lambda b: package(V, b.commit, entry("ui/dist/s", kind=tarfile.SYMTYPE, link="/etc")), "a link or a special file"),
    "a symlink instead of a folder": (lambda b: package(V, b.commit, entry("ui/dist/s", kind=tarfile.SYMTYPE, link="/tmp"), entry("ui/dist/s/out")), "a link or a special file"),
    "a hard link": (lambda b: package(V, b.commit, entry("ui/dist/h", kind=tarfile.LNKTYPE, link="panel")), "a link or a special file"),
    "a pipe": (lambda b: package(V, b.commit, entry("ui/dist/p", kind=tarfile.FIFOTYPE)), "a link or a special file"),
    "no interface": (lambda b: package(V, b.commit, without=("ui/dist/index.html",)), "not complete"),
    "no helper": (lambda b: package(V, b.commit, without=("fwhelper",)), "not complete"),
    "cut off": (lambda b: package(V, b.commit)[:-300], "is damaged"),
    "cut off inside": (lambda b: gzip.compress(gzip.decompress(package(V, b.commit))[:2000]), "is damaged"),
    "not an archive": (lambda b: b"<html>sign in to the hotel network</html>", "is damaged"),
    "huge inside": (lambda b: gzip.compress(b"\0" * (301 << 20), 1), "larger inside"),
}


@pytest.mark.parametrize("what", BAD)
def test_a_wrong_package_is_refused(box, what):
    """The checksum is right each time: these are packages that were made wrong or replaced together with their checksum."""
    make, why = BAD[what]
    box.page.put(V, make(box))
    assert box.run() == 22 and why in box.said, box.said
    nothing_left(box)


def test_a_wrong_checksum_is_refused(box):
    good = package(V, box.commit)
    name = f"macpanel-{V}-darwin-arm64.tar.gz"
    for sums, why in (
        ("0" * 64 + f"  {name}\n", "checksum"),
        ("", "does not have one checksum"),
        ("0" * 64 + "  other.tar.gz\n", "does not have one checksum"),
        (f"{'0' * 64}  {name}\n" * 2, "one checksum"),
    ):
        box.page.put(V, good, sums)
        assert box.run() == 22 and why in box.said, sums
    box.page.put(V, good)
    box.page.files[f"/{V}/{name}"] = good[:200] + bytes([good[200] ^ 1]) + good[201:]
    assert box.run() == 22 and "is wrong" in box.said
    nothing_left(box)


def test_a_download_that_never_ends_is_stopped(box):
    box.page.put(V, b"")
    box.page.files[f"/{V}/macpanel-{V}-darwin-arm64.tar.gz"] = endless
    assert box.run() == 22 and "larger than a package" in box.said
    nothing_left(box)


def test_a_download_that_fails_is_told_apart_from_a_refused_package(box):
    assert box.run() == 21 and "does not have SHA256SUMS (yet)" in box.said
    good = package(V, box.commit)
    box.page.put(V, good)
    path = f"/{V}/macpanel-{V}-darwin-arm64.tar.gz"
    del box.page.files[path]
    assert box.run() == 21 and "(yet)" in box.said
    box.page.files[path] = cut(good, 100)
    box.page.asked.clear()
    assert box.run() == 21 and "failed (curl 18" in box.said
    assert box.page.asked.count(path) == 3, "a connection that drops is tried again"
    tries = iter([cut(good, 100), lambda h: h.send_error(503)])
    box.page.files[path] = lambda h: next(tries, lambda h: (h.send_response(200), h.end_headers(), h.wfile.write(good)))(h)
    assert box.run() == 0, box.said
    shutil.rmtree(box.out)
    assert box.run(url="http://127.0.0.1:1") == 21
    nothing_left(box)


def test_called_wrongly(box):
    for args in (["--other"], ["a", "b"], [""], ["missing/folder"]):
        assert box.run(*args) == 2, args


def test_the_updater_knows_the_exit_codes():
    """run.py of an older version reads these numbers: they are a promise."""
    head = (REPO / "scripts/fetch-package.sh").read_text().split("set -euo")[0]
    assert re.findall(r"^#  +(\d+)  ", head, re.M) == ["0", "2", "20", "21", "22"]
    assert "MAY_BUILD = (20, 21, 124)" in (REPO / "cli/labcli/updater/run.py").read_text()


# ---- making the package


def test_the_version_of_a_package_comes_from_outside(tmp_path):
    (tmp_path / "scripts").mkdir()
    shutil.copy2(REPO / "scripts/version.sh", tmp_path / "scripts")
    git(tmp_path, "init", "-q")
    commit(tmp_path, "one")
    r = subprocess.run(["/bin/bash", "scripts/version.sh"], cwd=tmp_path, env={"PATH": "/usr/bin:/bin", "MACPANEL_VERSION": V}, capture_output=True, text=True)
    assert f"version.Version={V} -X" in r.stdout and r.stdout.strip().endswith(git(tmp_path, "rev-parse", "--short", "HEAD"))


def test_a_package_is_only_made_from_committed_code(tmp_path):
    (tmp_path / "scripts").mkdir()
    shutil.copy2(REPO / "scripts/package.sh", tmp_path / "scripts")
    git(tmp_path, "init", "-q")
    app = tmp_path / "MacPanel.app"  # Linux cannot build it and refuses to start without one
    app.mkdir()
    run = lambda *a: subprocess.run(["/bin/bash", "scripts/package.sh", *a, str(app)], cwd=tmp_path, capture_output=True, text=True)
    r = run(V, str(tmp_path.parent / "out"))
    assert r.returncode == 1 and "not committed" in r.stderr
    for v in ("1.2.3", "v1.2", "v1.2.3-rc1", "v1.2.3-dirty", ""):
        r = run(v, "out")
        assert r.returncode == 2 and "usage" in r.stderr, v


def test_a_package_is_not_made_without_the_menu_bar_app(tmp_path):
    """On Linux, where the package of a release is made, a forgotten app must not give a package without it."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "bin").mkdir()
    shutil.copy2(REPO / "scripts/package.sh", tmp_path / "scripts")
    (tmp_path / "bin/uname").write_text("#!/bin/bash\necho Linux\n")
    (tmp_path / "bin/uname").chmod(0o755)
    r = subprocess.run(["/bin/bash", "scripts/package.sh", V, "out"], cwd=tmp_path, capture_output=True, text=True, env={"PATH": f"{tmp_path}/bin:/usr/bin:/bin"})
    assert r.returncode == 2 and "third argument" in r.stderr


@pytest.mark.parametrize("brew", [False, True])
def test_the_license_of_go_itself_is_found(tmp_path, monkeypatch, brew):
    """Go of Homebrew has its license one folder above GOROOT. A package could not be made with it (GitHub, 2026-12-29)."""
    monkeypatch.syspath_prepend(str(REPO / "scripts"))
    tp = __import__("third-party")
    root = tmp_path / "1.2.3/libexec"
    root.mkdir(parents=True)
    (root / "PATENTS").write_text("not a license")
    (root.parent if brew else root).joinpath("LICENSE").write_text("license of go")
    monkeypatch.setattr(tp, "go", lambda *a: {"GOVERSION": "go1.2.3\n", "GOROOT": f"{root}\n"}[a[1]] if a[0] == "env" else "")
    [(_, version, folder)] = tp.go_parts(["panel"])
    assert version == "go1.2.3" and ("LICENSE", "license of go") in tp.texts(folder)
    sys.modules.pop("third-party")


def test_a_part_without_a_license_stops_the_package(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(REPO / "scripts"))
    tp = __import__("third-party")
    parts = {n: tmp_path / n for n in ("go", "mod", "react", "bare")}
    for n, d in parts.items():
        d.mkdir()
        (d / "package.json").write_text(f'{{"name": "{n}", "version": "1.0.0"}}')
        if n != "bare":
            (d / "LICENSE").write_text(f"license of {n}")
    (parts["mod"] / "LICENSE-SQLITE").write_text("second license")
    (parts["bare"] / "NOTICE").write_text("a notice is not a license")
    listed = tmp_path / "packages.txt"
    monkeypatch.setattr(tp, "go_parts", lambda _: [("Go", "go1", parts["go"]), ("example.com/mod", "v1", parts["mod"])])
    listed.write_text(str(parts["react"]))
    out = []
    monkeypatch.setattr("builtins.print", lambda *a, **_: out.append(" ".join(map(str, a))))
    tp.main(str(listed), "panel")
    text = "\n".join(out)
    assert all(x in text for x in ("license of go", "license of mod", "second license", "license of react", "react 1.0.0", "Cloudflare, Inc.")), "also what was copied into the source"
    listed.write_text(f"{parts['react']}\n{parts['bare']}")
    with pytest.raises(SystemExit) as e:
        tp.main(str(listed), "panel")
    assert "no license file in bare 1.0.0" in str(e.value)
    listed.write_text("")
    with pytest.raises(SystemExit):
        tp.main(str(listed), "panel")
    sys.modules.pop("third-party")
