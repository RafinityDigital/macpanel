"""get.sh, the one line that people paste: a fake HOME, Homebrew folder and system tools, real git against a server on 127.0.0.1, and a real terminal where it
asks something. sandbox-exec refuses writes outside the temporary folder and every other network address, so the real Homebrew installer cannot be reached.
install.sh is a stand-in that writes down how it was called; .github/workflows/install.yml runs the real one."""

import contextlib
import json
import os
import plistlib
import pty
import select
import subprocess
import time
from types import SimpleNamespace

import pytest
from pkgbox import REPO, Page
from test_panel_channel import commit, git

pytestmark = pytest.mark.macos
GET = REPO / "get.sh"
STUBS = {
    "uname": '[ "$1" = -m ] && echo "${ARCH:-arm64}" || echo "${OS:-Darwin}"',
    "sysctl": 'echo "${ARM:-0}"',
    "id": 'echo "${ID:-501}"',
    "xcode-select": '[ "${CLT:-1}" = 1 ]',
    "sudo": "exit 1",
    # What the official installer of Homebrew would do, as far as get.sh can see.
    "curl": """[ "${OFFLINE:-}" != 1 ] || exit 6
echo 'echo "brew installer runs, stdin: $([ -t 0 ] && echo terminal || echo none)"; [ "${BREWFAIL:-}" != 1 ] || exit 1; mkdir -p "$MACPANEL_BREW_PREFIX/bin"; printf "#!/bin/bash\\n" > "$MACPANEL_BREW_PREFIX/bin/brew"; chmod +x "$MACPANEL_BREW_PREFIX/bin/brew"' """,
}
INSTALL = """#!/bin/bash
/usr/bin/python3 -c 'import json,os,sys; json.dump({"args": sys.argv[1:], "tty": os.isatty(0), "cwd": os.getcwd(), "home": os.environ.get("MACPANEL_HOME")}, open(os.environ["STUB"] + "/installed", "w"))' "$@"
exit "${INSTALLRC:-0}"
"""


@pytest.fixture
def mac(tmp_path):
    tmp = tmp_path.resolve()
    home, brew, stub, src = tmp / "home", tmp / "brew", tmp / "stub", tmp / "src"
    for d in (home, brew / "bin", stub / "bin", tmp / "t", tmp / "www"):
        d.mkdir(parents=True)
    for n, body in STUBS.items():
        (stub / "bin" / n).write_text(f'#!/bin/bash\necho "{n} $*" >> "$STUB/calls"\n{body}\n')
        (stub / "bin" / n).chmod(0o755)
    (brew / "bin/brew").write_text("#!/bin/bash\n")
    (brew / "bin/brew").chmod(0o755)
    git(tmp, "init", "-q", "-b", "stable", str(src))
    (src / "install.sh").write_text(INSTALL)
    (src / "install.sh").chmod(0o755)
    (src / "number").write_text("1\n")
    git(src, "add", ".")
    commit(src, "one")
    git(src, "tag", "-am", "r", "v1.0.0")
    page = Page(tmp / "www")
    m = SimpleNamespace(tmp=tmp, home=home, brew=brew, stub=stub, src=src, page=page, root=home / "MacPanel", panel=home / "MacPanel/server/panel", url=f"{page.url}/origin.git")

    def publish():
        bare = tmp / "www/origin.git"
        subprocess.run(["rm", "-rf", str(bare)], check=True)
        git(tmp, "clone", "-q", "--bare", str(src), str(bare))
        git(bare, "update-server-info")

    m.publish = publish
    publish()
    profile = f"""(version 1)
(allow default)
(deny network*)
(allow network-outbound (remote ip "localhost:{page.port}"))
(deny file-write*)
(allow file-write* (subpath "{tmp}") (literal "/dev/null") (literal "/dev/tty") (regex #"^/dev/ttys") (subpath "/dev/fd") (literal "/dev/stdout") (literal "/dev/stderr"))
(deny process-exec (subpath "/opt/homebrew") (literal "/bin/launchctl") (literal "/usr/bin/security") (literal "/usr/bin/sudo"))
"""

    def run(*args, typed=None, script=None, pipe=False, zero="--", **env):
        """typed: None = no terminal at all. pipe: `curl ... | bash -s -- args`, else bash -c "$(curl ...)" -- args."""
        script = GET.read_text() if script is None else script
        full = {"HOME": str(home), "PATH": f"{stub}/bin:/usr/bin:/bin:/usr/sbin:/sbin", "TMPDIR": str(tmp / "t"), "STUB": str(stub), "LANG": "en_US.UTF-8"}
        full |= {"MACPANEL_BREW_PREFIX": str(brew), "MACPANEL_CLONE_URL": m.url, "GIT_CONFIG_GLOBAL": "/dev/null", **env}
        cmd = ["/usr/bin/sandbox-exec", "-p", profile, "/bin/bash", *(["-s", "--"] if pipe else ["-c", script.rstrip("\n"), zero]), *args]
        if typed is None:
            r = subprocess.run(cmd, env=full, cwd=tmp, input=script if pipe else "", capture_output=True, text=True, timeout=60, start_new_session=True)
            m.out = r.stdout + r.stderr
            return r.returncode
        return in_terminal(m, cmd, full, typed, script if pipe else None)

    m.run = run
    m.calls = lambda: (stub / "calls").read_text().splitlines() if (stub / "calls").exists() else []
    m.installed = lambda: json.loads((stub / "installed").read_text()) if (stub / "installed").exists() else None
    m.tree = lambda: sorted(str(p.relative_to(home)) for p in home.rglob("*"))
    yield m
    page.stop()


def in_terminal(m, cmd, env, typed, piped):
    r, w = os.pipe()
    pid, fd = pty.fork()
    if pid == 0:
        os.close(w)
        if piped is not None:
            os.dup2(r, 0)
        os.chdir(m.tmp)
        os.execve(cmd[0], cmd, env)
    os.close(r)
    os.write(fd, typed.encode())
    if piped is not None:
        os.write(w, piped.encode())
    os.close(w)
    out, end = b"", time.monotonic() + 60
    while time.monotonic() < end:
        if select.select([fd], [], [], 0.5)[0]:
            with contextlib.suppress(OSError):
                got = os.read(fd, 65536)
                out += got
                if got:
                    continue
            break
    os.close(fd)
    m.out = out.decode(errors="replace")
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])


def test_a_new_mac_gets_the_code_and_the_installer_with_the_terminal(mac):
    assert mac.run(typed="") == 0, mac.out
    assert mac.installed() == {"args": [], "tty": True, "cwd": str(mac.panel), "home": str(mac.root)}
    assert git(mac.panel, "describe", "--tags", "--exact-match") == "v1.0.0" and git(mac.panel, "rev-parse", "--abbrev-ref", "@{upstream}") == "origin/stable"
    assert [p.name for p in (mac.root / "server").iterdir()] == ["panel"], "no temporary folder may stay behind"
    assert not any(c.startswith("sudo") for c in mac.calls())


def test_a_pipe_can_still_ask_and_arguments_arrive_whole(mac):
    assert mac.run("--prebuilt", "/a b/c  d", "--tld", "x*y", pipe=True, typed="") == 0, mac.out
    assert mac.installed()["args"] == ["--prebuilt", "/a b/c  d", "--tld", "x*y"] and mac.installed()["tty"], "stdin is the terminal, not the rest of the script"


def test_the_exit_code_of_the_installer_is_passed_on(mac):
    assert mac.run("--yes", INSTALLRC="7") == 7


@pytest.mark.parametrize("pipe", [False, True])
def test_without_a_terminal_it_only_goes_on_with_yes(mac, pipe):
    assert mac.run(pipe=pipe) == 1 and "no terminal" in mac.out and "--yes" in mac.out
    assert mac.tree() == [] and mac.page.asked == []
    assert mac.run("--yes", pipe=pipe) == 0, mac.out
    assert mac.installed()["args"] == ["--yes"] and not mac.installed()["tty"]


def test_a_script_that_was_cut_off_does_nothing(mac):
    lines = GET.read_text().rstrip("\n").split("\n")
    assert lines[-1] == 'main "$@"' and len(lines) > 60
    for n in range(len(lines)):
        mac.run("--yes", script="\n".join(lines[:n]) or ":")
        assert mac.calls() == [] and mac.tree() == [] and "ERROR" not in mac.out and "==>" not in mac.out, f"cut off after line {n}: {mac.out}"
    assert mac.page.asked == [] and mac.installed() is None


@pytest.mark.parametrize(
    ("env", "why"),
    [
        ({"OS": "Linux"}, "only works on macOS"),
        ({"ARCH": "x86_64"}, "Intel processor"),
        ({"ARCH": "x86_64", "ARM": "1"}, "arch -arm64"),
        ({"ID": "0"}, "do not run this as root"),
        ({"CLT": "0"}, "xcode-select --install"),
        ({"MACPANEL_HOME": "/tmp/a b"}, "without spaces"),
        ({"MACPANEL_CLONE_URL": "http://example.com/o/r"}, "must be https"),
        ({"MACPANEL_CLONE_URL": "http://127.0.0.1@example.com/o/r"}, "must be https"),
        ({"MACPANEL_CLONE_URL": "file:///tmp/r"}, "must be https"),
        ({"MACPANEL_CLONE_URL": "--upload-pack=x"}, "must be https"),
    ],
)
def test_a_mac_that_cannot_run_it_is_told_why_before_anything_changes(mac, env, why):
    assert mac.run("--yes", **env) == 1 and why in mac.out, mac.out
    assert mac.tree() == [] and mac.installed() is None and mac.page.asked == []


def test_an_option_that_bash_would_swallow_is_not_lost(mac):
    """bash -c "$(curl ...)" --dry-run: bash keeps --dry-run as the name of the script, and a real installation would start."""
    assert mac.run(zero="--dry-run", typed="") == 1 and "write -- before the options" in mac.out
    assert mac.tree() == []


def test_dry_run_changes_nothing_and_uses_no_network(mac):
    (mac.brew / "bin/brew").unlink()
    assert mac.run("--dry-run", "--with", "recommended") == 0
    assert "Would ask to install Homebrew" in mac.out and "./install.sh --dry-run --with recommended" in mac.out
    assert mac.run("--help") == 0 and "install.sh" in mac.out
    assert mac.tree() == [] and mac.page.asked == [] and not any(c.startswith("curl") for c in mac.calls())


def test_homebrew_is_only_installed_after_a_yes(mac):
    (mac.brew / "bin/brew").unlink()
    ran = lambda: any(c.startswith("curl") for c in mac.calls())
    assert mac.run("--yes") == 1 and "--yes does not cover Homebrew" in mac.out and not ran()
    for typed in ("\n", "n\n", "nope\n", "sure\n"):
        assert mac.run("--yes", typed=typed) == 1 and "https://brew.sh" in mac.out and "asks for your Mac password itself" in mac.out and not ran(), typed
    assert mac.tree() == []
    assert mac.run(typed="y\n", OFFLINE="1") == 1 and "could not be downloaded" in mac.out
    assert mac.run(typed="y\n", BREWFAIL="1") == 1 and "Homebrew was not installed" in mac.out and mac.tree() == []
    assert mac.run(typed="y\n", pipe=True) == 0, mac.out
    assert "brew installer runs, stdin: terminal" in mac.out and mac.installed()["tty"]
    assert "curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh" in mac.calls()


def make_installed(mac, panel):
    agent = mac.home / "Library/LaunchAgents/com.macminiops.panel.plist"
    agent.parent.mkdir(parents=True, exist_ok=True)
    agent.write_bytes(plistlib.dumps({"WorkingDirectory": str(panel)}))
    (panel / "panel").write_text("#!/bin/bash\n")
    (panel / "panel").chmod(0o755)


@pytest.mark.parametrize("where", ["home/MacPanel", "elsewhere"])
def test_an_installed_macpanel_is_left_alone(mac, where):
    root = mac.tmp / where
    assert mac.run("--yes", MACPANEL_HOME=str(root)) == 0
    make_installed(mac, root / "server/panel")
    (root / "server/tld").write_text("test\n")
    (mac.src / "number").write_text("2\n")
    git(mac.src, "commit", "-qam", "two")
    mac.publish()
    (mac.stub / "installed").unlink()
    mac.page.asked.clear()
    before = mac.tree()
    assert mac.run("--yes") == 0 and "already installed" in mac.out and "https://panel.test/#/pembaruan" in mac.out
    assert mac.installed() is None and mac.page.asked == [] and mac.tree() == before and (root / "server/panel/number").read_text() == "1\n"


def test_code_that_was_never_installed_is_brought_up_to_date(mac):
    """The installer stopped last week, or 'macpanel uninstall' took only the panel away."""
    assert mac.run("--yes", INSTALLRC="1") == 1
    (mac.src / "number").write_text("2\n")
    git(mac.src, "commit", "-qam", "two")
    git(mac.src, "tag", "-am", "r", "v2.0.0")
    mac.publish()
    assert mac.run("--yes") == 0 and (mac.panel / "number").read_text() == "2\n" and git(mac.panel, "describe", "--exact-match") == "v2.0.0"
    (mac.panel / "number").write_text("mine\n")
    (mac.src / "number").write_text("3\n")
    git(mac.src, "commit", "-qam", "three")
    mac.publish()
    assert mac.run("--yes") == 0 and (mac.panel / "number").read_text() == "mine\n", "own changes stay"


def test_a_download_that_fails_or_was_cut_off_can_be_done_again(mac):
    www = mac.tmp / "www/origin.git"
    www.rename(mac.tmp / "gone")
    assert mac.run("--yes") == 1 and "the download failed" in mac.out and not mac.panel.exists() and list((mac.root / "server").iterdir()) == []
    (mac.tmp / "gone").rename(www)
    (mac.root / "server/.macpanel-download.Ab12Cd/panel").mkdir(parents=True)  # the Mac lost power
    assert mac.run("--yes") == 0, mac.out
    assert [p.name for p in (mac.root / "server").iterdir()] == ["panel"]


@pytest.mark.parametrize("how", ["no commit", "files missing"])
def test_a_clone_by_hand_that_was_cut_off_is_moved_aside(mac, how):
    mac.panel.parent.mkdir(parents=True)
    if how == "no commit":
        git(mac.tmp, "init", "-q", "-b", "stable", str(mac.panel))
        git(mac.panel, "remote", "add", "origin", mac.url)
    else:
        git(mac.tmp, "clone", "-q", "-b", "stable", mac.url, str(mac.panel))
        (mac.panel / "install.sh").unlink()
    (mac.panel / "notes.txt").write_text("mine")
    assert mac.run("--yes") == 0, mac.out
    aside = [p for p in mac.panel.parent.iterdir() if p.name.startswith("panel.unfinished-")]
    assert len(aside) == 1 and (aside[0] / "notes.txt").read_text() == "mine" and str(aside[0]) in mac.out
    assert git(mac.panel, "status", "--porcelain") == "" and mac.installed()


def test_a_folder_with_something_else_is_never_touched(mac):
    mac.panel.mkdir(parents=True)
    assert mac.run("--yes") == 0, "an empty folder is in nobody's way: " + mac.out
    (mac.stub / "installed").unlink()
    subprocess.run(["rm", "-rf", str(mac.panel)], check=True)
    mac.panel.mkdir()
    (mac.panel / "thesis.txt").write_text("mine")
    assert mac.run("--yes") == 1 and "Move it away" in mac.out and mac.tree()[-1].endswith("thesis.txt")
    git(mac.tmp, "init", "-q", str(mac.panel))
    git(mac.panel, "remote", "add", "origin", "https://github.com/someone/else")
    assert mac.run("--yes") == 1 and "copy from another address (https://github.com/someone/else)" in mac.out
    subprocess.run(["rm", "-rf", str(mac.panel)], check=True)
    mac.panel.symlink_to(mac.tmp / "nowhere")
    assert mac.run("--yes") == 1 and "Move it away" in mac.out and mac.panel.is_symlink()
    assert mac.installed() is None
