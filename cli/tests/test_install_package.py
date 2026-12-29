"""install.sh with the finished build of a release: no Go, Node or pnpm, nothing built, and nothing changed when the package cannot be had. The sandbox comes from
test_install_sh.py; what fetch-package.sh refuses is in test_fetch_package.py."""

import pytest
from pkgbox import Page, menubar, package
from test_install_sh import Mac
from test_panel_channel import commit, git

pytestmark = pytest.mark.macos
V = "v9.8.7"
BUILDERS = ("go", "node", "pnpm")


@pytest.fixture
def mac(tmp_path):
    """A clone whose commit is exactly the release v9.8.7, with its package on the release page."""
    m = Mac(tmp_path)
    git(m.src, "init", "-q", "-b", "stable")
    (m.src / ".gitignore").write_text("/panel\n/fwhelper\n/MacPanel.app\nui/dist\n__pycache__/\n")
    git(m.src, "add", ".")
    commit(m.src, "release")
    git(m.src, "tag", "-am", "release", V)
    m.page = Page()
    m.port, m.env = m.page.port, {"MACPANEL_DOWNLOAD_URL": m.page.url}
    m.page.put(V, package(V, git(m.src, "rev-parse", "HEAD")))
    yield m
    m.page.stop()


def built(mac):
    return [c for c in mac.calls() if c.startswith(("pnpm ", "go "))]


def with_tools(mac):
    for n in BUILDERS:
        (mac.prefix / "bin" / n).write_text((mac.stub / "pool" / n).read_text())
        (mac.prefix / "bin" / n).chmod(0o755)


def test_a_release_is_installed_without_go_node_or_pnpm(mac):
    out = mac.ok()
    assert f"MacPanel {V} (commit " in out and "is running." in out and f"the finished build of {V}, downloaded" in out
    assert (mac.src / "ui/dist/index.html").read_text() == f"ui {V}\n"
    assert not built(mac) and not [c for c in mac.calls() if c in [f"brew install {n}" for n in BUILDERS]], "nothing that only a build needs"
    assert git(mac.src, "status", "--porcelain") == "" and list((mac.tmp / "t").iterdir()) == []
    assert "is running." in mac.ok(), "and once more"


def test_the_menu_bar_app_of_the_package_is_the_one_that_is_installed(mac):
    head = git(mac.src, "rev-parse", "HEAD")
    mac.page.put(V, package(V, head, *menubar(V)))
    mac.ok(fail="swiftc")  # nothing is built
    app = mac.home / "Applications/MacPanel.app/Contents/MacOS/MacPanel"
    assert app.read_bytes() == (mac.src / "MacPanel.app/Contents/MacOS/MacPanel").read_bytes() and git(mac.src, "status", "--porcelain") == ""

    commit(mac.src, "two")
    git(mac.src, "tag", "-am", "release", "v9.8.8")
    mac.page.put("v9.8.8", package("v9.8.8", git(mac.src, "rev-parse", "HEAD"), *menubar("v9.8.8")))
    mac.ok(fail="swiftc")
    assert b"v9.8.8" in (mac.home / "Applications/MacPanel.app/Contents/Info.plist").read_bytes(), "an update brings the app along"

    commit(mac.src, "three")
    git(mac.src, "tag", "-am", "release", "v9.8.9")
    mac.page.put("v9.8.9", package("v9.8.9", git(mac.src, "rev-parse", "HEAD")))
    out = mac.ok(fail="swiftc")
    assert "the menu bar app stays at its old version" in out and "is running." in out and app.exists() and not (mac.src / "MacPanel.app").exists()


def test_build_and_commits_between_releases_are_built_here(mac):
    out = mac.ok("--build")
    assert "because of --build" in out and built(mac) and mac.page.asked == []
    assert [c for c in mac.calls() if c.startswith("brew install")][-4:] == ["brew install go", "brew install node", "brew install pnpm", "brew install python3"]
    commit(mac.src, "one more")
    before = len(built(mac))
    out = mac.ok()
    assert f"built on this Mac: this code is not exactly a release: {V}-1-g" in out and len(built(mac)) > before and mac.page.asked == []
    assert mac.run("--yes", "--build", "--prebuilt", str(mac.src)) == 2


def test_a_warning_of_git_is_not_taken_for_the_answer(mac):
    """The git of the Command Line Tools can complain about its cache on every call. The plan then showed that instead of the reason (GitHub, 2026-12-29)."""
    f = mac.src / "scripts/fetch-package.sh"
    f.write_text(f.read_text().replace("\nset -euo pipefail\n", '\nset -euo pipefail\necho "git: warning: no cache file" >&2\n', 1))
    git(mac.src, "add", ".")
    commit(mac.src, "noisy")
    assert mac.run("--dry-run") == 0 and "built on this Mac: this code is not exactly a release: " in mac.out and "no cache file" not in mac.out
    git(mac.src, "tag", "-am", "release", "v9.8.8")
    assert mac.run("--dry-run") == 0 and "the finished build of v9.8.8, downloaded" in mac.out and "no cache file" not in mac.out


def test_dry_run_says_which_one_without_the_network(mac):
    mac.port = 0
    before = mac.state()
    assert mac.run("--dry-run") == 0 and f"Panel        : the finished build of {V}, downloaded" in mac.out
    assert "go node pnpm" not in mac.out
    assert mac.run("--dry-run", "--build") == 0 and "because of --build" in mac.out and "go node pnpm" in mac.out
    commit(mac.src, "one more")
    assert mac.run("--dry-run") == 0 and "not exactly a release" in mac.out and "go node pnpm" in mac.out
    assert mac.state() == before and mac.page.asked == [] and not mac.root.exists()


@pytest.mark.parametrize("tools", [False, True])
def test_a_download_that_fails_changes_nothing_and_never_installs_go(mac, tools):
    if tools:
        with_tools(mac)
    mac.page.files.clear()
    assert mac.run("--yes") == 1
    assert "could not be downloaded" in mac.out and "try again in a few minutes" in mac.out and ("./install.sh --build" in mac.out) == tools
    assert not mac.root.exists() and not built(mac) and not any(c.startswith("brew install") for c in mac.calls())
    assert mac.run("--yes", "--build") == 0, "somebody who asks for it can still build: " + mac.out


def test_a_refused_package_stops_the_installation_even_when_it_could_build(mac):
    with_tools(mac)
    mac.page.put(V, package(V, "0" * 40))
    assert mac.run("--yes") == 1
    assert "was refused" in mac.out and "made from another commit" in mac.out and "--build" not in mac.out
    assert not mac.root.exists() and not built(mac) and not any(c.startswith("brew install") for c in mac.calls())


def test_a_wrong_test_address_is_not_a_reason_to_build(mac):
    mac.env = {"MACPANEL_DOWNLOAD_URL": "http://example.com"}
    assert mac.run("--yes") == 1 and "must be https" in mac.out and not built(mac) and not mac.root.exists()
