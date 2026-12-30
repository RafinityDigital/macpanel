"""Reads the slow queries of one database engine. It changes nothing; turning it on, off, and clearing it are in dbslowset.py.

    MariaDB     its slow query log. Can be turned on without a restart; performance_schema needs one and about 90 MB of memory.
    MySQL       performance_schema, which is on by default and already keeps one row per kind of query, without values.
    PostgreSQL  pg_stat_statements, the same idea. It has to be loaded when the server starts. log_min_duration_statement does not, but it writes the values.

read() gives the same rows for all three, so that another page (one site, one database) can filter them by `db`. Texts leave this module only through sqlmask.
"""

import contextlib
import io
import json
import os
import re
import stat
from pathlib import Path

from labcli import dbcfg, dbsites
from labcli.dbcore import ENG, PG, NoEngine, is_my, my_run, pg_run
from labcli.sqlmask import mask

SLOW_S = float(dbcfg.LIMIT)  # a query that never took this long is not in the list; for MariaDB it is the first value of long_query_time
READ_MAX = 8 << 20  # bytes of the end of the log
ROWS_MAX = 50  # queries in the answer
ASK_MAX = 300  # queries read from the server, before those with the same text are joined
SYSTEM = {"", "mysql", "sys", "information_schema", "performance_schema", "postgres", "template0", "template1"}

# When a query reads far more than it returns. Only said for a query with WHERE or JOIN, where an index can help.
SCAN_ROWS, SCAN_RATIO = 1000, 100
DATA_BYTES, DATA_ROWS = 10 << 20, 100

PG_MIN = 13  # total_exec_time


class Unread(Exception):
    """The engine cannot be read now; `state` is one of down, missing, denied, unsupported. For denied `why` says what helps: login = another password (dblogin.py),
    none = there is no stored password at all, rights = the account may log in but not read this, file = the log."""

    def __init__(self, state, why=""):
        super().__init__(state)
        self.state, self.why = state, why


def ask(eng, sql):
    """Rows of a query as the administrator of the engine, one JSON array per line."""
    prog = f"{ENG[eng]['bin']}{ENG[eng]['cli']}" if is_my(eng) else f"{PG}psql"
    if not Path(prog).exists():
        raise Unread("missing")
    try:
        with contextlib.redirect_stderr(io.StringIO()):  # NoEngine prints; the state says it already
            r = my_run(sql, ["-N", "-B", "--raw", "--connect-timeout=5"], eng=eng) if is_my(eng) else pg_run(sql, ["-At", "-X", "-q"])
    except NoEngine:
        raise Unread("denied", "none") from None
    if r.returncode:
        raise Unread(*refusal(r.stderr or r.stdout))  # mysql says on stdout that the password has expired
    try:
        return [json.loads(ln) for ln in r.stdout.split("\n") if ln.startswith("[")]
    except ValueError:
        raise Unread("failed") from None


def ask_one(eng, sql):
    """The row of a question that always has one answer."""
    rows = ask(eng, sql)
    if len(rows) != 1:
        raise Unread("failed")
    return rows[0]


# The server did not let the account in. MySQL and MariaDB say "Access denied" for a wrong password and for a missing right alike; only the code in front differs.
NO_LOGIN = re.compile(
    r"\(28000\)|using password: |authentication failed|no password supplied|no pg_hba\.conf entry|FATAL:\s+role \"[^\"]*\" (?:does not exist|is not permitted to log in)"
    r"|is not allowed to connect to this|account is locked|password has expired|must reset your password|must SET PASSWORD before|--connect-expired-password",
    re.I,
)


def refusal(err):
    """(state, reason) for an error message of the client."""
    if NO_LOGIN.search(err):
        return "denied", "login"
    if re.search(r"denied|must be superuser|insufficient privilege", err, re.I):
        return "denied", "rights"
    if re.search(r"can't connect|connection refused|could not connect|connection to server|starting up|shutting down|lost connection", err, re.I):
        return "down", ""
    return "failed", ""


def _row(db, text, count, total, longest, **more):
    return dict(dict(db=db, text=text, count=count, total=total, longest=longest, read=None, sent=0, bytes=None, last=None), **more)


def _merge(rows):
    """One row per query and database: what differs only in its values is the same query."""
    out = {}
    for r in rows:
        old = out.setdefault((r["db"], r["text"]), r)
        if old is r:
            continue
        for k in ("count", "total", "sent"):
            old[k] += r[k]
        old["longest"] = max(old["longest"], r["longest"])
        for k, join in (("read", sum), ("bytes", sum), ("last", max)):
            old[k] = None if old[k] is None or r[k] is None else join((old[k], r[k]))
    return sorted(out.values(), key=lambda r: -r["total"])


def hint(r):
    """scan: reads far more rows than it returns. data: the same for PostgreSQL, which counts blocks and not rows. "" without proof."""
    if not r["text"] or not re.search(r"\b(?:WHERE|JOIN)\b", r["text"], re.I):
        return ""
    sent = max(r["sent"] / r["count"], 1)
    if r["read"] is not None and r["read"] / r["count"] >= SCAN_ROWS and r["read"] / r["count"] >= SCAN_RATIO * sent:
        return "scan"
    if r["bytes"] is not None and r["bytes"] / r["count"] >= DATA_BYTES and sent <= DATA_ROWS:
        return "data"
    return ""


def _answer(eng, rows, **more):
    rows = _merge(rows)
    items = [
        dict(
            db=r["db"],
            text=r["text"] or "",
            hidden=r["text"] is None,
            count=r["count"],
            total_ms=round(r["total"], 1),
            avg_ms=round(r["total"] / r["count"], 1),
            max_ms=round(r["longest"], 1),
            rows_read=r["read"],
            rows_sent=r["sent"],
            bytes_read=r["bytes"],
            last=r["last"],
            hint=hint(r),
        )
        for r in rows[:ROWS_MAX]
    ]
    base = dict(engine=eng, state="on", why="", counts="all", threshold=SLOW_S, restart=False, sites=[], can_on=False, can_off=False, can_clear=False, since=None, cut=False)
    out = {**base, "more": max(0, len(rows) - ROWS_MAX), "items": items, **more}
    if out["restart"]:
        out["sites"] = dbsites.using(eng)
    return out


# ---------------------------------------------------------------- MariaDB: the slow query log

# The end of an entry can only be found by following the quotes: a text that a visitor typed can contain a line that looks like the start of an entry.
SPLIT = re.compile(
    r"""
    '[^'\\]*(?:(?:\\.|'')[^'\\]*)*(?:'|\Z)
  | "[^"\\]*(?:(?:\\.|"")[^"\\]*)*(?:"|\Z)
  | `[^`]*(?:`|\Z)
  | /\*.*?(?:\*/|\Z)
  | (?P<next>\n)(?=\#\ (?:Time|User@Host):\ |[^\s']+,\ Version:\ [^\n]*\ started\ with:\n)
  | (?:--(?=\s)|\#)[^\n]*
    """,
    re.X | re.S,
)
START = re.compile(r"^# User@Host: [^\n]*\n# Thread_id: \d+  Schema: [^\n]*\n# Query_time: ", re.M)
HEAD = re.compile(
    r"# User@Host: [^\n]*\n"
    r"# Thread_id: \d+  Schema: (?P<db>[^\n]*?)  QC_hit: \w+\n"
    r"# Query_time: (?P<took>[\d.]+)  Lock_time: [\d.]+  Rows_sent: (?P<sent>\d+)  Rows_examined: (?P<read>\d+)\n"
    r"(?:# Rows_affected: (?P<hit>\d+)[^\n]*\n)?"
    r"(?:#[^\n]*\n)*(?:use [^\n]*;\n)?(?:SET (?:\w+=\d+,)*timestamp=(?P<at>\d+)(?:\.\d+)?;\n)?"
)
DUMP = re.compile(r"\s*SELECT /\*!40001 SQL_NO_CACHE \*/", re.I)  # mariadb-dump: a backup, not an application


def tail(path, limit):
    """(text of the last `limit` bytes, whether something before them was left out)"""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)  # a pipe with this name must not keep us waiting
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise PermissionError
        f.seek(max(0, st.st_size - limit))
        return f.read(limit).decode(errors="replace"), st.st_size > limit


def entries(text, cut=False):
    """Rows of a slow query log of MariaDB."""
    if cut:  # starts in the middle of a statement
        m = START.search(text)
        text = text[m.start() :] if m else ""
    marks = [0, *(m.end() for m in SPLIT.finditer(text) if m.group("next")), len(text)]
    for a, b in zip(marks, marks[1:]):
        m = HEAD.match(text, a, b)
        if not m or m.group("db") in SYSTEM or DUMP.match(text, m.end(), b) or text.startswith("# administrator command", m.end()):
            continue
        ms = float(m.group("took")) * 1000
        at = int(m.group("at")) if m.group("at") else None
        yield _row(m.group("db"), mask(text[m.end() : b], "mariadb"), 1, ms, ms, read=int(m.group("read")), sent=int(m.group("sent")) + int(m.group("hit") or 0), last=at)


def archives():
    """Older parts of our log, packed by the daily log rotation once it is over 5 MB (cli/logrotate.sh). They hold queries with their values."""
    log = Path(dbcfg.MARIADB_SLOW)
    return sorted(log.parent.glob(f"{log.name}.*.gz"))


def _mariadb():
    on, over, output, folder, name = ask_one("mariadb", "SELECT JSON_ARRAY(IF(@@global.slow_query_log, 1, 0), @@global.long_query_time, @@global.log_output, @@datadir, @@global.slow_query_log_file)")
    on = bool(on) and "FILE" in output
    path = os.path.join(folder, name) if on else dbcfg.MARIADB_SLOW  # turned off: what was recorded before is still there
    rows, cut = [], False
    try:
        text, cut = tail(path, READ_MAX)
        rows = list(entries(text, cut))
    except FileNotFoundError:
        pass
    except OSError:
        raise Unread("denied", "file") from None
    ours = path == dbcfg.MARIADB_SLOW
    since = min((r["last"] for r in rows if r["last"]), default=None)
    return _answer(
        "mariadb",
        rows,
        state="on" if on else "off",
        counts="slow",
        threshold=float(over if on else dbcfg.limit("mariadb")),
        can_on=not on,
        can_off=on,
        can_clear=ours and bool(rows or archives()),
        since=since,
        cut=cut,
    )


# ---------------------------------------------------------------- MySQL: performance_schema

MY_ON = "SELECT JSON_ARRAY(@@performance_schema, (SELECT COUNT(*) FROM performance_schema.setup_consumers WHERE NAME IN ('global_instrumentation', 'thread_instrumentation', 'statements_digest') AND ENABLED = 'YES'))"
MY_ROWS = f"""SELECT JSON_ARRAY(SCHEMA_NAME, DIGEST_TEXT, COUNT_STAR, SUM_TIMER_WAIT / 1e9, MAX_TIMER_WAIT / 1e9, SUM_ROWS_EXAMINED, SUM_ROWS_SENT + SUM_ROWS_AFFECTED,
FLOOR(UNIX_TIMESTAMP(LAST_SEEN)), FLOOR(UNIX_TIMESTAMP(FIRST_SEEN)))
FROM performance_schema.events_statements_summary_by_digest
WHERE MAX_TIMER_WAIT >= {SLOW_S} * 1e12 AND DIGEST_TEXT IS NOT NULL AND SCHEMA_NAME NOT IN ('mysql', 'sys', 'information_schema', 'performance_schema')
AND DIGEST_TEXT NOT LIKE 'SELECT SQL_NO_CACHE %' ORDER BY SUM_TIMER_WAIT DESC LIMIT {ASK_MAX}"""  # SQL_NO_CACHE: mysqldump


def _mysql():
    on, consumers = ask_one("mysql", MY_ON)
    if not on or consumers < 3:
        return _answer("mysql", [], state="off", why="own", restart=True)
    found = ask("mysql", MY_ROWS)
    rows = [_row(db, mask(text, "mysql"), n, total, longest, read=read, sent=sent, last=last) for db, text, n, total, longest, read, sent, last, _ in found]
    return _answer("mysql", rows, can_clear=bool(rows), since=min((f[-1] for f in found), default=None))


# ---------------------------------------------------------------- PostgreSQL: pg_stat_statements

PG_ON = """SELECT json_build_array(current_setting('server_version_num')::int / 10000, current_setting('shared_preload_libraries'),
(SELECT count(*) FROM pg_available_extensions WHERE name = 'pg_stat_statements'), (SELECT count(*) FROM pg_extension WHERE extname = 'pg_stat_statements'),
(SELECT coalesce(sourcefile, '') FROM pg_settings WHERE name = 'shared_preload_libraries'))"""
PG_ROWS = f"""SELECT json_build_array(d.datname, s.query, s.calls, s.total_exec_time, s.max_exec_time, s.rows,
(s.shared_blks_hit + s.shared_blks_read) * current_setting('block_size')::bigint)
FROM pg_stat_statements s JOIN pg_database d ON d.oid = s.dbid
WHERE s.max_exec_time >= {SLOW_S * 1000} AND d.datname NOT IN ('postgres', 'template0', 'template1') AND s.query NOT ILIKE 'COPY % TO stdout%' ORDER BY s.total_exec_time DESC LIMIT {ASK_MAX}"""  # COPY: pg_dump
PG_SINCE = "SELECT json_build_array(extract(epoch FROM stats_reset)::bigint) FROM pg_stat_statements_info"


def libraries(text):
    return [x.strip().strip('"') for x in text.split(",") if x.strip()]


def _pgsql():
    ver, loaded, files, made, source = ask_one("pgsql", PG_ON)
    if ver < PG_MIN or not files:
        raise Unread("unsupported")
    loaded = "pg_stat_statements" in libraries(loaded)
    if not loaded or not made:
        return _answer("pgsql", [], state="off", restart=not loaded, can_on=True)
    found = ask("pgsql", PG_ROWS)
    if any(f[1] == "<insufficient privilege>" for f in found):
        raise Unread("denied", "rights")
    rows = [_row(db, mask(text, "pgsql"), n, total, longest, sent=sent, bytes=size) for db, text, n, total, longest, sent, size in found]
    ours = os.path.basename(source) == "postgresql.auto.conf"  # someone who put it in postgresql.conf also takes it out there
    since = ask_one("pgsql", PG_SINCE)[0] if ver >= 14 else None
    return _answer("pgsql", rows, restart=ours, can_off=ours, can_clear=bool(rows), since=since)


def read(eng):
    """The state of the recording and the slowest queries of one engine, with the longest total time first."""
    try:
        return {"mariadb": _mariadb, "mysql": _mysql, "pgsql": _pgsql}[eng]()
    except Unread as e:
        return _answer(eng, [], state=e.state, why=e.why)
