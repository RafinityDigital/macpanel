"""Exit codes of lab: a failure must be visible to scripts and to the panel. A handler may only return None or int.

The static guard (AST) here follows EVERY entry of HANDLERS, lambdas included, down to the functions they call (`return f(a)`), and refuses dead branches
`if failed: return X` that are directly followed by the same `return X`. The behavior guard makes sure that `main()` passes that value on to `sys.exit`.
"""

import ast
import glob
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(__file__)
LAB = os.path.join(HERE, "..", "macpanel")
PKG = os.path.join(HERE, "..", "labcli")


def _index(tree):
    """(module-level defs, {name: (module, name)} from `from labcli.x import y`, {alias: module} from `from labcli import x`, int constants)."""
    defs, names, mods, consts = {}, {}, {}, {}
    for n in tree.body:
        if isinstance(n, ast.FunctionDef):
            defs[n.name] = n
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Constant):
            consts[n.targets[0].id] = n.value.value
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.module and n.module.split(".")[0] == "labcli":
            for a in n.names:
                if n.module == "labcli":
                    mods[a.asname or a.name] = a.name
                else:
                    names[a.asname or a.name] = (n.module.split(".", 1)[1], a.name)
    return defs, names, mods, consts


def load(pkg=PKG):
    return {os.path.basename(f)[:-3]: _index(ast.parse(open(f).read())) for f in glob.glob(os.path.join(pkg, "*.py"))}


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _own_returns(fn):
    """The returns of this function itself (not those of functions/lambdas inside it)."""
    out, stack = [], list(fn.body)
    while stack:
        n = stack.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        if isinstance(n, ast.Return):
            out.append(n)
        stack.extend(ast.iter_child_nodes(n))
    return out


def _callee(idx, mod, func):
    """(module, name) of the labcli function behind a call expression, or None when it is not a labcli function that can be traced."""
    defs, names, mods, _ = idx[mod]
    if isinstance(func, ast.Name):
        if func.id in defs:
            return mod, func.id
        return names.get(func.id)
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in mods:
        return mods[func.value.id], func.attr
    return None


def _local_modules(fn):
    """Module aliases from `from labcli import x [as y]` inside a function body (lazy imports)."""
    out = {}
    for n in ast.walk(fn):
        if isinstance(n, ast.ImportFrom) and n.module == "labcli":
            out.update({a.asname or a.name: a.name for a in n.names})
        if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("labcli."):
            out.update({a.asname or a.name: (n.module.split(".", 1)[1], a.name) for a in n.names})
    return out


def bad_returns(idx, mod, name, seen=None):
    """The `return`s that are not None/int in the function mod.name and in all labcli functions whose result it passes on."""
    seen = set() if seen is None else seen
    if (mod, name) in seen:
        return []
    seen.add((mod, name))
    if mod not in idx or name not in idx[mod][0]:
        return [f"{mod}.{name}: fungsi tidak ditemukan"]
    fn = idx[mod][0][name]
    consts, local = idx[mod][3], _local_modules(fn)

    def value(v, line):
        if v is None or (isinstance(v, ast.Constant) and (v.value is None or _is_int(v.value))):
            return []
        if isinstance(v, ast.IfExp):
            return value(v.body, line) + value(v.orelse, line)
        if isinstance(v, ast.Name):
            if v.id in consts:
                return [] if _is_int(consts[v.id]) or consts[v.id] is None else [f"{mod}.{name}:{line}: return {v.id} (= {consts[v.id]!r})"]
            if v.id in idx[mod][1]:  # a constant imported from another labcli module
                m2, n2 = idx[mod][1][v.id]
                c = idx.get(m2, ({}, {}, {}, {}))[3].get(n2, "?")
                return [] if _is_int(c) else [f"{mod}.{name}:{line}: return {v.id} (= {c!r})"]
            return []  # local variable (e.g. rc): cannot be traced statically; main() ignores what is not an int
        if isinstance(v, ast.Call):
            f = v.func
            if isinstance(f, ast.Subscript) and isinstance(f.value, ast.Dict):  # dispatch {"x": fn, ...}[kunci](a)
                out = []
                for item in f.value.values:
                    out += call(item, line)
                return out
            return call(f, line)
        return [f"{mod}.{name}:{line}: return {ast.unparse(v)[:60]}"]

    def call(func, line):
        t = _callee(idx, mod, func)
        if t is None and isinstance(func, ast.Name) and isinstance(local.get(func.id), tuple):
            t = local[func.id]
        if t is None and isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and isinstance(local.get(func.value.id), str):
            t = local[func.value.id], func.attr
        if t is None:
            return [f"{mod}.{name}:{line}: return {ast.unparse(func)[:60]}(...) tidak terlacak ke fungsi labcli"]
        return bad_returns(idx, t[0], t[1], seen)

    out = []
    for r in _own_returns(fn):
        out += value(r.value, r.lineno)
    return out


def handler_targets(idx):
    """{HANDLERS key: [(module, function), ...]} for EVERY entry; a lambda is resolved to the functions it calls."""
    tree = ast.parse(open(os.path.join(PKG, "cli.py")).read())
    table = next(n.value for n in ast.walk(tree) if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "HANDLERS")
    defs, names, _, _ = idx["cli"]
    out = {}
    for k, v in zip(table.keys, table.values):
        if isinstance(v, ast.Name):
            ids = [v.id]
        else:
            args = {a.arg for a in v.args.args}
            ids = [n.id for n in ast.walk(v.body) if isinstance(n, ast.Name) and n.id not in args]
            if not ids:  # `lambda a: a.f(a)`: the function is set through set_defaults(f=cmd_*) in reg_<key>
                ids = sorted({n.id for n in ast.walk(defs[f"reg_{k.value}"]) if isinstance(n, ast.Name) and n.id in names and n.id.startswith("cmd_")})
        out[k.value] = [("cli", i) if i in defs else names[i] for i in ids if i in defs or i in names]
    return out


def test_every_handler_is_traced():
    """No HANDLERS entry escapes the analysis (all lambdas used to be skipped silently)."""
    from labcli.cli import HANDLERS

    targets = handler_targets(load())
    assert set(targets) == set(HANDLERS)
    kosong = [k for k, v in targets.items() if not v]
    assert kosong == [], f"handler tanpa fungsi yang bisa ditelusuri: {kosong}"
    assert len(targets["db"]) > 10 and ("worker", "run") in targets["worker"] and ("update", "apply") in targets["update"]


def test_handlers_return_none_or_int_only():
    idx = load()
    bad = []
    for key, fns in handler_targets(idx).items():
        for mod, fn in fns:
            bad += [f"{key}: {b}" for b in bad_returns(idx, mod, fn)]
    assert bad == []


def _dead_branches(tree):
    """`if condition: return X` without else, directly followed by the same `return X`: the condition changes nothing."""

    def norm(v):
        return "None" if v is None or (isinstance(v, ast.Constant) and v.value is None) else ast.dump(v)

    out = []
    for n in ast.walk(tree):
        blocks = [getattr(n, f, None) for f in ("body", "orelse", "finalbody")] + [h.body for h in getattr(n, "handlers", None) or []]
        for b in blocks:
            if not isinstance(b, list):
                continue
            for x, y in zip(b, b[1:]):
                if isinstance(x, ast.If) and not x.orelse and len(x.body) == 1 and isinstance(x.body[0], ast.Return) and isinstance(y, ast.Return):
                    if norm(x.body[0].value) == norm(y.value):
                        out.append(x.lineno)
    return out


def test_no_dead_return_branches():
    """Where this finding came from: `macpanel clean run --apply` checked for failed items and then still did `return None` (code 0)."""
    bad = []
    for f in sorted(glob.glob(os.path.join(PKG, "**", "*.py"), recursive=True)):
        bad += [f"{os.path.relpath(f, PKG)}:{ln}" for ln in _dead_branches(ast.parse(open(f).read()))]
    assert bad == []


def test_guards_can_fail():
    """The guard above must really catch the shape it guards against (and not pass because it sees nothing)."""
    old = "def f(a, res):\n    print(res)\n    if a.apply and any(i.get('error') for i in res['items']):\n        return None\n    return None\n"
    assert _dead_branches(ast.parse(old)) == [3]
    assert _dead_branches(ast.parse(old.replace("        return None", "        return 1"))) == []
    idx = {
        "m": _index(
            ast.parse(
                "from labcli.n import g, K\nfrom labcli import n\nOK = 3\nBAD = 'x'\ndef h(a):\n    if a.x:\n        return g(a)\n    if a.y:\n        return n.s(a)\n    return OK if a.z else K\n"
            )
        ),
        "n": _index(ast.parse("K = 4\ndef g(a):\n    return {'rows': []}\ndef s(a):\n    def inner():\n        return 'bukan milik s'\n    return True\n")),
    }
    bad = sorted(bad_returns(idx, "m", "h"))
    assert len(bad) == 2 and "n.g:3" in bad[0] and "n.s:7" in bad[1], bad
    idx["m"] = _index(ast.parse("BAD = 'x'\ndef h(a):\n    return BAD\n"))
    assert "return BAD" in bad_returns(idx, "m", "h")[0]
    idx["m"] = _index(ast.parse("def h(a):\n    return asing(a)\n"))
    assert "tidak terlacak" in bad_returns(idx, "m", "h")[0]


def test_main_forwards_handler_result_to_exit(monkeypatch):
    from labcli import cli

    def run_with(rc):
        monkeypatch.setattr(cli, "HANDLERS", dict(cli.HANDLERS, nginx=lambda a: rc))
        monkeypatch.setattr(sys, "argv", ["lab", "nginx", "test"])
        try:
            cli.main()
        except SystemExit as e:
            return e.code
        return 0

    assert run_with(None) == 0 and run_with(0) == 0
    assert run_with(1) == 1 and run_with(3) == 3 and run_with(4) == 4
    assert run_with(True) == 0, "bool is not an exit code: a handler must return int"


def run(*a, home=None):
    env = {**os.environ, "HOME": str(home), "MACPANEL_HOME": f"{home}/MacPanel"} if home else None
    return subprocess.run([sys.executable, LAB, *a], capture_output=True, text=True, timeout=60, env=env)


def test_failures_exit_nonzero():
    r = run("firewall", "block", "22", "--dry-run")  # port 22 is protected
    assert r.returncode == 1 and "dilindungi" in r.stderr


def test_success_exits_zero():
    assert run("firewall", "status").returncode == 0


@pytest.mark.macos  # the uninstall plan reads the Keychain through /usr/bin/security
def test_uninstall_plan_exits_zero(tmp_path):
    (tmp_path / "MacPanel/server").mkdir(parents=True)
    r = run("uninstall", "--level", "1", home=tmp_path)
    assert r.returncode == 0, r.stderr
