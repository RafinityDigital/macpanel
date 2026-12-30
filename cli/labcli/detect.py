"""Recognise a project folder: which folder to serve, what kind of site it is, and the PHP version composer.json asks for. Read-only.

The folder can be somebody else's repository: files are read with a limit, and never through a link that leads out of it. A .macpanel.json in it says nothing here,
because it comes along with the code (projects.app_of knows what MacPanel itself installed).
"""

import json
import re

PHP_ROOTS = ("public", "web", "public_html", "htdocs")
HTML_ROOTS = (".", "dist", "build", "out", "public", "public_html", "htdocs", "_site")
# Build tools and their output folders. Build output is usually not in git, so the folder may not exist yet.
BUILDERS = (("vite", "dist"), ("astro", "dist"), ("parcel", "dist"), ("@vue/cli-service", "dist"), ("react-scripts", "build"), ("gatsby", "public"))
SERVERS = ("next", "nuxt", "express", "fastify", "@nestjs/core", "koa", "hono", "@remix-run/node", "@sveltejs/adapter-node")
APP_FILES = ("go.mod", "requirements.txt", "pyproject.toml", "manage.py", "Gemfile", "Cargo.toml")
PY_WEB = {"django", "fastapi", "flask"}
MAX_FILE = 1 << 20


def inside(d, p):
    """Whether p stays in folder d, also when it is a link or is not there yet."""
    real, base = p.resolve(), d.resolve()
    return real == base or base in real.parents


def read(d, rel, limit=MAX_FILE):
    """The text of a file of the project; "" when it is not there, too large, a link to the outside, or not a file: a link to /dev/zero never ends."""
    p = d / rel
    try:
        if not p.is_file() or p.stat().st_size > MAX_FILE or not inside(d, p):
            return ""
        with p.open(encoding="utf-8", errors="replace") as f:
            return f.read(limit)
    except (OSError, RuntimeError, ValueError):  # RuntimeError: a link that leads to itself, before Python 3.13
        return ""


def _json(d, name):
    try:
        v = json.loads(read(d, name) or "{}")
    except (ValueError, RecursionError):
        return {}
    return v if isinstance(v, dict) else {}


def _table(d, key):
    v = d.get(key)
    return v if isinstance(v, dict) else {}


# ---------------------------------------------------------------- package.json


def package(d):
    """(all of package.json, its dependencies, its scripts)."""
    pkg = _json(d, "package.json")
    return pkg, _table(pkg, "devDependencies") | _table(pkg, "dependencies"), {k: v for k, v in _table(pkg, "scripts").items() if isinstance(v, str)}


def lock(d):
    """The package manager that the lockfile belongs to, or None."""
    return "pnpm" if (d / "pnpm-lock.yaml").exists() else "npm" if (d / "package-lock.json").exists() else None


# ---------------------------------------------------------------- what a Python project needs

STRING = r'"(?:\\.|[^"\\\n])*"|\'[^\'\n]*\''


def _section(text, name):
    """One table of a TOML file. tomllib came with Python 3.11, and this has to run on 3.9."""
    m = re.search(rf"^\[{re.escape(name)}\][ \t]*(?:#.*)?$(.*?)(?=^\[|\Z)", text, re.M | re.S)
    return m.group(1) if m else ""


def _strings(body, key):
    m = re.search(rf"^{key}\s*=\s*\[((?:#[^\n]*|{STRING}|[^\]\"'#])*)\]", body, re.M)
    out = []
    for x in re.findall(rf"#[^\n]*|{STRING}", m.group(1)) if m else []:
        if x[0] == "'":
            out.append(x[1:-1])
        elif x[0] == '"':
            try:
                out.append(json.loads(x))
            except ValueError:
                continue
    return out


def python_version(d):
    """The version of Python that pyproject.toml asks for."""
    m = re.search(r"^requires-python\s*=\s*[\"']([^\"'\n]{1,60})", _section(read(d, "pyproject.toml"), "project"), re.M)
    return m.group(1) if m else ""


def python_wants(d):
    """(what goes behind `pip install`, names of the packages). Nothing to install gives an empty list."""
    rows, args, toml = [], [], read(d, "pyproject.toml")
    if (d / "requirements.txt").is_file():
        text = read(d, "requirements.txt")
        args, rows = ["-r", "requirements.txt"], text.splitlines()
        for x in re.findall(r"^\s*(?:-r|--requirement)[ =]\s*(\S+)", text, re.M)[:20]:
            rows += read(d, x).splitlines()
    listed = _strings(_section(toml, "project"), "dependencies")
    poetry = re.findall(r"^\s*\"?([A-Za-z0-9][\w.-]*)\"?\s*=", _section(toml, "tool.poetry.dependencies"), re.M)
    if not args and "[build-system]" in toml:
        args = ["-e", "."]
    elif not args:  # not made to be a package (`uv init` writes it like this): only what it needs
        args = [x for x in listed if re.match(r"[A-Za-z0-9]", x)]
    names = set()
    for x in [*rows, *listed, *poetry]:
        m = re.match(r"\s*([A-Za-z0-9][\w.-]*)\s*(?:\[([^\]]*)\])?", x)
        if m:
            n = re.sub(r"[-_.]+", "-", m.group(1).lower())
            names |= {n, *(f"{n}[{e.strip().lower()}]" for e in (m.group(2) or "").split(",") if e.strip())}
    return args, names


# ---------------------------------------------------------------- what kind of project


def looks_like_project(d):
    """Does this folder itself look like a project? If not, it is treated as a container (an organisation name, say) and its contents are checked."""
    names = (".git", "composer.json", "package.json", "index.php", "index.html", "artisan", ".macpanel.json", *APP_FILES, *PHP_ROOTS, "dist", "build", "out")
    return any((d / n).exists() for n in names)


def app_kind(d):
    """go, python, nextjs or node when this surely is an app that runs by itself, even with an index.html or a build tool next to it; "" otherwise."""
    _, deps, _ = package(d)
    if (d / "go.mod").is_file() and (any(d.glob("*.go")) or (d / "cmd").is_dir()):  # without Go code it belongs to something else, such as Hugo
        return "go"
    if "next" in deps and not exported(d):
        return "nextjs"
    if (d / "manage.py").is_file() or python_wants(d)[1] & PY_WEB:
        return "python"
    return "node" if any(s in deps for s in SERVERS if s != "next") else ""


def exported(d):
    """A Next.js project that only makes files, in out/: there is nothing to run."""
    return any(re.search(r"""^[^/\n]*\boutput\s*:\s*["']export["']""", read(d, f"next.config.{x}"), re.M) for x in ("js", "mjs", "ts", "cjs"))


def detect(d):
    """dict(kind, mode, root, need). kind: laravel, wordpress, php, static, build (has to be built first), app (its own process), empty, unknown.
    mode "" = cannot be served as is. root is relative to the project folder. need = the PHP constraint from composer.json."""
    comp, (_, deps, scripts) = _json(d, "composer.json"), package(d)
    need = _table(comp, "require").get("php", "")
    need = need if isinstance(need, str) and re.fullmatch(r"[\w.*^~<>=!|, @-]{1,60}", need) else ""
    hit = lambda kind, mode, root: dict(kind=kind, mode=mode, root=root, need=need if mode == "php" else "")
    if (d / "artisan").is_file() and (d / "public").is_dir():
        return hit("laravel", "php", "public")
    if any((d / f).is_file() for f in ("wp-config.php", "wp-config-sample.php", "wp-load.php")):
        return hit("wordpress", "php", ".")
    for w in (*PHP_ROOTS, "."):
        if (d / w / "index.php").is_file():
            return hit("php", "php", w)
    if app_kind(d):
        return hit("app", "", "")
    if "next" in deps:
        return hit("build", "statis", "out")
    for tool, out in BUILDERS:
        if tool in deps:
            return hit("build", "statis", out)
    for w in HTML_ROOTS:
        if (d / w / "index.html").is_file():
            return hit("static", "statis", w)
    if any((d / f).exists() for f in APP_FILES) or "start" in scripts:
        return hit("app", "", "")
    empty = not any(p.name not in (".DS_Store", ".git") for p in d.iterdir())
    return hit("empty" if empty else "unknown", "", "")


def roots(d, first):
    """Folders that could be served: the detected one first, then others that hold a front page, then the project folder itself."""
    seen = [r for r in dict.fromkeys((*PHP_ROOTS, *HTML_ROOTS)) if (d / r / "index.php").is_file() or (d / r / "index.html").is_file()]
    return list(dict.fromkeys([*([first] if first else []), *seen, "."]))


# ---------------------------------------------------------------- PHP version


PART = re.compile(r"(\^|~|>=|<=|>|<|==?)?v?(\d+)(?:\.(\d+|\*|x))?(?:\.(\d+|\*|x))?(?:[@-].*)?", re.I)


def _part_ok(part, have):
    if part in ("*", ""):
        return True
    m = PART.fullmatch(part)
    if not m:
        return True  # a form we do not know: composer itself decides later
    op, major, minor, patch = m.group(1) or "=", int(m.group(2)), m.group(3), m.group(4)
    any_minor = minor in (None, "*", "x", "X")
    want = (major, 0 if any_minor else int(minor))
    if op == "^":
        return have[0] == major and have >= want
    if op == "~":
        return have == want if patch else have[0] == major and have >= want
    if op in (">=", ">"):
        return have >= want
    if op == "<=":
        return have <= want
    if op == "<":
        return have < want or (have == want and bool(patch) and patch not in ("0", "*", "x"))
    return have[0] == major if any_minor else have == want


def allows(need, v):
    """Does PHP series v (e.g. "8.4") satisfy a composer constraint? Compared down to the minor version only."""
    have = tuple(int(x) for x in v.split(".")[:2])
    for alt in re.split(r"\|\|?", need):
        alt = re.sub(r"(\S+)\s+-\s+(\S+)", r">=\1 <=\2", alt.strip())
        alt = re.sub(r"(\^|~|>=|<=|>|<|=)\s+", r"\1", alt)
        if all(_part_ok(p, have) for p in re.split(r"[\s,]+", alt)):
            return True
    return False


def pick_version(need, installed, preferred):
    """The installed version for this project: the preferred one if it fits, otherwise the newest that does. "" when there is none."""
    ok = [v for v in installed if not need or allows(need, v)]
    return preferred if preferred in ok else (ok[-1] if ok else "")
