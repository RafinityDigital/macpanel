"""Output contract of `macpanel db list`: the Go test reads the same golden file (internal/server/databases_test.go).

The panel once showed an empty database list because the section heading had changed (to 'MariaDB 11.8:') while the Go parser still matched 'MariaDB:'. Python
must print exactly the golden format, and Go must be able to parse the golden file: both sides are locked.
"""

from pathlib import Path
from types import SimpleNamespace

from labcli import db

GOLDEN = Path(__file__).parent / "golden/db_list.txt"


def test_cmd_list_prints_exactly_the_golden_format(monkeypatch, capsys):
    monkeypatch.setattr(db, "ENG", {"mariadb": {"label": "MariaDB 11.8"}, "mysql": {"label": "MySQL 8.4"}})
    out = {"mariadb": "", "mysql": "untung_demo\nuntung_landlord\n"}
    monkeypatch.setattr(db, "my_run", lambda sql, args=(), eng="mysql", **k: SimpleNamespace(returncode=0, stdout=out[eng], stderr=""))
    monkeypatch.setattr(db, "pg_run", lambda sql, args=(), **k: SimpleNamespace(returncode=0, stdout="dev\ntokoku\n", stderr=""))
    db.cmd_list(SimpleNamespace())
    assert capsys.readouterr().out == GOLDEN.read_text()
