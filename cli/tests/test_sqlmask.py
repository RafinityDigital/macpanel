"""No value of a query may be left after sqlmask.mask(). SECRET is in every value below, so one check covers all of them; what is hidden as a whole is None."""

import random
import re
import time

import pytest
from labcli import sqlmask
from labcli.sqlmask import mask

MY = ("mariadb", "mysql")
SECRET = "budi"


@pytest.mark.parametrize("eng", ["mariadb", "mysql", "pgsql"])
@pytest.mark.parametrize(
    "sql, want",
    [
        ("SELECT * FROM users WHERE email = 'budi@contoh.example' AND id = 42", "SELECT * FROM users WHERE email = ? AND id = ?"),
        ("select a from t where n in (1, 2,3)", "select a from t where n IN (...)"),
        ("select a from t where n in ('budi')", "select a from t where n IN (...)"),
        ("SELECT a FROM t WHERE x = 'it''s budi'", "SELECT a FROM t WHERE x = ?"),
        ("SELECT a FROM t WHERE x = -5.5e-3 AND y > +7 AND z = .5", "SELECT a FROM t WHERE x = ? AND y > ? AND z = ?"),
        ("SELECT a FROM t /* user=budi */ WHERE x = 1 -- budi", "SELECT a FROM t WHERE x = ?"),
        ("SELECT a -- it's budi\nFROM t", "SELECT a FROM t"),
        ("INSERT INTO t (a, b) VALUES ('budi', 1), ('budi', 2), ('x', 3);", "INSERT INTO t (a, b) VALUES (...)"),
        ("INSERT INTO t (a, b) VALUES ('budi', NOW()), ('budi', NOW())", "INSERT INTO t (a, b) VALUES (?, NOW())"),
        ("SELECT a FROM t WHERE ok = true AND no = FALSE AND x IS NULL", "SELECT a FROM t WHERE ok = ? AND no = ? AND x IS NULL"),
        ("SELECT col_1, t2.x FROM t2 LIMIT 10 OFFSET 20", "SELECT col_1, t2.x FROM t2 LIMIT ? OFFSET ?"),
        ("  SELECT\n\ta\nFROM t ;; ", "SELECT a FROM t"),
        ("SELECT 0xBADBUD1, x'4142', b'0101', N'budi'", "SELECT ?, ?, ?, ?"),
        ("(SELECT a FROM t WHERE x = 'budi') UNION (SELECT b FROM u)", "(SELECT a FROM t WHERE x = ?) UNION (SELECT b FROM u)"),
    ],
)
def test_values_become_question_marks(eng, sql, want):
    assert mask(sql, eng) == want


@pytest.mark.parametrize("eng", MY)
@pytest.mark.parametrize(
    "sql, want",
    [
        (r"SELECT a FROM t WHERE x = 'it\'s budi' AND y = 1", "SELECT a FROM t WHERE x = ? AND y = ?"),
        (r"SELECT a FROM t WHERE x = 'C:\\budi\\' AND y = 'budi'", "SELECT a FROM t WHERE x = ? AND y = ?"),
        ("""SELECT a FROM t WHERE x = "budi's" AND y = 'say "budi"'""", "SELECT a FROM t WHERE x = ? AND y = ?"),
        ("SELECT _utf8mb4'budi', _latin1 'budi' FROM t", "SELECT ?, ? FROM t"),
        ("SELECT a FROM t WHERE x = 1 # budi's note", "SELECT a FROM t WHERE x = ?"),
        ("SELECT `users`.`id`, `my-db`.`t` FROM `users`", "SELECT `users`.`id`, `my-db`.`t` FROM `users`"),
        ("SELECT SUM(x) AS `Budi Santoso`, 1 AS `08123456` FROM t", "SELECT SUM(x) AS `?`, ? AS `?` FROM t"),
        ("SELECT /*!40001 SQL_NO_CACHE */ * FROM t", "SELECT * FROM t"),
        ("SELECT 5--3", "SELECT ?--?"),  # not a comment without a space: 5 - -3
        ("SELECT `nama` FROM `t` WHERE `id` IN (...) AND `x` = ?", "SELECT `nama` FROM `t` WHERE `id` IN (...) AND `x` = ?"),  # a digest of MySQL
        ("INSERT INTO `t` ( `a` ) VALUES (...) /* , ... */", "INSERT INTO `t` ( `a` ) VALUES (...)"),
        ("SELECT @@`version_comment` LIMIT ?", "SELECT @@`version_comment` LIMIT ?"),
        ("PREPARE s FROM 'SELECT * FROM t WHERE x = \"budi\"'", "PREPARE s FROM ?"),
        ("CREATE USER budi_app IDENTIFIED BY 'budi-rahasia'", "CREATE USER budi_app IDENTIFIED BY ?"),
    ],
)
def test_mysql_and_mariadb(eng, sql, want):
    assert mask(sql, eng) == want


@pytest.mark.parametrize(
    "sql, want",
    [
        (r"SELECT a FROM t WHERE x = 'C:\' AND y = 'budi'", "SELECT a FROM t WHERE x = ? AND y = ?"),  # here a backslash is an ordinary character
        (r"SELECT a FROM t WHERE x = E'it\'s budi' AND y = $1", "SELECT a FROM t WHERE x = ? AND y = ?"),
        ("SELECT $$budi's$$, $x$ budi $$ budi $x$, U&'budi'", "SELECT ?, ?, ?"),
        ('SELECT "users"."id", 1 AS "Budi S." FROM "users"', 'SELECT "users"."id", ? AS "?" FROM "users"'),
        ("SELECT a /* satu /* budi */ budi */ FROM t", "SELECT a FROM t"),
        ("SELECT data->>'budi', data #> '{budi}', x::text FROM t WHERE d @> '{}'", "SELECT data->>?, data #> ?, x::text FROM t WHERE d @> ?"),
        ("SELECT a FROM t WHERE x = $1 /* budi */ AND id IN ($2,$3,$4) -- budi", "SELECT a FROM t WHERE x = ? AND id IN (...)"),  # what pg_stat_statements keeps
        ("SELECT a FROM t ORDER BY 3,4", "SELECT a FROM t ORDER BY ?,?"),
    ],
)
def test_postgresql(sql, want):
    assert mask(sql, "pgsql") == want


@pytest.mark.parametrize("eng", ["mariadb", "pgsql"])
@pytest.mark.parametrize(
    "sql",
    [
        "SELECT a FROM t WHERE x = 'budi",  # cut off inside a string
        "SELECT a FROM t WHERE x = 'a' AND y = 'budi' AND z = '",
        "SELECT a FROM t /* budi",
        'SELECT a FROM t WHERE "budi',
        "budi', 'santoso', 5)",  # the end of a statement whose beginning is missing
        "i', 'budi santoso', 'x",
        "santoso rahasia budi",
        "SELECT a FROM t WHERE x = 1; SELECT budi",
        "SELECT a FROM t WHERE x = \\budi",
        "SELECT a FROM t WHERE nama = Büdi",
        "SELECT a FROM t WHERE x = 1 \x00 budi",
        "",
        ";",
        "/* budi */",
        "SELECT a FROM t WHERE x = 'budi\ufffd",
    ],
)
def test_when_in_doubt_everything_is_hidden(eng, sql):
    assert mask(sql, eng) is None


def test_an_open_dollar_string_is_hidden():
    assert mask("SELECT $x$ budi $y$", "pgsql") is None


def test_a_backslash_that_can_mean_two_things_hides_the_text():
    """With NO_BACKSLASH_ESCAPES 'a\\' is complete. Read the other way, the value after it would stand outside the quotes."""
    assert mask(r"""SELECT a FROM t WHERE x = 'a\' /* ' budi /* */""", "mariadb") is None
    assert mask(r"""SELECT a FROM t WHERE x = 'a\' AND b = "', budi, '" """, "mariadb") is None


@pytest.mark.parametrize("eng", ["mariadb", "pgsql"])
def test_a_statement_cut_anywhere_shows_no_value(eng):
    sql = "INSERT INTO t (nama, n) SELECT 'budi''s budi', 7 FROM u WHERE a = 'budi' /* budi */ AND b IN ('budi', 'budi') AND c = 'budi'"
    for a in range(len(sql)):
        for b in (len(sql), a + 30, a + 61):
            got = mask(sql[a:b], eng)
            assert got is None or (a == 0 or sql[a:].lstrip().startswith("SELECT")) and SECRET not in got.lower(), (sql[a:b], got)


def test_random_statements_show_no_value():
    rnd = random.Random(1229)
    quoted = lambda s: "'" + s.replace("\\", "\\\\").replace("'", "''" if rnd.random() < 0.5 else "\\'") + "'"
    chars = "budi '\"\\`;#-/*\n?$()0é,"
    seen = 0
    for _ in range(4000):
        vals = [SECRET + "".join(rnd.choice(chars) for _ in range(rnd.randrange(12))) + SECRET for _ in range(3)]
        sql = "SELECT a FROM t WHERE x = {} AND y IN ({}, 5) AND z = {}".format(*map(quoted, vals))
        got = mask(sql, "mariadb")
        assert got is None or got == "SELECT a FROM t WHERE x = ? AND y IN (...) AND z = ?", (sql, got)
        seen += got is not None
    assert seen > 3000, "hiding is for doubtful texts, not for ordinary escaped quotes"


def test_nothing_that_looks_like_a_value_leaves_even_when_the_lexer_misses_it(monkeypatch):
    for left in ("SELECT 5 FROM t", "SELECT 'x' FROM t", "SELECT é FROM t"):
        monkeypatch.setattr(sqlmask, "_shape", lambda text, lexer, left=left: left)
        assert mask("SELECT 1", "mariadb") is None, left


def test_long_texts_are_cut_after_masking():
    got = mask("SELECT " + ", ".join(f"kolom_{i}" for i in range(500)) + " FROM t WHERE x = 'budi'", "mariadb")
    assert len(got) <= sqlmask.TEXT_MAX and got.endswith("...") and SECRET not in got


@pytest.mark.parametrize("sql", ["SELECT '" + "\\'" * 400_000, "INSERT INTO t VALUES " + ",".join(["('budi', 1)"] * 100_000), "SELECT " + "(" * 200_000, "SELECT '" + "''" * 400_000])
def test_a_huge_statement_does_not_hang(sql):
    t = time.monotonic()
    got = mask(sql, "mariadb")
    assert time.monotonic() - t < 5 and (got is None or not re.search(SECRET, got))
