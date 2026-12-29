"""Documents must not point to things that do not exist: relative links in every .md, and `macpanel ...` commands in the guide (id and en)."""

import argparse
import re
from pathlib import Path

import pytest
from labcli.cli import build_parser

ROOT = Path(__file__).resolve().parents[2]
DOCS = sorted(p for p in [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"), *(ROOT / "ui/scripts").rglob("*.md")])
GUIDE = [p for p in DOCS if p.parent.name in ("guide", "en")]


def rel(p):
    return str(p.relative_to(ROOT))


@pytest.mark.parametrize("doc", DOCS, ids=rel)
def test_relative_links_resolve(doc):
    text = re.sub(r"```.*?```|`[^`\n]*`", "", doc.read_text(), flags=re.S)
    links = [m.split("#")[0] for m in re.findall(r"\]\(([^)\s]+)\)", text) if not re.match(r"[a-z]+:|#", m)]
    assert [x for x in links if not (doc.parent / x).exists()] == []


def subs(p):
    return next((a.choices for a in p._actions if isinstance(a, argparse._SubParsersAction)), None)


def choices(p):
    """Choices of the first positional argument, e.g. on/off/status. None when anything is allowed."""
    return next((a.choices for a in p._actions if not a.option_strings), None)


def walk(p, words):
    """Walk word by word. Returns (parent of the last subcommand, last subcommand, first problem or None)."""
    parent, seen = p, False
    for i, w in enumerate(words):
        if w.startswith("-"):
            for f in w.split("|"):
                if f.startswith("--") and f.split("=")[0] not in p._option_string_actions:
                    return parent, p, f"opsi {f}"
            continue
        kids, names = subs(p), w.split("|")
        if not kids and (seen or not choices(p)):
            continue
        if re.match(r"[<{.]|[A-Z]+$", w):
            return parent, p, None
        if bad := [n for n in names if n not in (kids or choices(p))]:
            return parent, p, f"kata {bad[0]}"
        if not kids:
            seen = True
            continue
        for n in names[1:]:
            if err := walk(kids[n], words[i + 1 :])[2]:
                return parent, p, err
        parent, p = p, kids[names[0]]
    return parent, p, None


def commands(text):
    for block in re.findall(r"^```\w*\n(.*?)^```", text, flags=re.S | re.M):
        yield from (ln for ln in block.splitlines() if ln.startswith("macpanel "))
    yield from (c for c in re.findall(r"`([^`\n]+)`", re.sub(r"^```.*?^```", "", text, flags=re.S | re.M)) if c.startswith("macpanel "))


def problem(line, root):
    first, *rest = re.split(r"\s\|\s", re.split(r"\s#|\s<\s", line)[0].replace("[", " ").replace("]", " "))
    parent, leaf, err = walk(root, first.split()[1:])
    for part in map(str.split, rest):  # "macpanel site list | remove <nama>": after | comes a sibling of the last subcommand, or another choice for its argument
        if not err and part and part[0] not in (choices(leaf) or ()):
            err = walk(parent, part)[2]
    return err


@pytest.mark.parametrize("doc", GUIDE, ids=rel)
def test_commands_exist(doc):
    root = build_parser()
    assert [f"{c}  <- {e}" for c in commands(doc.read_text()) if (e := problem(c, root))] == []


def test_checker_catches_mistakes():
    root = build_parser()
    for ok in ("macpanel site list | remove <nama>", "macpanel worker|job enable <nama>", "macpanel db dump toko [--engine mysql]", "macpanel db", "macpanel warp strict on | off"):
        assert problem(ok, root) is None, ok
    for bad in ("macpanel site hapus x", "macpanel site list | buang x", "macpanel db dump toko --mesin x", "macpanel egress vps", "macpanel warp strict nyala"):
        assert problem(bad, root), bad


MESSAGES = sorted((ROOT / "ui/src/i18n/locales/parts").glob("*.??.ts"))


@pytest.mark.parametrize("part", MESSAGES, ids=rel)
def test_commands_in_messages_exist(part):
    """Error messages and job summaries tell the user to run `macpanel ...`; a command that does not exist makes the next step a dead end."""
    root = build_parser()
    found = re.findall(r"(?:[(`]|: )(macpanel [a-z][^)`.,;\"]*)", part.read_text())
    assert [f"{c}  <- {e}" for c in found if (e := walk(root, c.split()[1:])[2])] == []


def test_messages_are_really_scanned():
    assert sum(len(re.findall(r"(?:[(`]|: )macpanel [a-z]", p.read_text())) for p in MESSAGES) > 40


def panel_trouble(text):
    """Guide lines that display wrongly on the Documentation page: the panel's markdown reader (ui/src/pages/Docs.tsx) does not know code inside bold text and
    splits table cells at every |, also inside code."""
    bad, fence, cols = [], False, 0
    for n, ln in enumerate(text.split("\n"), 1):
        if ln.startswith("```"):
            fence = not fence
        if fence or not ln.strip().startswith("|"):
            cols = 0
        else:
            width = len(ln.strip().strip("|").split("|"))
            if cols and width != cols:
                bad.append(f"{n}: {width} sel, kepala tabelnya {cols}")
            cols = cols or width
        if not fence and any("`" in b for b in re.findall(r"\*\*[^*]+\*\*", ln)):
            bad.append(f"{n}: kode di dalam tebal tampil dengan backtick")
    return bad


@pytest.mark.parametrize("doc", GUIDE, ids=rel)
def test_guide_displays_correctly_in_the_panel(doc):
    assert panel_trouble(doc.read_text()) == []


def test_panel_trouble_catches_mistakes():
    assert panel_trouble("- `b` **c**\n\n| a | b |\n|---|---|\n| `x` | **y** |\n\n```\n| **`z`** |\n```\n") == []
    for bad in ("| a | b |\n|---|---|\n| `x|y` | z |", "hapus **`vendor`**"):
        assert panel_trouble(bad), bad
