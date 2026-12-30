"""The marker `macos` (conftest.py). A test that needs a tool of macOS and does not say so passes on every Mac, and fails on Linux only after the push."""

import re
from pathlib import Path

import pytest

SANDBOX = re.compile(r"^(?:from|import) (?:sitebox|previewkit)\b|\"/usr/bin/sandbox-exec\"", re.M)
# MACPANEL_DB_INTEGRATION: only runs when somebody asks for it, on a Mac with the database engines.
MARK = re.compile(r"^pytestmark = (?:\[[^\]]*?|[^\[\n]*)(?:pytest\.mark\.macos|MACPANEL_DB_INTEGRATION)|^ *@pytest\.mark\.macos$", re.M)
FILES = [f for f in sorted(Path(__file__).parent.glob("test_*.py")) if f.name != Path(__file__).name and SANDBOX.search(f.read_text())]


def test_the_files_are_found():
    assert {"test_site_matrix.py", "test_site_app.py", "test_get_sh.py"} <= {f.name for f in FILES}


@pytest.mark.parametrize("f", FILES, ids=lambda f: f.name)
def test_tests_in_the_sandbox_of_macos_are_marked(f):
    assert MARK.search(f.read_text()), "add `pytestmark = pytest.mark.macos`: Linux has no sandbox-exec"
