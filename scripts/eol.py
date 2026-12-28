#!/usr/bin/env python3
"""Writes cli/labcli/eol.json: until when each version of PHP, Node, Python, Go, the databases and Laravel gets fixes. Source: https://endoflife.date (MIT).

Run it before a release. The panel only reads the file, so no installation has to ask anyone.

Usage: scripts/eol.py [--check]     --check: only say whether the table is older than 120 days"""

import datetime
import json
import sys
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "cli/labcli/eol.json"
KINDS = {"php": "php", "node": "nodejs", "python": "python", "go": "go", "pgsql": "postgresql", "mysql": "mysql", "mariadb": "mariadb", "redis": "redis", "laravel": "laravel"}


def day(v):
    """A date, or "" when the source has none yet ("still supported")."""
    return v if isinstance(v, str) and datetime.date.fromisoformat(v) else ""


def main():
    today = datetime.date.today()
    if "--check" in sys.argv:
        old = (today - datetime.date.fromisoformat(json.loads(OUT.read_text())["made"])).days
        print(f"support table: {old} days old")
        return int(old > 120)
    out = {"made": today.isoformat(), "source": "https://endoflife.date", "kinds": {}}
    for kind, name in KINDS.items():
        with urllib.request.urlopen(f"https://endoflife.date/api/{name}.json", timeout=30) as r:
            rows = json.load(r)
        out["kinds"][kind] = {str(x["cycle"]): {"support": day(x.get("support")), "eol": day(x.get("eol"))} for x in rows if not day(x.get("eol")) or x["eol"] >= "2018"}
    OUT.write_text(json.dumps(out, indent=1) + "\n")
    print(f"{OUT.name}: {sum(map(len, out['kinds'].values()))} versions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
