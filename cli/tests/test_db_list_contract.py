"""Kontrak keluaran `lab db list`: berkas golden yang sama dibaca tes Go (internal/server/databases_test.go).

Panel pernah menampilkan daftar database kosong karena judul bagian berubah (menjadi 'MariaDB 11.8:') sementara parser Go
masih mencocokkan 'MariaDB:'. Python wajib mencetak persis format golden, dan Go wajib bisa mem-parse golden: dua sisi terkunci.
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
