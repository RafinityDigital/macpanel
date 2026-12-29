"""macpanel runtime: the versions of Node, Go, Python, pnpm through mise."""

import os
import re
import sys
from pathlib import Path

from labcli.core import APPS_DIR, MISE, die, sh, stream
from labcli.projects import RT_TOOL, meta_of

TOOLS = ["node", "go", "python", "pnpm"]


VER_RE = re.compile(r"latest|lts|\d+(\.\d+){0,2}")
NO_MISE = 4  # its own exit code, so the Runtimes page offers an install button instead of an error (noMise in internal/phpruntime/runtime.go)


def where(tool, version):
    """The install folder that `tool@version` uses now, or None."""
    r = sh([MISE, "where", f"{tool}@{version}"])
    return os.path.realpath(r.stdout.strip()) if r.returncode == 0 else None


def users(tool, version):
    """Go/Python/Next.js projects that use exactly this version (24 can mean 24.1.0): their app dies at the next restart when that version is removed."""
    target = where(tool, version)
    metas = {d.name: meta_of(d) for d in sorted(APPS_DIR.iterdir())} if target and APPS_DIR.is_dir() else {}
    return [n for n, m in metas.items() if m and RT_TOOL.get(m.get("kind")) == tool and where(tool, m.get("runtime")) == target]


def runtime(a):
    if not Path(MISE).exists():
        die("mise belum terpasang; pasang di halaman Runtime, atau jalankan macpanel setup mise", NO_MISE)
    if a.act == "list":
        sys.exit(stream([MISE, "ls"]))
    if a.tool not in TOOLS:
        die(f"tool didukung: {', '.join(TOOLS)}")
    if not VER_RE.fullmatch(a.version):
        die("versi: angka (22, 24.1) atau latest/lts")
    spec = f"{a.tool}@{a.version}"
    if a.act == "install":
        sys.exit(stream([MISE, "install", spec]))
    if a.act == "use":
        sys.exit(stream([MISE, "use", "-g", spec]))
    if a.act == "remove":
        used = users(a.tool, a.version)
        if used:
            die(f"masih dipakai proyek: {', '.join(used)}")
        sys.exit(stream([MISE, "uninstall", spec]))
