"""Classification and detection of updates for `macpanel update check --json`.

One flat list with a `kind`, so that the panel can split it into tabs:
  runtime : PHP, Python/Node/Go from Homebrew, and the mise tools (node, go, python, pnpm)
  service : services that Homebrew runs (nginx, PostgreSQL, MySQL, Redis, Apache, cloudflared, dnsmasq, ...)
  app     : npm apps in server/apps/* (e.g. 9Router) and apps from the Docker catalog
  tool    : CLI tools you installed yourself (gh, composer, ...)
  lib     : dependency libraries that Homebrew installed automatically (not installed directly)
  panel   : MacPanel itself (new commits on the cloned branch)

The functions here do not touch the disk or the network, except those whose name starts with `fetch_` or `read_`.
"""

import json
import re
import subprocess
import urllib.request
from pathlib import Path

RUNTIME_BREW = re.compile(r"^(php(@\d+\.\d+)?|python@[\d.]+|node(@\d+)?|go|openjdk(@\d+)?)\Z")
SERVICE_BREW = re.compile(r"^(nginx|httpd|redis|dnsmasq|cloudflared|mailpit|netdata|tailscale|postgresql(@\d+)?|mysql(@[\d.]+)?|mariadb(@[\d.]+)?)\Z")
KINDS = ("runtime", "service", "app", "tool", "lib", "panel", "newver")
NPM_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,59}\Z")
# Output of git describe: v0.2.0, v0.2.0-3-g1ef14f4, or only a hash. "dev" (built without git) does not match on purpose: it can be a branch name.
RELEASE = re.compile(r"(v\d[\w.]*(-[\w.]+)*|[0-9a-f]{7,40})\Z", re.ASCII)


def json_from(text):
    """JSON from output that may start with other lines (Homebrew sometimes prints '==> Downloading ...' to stdout)."""
    i = (text or "").find("{")
    if i < 0:
        return {}
    try:
        return json.loads(text[i:])
    except ValueError:
        return {}


def is_major(cur, new):
    """A change of major version. For 0.x, a minor change counts as risky too (semver 0.x promises no compatibility)."""
    a, b = str(cur).split("."), str(new).split(".")
    if a[0] != b[0]:
        return True
    return a[0] == "0" and len(a) > 1 and len(b) > 1 and a[1] != b[1]


def series(v):
    """Release series (major.minor). A runtime such as PHP/Python/Node changing series = a new version that can break projects, not a patch."""
    return tuple(str(v).split(".")[:2])


# Depth of a "series" per mise tool: node/pnpm change series at the major number (22, 24, 26); python/go at major.minor (3.13, 1.27).
SERIES_DEPTH = {"node": 1, "pnpm": 1, "python": 2, "go": 2}
MISE_SERIES = re.compile(r"^\d+(\.\d+){0,2}\Z")


def series_of(tool, version, depth=None):
    d = depth or SERIES_DEPTH.get(tool, 1)
    return ".".join(str(version).split(".")[:d])


def short(name):
    """Short name of a formula. `brew leaves`, `brew outdated`, `brew list --pinned`, and dependencies write a formula from a third-party tap as
    `owner/tap/name`, while `brew info` and `brew list --versions` use the short name. One Cellar rack = one short name."""
    return str(name).rsplit("/", 1)[-1]


def short_names(text):
    """Set of short names from brew output with one name per line."""
    return {short(n) for n in (text or "").split()}


def classify_brew(name, services, leaves):
    if RUNTIME_BREW.match(name):
        return "runtime"
    if SERVICE_BREW.match(name) or name in services:
        return "service"
    return "tool" if name in leaves else "lib"


DB_BREW = re.compile(r"^(postgresql(@\d+)?|mysql(@[\d.]+)?|mariadb(@[\d.]+)?|redis|valkey)\Z")
HOMEPAGE = re.compile(r"^https?://[A-Za-z0-9.-]{1,100}(/[A-Za-z0-9._~%/+:@!$&'()*,;=?#-]{0,200})?\Z")


def action_page(kind, name):
    """The panel page where major versions of a runtime/database/service are handled (UI route id). Tools and libraries: none."""
    if kind == "runtime":
        return "runtime"
    if kind == "service":
        return "database" if DB_BREW.match(name) else "aplikasi"
    return ""


def safe_homepage(url):
    return url if isinstance(url, str) and HOMEPAGE.match(url) else ""


def active_version(f, active=None):
    """The ACTIVE version from one `brew outdated` row. `installed_versions` holds all kegs in ascending order (tailscale: 1.104.7 old and 1.106.6 active),
    so the first element is not the one in use. active = {formula: the version that the opt/<formula> symlink points to}."""
    vs = f.get("installed_versions") or [""]
    cur = (active or {}).get(short(f.get("name")))
    return cur if cur in vs else vs[-1]


def brew_items(outdated, pins, services, leaves, graph=None, active=None):
    """graph = the result of brew_graph() (optional): adds used_by and homepage. active = the active version per formula (opt symlink)."""
    g = graph or {}
    used, home = g.get("used_by", {}), g.get("homepage", {})
    out = []
    for f in outdated.get("formulae", []):
        n = short(f["name"])
        cur, new = active_version(f, active), f["current_version"]
        kind = classify_brew(n, services, leaves)
        if n == "php" and series(cur) != series(new):
            ns = ".".join(str(new).split(".")[:2])
            out.append(
                dict(kind="newver", source="homebrew", name=f"PHP {ns}", **{"from": cur, "to": new}, pinned=False, major=False, upgradable=True, target=f"newver:php:{ns}", note="newseries", formula=n)
            )
            continue
        major = is_major(cur, new) or (kind == "runtime" and series(cur) != series(new))
        pinned = n in pins
        note = "major" if major else ("pinned" if pinned else ("bulk" if kind == "lib" else ("restart" if kind == "service" else "")))
        # A CLI tool without data may go up a major version after confirmation (allow_major); major runtimes/services are handled on their own page.
        can = kind != "lib" and (not major or kind == "tool")
        row = dict(kind=kind, source="homebrew", name=n, **{"from": cur, "to": new}, pinned=pinned, major=major, upgradable=can, target=n, note=note)
        row["used_by"] = sorted(used.get(n, ()))[:20]
        hp = safe_homepage(home.get(n))
        if hp:
            row["homepage"] = hp
        if major and action_page(kind, n):
            row["action_page"] = action_page(kind, n)
        if major and kind == "lib":
            row["skip"] = "major"
        elif pinned and kind == "lib":
            row["skip"] = "pinned"
        out.append(row)
    return out


# ---- Homebrew dependency graph (from `brew info --json=v2 --installed`; without `brew uses` per formula, which is slow)


def brew_graph(info):
    """{used_by: {f: set(direct dependents)}, used_by_all: {f: set(recursive dependents)}, deps_all: {f: set(recursive dependencies)}, homepage, on_request,
    version, pinned}. Direct dependent = an installed formula that declares f in `dependencies`; recursive = also through installed runtime_dependencies
    (already closed) and a reverse walk."""
    formulae = (info or {}).get("formulae", []) or []
    names = {f.get("name") for f in formulae if f.get("name")}
    used, deps_all, home, onreq, ver, pinned = {}, {}, {}, {}, {}, set()
    compat, built, tap, has_svc = {}, {}, {}, set()
    for f in formulae:
        n = f.get("name")
        if not n:
            continue
        kegs = f.get("installed") or [{}]
        # Several kegs can pile up; the linked one is the one in use. A keg-only formula has no linked_keg: take the last one.
        inst = next((k for k in kegs if k and k.get("version") == f.get("linked_keg")), kegs[-1]) or {}
        direct = {short(d) for d in f.get("dependencies") or []} & names
        rt = {short(d.get("full_name")) for d in inst.get("runtime_dependencies") or [] if isinstance(d, dict)}
        deps_all[n] = (direct | rt) & names
        for d in direct:
            used.setdefault(d, set()).add(n)
        # ABI compatibility versions as recorded by Homebrew: the one of the latest formula, and the one of the library when this dependent was installed.
        compat[n] = f.get("compatibility_version")
        built[n] = {short(d.get("full_name")): d.get("compatibility_version") for d in inst.get("runtime_dependencies") or [] if isinstance(d, dict)}
        tap[n] = f.get("tap") or ""
        if f.get("service"):
            has_svc.add(n)
        home[n] = f.get("homepage") or ""
        onreq[n] = bool(inst.get("installed_on_request"))
        ver[n] = inst.get("version") or ""
        if f.get("pinned"):
            pinned.add(n)
    # Close the dependencies recursively (runtime_dependencies is already closed, but `dependencies` is not).
    changed = True
    while changed:
        changed = False
        for n, ds in deps_all.items():
            more = set().union(*(deps_all.get(d, set()) for d in ds)) - ds - {n} if ds else set()
            if more:
                ds |= more
                changed = True
    used_all = {}
    for n, ds in deps_all.items():
        for d in ds:
            used_all.setdefault(d, set()).add(n)
    return dict(used_by=used, used_by_all=used_all, deps_all=deps_all, homepage=home, on_request=onreq, version=ver, pinned=pinned, compat=compat, built=built, tap=tap, has_service=has_svc)


def parse_linkage(text):
    """Names of the formulas whose libraries are linked directly, from the 'Homebrew libraries:' section of the `brew linkage <f>` output."""
    out, on = set(), False
    for ln in (text or "").splitlines():
        if not ln.startswith(" "):
            on = ln.strip().rstrip(":") == "Homebrew libraries"
            continue
        m = re.search(r"\(([a-z0-9][a-z0-9@._+-]{0,59})\)\s*$", ln) if on else None
        if m:
            out.add(m.group(1))
    return out


def abi_declared(lib, user, graph):
    """True when Homebrew RECORDED that the new version of `lib` still has the compatibility version from when `user` was installed. A record that is missing
    on either side = unknown = False. This is a necessary condition, not proof: for a pinned formula, `apply` still checks the contents of the new bottle
    (see update.abi_proof) before it changes anything."""
    new = graph.get("compat", {}).get(lib)
    old = graph.get("built", {}).get(user, {}).get(lib)
    return type(new) is int and type(old) is int and new == old


def linked_files(text, lib):
    """Names of the dylib files of `lib` that are linked directly, from the output of `brew linkage <f>`."""
    out, on = set(), False
    for ln in (text or "").splitlines():
        if not ln.startswith(" "):
            on = ln.strip().rstrip(":") == "Homebrew libraries"
            continue
        m = re.search(r"/([A-Za-z0-9._+-]+\.dylib) \(([a-z0-9][a-z0-9@._+-]{0,59})\)\s*$", ln) if on else None
        if m and m.group(2) == lib:
            out.add(m.group(1))
    return out


def held_libs(rows):
    """{library: [pins that hold it back]} for libraries that must not be upgraded, including those still waiting for proof of compatibility."""
    return {r["name"]: r.get("blocked_by") or r["check_abi"] for r in rows if r.get("kind") == "lib" and not r.get("blocked_libs") and (r.get("blocked_by") or r.get("check_abi"))}


def pin_guard(lib, pins, used_by_all, outdated, links):
    """Pinned dependents that can break when `lib` is upgraded (brew does not rebuild a pinned formula).

    At risk = a pinned formula that uses lib (recursively) AND links its library directly (links[pin] = the set from parse_linkage; None = unknown ->
    counts as at risk). Returns (at risk, upgraded along, blocking): a pinned dependent with a non-major update in brew outdated is upgraded along (unpin
    -> upgrade -> pin); one without makes lib skipped."""
    risk = sorted(p for p in used_by_all.get(lib, ()) if p in pins and p != lib and (links.get(p) is None or lib in links[p]))
    co, block = [], []
    for p in risk:
        row = outdated.get(p)
        (co if row and not is_major(row["from"], row["to"]) and series(row["from"])[0] == series(row["to"])[0] else block).append(p)
    return risk, co, block


def guard_libs(rows, pins, graph, links):
    """Mark library rows (from brew_items) with pinned_dependents, with_pinned, blocked_by, and skip='blocked'. A library skipped because of a major version
    keeps skip='major' but is assessed too (blocked_by/with_pinned), because it may be updated one at a time with --allow-major unless a pin blocks it."""
    outdated = {r["name"]: r for r in rows if r.get("source") == "homebrew"}
    for r in rows:
        if r.get("kind") != "lib" or r.get("skip") not in (None, "major"):
            continue
        risk, co, block = pin_guard(r["name"], pins, graph.get("used_by_all", {}), outdated, links)
        r["pinned_dependents"] = risk
        # Patch/minor with the same compatibility version: may be planned, as long as apply proves it from the bottle (check_abi).
        if block and not r.get("major") and all(abi_declared(r["name"], p, graph) and links.get(p) for p in block):
            r["check_abi"] = block
            block = []
        if block:
            r["blocked_by"] = block
            if not r.get("skip"):
                r["skip"] = "blocked"
        elif co:
            r["with_pinned"] = co
    return rows


# ---- full plan: everything that will be touched, not only what was asked for


def formula_of(row):
    """Homebrew formula name of a row (a new PHP series uses the display name 'PHP 8.7')."""
    return row.get("formula") or row["name"]


def full_plan(names, rows, graph):
    """Every formula that changes when `names` is upgraded, computed until nothing more is added.

    Why `brew upgrade --dry-run` is not enough: the dry run names the dependents (php, php@8.2, ...) but does NOT name the outdated dependencies of those
    dependents. On 2026-12-23 `lib:all` skipped krb5, brew upgraded php as a dependent, and php pulled krb5 up. That is why apply runs brew with
    HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK=1 (brew only touches what was asked for and its dependencies), and dependents that really have to come along are
    put into the plan here, in the open.

    along   : outdated dependents that are requested along, because Homebrew does not state that the library is still compatible with them
    deps    : outdated dependencies that brew pulls up
    pinned  : pins released for a while; check_abi: {library: [pins]} that must be proven first
    blocked : [{name, blocked_by}] libraries that must not be upgraded; stuck: [{name, needs}] dependents that have to come along but cannot"""
    by = {formula_of(r): r for r in rows if r.get("source") == "homebrew"}
    deps_all, used_all = graph.get("deps_all", {}), graph.get("used_by_all", {})
    seen, along, pinned, stuck, todo = [], set(), set(), {}, list(names)
    while todo:
        n = todo.pop(0)
        if n in seen:
            continue
        seen.append(n)
        todo += sorted(d for d in deps_all.get(n, ()) if d in by and d not in seen)
        row = by.get(n)
        if not row:
            continue
        co = row.get("with_pinned", [])
        pinned.update(co)
        todo += [p for p in co if p not in seen]
        if row.get("kind") != "lib":
            continue
        for d in sorted(used_all.get(n, ())):
            r = by.get(d)
            if not r or d in seen or d in along or r.get("pinned") or abi_declared(n, d, graph):
                continue  # not outdated (Homebrew sees no need to rebuild it), pinned (the pin guard), or compatible
            if r.get("kind") == "newver" or r.get("major") or r.get("skip") in ("major", "pinned", "needs"):
                stuck[n] = d
                continue
            along.add(d)
            todo.append(d)
    touched = [n for n in seen if n in by]
    blocked = [dict(name=n, blocked_by=by[n]["blocked_by"]) for n in touched if by[n].get("blocked_by") and not by[n].get("blocked_libs")]
    asked = set(names)
    return dict(
        touched=touched,
        along=sorted(along - asked),
        deps=sorted(set(touched) - asked - along - pinned),
        pinned=sorted(pinned),
        blocked=blocked,
        stuck=[dict(name=k, needs=v) for k, v in sorted(stuck.items())],
        check_abi={n: by[n]["check_abi"] for n in touched if by[n].get("check_abi")},
    )


def mark_blocked_rows(rows, graph):
    """A row whose upgrade is sure to be refused must say so before its button is pressed. php pulls in krb5, which a pin holds back: upgradable=False,
    note='blocked', blocked_libs + blocked_by. needs = packages that must be updated first. Such a library is left out of lib:all."""
    todo = [r for r in rows if r.get("source") == "homebrew" and r.get("kind") != "panel" and not r.get("skip")]
    plans = [(r, full_plan([formula_of(r)], rows, graph)) for r in todo]  # compute all of them first: the result of one row does not affect the others
    for r, p in plans:
        held = [b for b in p["blocked"] if b["name"] != formula_of(r) and set(b["blocked_by"]) - {r["name"]}]
        libs = [b["name"] for b in held]
        users = sorted({u for b in held for u in b["blocked_by"]})
        needs = sorted({s["needs"] for s in p["stuck"]} - {formula_of(r)})
        if libs:
            r.update(blocked_libs=libs, blocked_by=users, note="blocked", upgradable=False)
        elif needs:
            r.update(needs=needs, note="needs", upgradable=False)
        else:
            continue
        if r["kind"] == "lib":
            r["skip"] = "blocked" if libs else "needs"
    return rows


def lib_plan(rows):
    """The 'update all libraries' plan: (what is updated, pins that are updated along, what is skipped and why)."""
    libs = [r for r in rows if r.get("kind") == "lib"]
    ok = [r["name"] for r in libs if not r.get("skip")]
    co = sorted({p for r in libs if not r.get("skip") for p in r.get("with_pinned", [])})
    skipped = [
        dict(name=r["name"], reason=r["skip"], blocked_by=r.get("blocked_by", []), used_by=r.get("used_by", []), **{k: r[k] for k in ("blocked_libs", "needs") if r.get(k)})
        for r in libs
        if r.get("skip")
    ]
    return ok, co, skipped


DRY_HEAD = re.compile(r"^==> Would upgrade (\d+) (requested outdated packages?|outdated packages?|dependents?|dependency|dependencies)\b")
DRY_INSTALL = re.compile(r"^==> Would install (\d+) (dependency|dependencies)\b")
DRY_CURRENT = re.compile(r"^Warning: ([a-z0-9][a-z0-9@._+/-]{0,80}) \S+ already installed")
DRY_ROW = re.compile(r"^([a-z0-9][a-z0-9@._+/-]{0,80})\s+(\S+(?:,\s*\S+)*)\s+->\s+(\S+)")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def parse_dry_run(text):
    """Output of `brew upgrade --dry-run <f...>` -> {requested, dependents: [{name, from, to}], pinned_skipped: [names]}.

    Recognized sections: '==> Would upgrade N requested outdated package(s)', '==> Would upgrade N dependent(s)' (dependents that are updated ALONG without
    being asked for) and 'Warning: Not upgrading N pinned dependent(s):' (next line: 'a 1.0, b 2.0')."""
    out = dict(requested=[], dependents=[], pinned_skipped=[], installs=[], current=[])
    sect = None
    for raw in (text or "").splitlines():
        ln = ANSI.sub("", raw).rstrip()
        m = DRY_HEAD.match(ln)
        if m:
            # 'dependent(s)' = packages that use it and are rebuilt along; 'dependency/dependencies' = libraries pulled up by the requested package (mycli -> a
            # major version of cryptography). Both change without being asked for, so they appear in the same section.
            sect = "dependents" if m.group(2).startswith("dependen") else "requested"
            continue
        if DRY_INSTALL.match(ln):
            sect = "installs"
            continue
        m = DRY_CURRENT.match(ln)
        if m:
            out["current"].append(m.group(1).split("/")[-1])
            continue
        if re.match(r"^(Warning: )?Not upgrading \d+ pinned dependents?", ln):
            sect = "pinned"
            continue
        if ln.startswith("==>") or ln.startswith("Warning:") or ln.startswith("Error:") or not ln.strip():
            sect = None if not ln.strip() or ln.startswith("==>") else sect
            continue
        if sect in ("requested", "dependents"):
            r = DRY_ROW.match(ln.strip())
            if r:
                name = r.group(1).split("/")[-1]
                if all(x["name"] != name for x in out[sect]):
                    out[sect].append({"name": name, "from": r.group(2).split(",")[-1].strip(), "to": r.group(3)})
        elif sect == "installs":
            name = ln.split()[0].split("/")[-1]
            if re.fullmatch(r"[a-z0-9][a-z0-9@._+-]{0,59}", name) and name not in out["installs"]:
                out["installs"].append(name)
        elif sect == "pinned":
            for part in ln.split(","):
                n = part.strip().split(" ")[0]
                if re.fullmatch(r"[a-z0-9][a-z0-9@._+-]{0,59}", n) and n not in out["pinned_skipped"]:
                    out["pinned_skipped"].append(n)
    return out


def broken_from_linkage_test(text):
    """Names of the broken formulas from `brew linkage --test a b c`. The format: '==> Checking a linkage', then, when it is broken, a section
    'Missing libraries:' / 'Broken dependencies:' (heading in column 0, contents indented). Other sections (e.g. 'Undeclared dependencies with linkage')
    are only notes on the tidiness of the formula, not a program that fails to run."""
    bad, cur = set(), None
    for raw in (text or "").splitlines():
        ln = ANSI.sub("", raw).rstrip()
        m = re.match(r"^==> Checking ([a-z0-9][a-z0-9@._+-]{0,59}) linkage", ln)
        if m:
            cur = m.group(1)
            continue
        if cur and re.match(r"^(Broken dependencies|Missing libraries):", ln):
            bad.add(cur)
    return bad


INV_KINDS = ("app", "runtime", "tool", "lib")


def parse_lsof_listen(text):
    """TCP listen addresses from `lsof -nP -a -p PID -iTCP -sTCP:LISTEN -Fn` (lines 'n127.0.0.1:8025', 'n*:1025', 'n[::1]:8025')."""
    out = set()
    for ln in (text or "").splitlines():
        if ln.startswith("n") and ":" in ln and "->" not in ln:
            out.add(ln[1:].strip())
    return out


def is_loopback(addr):
    host = addr.rsplit(":", 1)[0].strip("[]")
    return host.startswith("127.") or host in ("::1", "localhost")


def bind_widened(before, after):
    """New listen addresses that are NOT loopback although the service used to listen only on loopback, per port (e.g. mailpit 127.0.0.1:8025 -> *:8025 after
    a custom plist was overwritten). Ports that were already open before do not count."""
    if not before:
        return []
    open_before = {a.rsplit(":", 1)[-1] for a in before if not is_loopback(a)}
    all_local = all(is_loopback(a) for a in before)
    return sorted(a for a in after if not is_loopback(a) and a not in before and (all_local or a.rsplit(":", 1)[-1] not in open_before))


def inventory_items(info, services, leaves, pins=(), active=None):
    """Every installed Homebrew package (formulas + casks) for the System > Packages tab. Kinds: app (service or cask), runtime, tool, lib."""
    g = brew_graph(info)
    pins = set(pins) | g["pinned"]
    out = []
    for f in (info or {}).get("formulae", []) or []:
        n = f.get("name")
        if not n:
            continue
        k = classify_brew(n, services, leaves)
        st = (f.get("versions") or {}).get("stable") or ""
        rev = f.get("revision") or 0
        latest = f"{st}_{rev}" if st and rev else st
        row = dict(
            name=n,
            version=(active or {}).get(n) or g["version"].get(n, ""),
            kind="app" if k == "service" else k,
            service=k == "service",
            cask=False,
            pinned=n in pins,
            on_request=g["on_request"].get(n, False),
            used_by=sorted(g["used_by"].get(n, ()))[:20],
            used_by_count=len(g["used_by"].get(n, ())),
            outdated=bool(f.get("outdated")),
            latest=latest if f.get("outdated") else "",
            desc=(f.get("desc") or "")[:160],
        )
        hp = safe_homepage(f.get("homepage"))
        if hp:
            row["homepage"] = hp
        out.append(row)
    for c in (info or {}).get("casks", []) or []:
        n = c.get("token")
        if not n:
            continue
        row = dict(
            name=n,
            version=str(c.get("installed") or ""),
            kind="app",
            service=False,
            cask=True,
            pinned=False,
            on_request=True,
            used_by=[],
            used_by_count=0,
            outdated=bool(c.get("outdated")),
            latest=str(c.get("version") or "") if c.get("outdated") else "",
            desc=(c.get("desc") or "")[:160],
        )
        hp = safe_homepage(c.get("homepage"))
        if hp:
            row["homepage"] = hp
        out.append(row)
    out.sort(key=lambda r: (INV_KINDS.index(r["kind"]), r["name"]))
    return out


def mise_newver_item(tool, cur, latest):
    ns = series_of(tool, latest)
    return dict(kind="newver", source="mise", name=f"{tool} {ns}", **{"from": cur, "to": latest}, pinned=False, major=False, upgradable=True, target=f"newver:mise:{tool}@{ns}", note="newseries")


def mise_items(outdated, tools, installed=None, bump=None):
    """An update within the same series -> kind runtime. A new series (node 28, python 3.15, ...) -> kind newver: installed SIDE BY SIDE, never as a
    replacement. installed = {tool: {series}} so that a series that is already installed is not offered again."""
    installed = installed or {}
    out, seen = [], set()

    def have(tool, ns):
        return ns in installed.get(tool, set())

    for k, v in (outdated or {}).items():
        if k not in tools:
            continue
        cur, new = str(v.get("current")), str(v.get("latest"))
        if series_of(k, cur) != series_of(k, new):
            ns = series_of(k, new)
            if not have(k, ns) and (k, ns) not in seen:
                seen.add((k, ns))
                out.append(mise_newver_item(k, cur, new))
            continue
        out.append(dict(kind="runtime", source="mise", name=k, **{"from": cur, "to": new}, pinned=False, major=False, upgradable=True, target=f"mise:{k}", note=""))
    for k, v in (bump or {}).items():
        if k not in tools:
            continue
        cur, new = str(v.get("current")), str(v.get("latest"))
        ns = series_of(k, new)
        if series_of(k, cur) != ns and not have(k, ns) and (k, ns) not in seen:
            seen.add((k, ns))
            out.append(mise_newver_item(k, cur, new))
    return out


def npm_items(app, outdated, upgradable_apps):
    """app = folder name in server/apps; outdated = output of `npm outdated --json` in that folder."""
    out = []
    for name, v in (outdated or {}).items():
        cur, new = v.get("current"), v.get("latest")
        if not cur or not new or cur == new:
            continue
        major = is_major(cur, new)
        # A known app may be upgraded even to a new major version: the panel asks for confirmation, backs up the data, and rolls back when it is not healthy.
        can = name in upgradable_apps
        out.append(
            dict(
                kind="app",
                source="npm",
                name=name,
                **{"from": cur, "to": new},
                pinned=False,
                major=major,
                upgradable=can,
                target=f"npm:{name}",
                note="major" if major else ("restart" if can else "manual"),
            )
        )
    return out


def panel_item(head, remote, behind, homepage=""):
    if not behind or head == remote:
        return []
    return [
        dict(kind="panel", source="git", name="macpanel", **{"from": head, "to": remote}, pinned=False, major=False, upgradable=True, target="panel", note="deploy", behind=behind, homepage=homepage)
    ]


def summarize(items):
    c = {k: 0 for k in KINDS}
    for i in items:
        c[i["kind"]] = c.get(i["kind"], 0) + 1
    return c


def read_npm_outdated(npm, folder, timeout=45):
    """`npm outdated --json` exits with code 1 when something is outdated; that is normal. None when it could not be measured."""
    try:
        r = subprocess.run([str(npm), "outdated", "--json"], cwd=str(folder), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode not in (0, 1):
        return None
    return json_from(r.stdout)


def read_npm_apps(apps_dir):
    d = Path(apps_dir)
    if not d.is_dir():
        return []
    return sorted(p for p in d.iterdir() if (p / "package.json").is_file() and not p.is_symlink())


def fetch_version(url, timeout=3):
    """Version of the running panel, from its /healthz. "" when it does not answer or is a release that does not say it yet."""
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # a system proxy cannot reach the loopback address of this Mac
    try:
        with direct.open(url, timeout=timeout) as r:
            return str(json.load(r)["version"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def own_repo(repo):
    """False for an archive unpacked inside another repo, such as dotfiles in the home folder: git would answer for that repo."""
    return (Path(repo) / ".git").exists()


def read_version(repo, ref="", timeout=10):
    """Version of the code in `repo` (or at `ref`), by the same rule as scripts/version.sh: work tags are not releases. "dev" when it is not a git repo."""
    if not own_repo(repo):
        return "dev"
    try:
        r = subprocess.run(["/usr/bin/git", "-C", str(repo), "describe", "--tags", "--match", "v[0-9]*", "--always", ref or "--dirty"], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return "dev"
    return r.stdout.strip() if r.returncode == 0 else "dev"


def release_branch(git):
    """The branch that this clone follows: `stable` for users, `main` for developers. git: runs a git command in the clone."""
    up = git("rev-parse", "--abbrev-ref", "@{upstream}").stdout.strip()
    return up if up.startswith("origin/") else "origin/main"


def fetch_panel(repo, url="", timeout=25):
    """(installed version, latest version, number of commits between them), or None when it is not a git repo or the fetch fails.

    url: /healthz of the running panel. That panel is compared, not the code on disk: after a `git pull` whose install failed, the code is new
    but the panel is still the old one."""
    repo = str(repo)

    def git(*a):
        return subprocess.run(["/usr/bin/git", "-C", repo, *a], capture_output=True, text=True, timeout=timeout)

    if not own_repo(repo):
        return None
    try:
        if git("fetch", "-q", "origin").returncode != 0:
            return None
        up = release_branch(git)
        running = fetch_version(url) if url else ""
        name = running.removesuffix("-dirty")
        known = RELEASE.match(name) and git("rev-parse", "-q", "--verify", name + "^{commit}").returncode == 0
        behind = int(git("rev-list", "--count", f"{name if known else 'HEAD'}..{up}").stdout.strip() or 0)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    return running if known else read_version(repo, "HEAD"), read_version(repo, up), behind
