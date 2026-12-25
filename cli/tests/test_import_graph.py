"""Boundaries between labcli modules (docs/architecture/README.md, "Aturan CLI" number 1), the counterpart of internal/archtest on the Go side.

Imports inside functions count too: a cycle hidden that way is still a cycle, and its modules can no longer be read or moved on their own.
KNOWN is the debt that already exists. That list may only shrink: break up a group, then delete or reduce its line.
"""

import ast
from pathlib import Path

LIB = Path(__file__).resolve().parents[1] / "labcli"
MODULES = {p.stem for p in LIB.glob("*.py")}
KNOWN = [
    {"appproxy", "dockerproxy", "mihomo", "proxysrc", "securedns", "tailscale", "tun", "uninstall", "warp", "warpfull"},
    {"autoupdate", "backup", "backupcatch", "restorebox", "setup", "update"},
    {"clean", "cleanagents", "cleanapps", "cleaninst", "cleanopt", "cleanpurge"},
    {"dbcut", "dbcutdrv", "dbswitch"},
    {"restore", "restoreplan", "restorerun"},
    {"dockerloc", "services"},
    {"exposure", "firewall"},
    {"nginx", "public"},
]


def imports(name, lazy):
    tree = ast.parse((LIB / f"{name}.py").read_text())
    out = set()
    for node in ast.walk(tree) if lazy else tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == "labcli":
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("labcli."):
            out.add(node.module.split(".")[1])
        elif isinstance(node, ast.Import):
            out |= {a.name.split(".")[1] for a in node.names if a.name.startswith("labcli.")}
    return (out & MODULES) - {name}


def cycles(lazy):
    """Groups of modules that import each other, directly or through other modules."""
    graph = {m: imports(m, lazy) for m in MODULES}

    def reach(m):
        seen, todo = set(), [m]
        while todo:
            new = graph[todo.pop()] - seen
            seen |= new
            todo += new
        return seen

    far = {m: reach(m) for m in MODULES}
    return {frozenset({m} | {n for n in far[m] if m in far[n]}) for m in MODULES if m in far[m]}


def test_core_knows_no_domain():
    assert not imports("core", lazy=True)


def test_no_cycle_at_import_time():
    assert not cycles(lazy=False)


def test_no_new_cycle_hidden_in_a_function():
    new = [sorted(c) for c in cycles(lazy=True) if not any(c <= k for k in KNOWN)]
    assert not new, f"siklus impor baru: {new}. Pindahkan bagian yang dipakai bersama ke modul di bawah keduanya."


def test_solved_cycles_leave_the_list():
    now = cycles(lazy=True)
    assert [sorted(k) for k in KNOWN if frozenset(k) not in now] == [], "this group has changed: reduce it or remove it from KNOWN"
