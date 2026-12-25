"""Golden tests: the shape of the `lab` command (arguments, options, help text) must not change by accident.

The panel (Go) calls `lab` with certain arguments; these tests guard that contract. When a change is intended, update the snapshot:
`python3 cli/tests/update_golden.py`, then review the diff.
"""

import argparse

from labcli import cli
from labcli.cli import build_parser

PHPS = ["8.2", "8.3", "8.4", "8.5", "8.6"]  # fixed: the real list follows the PHP versions installed on the machine


def walk(parser, path=()):
    yield " ".join(path) or "(root)", parser.format_help()
    for act in parser._actions:
        if isinstance(act, argparse._SubParsersAction):
            for name, sub in act.choices.items():
                yield from walk(sub, (*path, name))


def test_help_tree_matches_snapshot(golden, monkeypatch):
    monkeypatch.setattr(cli, "PHPS", PHPS)
    now = dict(walk(build_parser()))
    assert set(now) == set(golden), f"perintah berubah: tambah={sorted(set(now) - set(golden))} hilang={sorted(set(golden) - set(now))}"
    beda = [k for k in golden if now[k] != golden[k]]
    assert not beda, "teks bantuan berubah untuk: " + ", ".join(beda)


def test_every_top_level_command_is_registered():
    from labcli.cli import HANDLERS

    p = build_parser()
    tops = next(a for a in p._actions if isinstance(a, argparse._SubParsersAction)).choices
    assert set(tops) == set(HANDLERS), "every top-level command must have a handler and the other way around"
