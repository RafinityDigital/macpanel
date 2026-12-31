"""third-party.py <packages.txt> <program>...: the licenses of everything that went into a package of MacPanel, as one text on stdout (scripts/package.sh).

Go modules are read from the programs themselves. npm packages and fonts come from packages.txt, the folders that the build of the interface really used
(ui/vite.config.ts). What was copied into this repository by hand is described in THIRD_PARTY_NOTICES.md. Fails when something has no license file: then
MacPanel may not pass it on."""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LICENSE = re.compile(r"licen[sc]e|copying", re.I)
ALSO = re.compile(r"licen[sc]e|copying|notice|patents|copyright", re.I)
LINE = "=" * 78


def texts(folder):
    """The license files of one component, [] when it has none. sqlite and libc have several."""
    files = sorted(f for f in Path(folder).iterdir() if f.is_file() and ALSO.search(f.name) and f.suffix not in (".go", ".js", ".py"))
    return [(f.name, f.read_text(errors="replace").strip()) for f in files] if any(LICENSE.search(f.name) for f in files) else []


def go(*a):
    return subprocess.run(["go", *a], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def go_parts(programs):
    """[(name, version, folder)] of Go itself and of every module that the linker put into one of the programs."""
    deps = set()
    for line in go("version", "-m", *programs).splitlines():
        f = line.split("\t")
        if len(f) > 3 and f[1] in ("dep", "=>"):
            deps.add((f[2], f[3]))
    root = Path(go("env", "GOROOT").strip())
    if not (root / "LICENSE").is_file():  # Homebrew: Go is in <version>/libexec, its license one folder up
        root = root.parent
    parts = [("Go (standard library and runtime)", go("env", "GOVERSION").strip(), root)]
    for name, version in sorted(deps):
        parts.append((name, version, json.loads(go("mod", "download", "-json", f"{name}@{version}"))["Dir"]))
    return parts


def rule_parts():
    """The attack rules that are built into the panel (scripts/crs.sh). Their license asks for its text, also in a package."""
    crs = ROOT / "internal/inspect/crs"
    version = {line.split()[0]: line.split()[1] for line in (crs / "SOURCE").read_text().splitlines()}
    return [("OWASP Core Rule Set", version["crs"], crs), ("OWASP Core Rule Set, exceptions for WordPress", version["wordpress"], crs / "wordpress")]


def npm_parts(listed):
    parts = []
    for folder in listed.read_text().split("\n"):
        if folder:
            d = json.loads((Path(folder) / "package.json").read_text())
            parts.append((d["name"], d["version"], folder))
    return parts


def main(listed, *programs):
    npm, mods = npm_parts(Path(listed)), go_parts(programs)
    if not npm or len(mods) < 2:
        sys.exit("third-party: the list of npm packages or of Go modules is empty, so something is wrong with the build")
    out, without = [], []
    parts = mods + rule_parts() + npm
    for name, version, folder in parts:
        found = texts(folder)
        if not found:
            without.append(f"{name} {version} ({folder})")
        for file, text in found:
            out.append(f"{LINE}\n{name} {version}: {file}\n{LINE}\n\n{text}\n")
    if without:
        sys.exit("third-party: no license file in " + ", ".join(without))
    own = (ROOT / "THIRD_PARTY_NOTICES.md").read_text().split("## Included in this repository\n", 1)[1].split("\n## ", 1)[0].strip()
    names = "\n".join(f"  {name} {version}" for name, version, _ in parts)
    print(f"MacPanel is MIT licensed, see LICENSE. This package also contains the work of others:\n\n{names}\n\nTheir licenses follow.\n")
    print("\n".join(out))
    print(f"{LINE}\nParts of the MacPanel source that come from others\n{LINE}\n\n{own}")


if __name__ == "__main__":
    main(*sys.argv[1:])
