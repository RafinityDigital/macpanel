"""`--lang en` for setup and restore: reasons from shared modules are in English too."""

import ast
import re
import types
from pathlib import Path

from labcli import dbswitch, setup, shared_en

LAB = Path(__file__).resolve().parents[1] / "labcli"
# Functions of shared modules that setup/restore call and whose errors reach the screen.
USED = {
    "dbswitch.py": {"sh", "init_start", "install_formula", "live_inst", "user_dbs"},
    "dbcore.py": {"load_root", "my_run", "pg_run"},
    "db.py": {"line_check"},
    "domain.py": {"issue_cert"},
}


def raised(file, names):
    for fn in ast.walk(ast.parse((LAB / file).read_text())):
        if isinstance(fn, ast.FunctionDef) and fn.name in names:
            for n in ast.walk(fn):
                if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call) and n.exc.args:
                    a = n.exc.args[0]
                    parts = a.values if isinstance(a, ast.JoinedStr) else [a]
                    yield "".join(p.value if isinstance(p, ast.Constant) else "X1" for p in parts)


def test_every_shared_reason_has_english():
    texts = [t for f, names in USED.items() for t in raised(f, names)]
    assert len(texts) >= 13, "the scanner no longer finds the texts"
    assert [t for t in texts if re.search(r"[a-z]{4}", t) and not shared_en.translate(t)] == []


def test_setup_db_reports_the_reason_in_the_chosen_language(monkeypatch, capsys):
    def boom(engine):
        raise dbswitch.SwitchError("brew install mysql@9.9 gagal; tidak ada yang diubah")

    monkeypatch.setattr(setup, "setup_db", boom)
    monkeypatch.setattr(setup, "LANG", "id")
    for lang, want in (("en", "brew install mysql@9.9 failed; nothing was changed"), ("id", "brew install mysql@9.9 gagal; tidak ada yang diubah")):
        assert setup.setup_cmd(types.SimpleNamespace(act="db", engine="mysql", lang=lang)) == 1
        assert capsys.readouterr().err.strip() == f"macpanel: {want}"


def test_unknown_text_is_shown_as_is(monkeypatch):
    monkeypatch.setattr(setup, "LANG", "en")
    assert setup.reason(OSError("No space left on device")) == "No space left on device"
