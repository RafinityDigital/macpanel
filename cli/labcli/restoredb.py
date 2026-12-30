"""One project database out of a dump of the whole engine (backup.sh: --all-databases and pg_dumpall).

The dump is loaded as the project user, which has rights on that database only, not as root, into an engine that may already contain other databases.
A name that already exists is always refused. System users and GRANTs from the dump are never executed.
"""

import gzip
import os
import re
import secrets
import subprocess
import tempfile
import zlib
from types import SimpleNamespace

from labcli import db, dbver
from labcli import dbswitch as sw
from labcli.core import die
from labcli.dbcore import DBNAME_RE, PROJ, RESERVED, db_user, exists, is_my, lit, my_run, pg_run, write_env_file
from labcli.dbswitch import SYS_MY
from labcli.setup import SetupError, reason, t

MY_MARK = re.compile(rb"^-- Current Database: `((?:[^`]|``)+)`\s*$")
PG_MARK = re.compile(rb'^\\connect (?:"([^"]+)"|([A-Za-z0-9_$.-]+))\s*$')
PG_NEXT = re.compile(rb'^-- Database ".*" dump\s*$')
DROP_MY = re.compile(rb"^(USE `|CREATE DATABASE |SET @@|/\*!\d+ SET GLOBAL )", re.I)  # SET @@/GLOBAL needs root rights and changes the whole engine
TABLE = re.compile(rb"^CREATE (?:UNLOGGED )?TABLE ")
PASS_OK = re.compile(r"^[A-Za-z0-9._+=:,@%^~!*#/-]{8,128}\Z")
SYS_PG = {"postgres", "template0", "template1"}


def split(path, eng):
    """(database or None, line) for the whole dump. Markers are only read at the start of a statement: table contents and function bodies never count."""
    cur, pg = None, db.PgReader()
    with gzip.open(path, "rb") as g:
        for no, raw in enumerate(db.chunks(g), 1):
            if is_my(eng):
                m = MY_MARK.match(raw) if raw.startswith(b"-- Current") else None
                if m:
                    cur = m.group(1).replace(b"``", b"`").decode("utf-8", "replace")
            elif pg.top and (m := PG_MARK.match(raw)):
                cur = (m.group(1) or m.group(2)).decode("utf-8", "replace")
                continue
            elif pg.top and PG_NEXT.match(raw):
                cur = None
            elif not (pg.top and db.PG_KEY.match(raw)):
                pg.feed(raw, no)
            yield cur, raw


def databases(path, eng):
    """{name: dict(size, tables)} of the project databases in the dump."""
    out, system = {}, SYS_MY if is_my(eng) else SYS_PG
    try:
        for name, raw in split(path, eng):
            if name is None or name in system:
                continue
            d = out.setdefault(name, dict(size=0, tables=0))
            d["size"] += len(raw)
            d["tables"] += bool(TABLE.match(raw))
    except (OSError, EOFError, zlib.error) as e:
        raise SetupError(t(f"backup rusak: {path.name} tidak bisa dibaca", f"damaged backup: {path.name} cannot be read")) from e
    return out


EVENT_ON = re.compile(rb"^(/\*!50106 CREATE\*/.*?EVENT .*? ON COMPLETION (?:NOT )?PRESERVE) ENABLE\b")


def event_off(raw):
    """A dump line that creates a schedule (EVENT) creates it disabled; other lines are unchanged."""
    return EVENT_ON.sub(rb"\1 DISABLE", raw)


def lines_of(path, eng, name, hold_events=True):
    """The lines to run for one database: the opening of a MySQL dump (character set) and the block of that database, already cleaned.

    hold_events: schedules inside the database (EVENT) are created disabled. On a new Mac MySQL would run them instantly, before they could be turned off
    afterwards; a database that goes back to an older version on its own Mac keeps them.
    """

    def mine():
        for cur, raw in split(path, eng):
            if is_my(eng):
                if cur in (None, name) and not DROP_MY.match(raw):
                    yield event_off(raw) if hold_events else raw
            elif cur == name:
                yield raw

    return db.clean_iter(mine(), eng)


def precheck(path, eng, name):
    """Read the whole database part once BEFORE touching the engine; a client command (shell, file) gets the dump refused."""
    try:
        return sum(bool(TABLE.match(raw)) for raw in lines_of(path, eng, name))
    except db.Reject as e:
        raise SetupError(t(f"dump ditolak: {e}", f"dump refused: {reason(e)}")) from e


def usable(cred):
    """Stored credentials that are safe to reuse; None means that a new password is made."""
    if not cred or not DBNAME_RE.match(cred.get("user") or "") or cred["user"] in RESERVED or not PASS_OK.match(cred.get("password") or ""):
        return None
    return cred


def user_exists(eng, u):
    if is_my(eng):
        r = my_run(f"SELECT COUNT(*) FROM mysql.user WHERE user='{u}'", ["-N"], eng=eng)
    else:
        r = pg_run(f"SELECT COUNT(*) FROM pg_roles WHERE rolname='{u}'", ["-At"])
    if r.returncode:
        raise SetupError(r.stderr.strip()[:200])
    return r.stdout.strip() != "0"


def pick_user(eng, name, cred):
    """(user, password, changed). A user that already exists in this engine belongs to another project: it is never used or changed."""
    good = usable(cred)
    if good and not user_exists(eng, good["user"]):
        return good["user"], good["password"], False
    for u in [name, *(f"{name[:29]}_{i}" for i in range(2, 10))]:
        if not user_exists(eng, u):
            return u, secrets.token_urlsafe(24).replace("-", "x").replace("_", "y"), True
    raise SetupError(t(f"tidak ada nama pengguna yang bebas untuk {name}", f"no free user name for {name}"))


def count_tables(eng, n):
    if is_my(eng):
        r = my_run(f"SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='{n}' AND table_type='BASE TABLE'", ["-N"], eng=eng)
    else:
        r = pg_run("SELECT COUNT(*) FROM information_schema.tables WHERE table_type='BASE TABLE' AND table_schema NOT IN ('pg_catalog','information_schema')", ["-At"], db=n)
    return int(r.stdout.strip() or 0)


def disable_events(eng, n):
    """The schedules inside the database (EVENT) are off, just like workers and cron: any that is still on is turned off. Returns all their names."""
    if not is_my(eng):
        return []
    rows = my_run(f"SELECT status, event_name FROM information_schema.events WHERE event_schema='{n}'", ["-N", "-B"], eng=eng).stdout.splitlines()
    events = [r.split("\t", 1) for r in rows if "\t" in r]
    for e in (name for status, name in events if status == "ENABLED"):
        r = my_run("ALTER EVENT `{}`.`{}` DISABLE;".format(n, e.replace("`", "``")), eng=eng)
        if r.returncode:
            raise SetupError(r.stderr.strip()[:200])
    return [name for _, name in events]


def cmd_restore_quiet(a):
    """`macpanel db restore --events-off`, for the copy of a site next to its source: its schedules are off from the start, also those that event_off misses."""
    db.cmd_restore(a, event_off if is_my(a.engine) else None)
    try:
        events = disable_events(a.engine, a.name)
    except SetupError as e:
        die(str(e))
    if events:
        print("OK: jadwal di database salinan (EVENT) mati: " + ", ".join(re.sub(r"[^\w $.-]", "?", e) for e in events))


def _mark(eng, name):
    """The "being restored" note holds the name of the user made for it (not the password). Written before the database is created, deleted once it is finished
    or cleaned up. A note left behind means the process died halfway, so that database is only half loaded."""
    return PROJ / f".{name}.{eng}.pulih"


def unfinished(eng, name):
    """The database user of an interrupted restore; "" when the database is not a leftover of one. If official credentials for the database exist, or its user
    is already used by another project, it belongs to someone else and must not be touched."""
    try:
        user = _mark(eng, name).read_text().strip()
    except (OSError, ValueError):
        return ""
    tail = f".{eng}.env"
    if not DBNAME_RE.match(user) or (PROJ / f"{name}{tail}").exists() or any(db_user(f.name[: -len(tail)], eng) == user for f in PROJ.glob(f"*{tail}")):
        return ""
    return user


def restore_one(path, eng, name, cred):
    """Create the database + its user, then load the contents. Failure = only what was created here is deleted."""
    label = dbver.label(eng)
    if not DBNAME_RE.match(name) or name in RESERVED:
        raise SetupError(t(f"nama database {name!r} tidak didukung untuk pemulihan otomatis", f"database name {name!r} is not supported for automatic restore"))
    left, here = unfinished(eng, name), exists(eng, name)
    if here and not left:
        raise SetupError(t(f"database {name} sudah ada di {label}; tidak ditimpa", f"database {name} already exists in {label}; it is not overwritten"))
    want = precheck(path, eng, name)
    if left:
        if here:
            print("  " + t(f"{name}: sisa pemulihan yang terputus; di-dump dulu, lalu diulang", f"{name}: left over from an interrupted restore; dumped first, then restored again"), flush=True)
            db.cmd_dump(SimpleNamespace(name=name, engine=eng))
        err = db.cleanup(eng, name, left)
        if err:
            raise SetupError(err)
    user, pw, changed = pick_user(eng, name, cred)
    PROJ.mkdir(parents=True, exist_ok=True)
    PROJ.chmod(0o700)
    _mark(eng, name).write_text(user)
    try:
        err = db.make_db(eng, name, user, pw)
        if err:
            raise SetupError(err)
        rc, err = db.load_lines(eng, name, dict(DB_USERNAME=user, DB_PASSWORD=pw), lines_of(path, eng, name))
        if rc:
            raise SetupError(t("isi database gagal dimuat: ", "the database contents could not be loaded: ") + reason(err.replace(pw, "***").strip())[:240])
        got = count_tables(eng, name)
        if got < want:
            raise SetupError(t(f"hanya {got} dari {want} tabel yang masuk", f"only {got} of {want} tables were loaded"))
        events = disable_events(eng, name)
        write_env_file(PROJ / f"{name}.{eng}.env", db.env_values(eng, name, user, pw))
    except BaseException:
        if not db.cleanup(eng, name, user):  # the server is down: its note stays, so that the next run recognizes the leftovers
            _mark(eng, name).unlink(missing_ok=True)
        raise
    _mark(eng, name).unlink(missing_ok=True)
    return dict(user=user, password=pw, changed=changed, tables=got, events=events)


# ---------------------------------------------------------------- replacing the contents of a database that is in use


def put_back(eng, name, dump):
    """Load a dump of this Mac again. Returns the error message, empty on success."""
    err = db.refill(eng, name, db.project_cred(name, eng), db.clean_lines(dump, eng))
    return t(f"isi {name} yang sebelumnya gagal dimuat lagi; dumpnya ada di {dump}: {err}", f"the previous contents of {name} could not be loaded again; the dump is {dump}: {err}") if err else ""


def replace_one(eng, name, lines, want, keep=lambda dump: None):
    """Replace the contents of a project database. lines(): the new contents, already checked; want: the number of tables in them.

    What is in it now is dumped first, and keep(dump) is called before anything changes. When the new contents cannot be loaded, the old ones come back.
    """
    cred = db.project_cred(name, eng)
    old = db.dump(name, eng)
    db.scan_dump(old, eng)  # it must be possible to load it again, before anything is emptied
    keep(old)
    try:
        err = db.refill(eng, name, cred, lines())
        if err:
            raise SetupError(t("isi database gagal dimuat: ", "the database contents could not be loaded: ") + reason(err)[:240])
        got = count_tables(eng, name)
        if got < want:
            raise SetupError(t(f"hanya {got} dari {want} tabel yang masuk", f"only {got} of {want} tables were loaded"))
    except BaseException as e:
        bad = put_back(eng, name, old)
        if bad:
            raise SetupError(f"{reason(e) or type(e).__name__}; {bad}") from e
        raise
    return dict(dump=old, tables=got)


# ---------------------------------------------------------------- the dump of a whole engine


OWN_ROLE = re.compile(rb"^(CREATE|ALTER) ROLE dev\b")


def dump_parts(eng, f):
    """The dump of a whole engine without the lines about the account that loads it. A dump from a Mac where `dev` is no superuser would take that right away
    halfway, and everything after it would be refused."""
    if eng == "pgsql":
        for ln in f:  # the roles come first; from the first \\connect on it is data, which is passed on as it is
            if not OWN_ROLE.match(ln):
                yield ln
            if ln.startswith(b"\\connect"):
                break
    yield from iter(lambda: f.read(1 << 20), b"")


def root_again(pw):
    """The root accounts of this machine, after the dump replaced the whole table of accounts. The old machine may not have had both of them."""
    who, pw = ("'root'@'127.0.0.1'", "'root'@'localhost'"), lit("mysql", pw)
    each = "".join(f"CREATE USER IF NOT EXISTS {u} IDENTIFIED BY {pw};\nGRANT ALL ON *.* TO {u} WITH GRANT OPTION;\nALTER USER {u} IDENTIFIED BY {pw};\n" for u in who)
    return f"\nFLUSH PRIVILEGES;\n{each}FLUSH PRIVILEGES;\n"


def load_dump(inst, path):
    """Stream a dump into an empty engine. The root password of THIS machine is set again at the end: an --all-databases dump brings the root account of the
    old machine."""
    env = dict(os.environ, **sw.LOCALE, **(sw.pg_env(inst) if inst.eng == "pgsql" else sw.my_env(inst)))
    if inst.eng == "pgsql":
        argv, tail = [inst.bin + "psql", "-h127.0.0.1", f"-p{inst.port}", "-Udev", "-d", "postgres", "-X", "-q"], b""
    else:
        argv = [inst.bin + ("mariadb" if inst.eng == "mariadb" else "mysql"), "-h127.0.0.1", f"-P{inst.port}", "-uroot"]
        tail = root_again(inst.rootpw).encode()
    with tempfile.TemporaryFile() as err:
        p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err, env=env)
        try:
            with gzip.open(path, "rb") as f:
                for part in dump_parts(inst.eng, f):
                    p.stdin.write(part)
            p.stdin.write(tail)
            p.stdin.close()
        except BrokenPipeError:
            pass  # the client stopped because of an SQL error; its message is read below
        rc = p.wait()
        err.seek(0)
        text = err.read().decode("utf-8", "replace")
    # the superuser that Homebrew made on the old Mac has the name of its owner, and the same one may exist here
    bad = [ln for ln in text.splitlines() if "ERROR" in ln and not re.search(r'role "[^"]+" already exists', ln)]
    if rc or bad:
        raise SetupError((bad or text.strip().splitlines() or [f"rc={rc}"])[0].replace(inst.rootpw, "***")[:300])
