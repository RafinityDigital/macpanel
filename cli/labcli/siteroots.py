"""Folder and PHP version of every site, read from its nginx config and Apache vhost. Paused sites count too: the folder is still theirs."""

import re
from pathlib import Path

from labcli import apache, core

ROOT_RE = re.compile(r"^\s*root\s+([^;\s]+);", re.M)
DOC_RE = re.compile(r'^\s*DocumentRoot\s+"([^"]+)"', re.M)
SOCK_RE = re.compile(r"php-fpm-dev-(\d+\.\d+)\.sock")

# Served folders inside a project. "public" always is one; other names only when the folder above really is a project (MARKS).
# Same as webDirs and projectMarks in internal/sites/env.go.
WEB_DIRS = ("public", "dist", "build", "out", "web", "public_html", "htdocs")
MARKS = (".git", "composer.json", "package.json")
SPECIAL = re.compile(r"[\s;{}\"'\\$#]")  # not in the path of a project; same as folder() in addsite.sh: it is written unquoted in the nginx config


def conf_of(name):
    """Config file of a site, active or paused; None when there is none."""
    return next((p for p in (core.SITES / f"{name}.conf", core.SITES / f"{name}.conf.disabled") if p.is_file()), None)


def read(name, text):
    """(served folder, PHP version). On an Apache site nginx only forwards; the folder and PHP are in the vhost."""
    vhost = apache.SITES / f"{name}.conf"
    if f"proxy_pass http://127.0.0.1:{apache.PORT};" in text and vhost.exists():
        text = vhost.read_text(errors="replace")
        m = DOC_RE.search(text)
    else:
        m = ROOT_RE.search(text)
    v = SOCK_RE.search(text)
    return (Path(m.group(1)).resolve() if m else None), (v.group(1) if v else "")


def project_dir(root, www=None):
    """Project folder of a served folder."""
    www = (www or core.APPS_DIR).resolve()
    up = root.parent
    if root.name == "public" or (root.name in WEB_DIRS and up != www and any((up / m).exists() for m in MARKS)):
        return up
    return root


def names():
    """Every site, active or paused."""
    return sorted(f.name.removesuffix(".disabled").removesuffix(".conf") for f in [*core.SITES.glob("*.conf"), *core.SITES.glob("*.conf.disabled")])


def every():
    """[dict(name, root, dir, php)] of every site that serves a folder."""
    out = []
    for f in sorted([*core.SITES.glob("*.conf"), *core.SITES.glob("*.conf.disabled")]):
        name = f.name.removesuffix(".disabled").removesuffix(".conf")
        root, php = read(name, f.read_text(errors="replace"))
        if root:
            out.append(dict(name=name, root=root, dir=project_dir(root), php=php))
    return out


def owner(d):
    """The site whose project contains folder d (the deepest one); None when no site owns it."""
    d = Path(d).resolve()
    hit = [s for s in every() if s["dir"] == d or s["dir"] in d.parents]
    return max(hit, key=lambda s: len(s["dir"].parts)) if hit else None
