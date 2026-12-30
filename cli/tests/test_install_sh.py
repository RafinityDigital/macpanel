"""install.sh from start to finish in a sandbox: fake HOME, MACPANEL_HOME and Homebrew prefix; brew, launchctl, mkcert, nginx, security, curl, go and pnpm
are fakes that keep their state in files. sandbox-exec refuses writes outside the temporary folder, network access, and running anything from the real
/opt/homebrew, launchctl, security or sudo, so this machine cannot be touched.

What is proven: the order, repeated runs, the failure of every step, and the messages. What is NOT proven: the behavior of the real Homebrew, launchd,
Keychain and nginx. Only a clean Mac or the CI job .github/workflows/install.yml proves that.
"""

import contextlib
import hashlib
import os
import plistlib
import pty
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SANDBOX = "/usr/bin/sandbox-exec"  # missing = a failure, not a silent skip
pytestmark = pytest.mark.macos

HEAD = '#!/bin/bash\necho "$(basename "$0") $*" >> "$STUB/calls"\n'
STUBS = {
    "xcode-select": '[ "${FAIL:-}" != clt ]',
    "uname": '[ "$1" = -m ] && echo arm64 || echo Darwin',
    "sudo": "exit 1",
    "pgrep": '[ -f "$STUB/nginx-up" ]',
    "brew": """case "$1" in
  list) [ -d "$MACPANEL_BREW_PREFIX/opt/$3" ] || exit 1; echo "$3 1.0";;
  install) shift; [ $# -gt 1 ] && { for f in "$@"; do "$0" install "$f" || exit 1; done; exit; }; set -- install "$1"
    [ "${FAIL:-}" = "brew-$2" ] && { echo "Error: download failed"; exit 1; }
    mkdir -p "$MACPANEL_BREW_PREFIX/opt/$2"; [ -e "$STUB/pool/$2" ] && cp -R "$STUB/pool/$2" "$MACPANEL_BREW_PREFIX/bin/$2"
    if [ "$2" = nginx ]; then mkdir -p "$MACPANEL_BREW_PREFIX/etc/nginx"; for f in nginx.conf nginx.conf.default; do [ -e "$MACPANEL_BREW_PREFIX/etc/nginx/$f" ] || echo stock > "$MACPANEL_BREW_PREFIX/etc/nginx/$f"; done; fi
    if [ "$2" = dnsmasq ]; then echo "# contoh" > "$MACPANEL_BREW_PREFIX/etc/dnsmasq.conf"; fi; exit 0;;
  services) [ "$2 $3" = "start nginx" ] && touch "$STUB/nginx-up"; exit 0;;
esac""",
    "launchctl": """l="${2##*/}"; mkdir -p "$STUB/loaded"
case "$1" in
  bootstrap) l="$(basename "$3" .plist)"; [ "${FAIL:-}" = launchctl ] && { echo "Bootstrap failed: 125: Domain does not support specified action" >&2; exit 125; }
    n=$(cat "$STUB/race" 2>/dev/null || echo 0); [ "$n" -gt 0 ] && { echo $((n-1)) > "$STUB/race"; echo "Bootstrap failed: 5: Input/output error" >&2; exit 5; }
    [ -f "$STUB/loaded/$l" ] && exit 5; /usr/bin/plutil -lint -s "$3" || exit 1; touch "$STUB/loaded/$l";;
  bootout) [ -f "$STUB/loaded/$l" ] || exit 3; rm "$STUB/loaded/$l";;
  print) [ -f "$STUB/loaded/$l" ];;
  print-disabled) cat "$STUB/disabled" 2>/dev/null; exit 0;;
esac""",
    "security": """case "$1" in
  find-generic-password) [ -f "$STUB/key" ];;
  verify-cert) [ -f "$STUB/trusted" ];;
  *) exit 0;;
esac""",
    "curl": """[ "${FAIL:-}" = panel ] && { printf 000; exit 7; }
[ -f "$STUB/loaded/com.macminiops.panel" ] || { printf 000; exit 7; }
case "$*" in *https://*) [ -f "$STUB/nginx-up" ] && grep -q "nginx/sites/" "$MACPANEL_BREW_PREFIX/etc/nginx/nginx.conf" && [ -f "$MACPANEL_HOME/server/nginx/sites/panel.conf" ] || { printf 000; exit 7; };; esac
printf 200""",
}
POOL = {
    "node": "exit 0",
    "dnsmasq": "exit 0",
    "nginx": """[ "$1" = -s ] && { [ -f "$STUB/nginx-up" ]; exit; }
[ "${FAIL:-}" = nginx ] && { echo "nginx: [emerg] bind() failed" >&2; exit 1; }
for c in $(cat "$MACPANEL_HOME"/server/nginx/sites/*.conf 2>/dev/null | sed -n 's/^ *ssl_certificate[_key]* *\\(.*\\);/\\1/p'); do [ -f "$c" ] || { echo "nginx: [emerg] cannot load certificate \\"$c\\"" >&2; exit 1; }; done""",
    "mkcert": """[ "$1" = -CAROOT ] && { echo "$HOME/ca"; exit 0; }
[ "${FAIL:-}" = mkcert ] && { echo "ERROR: mkcert" >&2; exit 1; }
mkdir -p "$HOME/ca"; touch "$HOME/ca/rootCA.pem"; touch "$2" "$4\"""",
    "pnpm": """[ "${FAIL:-}" = pnpm ] && { echo "ERR_PNPM"; exit 1; }
[ "$1" = run ] && { mkdir -p dist; echo ok > dist/index.html; }; exit 0""",
    "go": """[ "${FAIL:-}" = go ] && { echo "build failed"; exit 1; }
while [ $# -gt 0 ]; do case "$1" in -o) o="$2"; shift;; -ldflags) echo "$2" > "$STUB/ldflags"; shift;; esac; shift; done
cat > "$o" <<'E'
#!/bin/bash
en() { [ "${MACPANEL_LANG:-}" = en ] || { echo "panel: kalimat ini tidak berbahasa Inggris" >&2; exit 1; }; }  # what the real binary does without that variable
case "$1 ${2:-}" in
  "version ") en; [ "${FAIL:-}" = start ] && { echo "Killed: 9" >&2; exit 137; }; echo "MacPanel v0.0.0-stub (commit abc1234)";;
  "init-key ") en; [ "${FAIL:-}" = keychain ] && { echo "panel: The Keychain is locked for this session (SSH)." >&2; exit 1; }
    [ -f "$STUB/key" ] && { echo "panel: the key already exists and was kept" >&2; exit 3; }; touch "$STUB/key"; echo "OK: encryption key created";;
  "user list") cat "$STUB/users" 2>/dev/null; exit 0;;
  "user add") en; [ -f "$STUB/pwfail" ] && { echo "panel: no password was set; run the same command again" >&2; exit 1; }
    echo "$3 admin" > "$STUB/users"; echo "User created: $3";;
esac
E
chmod +x "$o\"""",
}


# The real one takes swiftc several seconds; test_menubar_app.py runs it. This makes a bundle that is signed as well, because `lab` checks that.
MENUBAR = """[ "${FAIL:-}" = swiftc ] && { echo "error: no such module AppKit" >&2; exit 1; }
A="$1/MacPanel.app/Contents"; mkdir -p "$A/MacOS"; cp /usr/bin/true "$A/MacOS/MacPanel"
V="$(/usr/bin/git -C "$(dirname "$0")/.." describe --tags --match 'v[0-9]*' --always --dirty 2>/dev/null || echo dev)"
printf '<plist version="1.0"><dict><key>CFBundleIdentifier</key><string>com.macminiops.menubar</string><key>CFBundleExecutable</key><string>MacPanel</string><key>MacPanelVersion</key><string>%s</string></dict></plist>' "$V" > "$A/Info.plist"
/usr/bin/codesign --force --sign - "$1/MacPanel.app" 2>/dev/null"""


def script(path, body):
    path.write_text(HEAD + body + "\n")
    path.chmod(0o755)


class Mac:
    """One fake Mac that persists across several runs of install.sh."""

    def __init__(self, tmp, home="Users/orang-lain", root=None):
        self.tmp = Path(os.path.realpath(tmp))
        self.home, self.prefix, self.stub, self.src = self.tmp / home, self.tmp / "brew", self.tmp / "stub", self.tmp / "src/macpanel"
        self.root = self.tmp / root if root else self.home / "MacPanel"
        self.custom_root = bool(root)
        self.port, self.env = 0, {}  # port: the only address on this machine that the sandbox lets through
        for d in (self.home, self.prefix / "bin", self.prefix / "etc", self.stub / "pool", self.src / "ui", self.tmp / "t"):
            d.mkdir(parents=True)
        for d in ("cli", "scripts", "nginx", "docs/guide"):
            shutil.copytree(REPO / d, self.src / d, ignore=shutil.ignore_patterns("tests", "__pycache__", ".coverage"))
        shutil.copy2(REPO / "install.sh", self.src)
        script(self.src / "scripts/build-menubar.sh", MENUBAR)
        for n, b in STUBS.items():
            script(self.prefix / "bin" / n, b)
        for n, b in POOL.items():
            script(self.stub / "pool" / n, b)
        (self.stub / "pool/python3").write_text(f'#!/bin/bash\nexec "{sys.executable}" "$@"\n')
        (self.stub / "pool/python3").chmod(0o755)

    def profile(self):
        py = {os.path.realpath(sys.executable), sys.executable}
        return f"""(version 1)
(allow default)
(deny network*)
{f'(allow network-outbound (remote ip "localhost:{self.port}"))' if self.port else ""}
(deny file-write*)
(allow file-write* (subpath "{self.tmp}") (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd") (literal "/dev/stdout") (literal "/dev/stderr"))
(deny process-exec (subpath "/opt/homebrew") (literal "/bin/launchctl") (literal "/usr/bin/security") (literal "/usr/bin/sudo") (literal "/usr/sbin/networksetup"))
(allow process-exec (subpath "{os.path.realpath(sys.base_prefix)}") {" ".join(f'(literal "{p}")' for p in py)})
"""

    def run(self, *args, fail="", stdin="", tty=False):
        env = {
            "HOME": str(self.home),
            "PATH": f"{self.prefix}/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "TMPDIR": str(self.tmp / "t"),
            "LANG": "en_US.UTF-8",
            "STUB": str(self.stub),
            "FAIL": fail,
            "MACPANEL_BREW_PREFIX": str(self.prefix),
            "MACPANEL_RESOLVER_DIR": str(self.tmp / "resolver"),
            "MACPANEL_DNS_DIR": str(self.tmp / "MacPanelDNS"),
            "MACPANEL_RETRY_DELAY": "0",
            "MACPANEL_CHECK_WAIT": "0",
            "DEPLOY_WAIT": "0",
            "PYTHONDONTWRITEBYTECODE": "1",
            **self.env,
        }
        if self.custom_root:
            env["MACPANEL_HOME"] = str(self.root)
        cmd = [SANDBOX, "-p", self.profile(), "/bin/bash", str(self.src / "install.sh"), *args]
        if tty:  # the question for the admin account appears only in a real terminal
            master, slave = pty.openpty()
            os.write(master, stdin.encode())
            r = subprocess.run(cmd, env=env, stdin=slave, capture_output=True, text=True, timeout=120, cwd=self.tmp)
            os.close(master)
            os.close(slave)
        else:
            r = subprocess.run(cmd, env=env, input=stdin, capture_output=True, text=True, timeout=120, cwd=self.tmp)
        self.out = r.stdout + r.stderr
        return r.returncode

    def ok(self, *args, **kw):
        rc = self.run("--yes", *args, **kw)
        assert rc == 0, self.out
        return self.out

    def calls(self):
        f = self.stub / "calls"
        return f.read_text().splitlines() if f.exists() else []

    def agent(self, name):
        return self.home / f"Library/LaunchAgents/com.macminiops.{name}.plist"

    def loaded(self):
        d = self.stub / "loaded"
        return sorted(p.name for p in d.iterdir()) if d.exists() else []

    def state(self):
        """Contents of all installed files (not the build output or the records of the fakes)."""
        out = {}
        for base in (self.home, self.root, self.prefix / "etc"):
            for p in sorted(base.rglob("*")):
                if p.is_symlink():
                    out[str(p)] = os.readlink(p)
                elif p.is_file():
                    out[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
        return out


@pytest.fixture
def mac(tmp_path):
    return Mac(tmp_path)


def test_first_run_on_an_empty_mac(mac):
    out = mac.ok()
    assert "The panel is running." in out and "FAIL" not in out
    assert mac.loaded() == ["com.macminiops.backup", "com.macminiops.backup-catchup", "com.macminiops.logrotate", "com.macminiops.menubar", "com.macminiops.panel"], (
        "backup and logrotate schedules must be installed"
    )
    assert "snippets/panel_proxy.conf;" in (mac.root / "server/nginx/sites/panel.conf").read_text()
    ngx = mac.prefix / "etc/nginx/nginx.conf"
    assert os.readlink(ngx) == str(mac.root / "server/nginx/nginx.conf")
    assert (mac.root / "server/nginx/sites/panel.conf").exists() and (mac.prefix / "etc/nginx/certs/panel.lab.pem").exists()
    assert (mac.prefix / "etc/nginx/certs").stat().st_mode & 0o777 == 0o700
    for n, f in (("macpanel", "lab"), ("panelctl", "panelctl")):
        assert (mac.prefix / "bin" / n).resolve() == mac.src / "cli" / f
    assert not os.path.lexists(mac.prefix / "bin/lab"), "the old name ended: a Mac that never had it does not get it"
    assert (mac.root / "server/scripts/lab").resolve() == mac.src / "cli/lab", "versions before 1.10.0 need this one to update themselves"
    assert (mac.root / "server/scripts/pg-stale-pid-guard.sh").resolve().exists()
    assert (mac.src / "fwhelper").exists(), "the firewall helper must be built too"
    assert "address=/lab/127.0.0.1" in (mac.prefix / "etc/dnsmasq.conf").read_text()
    assert not any(c.startswith("sudo") for c in mac.calls()), "install.sh must not use sudo"
    text = "".join(p.read_text() for p in (mac.root / "server/nginx").rglob("*.conf"))
    assert "__ROOT__" not in text and "__HOME__" not in text


def test_printed_dns_commands_do_not_feed_text_to_sudo_as_a_password(mac):
    out = mac.ok()
    assert "sudo -S" not in out
    assert "macpanel dns lock" in out and "brew services start dnsmasq" not in out, "the old step runs files of a normal account as root"
    (mac.tmp / "resolver").mkdir()
    (mac.tmp / "resolver/lab").write_text("nameserver 127.0.0.1\n")
    out = mac.ok()
    assert "sudo tee /etc/resolver" not in out and "macpanel sys dns" in out


def test_a_missing_rule_is_only_mentioned_while_homebrew_dnsmasq_is_used(mac):
    mac.ok()
    conf = mac.prefix / "etc/dnsmasq.conf"
    conf.unlink()
    conf.write_text("listen-address=127.0.0.1\n")
    assert "has no rule for .lab" in mac.ok()
    (mac.tmp / "MacPanelDNS").mkdir()
    assert "has no rule for .lab" not in mac.ok(), "a locked dnsmasq does not read that file"


def test_a_lab_command_of_another_program_is_left_alone(mac):
    """Homebrew has a formula `lab` (for GitLab): its link is not touched, and there is nothing to say about it either."""
    other = mac.prefix / "Cellar/lab/0.25.1/bin/lab"
    other.parent.mkdir(parents=True)
    script(other, "exit 9")
    link = mac.prefix / "bin/lab"
    link.symlink_to("../Cellar/lab/0.25.1/bin/lab")
    out = mac.ok()
    assert os.readlink(link) == "../Cellar/lab/0.25.1/bin/lab"
    assert "belongs to another program" not in out
    assert (mac.prefix / "bin/panelctl").resolve() == mac.src / "cli/panelctl"


@pytest.mark.parametrize("where", ["brew/bin", "own/bin"])
def test_a_macpanel_command_of_another_program_is_left_alone(mac, where):
    """Also one that is somewhere else in PATH: a link in the folder of Homebrew could come first and hide it."""
    other = mac.tmp / where / "macpanel"
    other.parent.mkdir(parents=True, exist_ok=True)
    script(other, "exit 9")
    before = other.read_text()
    mac.env["PATH"] = f"{mac.prefix}/bin:{mac.tmp}/own/bin:/usr/bin:/bin:/usr/sbin:/sbin"
    out = mac.ok()
    assert other.read_text() == before and not other.is_symlink()
    assert f"{other} belongs to another program" in out and f"{mac.root}/server/scripts/macpanel" in out
    assert where == "brew/bin" or not (mac.prefix / "bin/macpanel").exists()


# ---- the menu bar app


def bar(mac):
    return mac.home / "Applications/MacPanel.app"


def test_a_new_installation_gets_the_menu_bar_app_and_says_so_first(mac):
    assert mac.run("--dry-run") == 0 and "Menu bar icon: MacPanel.app in ~/Applications" in mac.out and "--no-menubar" in mac.out and not bar(mac).exists()
    mac.ok()
    d = plistlib.loads(mac.agent("menubar").read_bytes())
    assert d["ProgramArguments"] == [str(bar(mac) / "Contents/MacOS/MacPanel")] and d["RunAtLoad"] is True
    assert "Menu bar icon" not in mac.ok(), "already there"


def test_no_menubar_leaves_it_out_for_good(mac):
    out = mac.ok("--no-menubar")
    assert "Menu bar icon: not installed, because of --no-menubar" in out
    assert not bar(mac).exists() and not mac.agent("menubar").exists() and (mac.home / ".config/macminiops/menubar-offered").exists(), "and the panel does not offer it"
    mac.agent("panel").unlink()
    mac.ok()
    assert not bar(mac).exists()


def test_an_existing_installation_never_gets_it_by_itself(mac):
    mac.agent("panel").parent.mkdir(parents=True)
    mac.agent("panel").write_text("from an older version")
    out = mac.ok()
    assert "Menu bar icon" not in out and not bar(mac).exists() and not mac.agent("menubar").exists()
    assert not (mac.home / ".config/macminiops/menubar-offered").exists(), "the panel may offer it"


def test_a_menu_bar_app_that_cannot_be_built_does_not_stop_the_installation(mac):
    out = mac.ok(fail="swiftc")
    assert "The panel is running." in out and "The menu bar icon was not installed (reason above)" in out
    assert "the menu bar app could not be built" in out and "no such module AppKit" in out and not bar(mac).exists()


def test_another_app_with_that_name_is_kept_by_the_installer(mac):
    bar(mac).mkdir(parents=True)
    (bar(mac) / "mine").write_text("x")
    out = mac.ok()
    assert "belongs to another app" in out and [p.name for p in bar(mac).iterdir()] == ["mine"] and "The panel is running." in out


def test_links_of_a_moved_panel_folder_are_renewed(mac):
    for n in ("lab", "macpanel", "panelctl"):
        (mac.prefix / "bin" / n).symlink_to(mac.tmp / "lama/server/scripts" / n)
    mac.ok()
    for n in ("lab", "macpanel", "panelctl"):
        assert (mac.prefix / "bin" / n).resolve() == mac.src / "cli" / {"macpanel": "lab"}.get(n, n)


def test_second_run_changes_nothing(mac):
    mac.ok()
    before = mac.state()
    out = mac.ok()
    assert mac.state() == before
    assert "already linked" in out and "site already present" in out and "key already present" in out
    assert not [c for c in mac.calls()[len(mac.calls()) // 2 :] if c.startswith("brew install")]


@pytest.mark.parametrize("clash", [False, True])
def test_a_release_file_nginx_refuses_is_put_back(mac, clash):
    """An unchanged panel snippet follows the new release. If it clashes with a panel.conf that the user changed, nginx does not start after a reboot."""
    mac.ok()
    rel = "nginx/snippets/panel_proxy.conf"
    snip, conf, new = mac.root / "server" / rel, mac.root / "server/nginx/sites/panel.conf", (mac.src / rel).read_text()
    old = new.split("client_max_body_size")[0]
    git = lambda *a: subprocess.run(["/usr/bin/git", "-C", str(mac.src), "-c", "user.name=u", "-c", "user.email=u@example.com", *a], check=True, capture_output=True)
    git("init", "-q")
    for body in (old, new):
        (mac.src / rel).write_text(body)
        git("add", rel)
        git("commit", "-qm", "rilis")
    snip.write_text(old)
    if clash:
        conf.write_text(conf.read_text().replace("panel_proxy.conf;", "panel_proxy.conf;\n        client_max_body_size 512m;"))
    script(mac.prefix / "bin/nginx", f'[ "$1" = -s ] && exit 0\n[ "$(cat "{snip}" "{conf}" | grep -c "^ *client_max_body_size")" -lt 2 ] || {{ echo "nginx: [emerg] duplicate" >&2; exit 1; }}')
    out = mac.ok()
    assert snip.read_text() == (old if clash else new), out
    assert ("the previous ones are back" in out) == clash
    assert (snip.with_name(snip.name + ".new").read_text() == new) if clash else list(snip.parent.glob("panel_proxy.conf.bak.*"))


def test_second_run_keeps_your_changes(mac):
    mac.ok()
    snip = mac.root / "server/nginx/snippets/proxy.conf"
    snip.write_text(snip.read_text() + "proxy_buffering off;\n")
    (mac.root / "server/tld").write_text("test\n")
    bk = plistlib.loads(mac.agent("backup").read_bytes())
    bk["StartCalendarInterval"] = {"Hour": 5, "Minute": 0}
    mac.agent("backup").write_bytes(plistlib.dumps(bk))
    p = plistlib.loads(mac.agent("panel").read_bytes())
    i = p["ProgramArguments"].index("--origin") + 1
    p["ProgramArguments"][i] = "https://panel.test,https://panel.lab"  # written by `macpanel domain` while two suffixes exist side by side
    mac.agent("panel").write_bytes(plistlib.dumps(p))
    out = mac.ok()
    assert "proxy_buffering off;" in snip.read_text() and "kept your" in out
    assert (mac.root / "server/tld").read_text() == "test\n", "the domain suffix must not go back to .lab"
    assert plistlib.loads(mac.agent("backup").read_bytes())["StartCalendarInterval"]["Hour"] == 5
    assert plistlib.loads(mac.agent("panel").read_bytes())["ProgramArguments"][i] == "https://panel.test,https://panel.lab"
    assert list(mac.agent("panel").parent.glob("com.macminiops.panel.plist.bak-*")), "the old plist must be backed up"


@pytest.mark.parametrize(
    ("fail", "message"),
    [
        ("brew-nginx", "could not install: nginx"),
        ("brew-go", "could not install: go"),
        ("pnpm", "building the interface failed"),
        ("go", "building the panel failed"),
        ("start", "the new panel program does not start"),
        ("mkcert", "panel site was not created"),
        ("launchctl", "Domain does not support specified action"),
        ("nginx", "nginx refuses its configuration"),
        ("keychain", "security unlock-keychain"),
        ("panel", "panel.log"),
    ],
)
def test_a_failure_at_any_step_is_reported_and_a_rerun_recovers(mac, fail, message):
    assert mac.run("--yes", fail=fail) != 0, "kegagalan tidak boleh keluar 0:\n" + mac.out
    assert message in mac.out and "The panel is running." not in mac.out
    mac.ok()


@pytest.mark.parametrize(("break_", "message"), [("clt", "xcode-select --install"), ("brew", "https://brew.sh")])
def test_missing_prerequisites_stop_before_anything_is_written(mac, break_, message):
    if break_ == "brew":
        (mac.prefix / "bin/brew").unlink()
    assert mac.run("--yes", fail=break_) == 1 and message in mac.out
    assert not mac.root.exists() and not (mac.home / "Library").exists()


@pytest.mark.parametrize(("arm", "message"), [("0", "this Mac has an Intel processor"), ("1", "Rosetta")])
@pytest.mark.parametrize("brew", [True, False])
def test_an_intel_mac_or_a_rosetta_terminal_is_told_the_real_reason(mac, arm, message, brew):
    """Homebrew on an Intel Mac lives in /usr/local: "install Homebrew" would tell users to install what they already have."""
    script(mac.prefix / "bin/uname", '[ "$1" = -m ] && echo x86_64 || echo Darwin')
    script(mac.prefix / "bin/sysctl", f"echo {arm}")
    if not brew:
        (mac.prefix / "bin/brew").unlink()
    assert mac.run("--yes") == 1
    assert message in mac.out and "https://brew.sh" not in mac.out and "Plan" not in mac.out and not mac.root.exists()
    assert not any(c.startswith("brew") for c in mac.calls())


NODE_NEEDS = "^20.19.0 || >=22.12.0"


@pytest.mark.parametrize(
    ("node", "fits"),
    [
        ("18.20.8", False),
        ("20.18.3", False),
        ("20.19.0", True),
        ("20.20.1", True),
        ("21.7.3", False),
        ("22.11.0", False),
        ("22.12.0", True),
        ("22.9.0", False),
        ("24.0.1", True),
        ("100.0.0", True),
        ("nightly", True),
    ],
)
def test_a_node_that_is_too_old_is_named_before_anything_changes(mac, node, fits):
    """Vite would only complain during the build, after packages were installed. The requirement comes from the lockfile, it is not written again in the installer."""
    (mac.src / "ui/pnpm-lock.yaml").write_text((REPO / "ui/pnpm-lock.yaml").read_text())
    for name in ("node", "pnpm"):
        script(mac.prefix / "bin" / name, f'[ "$1" = -v ] && echo v{node}\n{POOL[name]}')
    before = mac.state()
    assert mac.run("--dry-run") == 0 and (f"Node {node} : too old" in mac.out) != fits
    if fits:
        mac.ok()
        return
    assert mac.run("--yes") == 1
    assert f"Node {node} is too old" in mac.out and NODE_NEEDS in mac.out and "brew upgrade node" in mac.out and "mise use -g node@lts" in mac.out
    assert mac.state() == before and not mac.root.exists()


def test_node_only_in_mise_also_runs_a_homebrew_pnpm(mac):
    """pnpm from Homebrew does not bring node: outside mise it stops with "env: node: No such file or directory"."""
    (mac.src / "ui/pnpm-lock.yaml").write_text((REPO / "ui/pnpm-lock.yaml").read_text())
    script(mac.prefix / "bin/mise", '[ "$1" = which ] && { [ "$2" = node ]; exit; }\n[ "$1 $2" = "exec --" ] || exit 1; shift 2; [ "$1" = node ] && { echo v24.1.0; exit; }; IN_MISE=1 "$@"')
    script(mac.stub / "pool/pnpm", '[ "${IN_MISE:-}" = 1 ] || { echo "env: node: No such file or directory" >&2; exit 127; }\n' + POOL["pnpm"])
    mac.ok()
    assert "brew install pnpm" in mac.calls() and "brew install node" not in mac.calls()


def test_admin_account_a_wrong_name_is_asked_again_and_a_failure_is_not_swallowed(mac):
    """`panel user add` itself explains a rejected password and asks again (cmd/panel/enrol_test.go)."""
    assert mac.run("--yes", stdin="y\n1abc\nAdmin\npemilik\n", tty=True) == 0, mac.out
    assert mac.out.count("Not accepted: 3-32 characters") == 2 and "User created: pemilik" in mac.out and "NOT created" not in mac.out
    assert "OK    admin account" in mac.out and mac.out.rstrip().split("\n")[-1] != "" and "Open https://panel.lab" in mac.out
    (mac.stub / "users").unlink()
    for typed, why in (("y\nx\nx\nx\n", "No account was created"), ("y\npemilik\n", "The admin account was NOT created")):
        (mac.stub / "pwfail").touch()
        assert mac.run("--yes", stdin=typed, tty=True) == 0, mac.out
        todo = mac.out.split("TODO  admin account")[1].split("\n")[1]
        assert why in mac.out and todo.endswith("/panel user add <name> --lang en")
        assert "Create the admin account (TODO above), then open https://panel.lab" in mac.out


ID_WORDS = re.compile(
    r"\b(ada|agar|akan|akun|anda|atau|bahasa|bawaan|belum|berhasil|berjalan|biner|buat|bukan|catatan|coba|dan|dari|daftar|dengan|dibuat|dibatalkan|dihapus|dimuat|dipakai|ditandatangani|diubah|gagal|"
    r"harus|izin|jadi|jalan|jalankan|jika|juga|karena|karakter|kata|kunci|lagi|lama|lewat|nama|oleh|pada|pakai|panggil|paling|pasang|perlu|sandi|sebagai|selesai|semua|sertifikat|sudah|supaya|tanpa|tetap|"
    r"tidak|tampil|tiap|ulang|ulangi|untuk|yang)\b",
    re.I,
)


@pytest.mark.parametrize("fail", ["", "mkcert", "keychain", "launchctl", "nginx", "panel", "start", "go", "pnpm"])
def test_the_whole_installer_speaks_english(mac, fail):
    """Indonesian sentences from sign.sh, addsite.sh and the panel binary used to slip in between the English output."""
    outs = [(mac.run("--yes", fail=fail), mac.out)[1]]
    outs.append((mac.run(stdin="y\nn\ny\npemilik\n", tty=True, fail=fail), mac.out)[1])
    for out in outs:
        found = [ln for ln in out.replace(str(mac.tmp), "").split("\n") if ID_WORDS.search(ln.replace("orang-lain", ""))]
        assert not found, "\n".join(found)


def test_the_sentences_translated_for_the_panel_site_still_exist():
    """install.sh translates what addsite.sh refuses. A sentence that changes over there would pass untranslated."""
    add, inst = (REPO / "cli/addsite.sh").read_text(), (REPO / "install.sh").read_text()
    left = [m for m in re.findall(r"s/\^(.*?)\$?/[^/]*/'", inst.split("site_text() {")[1].split("\n}")[0])]
    assert len(left) == 4
    for s in left:
        for part in re.split(r"\(\.\*\)", s):
            assert part.strip() in add, part


def test_running_again_to_update_lists_only_what_is_left(mac):
    """Running the installer again is how the panel is updated: the summary does not repeat the steps of a first install."""
    first = mac.ok()
    assert "macpanel restore plan" in first and "macpanel setup stack" in first
    (mac.stub / "users").write_text("pemilik              admin\n")
    (mac.prefix / "opt/php@8.4").mkdir()
    out = mac.ok()
    assert "Steps left for you" not in out and "macpanel restore plan" not in out and "macpanel setup stack" not in out
    assert out.rstrip().endswith("MacPanel v0.0.0-stub (commit abc1234) is running.\nOpen https://panel.lab")
    assert mac.run("--yes", fail="go") == 1 and "The panel you already have keeps running" in mac.out and "not installed yet" not in mac.out


def test_the_build_is_stamped_with_the_nearest_release(mac):
    mac.ok()
    assert (mac.stub / "ldflags").read_text().strip() == "", "without git the binary says dev"
    git = lambda *a: subprocess.run(["/usr/bin/git", "-C", str(mac.src), "-c", "user.name=u", "-c", "user.email=u@example.com", *a], check=True, capture_output=True)
    git("init", "-q")
    (mac.src / ".gitignore").write_text("panel\nfwhelper\nui/dist\n")
    git("add", ".")
    git("commit", "-qm", "release")
    git("tag", "-am", "release", "v9.8.7")
    mac.ok()
    flags = (mac.stub / "ldflags").read_text()
    assert "internal/version.Version=v9.8.7 -X" in flags, "installing must not by itself make the code look modified (-dirty): " + flags


def test_dry_run_and_no_terminal_change_nothing(mac):
    before = mac.state()
    assert mac.run("--dry-run") == 0 and "Brew packages: nginx" in mac.out
    assert mac.run() == 1 and "--yes" in mac.out
    assert mac.state() == before and not any("install" in c for c in mac.calls())


def test_customised_nginx_is_left_alone_and_the_result_is_not_called_finished(mac):
    d = mac.prefix / "etc/nginx"
    d.mkdir()
    (d / "nginx.conf.default").write_text("stock\n")
    (d / "nginx.conf").write_text("http { }\n")
    assert mac.run("--yes") == 1
    assert (d / "nginx.conf").read_text() == "http { }\n" and "NOT FINISHED" in mac.out
    assert f"include {mac.root}/server/nginx/sites/*.conf;" in mac.out
    (d / "nginx.conf").write_text(f"http {{ include {mac.root}/server/nginx/sites/*.conf; }}\n")
    mac.ok()


def test_launchd_race_and_a_label_turned_off(mac):
    (mac.stub / "race").write_text("3")
    (mac.stub / "disabled").write_text('\t"com.macminiops.backup" => disabled\n')
    out = mac.ok()
    assert "left off (you turned it off)" in out and "com.macminiops.backup" not in mac.loaded() and "com.macminiops.panel" in mac.loaded()


def test_reinstall_after_uninstall_level_1_explains_the_lost_2fa_key(mac):
    """Level 1 removes the agents and the Keychain key, but panel.db and its accounts stay."""
    mac.ok()
    (mac.stub / "users").write_text("pemilik              admin\n")
    (mac.stub / "key").unlink()
    for n in ("panel", "backup", "backup-catchup", "logrotate", "menubar"):
        mac.agent(n).unlink()
        (mac.stub / "loaded" / f"com.macminiops.{n}").unlink()
    shutil.rmtree(bar(mac))
    (mac.home / ".config/macminiops/menubar-offered").unlink()
    ngx = mac.prefix / "etc/nginx/nginx.conf"
    ngx.unlink()
    shutil.copy2(f"{ngx}.default", ngx)
    out = mac.ok()
    assert "panel user 2fa on pemilik" in out
    assert len(mac.loaded()) == 5 and ngx.is_symlink() and bar(mac).exists()


def test_sites_from_a_backup_get_new_certificates(mac):
    sites = mac.root / "server/nginx/sites"
    sites.mkdir(parents=True)
    c = mac.prefix / "etc/nginx/certs"
    (sites / "toko.conf").write_text(f"server {{\n  server_name toko.lab *.toko.lab;\n  ssl_certificate {c}/toko.lab.pem;\n  ssl_certificate_key {c}/toko.lab-key.pem;\n}}\n")
    assert "certificate created: toko.lab, *.toko.lab" in mac.ok()
    assert (c / "toko.lab-key.pem").stat().st_mode & 0o777 == 0o600


def test_custom_root_reaches_nginx_launchd_and_the_cli(tmp_path):
    mac = Mac(tmp_path, root="srv/panel-root")
    out = mac.ok()
    assert f"include {mac.root}/server/nginx/sites/*.conf;" in (mac.root / "server/nginx/nginx.conf").read_text()
    for n in ("panel", "backup", "backup-catchup", "logrotate"):
        assert plistlib.loads(mac.agent(n).read_bytes())["EnvironmentVariables"]["MACPANEL_HOME"] == str(mac.root)
    assert not (mac.home / "MacPanel").exists() and "export MACPANEL_HOME=" in out


def test_a_root_nginx_cannot_use_is_refused(tmp_path):
    mac = Mac(tmp_path, root="ada spasi/MacPanel")
    assert mac.run("--yes") == 1 and "without spaces" in mac.out


def test_domain_choice(mac):
    assert mac.run("--yes", "--tld", "Bad!") == 2
    mac.ok("--tld", "test")
    assert (mac.root / "server/tld").read_text() == "test\n" and (mac.root / "server/nginx/sites/panel.conf").exists()
    mac.ok()
    assert (mac.root / "server/tld").read_text() == "test\n"
    assert mac.run("--yes", "--tld", "lab") == 1 and "macpanel domain set lab" in mac.out


def test_recommended_failure_does_not_hide_a_working_panel(mac):
    """The sandbox refuses the real Homebrew, so the stack fails: the panel is still reported as running and the command to try again is named."""
    out = mac.ok("--with", "recommended", "--php", "none", "--db", "none")
    assert "Run again: macpanel setup stack --php none --db none --yes" in out


def test_interactive_question_offers_the_stack_and_says_what_no_means(mac):
    assert mac.run(stdin="y\nn\n") == 0, mac.out
    assert "Usual stack:" not in mac.out and "macpanel setup stack" in mac.out
    asked = mac.out.split("Also install the usual stack")[0]
    assert "you cannot create PHP sites or databases" in asked and "With N you can still add it later: macpanel setup stack" in asked


def test_every_command_the_installer_prints_exists():
    from labcli.cli import build_parser

    text = (REPO / "install.sh").read_text()
    cmds = set(re.findall(r"(?:\"\$LAB\"|\bmacpanel) ((?:setup|restore|domain) [a-z-]+)", text))
    assert {"setup agents", "setup check", "setup stack", "setup old-name", "restore plan"} <= cmds
    extra = {"setup stack": [], "setup check": [], "restore plan": [], "domain set": ["test"]}
    for c in cmds:
        build_parser().parse_args([*c.split(), *extra.get(c, [])])


def test_running_again_does_not_cut_a_panel_job(mac):
    """Replacing the panel while a job runs cuts that job off (backup, switching a database version). The old panel is left alone and the user is told."""
    mac.ok()
    db = mac.home / ".config/macminiops/panel/panel.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(db)) as c, c:
        c.execute("CREATE TABLE jobs(id INTEGER PRIMARY KEY, action TEXT, status TEXT)")
        c.execute("INSERT INTO jobs(action,status) VALUES('backup_run lokal','berjalan')")
    before = len(mac.calls())
    out = mac.ok()
    assert "waiting for running panel jobs to finish" in out and "backup_run lokal" in out
    assert "The old panel is still running because it was busy" in out.split("Steps left for you")[1]
    assert not [c for c in mac.calls()[before:] if "bootout" in c and c.endswith("com.macminiops.panel")]
    with contextlib.closing(sqlite3.connect(db)) as c, c:
        c.execute("UPDATE jobs SET status='ok'")
    assert "it was busy" not in mac.ok()
    assert [c for c in mac.calls()[before:] if "bootout" in c and c.endswith("com.macminiops.panel")]
