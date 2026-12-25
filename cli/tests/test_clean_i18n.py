"""Every entry of the cleanup catalog must have its name/reason translated in the UI (id and en); otherwise the English interface shows Indonesian text."""

import re
from pathlib import Path

from labcli import clean

PARTS = Path(__file__).resolve().parents[2] / "ui/src/i18n/locales/parts"


def keys(lang):
    return set(re.findall(r'"(clean\.cat\.[^"]+)"', (PARTS / f"server.{lang}.ts").read_text()))


def test_every_catalog_entry_is_translated(tmp_path):
    cat = clean.catalog(home=tmp_path / "h", root=tmp_path / "r")
    assert len(cat) >= 20
    for lang in ("id", "en"):
        have = keys(lang)
        for e in cat:
            k = "clean.cat." + e["id"].replace(":", "-")
            assert k + ".l" in have, f"{lang}: {k}.l"
            assert k + ".w" in have, f"{lang}: {k}.w"
            if e.get("cost"):
                assert k + ".c" in have, f"{lang}: {k}.c"


def test_hermes_backups_entry_is_checked_even_when_absent(tmp_path):
    # a conditional entry (cx:hermes-backups) only appears when its folder exists; its keys must exist all the same
    assert "clean.cat.cx-hermes-backups.l" in keys("en")
