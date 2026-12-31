"""PostgreSQL as Homebrew sets it up lets every program on this Mac copy the whole server without a password: `host replication all 127.0.0.1/32 trust`. For an isolated
site that uses PostgreSQL that would be a way to all the other databases, so the first one that is isolated closes it (isolate.py). Replication then asks for a password
like every other connection does. Nothing else in the file changes, and the server does not have to restart.
"""

import os
import re
import time
from pathlib import Path

from labcli.dbcore import pg_run

PORT = 5432
OPEN = re.compile(r"^([ \t]*host\w*[ \t]+replication[ \t]+\S+[ \t]+\S+(?:[ \t]+\d[\d.]*)?[ \t]+)trust\b", re.M)
STILL = "SELECT count(*) FROM pg_hba_file_rules WHERE error IS NOT NULL OR (type LIKE 'host%' AND 'replication' = ANY(database) AND auth_method = 'trust')"
ANYBODY = "SELECT count(*) FROM pg_hba_file_rules WHERE type LIKE 'host%' AND NOT 'replication' = ANY(database) AND auth_method = 'trust'"


class Failed(Exception):
    """The door is still open; the file is as it was."""


def ask(sql):
    r = pg_run(sql, ["-At", "-X"])
    if r.returncode:
        raise Failed("PostgreSQL tidak menjawab, jadi pintu replikasinya tidak bisa diperiksa")
    return r.stdout.strip()


def put(path, text, mode):
    tmp = path.with_name(f".{path.name}.macpanel")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write(text)
    tmp.chmod(mode)
    tmp.replace(path)


def close():
    """True when it was open and is closed now, False when there was nothing to close."""
    path = Path(ask("SHOW hba_file"))
    try:
        old, mode = path.read_text(), path.stat().st_mode & 0o777
        new = OPEN.sub(r"\1scram-sha-256", old)
        if new == old:
            return False
        kept = path.with_name(f"{path.name}.bak.{time.strftime('%Y%m%d-%H%M%S')}")
        put(kept, old, 0o600)
        put(path, new, mode)
    except OSError as e:
        raise Failed(f"pengaturan akses PostgreSQL tidak bisa diubah: {e.strerror}") from e
    try:
        ask("SELECT pg_reload_conf()")
        if ask(STILL) != "0":
            raise Failed("PostgreSQL masih menerima replikasi tanpa kata sandi")
    except Failed:
        put(path, old, mode)
        pg_run("SELECT pg_reload_conf()", ["-At", "-X"])
        raise
    return True


def lets_anybody_in():
    """Whether ordinary connections need no password either. The owner did that, and sites may count on it, so nothing here changes it."""
    return ask(ANYBODY) != "0"
