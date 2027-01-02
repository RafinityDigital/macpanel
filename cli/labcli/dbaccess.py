"""--only-db: the databases that the account who asks may manage, when that is not all of them (an account whose role an admin made).

A safety copy, the copy for a test site, and putting a database back use the main account of the engine, which can open every database. Their names come from .env,
which such an account can change, so the panel cannot decide beforehand: a name is compared here, at the moment that it is used. Without the option (an admin, Terminal)
nothing is limited. With an empty list nothing is allowed.
"""

import os
import secrets
import subprocess

from labcli import dbcore
from labcli.core import die


def option(parser):
    parser.add_argument("--only-db", type=names, metavar="mesin/nama,...", help="hanya database ini yang boleh dipakai (kosong = tidak ada); diisi panel untuk akun dengan peran buatan admin")


def names(text):
    return frozenset(x for x in text.split(",") if x)


def may(only, engine, name):
    """An SQLite file comes with its site, like everything else in the project folder; previewenv and deployrun refuse one that is outside it."""
    return only is None or engine == "sqlite" or f"{engine}/{name}" in only


def need(only, engine, name):
    if not may(only, engine, name):
        die(f"database {name} ({engine}) belum dipilihkan untuk akun Anda, jadi permintaan ini ditolak. Minta admin memilihkan database itu di menu Pengguna")


def opens(engine, name, user, password):
    """Whether this account gets into this database with this password, on the server of MacPanel. A server that takes any password proves nothing."""
    return bool(user) and _enters(engine, name, user, password) and not _enters(engine, name, user, secrets.token_hex(12))


def _enters(engine, name, user, password):
    # Another home folder: a client looks there for stored passwords (.my.cnf, .mylogin.cnf, .pgpass), and those of the owner of this Mac would answer instead.
    env = dict(os.environ, HOME="/var/empty", PGPASSFILE="/dev/null", PGCONNECT_TIMEOUT="5", MYSQL_PWD=password, PGPASSWORD=password)
    if dbcore.is_my(engine):
        g = dbcore.ENG[engine]
        cmd = [g["bin"] + g["cli"], "--no-defaults", "-h127.0.0.1", f"-P{g['port']}", f"--user={user}", "--connect-timeout=5", f"--database={name}", "-e", "SELECT 1"]
    else:
        cmd = [dbcore.PG + "psql", "-X", "-w", "-h127.0.0.1", f"--username={user}", f"--dbname={name}", "-c", "SELECT 1"]
    try:
        return subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=30).returncode == 0
    except (OSError, ValueError, subprocess.TimeoutExpired):  # ValueError: a NUL byte
        return False
