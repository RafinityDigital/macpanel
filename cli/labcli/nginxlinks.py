"""What nginx may serve from the folder of a site that runs in a closed box: an isolated site (isolate.py) or a test copy (preview.py).

nginx runs outside the box and with the rights of the owner. A link (symlink) in the folder of the site would let it read out to every visitor what the code of the
site itself cannot read. So for these sites nginx follows no link below the project folder. That is in one small file per site, server/nginx/links/<site>.conf, which
only this module writes and which every server block of the site includes (isolaterun.py puts the line there before nginx loads its config).

A link to another folder of the same project is wanted, such as public/storage of Laravel. It gets an address of its own that leads to that folder by a path without
links. When somebody puts a link in the place of that folder later, nginx does not follow it either.
"""

import itertools
import os
import re
from pathlib import Path

from labcli import core
from labcli.boxkit import Unproven

DIR = core.OPS / "nginx/links"
DEPTH, MOST = 3, 5000  # how far below the served folder links are looked for, and in how many files
PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._@+-]*")  # of a path that is written into the config
SKIP = ("node_modules", "vendor")
ROOT = re.compile(r"(?m)^\s*root\s+([^;\s]+)\s*;")
SPECIAL = re.compile(r"[\s;{}\"'\\$#]")  # not in a path here, as in siteroots.py
LINE = re.compile(r"(?m)^[ \t]*include [^;\n]*/nginx/links/[^;\n]*;\n")
SERVER = re.compile(r"(?m)^([ \t]*server[ \t]*\{)\n?")
REST = re.compile(r"try_files\s+\$uri\s+\$uri/\s+([^;{}]+);")
LOCATION = re.compile(r"\blocation\s+([^{;]*?)\s*\{")
# In a location: who may see it. An address of its own next to it would be open to everybody.
DOOR = re.compile(r"\b(?:auth_\w+|allow|deny|satisfy|internal)\b|\binclude\s+(?!\S*(?:/fastcgi_params|/snippets/proxy\.conf)\s*;)")
USUAL = ("~ /\\.", "~ \\.php$", "~ ^/index\\.php")  # the patterns that MacPanel writes; linked() has the first two itself


def file(name):
    return DIR / f"{name}.conf"


def put(text, name, on):
    """The config of a site with the line in every server block, or in none."""
    text = LINE.sub("", text)
    return SERVER.sub(lambda m: f"{m[1]}\n    include {file(name)};\n", text) if on else text


def has(text):
    return LINE.search(text) is not None


def top(root, d):
    """The project folder d as the config of the site writes it: nginx compares names, and a folder above it can be a link of the owner."""
    rel = os.path.relpath(os.path.realpath(root), d) if root else ".."
    if rel == ".":
        return root
    return root[: -len(rel) - 1] if not rel.startswith("..") and root.endswith("/" + rel) else str(d)


def linked(root, d):
    """({address: folder in the project}, [links that lead out of the project]) of the links in the served folder."""
    served = Path(os.path.realpath(root))
    out, away, todo, left = {}, [], [(root, 1)], MOST
    if served != d and d not in served.parents:
        return out, away
    while todo and left > 0:
        at, deep = todo.pop()
        try:
            with os.scandir(at) as it:
                rows = list(itertools.islice(it, left))
        except OSError:
            continue
        left -= len(rows)
        for e in rows:
            if e.is_symlink():
                to, name = Path(os.path.realpath(e.path)), os.path.relpath(e.path, root)
                if d not in to.parents:
                    away.append(name)
                elif to.is_dir() and to != served and to not in served.parents and all(PART.fullmatch(x) for x in (*Path(name).parts, *to.relative_to(d).parts)):
                    out[name] = str(to.relative_to(d))
            elif deep < DEPTH and e.name not in SKIP and PART.fullmatch(e.name) and e.is_dir(follow_symlinks=False):
                todo.append((e.path, deep + 1))
    return out, sorted(away)


def blocks(conf):
    """(what it is for, what is in it) of every location."""
    for m in LOCATION.finditer(conf):
        level, i = 1, m.end()
        while i < len(conf) and level:
            level += {"{": 1, "}": -1}.get(conf[i], 0)
            i += 1
        yield m[1], conf[m.end() : i]


def content(conf, d):
    """(the file for a site with this config and project folder, the links that nobody can visit)."""
    d = Path(d).resolve()
    m = ROOT.search(conf)
    root = m[1].rstrip("/") if m else ""
    base = top(root, d)
    if SPECIAL.search(base):
        raise Unproven("nama folder memuat karakter yang tidak bisa dipakai")
    out = f"# Written by `macpanel nginx reload`; changes made here are lost. nginx follows no link in the folder of this site.\ndisable_symlinks on from={base};\n"
    found, away = linked(root, d) if root else ({}, [])
    known = list(blocks(conf))
    if any(DOOR.search(body) for _, body in known):
        return out, sorted([*found, *away])
    first = "^~ " if all(not head.startswith("~") or head.startswith(USUAL) for head, _ in known) else ""  # with it nginx does not ask the patterns of the site
    rest = REST.search(conf)
    for name, to in sorted(found.items()):
        if any(head.split()[-1:] in ([f"/{name}"], [f"/{name}/"]) for head, _ in known):
            continue  # the site has its own rules for this address
        out += f"location {first}/{name}/ {{\n    alias {base}/{to}/;\n    try_files $uri {rest[1].strip() if rest else '=404'};\n"
        out += "    location ~ /\\.(?!well-known) { return 404; }\n    location ~* \\.php$ { return 404; }\n}\n"
    return out, away


def write(name, conf, d):
    """(whether the file changed, the links that nobody can visit)."""
    text, away = content(conf, d)
    f = file(name)
    try:
        if f.read_text() == text:
            return False, away
    except OSError:
        pass
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f".{f.name}.tmp")
    tmp.write_text(text)
    tmp.replace(f)
    return True, away


def sweep(keep):
    """Remove the files of sites that have no box anymore. Only when no config asks for them."""
    for f in DIR.glob("*.conf") if DIR.is_dir() else []:
        if f.stem not in keep:
            f.unlink(missing_ok=True)
