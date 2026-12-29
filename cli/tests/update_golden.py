#!/usr/bin/env python3
"""Update the golden snapshot of the `macpanel` help texts. Run it only when a change to the commands is intended, then review the diff."""

import json
import os
import sys
from pathlib import Path

os.environ["MACPANEL_LANG"] = "id"
os.environ["COLUMNS"] = "100"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from labcli import cli  # noqa: E402
from test_help_golden import PHPS, walk  # noqa: E402

cli.PHPS = PHPS

out = Path(__file__).parent / "golden" / "help.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(dict(walk(cli.build_parser())), indent=1, sort_keys=True, ensure_ascii=False) + "\n")
print("snapshot ditulis:", out)
