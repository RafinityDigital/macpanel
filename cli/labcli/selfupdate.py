"""`macpanel update apply panel`: MacPanel updates itself. This part checks whether it can, then hands over to updater/run.py, which runs outside the panel."""

import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from labcli import launchd, updatecheck
from labcli.core import ENV, HOME, OPS, ROOT, die

REPO = OPS / "panel"
BOX = HOME / ".config/macminiops/self-update"
LOG = HOME / "Library/Logs/macminiops-self-update.log"
PANEL_AGENT = HOME / "Library/LaunchAgents/com.macminiops.panel.plist"
LABEL = "com.macminiops.self-update"
HEALTH = "http://127.0.0.1:9100/healthz"
SRC = Path(__file__).with_name("updater") / "run.py"
NEED_GB = 3  # to build it here
NEED_PACKAGE_GB = 1  # the finished build, unpacked, next to a copy of the old version
FULL_RELEASE = re.compile(r"v\d+\.\d+\.\d+", re.ASCII)  # same as RELEASE in scripts/fetch-package.sh
STALE_S = 600  # the runner touches its state every few seconds
UID = os.getuid()


def git(*a, timeout=60):
    try:
        return subprocess.run(["/usr/bin/git", "-C", str(REPO), *a], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(a, 124, "", str(e))


def out(*a):
    return git(*a).stdout.strip()


def _launchctl(*a):
    return subprocess.run(["/bin/launchctl", *a], capture_output=True, text=True, timeout=30)


def state():
    """The state of the last update, {} when there was none. An update whose process is gone was cut off."""
    f = BOX / "state.json"
    try:
        s = json.loads(f.read_text())
        age = time.time() - f.stat().st_mtime
        if s["state"] == "running":
            try:
                os.kill(int(s["pid"]), 0)
            except ProcessLookupError:
                age = STALE_S + 1
            if age > STALE_S:
                s["state"] = "cut"
        return s
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def notes_url(to):
    """Release notes on GitHub, "" for a version that is not a release or a repository somewhere else."""
    m = re.fullmatch(r"(?:https://github\.com/|git@github\.com:)([A-Za-z0-9._-]+/[A-Za-z0-9._-]+?)(?:\.git)?/?", out("remote", "get-url", "origin"))
    return f"https://github.com/{m[1]}/releases/tag/{to}" if m and re.fullmatch(r"v\d+(\.\d+)*", to) else ""


def news():
    """What the panel asks twice a day: one git fetch, no Homebrew or npm."""
    p = updatecheck.fetch_panel(REPO, HEALTH)
    return dict(ok=p is not None, version=p[0] if p else "", latest=p[1] if p else "", behind=p[2] if p else 0)


NOTES = {"id": "CHANGELOG.id.md", "en": "CHANGELOG.md"}  # same as changelogs in internal/updates/changelog.go
NOTES_MAX = 1 << 20


def notes():
    """The release notes at the newest version that a check has fetched. Only reads the clone, because the panel asks for it when a page opens."""
    commit = version = ""
    if updatecheck.own_repo(REPO):
        commit = out("rev-parse", "-q", "--verify", updatecheck.release_branch(git) + "^{commit}")
    if commit:
        version = updatecheck.read_version(REPO, commit)
    if version in ("", "dev"):
        return dict(ok=False, version="", checked=0, url="", notes={})
    texts = {}
    for lang, name in NOTES.items():
        size = out("cat-file", "-s", f"{commit}:{name}")
        if size.isdigit() and int(size) <= NOTES_MAX:
            r = subprocess.run(["/usr/bin/git", "-C", str(REPO), "show", f"{commit}:{name}"], capture_output=True, timeout=60)
            if r.returncode == 0:
                texts[lang] = r.stdout.decode("utf-8", "replace")
    return dict(ok=True, version=version, checked=last_fetch(), url=notes_url(version), notes=texts)


def last_fetch():
    """When git last fetched something, 0 when that is unknown: a fetch that fails leaves an empty file behind."""
    try:
        f = (REPO / out("rev-parse", "--git-path", "FETCH_HEAD")).stat()
        return int(f.st_mtime) if f.st_size else 0
    except OSError:
        return 0


def show(a):
    if getattr(a, "notes", False):
        print(json.dumps(notes()))
        return
    n = news()
    if a.json:
        print(json.dumps(n))
        return
    if not n["ok"]:
        print("MacPanel: tidak bisa diperiksa (dipasang tanpa git, atau tidak ada internet)")
    elif n["behind"]:
        print(f"MacPanel {n['version']} -> {n['latest']}. Pasang: macpanel update apply panel")
    else:
        print(f"MacPanel {n['version']}: terbaru")
    s = state()
    if s:
        print(f"Pembaruan terakhir: {s['from']} -> {s['to']}: {s['state']} {s.get('error', '')}".rstrip() + f" (log: {LOG})")


def missing_tools():
    """Which of go, node and pnpm a build needs and this Mac does not have."""
    r = subprocess.run(["/bin/bash", str(REPO / "scripts/build.sh"), "--missing"], env=ENV, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    return r.stdout.split() if r.returncode == 0 else []


def prepare():
    """Everything that can be known beforehand is refused here, while the user is looking. Returns the job for the runner."""
    if not updatecheck.own_repo(REPO):
        die("MacPanel ini dipasang tanpa git, jadi tidak bisa memperbarui dirinya. Pasang ulang dari klon repositorinya; situs dan data tetap ada")
    last = state()
    if last.get("state") == "running":
        die("pembaruan MacPanel sedang berjalan")
    if not PANEL_AGENT.exists() or not (REPO / "panel").exists():
        die("panel belum terpasang lengkap; jalankan ./install.sh di folder MacPanel dulu")
    changed = [ln[3:] for ln in git("status", "--porcelain", "--untracked-files=no").stdout.splitlines()]
    if changed:
        names = ", ".join(changed[:5]) + (", ..." if len(changed) > 5 else "")
        die(f"kode MacPanel di Mac ini pernah diubah ({names}), jadi tidak ditimpa. Simpan atau batalkan perubahan itu dulu")
    if git("fetch", "-q", "--tags", "origin", timeout=120).returncode:
        die("versi baru tidak bisa diambil; periksa internet, lalu coba lagi")
    up = out("rev-parse", "--abbrev-ref", "@{upstream}")
    if not up.startswith("origin/"):
        die("kode MacPanel tidak mengikuti cabang rilis; jalankan git switch stable di folder MacPanel dulu")
    head, new = out("rev-parse", "HEAD"), out("rev-parse", up)
    if git("merge-base", "--is-ancestor", head, new).returncode:
        die("kode MacPanel di Mac ini punya commit sendiri, jadi tidak bisa diperbarui dari sini. Gabungkan dulu dengan git")
    to = updatecheck.read_version(REPO, new)
    now = updatecheck.fetch_version(HEALTH)
    if not now:
        die("panel tidak menjawab, jadi versi lamanya tidak bisa dijamin kembali; jalankan ./install.sh --yes di folder MacPanel")
    if now == to:
        die(f"MacPanel sudah versi terbaru ({to})")
    # Whoever follows another branch than stable builds every commit; so does a commit of stable that is not a release.
    package = up == "origin/stable" and bool(FULL_RELEASE.fullmatch(to))
    if not package and (missing := missing_tools()):
        die(f"versi ini harus dirakit di Mac ini, tetapi {', '.join(missing)} belum ada. Pasang dengan: brew install {' '.join(missing)}")
    free, need = shutil.disk_usage(HOME).free / 1e9, NEED_PACKAGE_GB if package else NEED_GB
    if free < need:
        die(f"ruang disk kurang: butuh {need} GB, tersisa {free:.1f} GB")
    # The commit of the running panel, which is older than HEAD when an earlier update was cut off after the code had changed.
    old = out("rev-parse", "-q", "--verify", now.removesuffix("-dirty") + "^{commit}") if updatecheck.RELEASE.match(now.removesuffix("-dirty")) else ""
    resume = last.get("state") == "cut" and last.get("from") == now
    return {
        "repo": str(REPO),
        "root": str(ROOT),
        "home": str(HOME),
        "log": str(LOG),
        "label": LABEL,
        "health": HEALTH,
        "from": now,
        "to": to,
        "head": head,
        "old": old or head,
        "new": new,
        "resume": resume,
        "package": package,
    }


def start():
    job = prepare()
    BOX.mkdir(parents=True, exist_ok=True)
    BOX.chmod(0o700)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text("")
    LOG.chmod(0o600)
    shutil.copyfile(SRC, BOX / "run.py")
    (BOX / "job.json").write_text(json.dumps(job))
    # Written here already, so that the panel shows the update from the moment this job is done.
    (BOX / "state.json").write_text(json.dumps({"state": "running", "step": "build", "from": job["from"], "to": job["to"], "error": "", "started": int(time.time()), "ended": 0, "pid": os.getpid()}))
    agent = BOX / f"{LABEL}.plist"  # not in LaunchAgents: it must not run again at the next login
    env = {"PATH": ENV["PATH"], "HOME": str(HOME), "MACPANEL_HOME": str(ROOT), "MACPANEL_LANG": "en", "LANG": "en_US.UTF-8", "CI": "1"}
    if test_page := os.environ.get("MACPANEL_DOWNLOAD_URL"):  # only for the tests: see scripts/fetch-package.sh
        env["MACPANEL_DOWNLOAD_URL"] = test_page
    agent.write_bytes(
        plistlib.dumps(
            {
                "Label": LABEL,
                "ProgramArguments": [sys.executable, str(BOX / "run.py"), str(BOX)],
                "RunAtLoad": True,
                "EnvironmentVariables": env,
                "StandardOutPath": str(LOG),
                "StandardErrorPath": str(LOG),
            }
        )
    )
    r = launchd.reload_job(_launchctl, f"gui/{UID}", LABEL, agent)
    if r.returncode:
        (BOX / "state.json").unlink()
        die(f"pembaruan MacPanel tidak bisa dimulai: {(r.stderr or r.stdout).strip()[-160:] or 'tanpa pesan'}")
    for _ in range(50):  # until the runner has written its own process number; this one is about to end
        if state().get("pid") != os.getpid():
            break
        time.sleep(0.2)
    print(f"OK: pembaruan MacPanel {job['from']} -> {job['to']} dimulai; kemajuannya ada di halaman Pembaruan")
