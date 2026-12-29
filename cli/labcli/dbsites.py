"""Which active sites use a database engine, from the settings in their own project folder. Only names of sites come out, never what is in those files."""

import re
from urllib.parse import urlsplit

from labcli import core, siteroots
from labcli.dbcfg import DBPORT
from labcli.laravelsetup import LOCAL, read, value
from labcli.projects import META

WP_HOST = re.compile(r"""^\s*define\(\s*['"]DB_HOST['"]\s*,\s*['"]([^'"\n]*)['"]""", re.M)
KIND = {"pgsql": "pgsql", "postgres": "pgsql", "postgresql": "pgsql", "mysql": "mysql", "mysql2": "mysql", "mariadb": "mysql"}


def _engine(kind, host, port):
    if host not in ("", *LOCAL) and not host.startswith("/"):
        return ""  # a server on another computer
    if KIND.get(kind) == "mysql":  # both speak the same protocol; only the port tells them apart
        return "mysql" if str(port) == str(DBPORT["mysql"]) else "mariadb"
    return KIND.get(kind, "")


def engine_of(folder):
    """Engine that the project in this folder connects to; "" when it does not say."""
    env = read(folder / ".env")
    url = value(env, "DATABASE_URL") or value(env, "DB_URL")
    if url:
        try:
            u = urlsplit(url)
            return _engine(u.scheme.split("+")[0], u.hostname or "", u.port or "")
        except ValueError:
            return ""
    if conn := value(env, "DB_CONNECTION"):
        return _engine(conn, value(env, "DB_HOST"), value(env, "DB_PORT"))
    if m := WP_HOST.search(read(folder / "wp-config.php")):
        host, _, port = m.group(1).partition(":")
        return _engine("mysql", host, port)
    return ""


def using(eng):
    """Names of the active sites that use this engine."""
    folders = {s["name"]: s["dir"] for s in siteroots.every()}
    out = []
    for conf in sorted(core.SITES.glob("*.conf")):
        name = conf.name[: -len(".conf")]
        folder = folders.get(name)
        if folder is None and (core.APPS_DIR / name / META).exists():  # an app with its own process; nginx only forwards to it
            folder = core.APPS_DIR / name
        if folder and engine_of(folder) == eng:
            out.append(name)
    return out
