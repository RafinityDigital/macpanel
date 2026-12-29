"""The settings of a test copy (previewenv.py): which database the parent uses, and what is left of its keys and passwords."""

import pytest
from labcli import previewenv as E

MYSQL = "DB_CONNECTION=mysql\nDB_HOST=127.0.0.1\nDB_PORT=3306\nDB_DATABASE=toko\nDB_USERNAME=u\nDB_PASSWORD=pw123456789\n"


@pytest.fixture
def d(tmp_path):
    out = tmp_path / "www/toko-a"
    out.mkdir(parents=True)
    return out


@pytest.mark.parametrize(
    ("text", "want"),
    [
        (MYSQL, ("mariadb", "toko", "pw123456789", False)),
        (MYSQL.replace("3306", "3307"), ("mysql", "toko", "pw123456789", False)),
        (MYSQL.replace("3306", "3399"), ("mariadb", "toko", "pw123456789", True)),  # a server that is not one of MacPanel
        (MYSQL.replace("127.0.0.1", "db.contoh.com"), ("mariadb", "toko", "pw123456789", True)),
        ("DATABASE_URL=postgresql+psycopg2://u:p%40w@localhost/toko?x=1\n", ("pgsql", "toko", "p@w", False)),
        ("DATABASE_URL=mysql://u:p@db.contoh.com:3306/toko\nDIRECT_URL=mysql://u:p@db.contoh.com:3306/toko\n", ("mariadb", "toko", "p", True)),
        ("POSTGRES_DB=toko\nPOSTGRES_USER=u\nPOSTGRES_PASSWORD=x\n", ("pgsql", "toko", "x", False)),
        ("DB_CONNECTION=sqlite\n", ("sqlite", "database/database.sqlite", "", False)),
        ("DATABASE_URL=sqlite:///x.db\n", ("sqlite", "x.db", "", False)),
        ("APP_NAME=x\nGEOIP_DATABASE=/a/b.mmdb\n", ("", "", "", False)),
        (MYSQL + "DB_LOG_DATABASE=\n", ("mariadb", "toko", "pw123456789", False)),
    ],
)
def test_the_database_of_the_parent(d, text, want):
    assert tuple(E.from_env(d, text)) == want


@pytest.mark.parametrize(
    ("text", "code"),
    [
        (MYSQL + "DB_LOG_DATABASE=toko_log\n", "many_db"),
        ("DATABASE_URL=mysql://u:p@localhost/toko\nREPORT_DATABASE_URL=mysql://u:p@localhost/lain\n", "many_db"),
        ("DATABASE_URL=mongodb://localhost/y\n", "unknown"),
        ("DATABASE_URL=sqlite:////etc/x.db\n", "unknown"),
        ("DB_CONNECTION=sqlite\nDB_DATABASE=/etc/hosts\n", "unknown"),
    ],
)
def test_a_parent_that_cannot_have_a_copy(d, text, code):
    with pytest.raises(E.Refused) as e:
        E.from_env(d, text)
    assert e.value.code == code


KV = {"engine": "mariadb", "name": "toko_a", "user": "toko_a", "password": "BARU", "port": 3306}
FULL = """APP_NAME=Toko
APP_ENV=production
APP_KEY=base64:abc
APP_URL=https://toko.lab
DB_CONNECTION=mysql
DB_HOST=127.0.0.1
DB_PORT=3306
DB_DATABASE=toko
DB_USERNAME=toko
DB_PASSWORD="rahasia lama"
DB_URL=mysql://toko:rahasia@127.0.0.1/toko?charset=utf8
DB_LOG_DATABASE=toko_log
SESSION_DRIVER=redis
CACHE_STORE=redis
REDIS_HOST=127.0.0.1
REDIS_PASSWORD=null
FILESYSTEM_DISK=s3
MAIL_MAILER=smtp
MAIL_HOST=smtp.contoh.com
MAIL_PASSWORD=x9
MIDTRANS_SERVER_KEY=Mid-server-1
JWT_SECRET=tetap
GUDANG_TOKEN=tkn-123
ERP_URL=https://erp.contoh.com
GUDANG_NOMOR=7
"""


def about(d, **kw):
    return {"src": d.parent / "toko", "out": d, "parent": "toko", "name": "toko-a", "was": "toko", "kv": KV, "sqlite": False, "blank": []} | kw


def test_a_laravel_env(d):
    text, gone = E.env_text(FULL, about(d), True, True)
    v = E.values(text)
    want = {"APP_NAME": "Toko", "APP_ENV": "staging", "APP_KEY": "base64:abc", "DB_HOST": "127.0.0.1", "DB_PORT": "3306", "DB_DATABASE": "toko_a", "DB_USERNAME": "toko_a", "DB_PASSWORD": "BARU"}
    want |= {"SESSION_DRIVER": "file", "CACHE_STORE": "file", "QUEUE_CONNECTION": "sync", "FILESYSTEM_DISK": "local", "MAIL_MAILER": "log", "JWT_SECRET": "tetap", "GUDANG_NOMOR": "7"}
    assert {k: v[k] for k in want} == want
    assert v["APP_URL"].startswith("https://toko-a.") and v["DB_URL"] == "mysql://toko_a:BARU@127.0.0.1:3306/toko_a?charset=utf8"
    empty = ("DB_LOG_DATABASE", "REDIS_HOST", "MIDTRANS_SERVER_KEY", "GUDANG_TOKEN", "ERP_URL", "MAIL_PASSWORD")
    assert all(not v.get(k) for k in empty) and {"DB_LOG_DATABASE", "MIDTRANS_SERVER_KEY", "GUDANG_TOKEN", "ERP_URL", "MAIL_PASSWORD"} <= set(gone)
    assert not [x for x in ("rahasia", "x9", "Mid-server-1", "tkn-123", "contoh.com", "toko_log") if x in text]
    assert E.env_text(text, about(d), True, True)[0] == text, "it is applied again after every update"


def test_a_copy_without_a_database_cannot_open_one(d):
    text, _ = E.env_text(FULL, about(d, kv=None), True, True)
    v = E.values(text)
    assert not any(v.get(k) for k in ("DB_DATABASE", "DB_PASSWORD", "DB_URL", "DB_HOST"))


def test_a_name_that_the_owner_added_is_emptied(d):
    text, gone = E.env_text("NOMOR_WA=62811\n", about(d, blank=["NOMOR_WA"]), False, True)
    assert E.values(text).get("NOMOR_WA", "") == "" and gone == ["NOMOR_WA"]


WP = """<?php
define( 'DB_NAME', 'toko' );
define( 'DB_USER', 'u' );
define( 'DB_PASSWORD', 'lama-sekali' );
define( 'DB_HOST', 'localhost' );
define('AUTH_KEY','tetap-ini');
define('WPMS_SMTP_PASS','abc');
define('STRIPE_SECRET_KEY', 'sk_live_9');
define( 'DISABLE_WP_CRON', false );
$table_prefix = 'wp_';
"""


def test_a_wordpress_config(d):
    assert tuple(E.from_wp(WP)) == ("mariadb", "toko", "lama-sekali", False)
    text, gone = E.wp_text(WP, about(d))
    for x in (
        "'DB_NAME', 'toko_a'",
        "'DB_USER', 'toko_a'",
        "'DB_PASSWORD', 'BARU'",
        "'DISABLE_WP_CRON', true",
        "'AUTOMATIC_UPDATER_DISABLED', true",
        "'WP_ENVIRONMENT_TYPE', 'staging'",
        "tetap-ini",
        "https://toko-a.",
    ):
        assert x in text, x
    assert "lama-sekali" not in text and "sk_live_9" not in text and "'abc'" not in text and gone == ["WPMS_SMTP_PASS", "STRIPE_SECRET_KEY"]
    assert E.wp_text(text, about(d))[0] == text


def test_a_second_database_in_wordpress(d):
    with pytest.raises(E.Refused) as e:
        E.from_wp(WP + "define('LOG_DB_NAME', 'log');\n")
    assert e.value.code == "many_db"


def test_links_to_settings_of_the_parent_are_not_written_through(d):
    parent = d.parent / "toko"
    parent.mkdir()
    (parent / ".env").write_text(MYSQL)
    (d / ".env").symlink_to(parent / ".env")
    E.apply(about(d))
    assert not (d / ".env").is_symlink() and (parent / ".env").read_text() == MYSQL
    assert "pw123456789" not in (d / ".env").read_text() and (d / ".env").stat().st_mode & 0o777 == 0o600


def test_the_password_is_found_wherever_it_is(d):
    (d / "config").mkdir()
    (d / "config/db.php").write_text("<?php $p = 'pw123456789';")
    (d / "vendor").mkdir()
    (d / "vendor/x.php").write_text("pw123456789")
    assert E.still_holds(d, E.Source("mariadb", "toko", "pw123456789")) == "config/db.php"
    assert E.still_holds(d, E.Source("mariadb", "toko", "lain-lagi")) == "" == E.still_holds(d, E.Source("mariadb", "toko", ""))
    (d / "a.txt").write_text("nama abc")
    assert E.still_holds(d, E.Source("mariadb", "toko", "abc")) == "", "a short password alone says nothing"
    (d / "a.txt").write_text("toko abc")
    assert E.still_holds(d, E.Source("mariadb", "toko", "abc")) == "a.txt"
