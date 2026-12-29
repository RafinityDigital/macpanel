"""The menu bar app: `macpanel app install menubar` and `remove`. Its source is in menubar/, its data comes from the socket of the panel (internal/menubar).

The finished app comes with the package of a release (install.sh puts it next to the panel). Without it, it is built here with swiftc from the Command Line Tools.
Only an app and a LaunchAgent that carry our own id are ever replaced or deleted."""

import contextlib
import os
import plistlib
import shutil
import subprocess
import tempfile
from pathlib import Path

from labcli import launchd, updatecheck
from labcli.core import ENV, HOME, OPS, UID, both, die, sh

LABEL = "com.macminiops.menubar"  # also the bundle id; the same as in menubar/Info.plist and internal/menubar
REPO = OPS / "panel"
READY = REPO / "MacPanel.app"  # from the package
APP = HOME / "Applications/MacPanel.app"
AGENT = HOME / f"Library/LaunchAgents/{LABEL}.plist"
CONFIG = HOME / ".config/macminiops"
OFFERED = CONFIG / "menubar-offered"  # the panel offers the app only while this is missing
OWN_FILES = (CONFIG / "menubar.json", HOME / f"Library/Preferences/{LABEL}.plist")
BUILD_S = 600


class Problem(Exception):
    pass


def lc(*a):
    fake = Path(os.environ.get("MACPANEL_BREW_PREFIX") or "/nonexistent") / "bin/launchctl"  # only in the tests of install.sh
    return sh([str(fake) if fake.exists() else "/bin/launchctl", *a])


def info(app):
    try:
        with open(app / "Contents/Info.plist", "rb") as f:
            d = plistlib.load(f)
    except Exception:  # plistlib raises many kinds for a broken file
        return {}
    return d if isinstance(d, dict) else {}


def owner(app):
    """none, ours or foreign. A link is foreign: what it points to was not put there by us."""
    if not os.path.lexists(app):
        return "none"
    return "ours" if not app.is_symlink() and info(app).get("CFBundleIdentifier") == LABEL else "foreign"


def signed(app):
    return subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(app)], capture_output=True).returncode == 0


def finished(folder, version):
    """The app of this version, whole and signed: from the package, or built in `folder`."""
    if owner(READY) == "ours" and info(READY).get("MacPanelVersion") == version and signed(READY):
        return READY
    print(both("merakit aplikasi menu bar di Mac ini...", "building the menu bar app on this Mac..."), flush=True)
    try:
        r = subprocess.run(["/bin/bash", str(REPO / "scripts/build-menubar.sh"), folder], env=ENV, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=BUILD_S)
        why = "\n".join((r.stderr or r.stdout).strip().splitlines()[-12:]) if r.returncode else ""
    except (OSError, subprocess.TimeoutExpired) as e:
        r, why = None, str(e)
    app = Path(folder) / "MacPanel.app"
    if r is None or r.returncode or owner(app) != "ours" or not signed(app):
        raise Problem(
            both(
                f"aplikasi menu bar tidak bisa dirakit. Panel tetap berjalan seperti biasa. Perbarui Command Line Tools (xcode-select --install), lalu coba lagi. Pesan perakit:\n{why}",
                f"the menu bar app could not be built. The panel works as before. Update the Command Line Tools (xcode-select --install), then try again. The builder says:\n{why}",
            )
        )
    return app


def agent_plist(at_login):
    return {
        "Label": LABEL,
        "ProgramArguments": [str(APP / "Contents/MacOS/MacPanel")],
        "RunAtLoad": at_login,  # the switch "Open at login" in the menu changes this
        "LimitLoadToSessionType": "Aqua",
        "ProcessType": "Interactive",
        "AssociatedBundleIdentifiers": LABEL,
    }


def ours_or_stop():
    if owner(APP) == "foreign":
        raise Problem(
            both(
                f"{APP} milik aplikasi lain, jadi tidak disentuh. Pindahkan atau ganti namanya dulu, lalu ulangi",
                f"{APP} belongs to another app, so it was not touched. Move or rename it first, then try again",
            )
        )


def stop():
    """True when it was running."""
    target = f"gui/{UID}/{LABEL}"
    was = lc("print", target)
    lc("bootout", target)
    launchd.wait_gone(lc, target)
    return was.returncode == 0 and "state = running" in was.stdout


def put_in_place(app):
    """Next to the old one first, then renamed, so that a copy that is cut off leaves the old one whole."""
    new, old = APP.with_name(".MacPanel.app.new"), APP.with_name(".MacPanel.app.old")
    for d in (new, old):
        shutil.rmtree(d, ignore_errors=True)
    APP.parent.mkdir(mode=0o700, exist_ok=True)
    shutil.copytree(app, new, symlinks=True)
    if APP.exists():
        APP.rename(old)
    new.rename(APP)
    shutil.rmtree(old, ignore_errors=True)


def offered():
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    OFFERED.touch(mode=0o600)


def install(show=True):
    """show: open it now. An update opens it only when it was open."""
    ours_or_stop()
    version = updatecheck.read_version(REPO)
    with tempfile.TemporaryDirectory(prefix="macpanel-menubar.") as tmp:
        app = finished(tmp, version)
        at_login = launchd.read_plist(AGENT).get("RunAtLoad", True) is not False
        # macOS ties a LaunchAgent to the signature of its program at load time: replacing the program under a loaded agent gets the next start killed.
        show = stop() or show
        ours_or_stop()  # building can take minutes
        put_in_place(app)
    AGENT.parent.mkdir(parents=True, exist_ok=True)
    AGENT.write_bytes(plistlib.dumps(agent_plist(at_login)))
    AGENT.chmod(0o644)
    offered()
    r = launchd.bootstrap(lc, f"gui/{UID}", AGENT)
    if r.returncode:
        print(both(f"OK: terpasang di {APP}. Ikonnya muncul setelah Anda login lagi di layar Mac ini.", f"OK: installed in {APP}. Its icon appears after you log in again at the screen of this Mac."))
        return
    if show and not at_login:
        lc("kickstart", f"gui/{UID}/{LABEL}")
    print(
        both(
            f"OK: aplikasi menu bar {version} terpasang di {APP}. Ikonnya ada di kanan atas layar Mac ini.",
            f"OK: the menu bar app {version} is installed in {APP}. Its icon is at the top right of the screen of this Mac.",
        )
    )


def remove():
    ours_or_stop()
    had = owner(APP) == "ours" or AGENT.exists()
    stop()
    AGENT.unlink(missing_ok=True)
    if owner(APP) == "ours":
        shutil.rmtree(APP)
    for f in OWN_FILES:
        with contextlib.suppress(OSError):
            f.unlink(missing_ok=True)
    offered()
    print(
        both("OK: aplikasi menu bar dihapus beserta pengaturannya", "OK: the menu bar app and its settings are removed")
        if had
        else both("belum terpasang: aplikasi menu bar", "not installed: the menu bar app")
    )


def refresh():
    """After an update of MacPanel: the app of the new version, but only where it is installed. A failure here never fails the update: the old app keeps working."""
    if owner(APP) != "ours" or info(APP).get("MacPanelVersion") == updatecheck.read_version(REPO):
        return ""
    try:
        install(show=False)
    except (Problem, OSError, shutil.Error) as e:
        return str(e)
    return ""


def app(act):
    try:
        install() if act == "install" else remove()
    except Problem as e:
        die(str(e))
