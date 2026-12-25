"""Recognise a project folder: which folder to serve, what kind of site it is, and the PHP version composer.json asks for. Read-only."""

import json
import re

PHP_ROOTS = ("public", "web", "public_html", "htdocs")
HTML_ROOTS = (".", "dist", "build", "out", "public", "public_html", "htdocs", "_site")
# Build tools and their output folders. Build output is usually not in git, so the folder may not exist yet.
BUILDERS = (("vite", "dist"), ("astro", "dist"), ("parcel", "dist"), ("@vue/cli-service", "dist"), ("react-scripts", "build"), ("gatsby", "public"))
SERVERS = ("next", "nuxt", "express", "fastify", "@nestjs/core", "koa", "hono", "@remix-run/node", "@sveltejs/adapter-node")
APP_FILES = ("go.mod", "requirements.txt", "pyproject.toml", "manage.py", "Gemfile", "Cargo.toml")


def _json(p):
    try:  # is_file: a link to /dev/zero in someone else's repository has size 0 and never ends
        d = json.loads(p.read_text(errors="replace")) if p.is_file() and p.stat().st_size < 1 << 20 else {}
    except (OSError, ValueError, RecursionError):
        return {}
    return d if isinstance(d, dict) else {}


def _table(d, key):
    v = d.get(key)
    return v if isinstance(v, dict) else {}


def looks_like_project(d):
    """Does this folder itself look like a project? If not, it is treated as a container (an organisation name, say) and its contents are checked."""
    names = (".git", "composer.json", "package.json", "index.php", "index.html", "artisan", ".macpanel.json", *APP_FILES, *PHP_ROOTS, "dist", "build", "out")
    return any((d / n).exists() for n in names)


def detect(d):
    """dict(kind, mode, root, need). kind: laravel, wordpress, php, static, build (has to be built first), app (its own process), empty, unknown.
    mode "" = cannot be served as is. root is relative to the project folder. need = the PHP constraint from composer.json."""
    comp, pkg = _json(d / "composer.json"), _json(d / "package.json")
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
    deps = _table(pkg, "dependencies") | _table(pkg, "devDependencies")
    if any(s in deps for s in SERVERS) or (d / ".macpanel.json").exists():
        return hit("app", "", "")
    for tool, out in BUILDERS:
        if tool in deps:
            return hit("build", "statis", out)
    for w in HTML_ROOTS:
        if (d / w / "index.html").is_file():
            return hit("static", "statis", w)
    if any((d / f).exists() for f in APP_FILES) or "start" in _table(pkg, "scripts"):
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
