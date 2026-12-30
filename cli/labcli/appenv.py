"""The .env file of an app: how a value is read and written, and the small program that starts an app with them.

A Go binary, and many Python and Node apps, never read .env themselves. launchd starts such an app as `python3 -I appenv.py <file> <program> [arguments]`: this
reads the file and becomes the program, so the values are never in the definition of the worker, which every user of this Mac can read. A change in .env
counts from the next restart, and what the worker sets itself (PORT, HOST) wins, as in every dotenv library.

taskhist.py copies this file to ~/.config/macminiops, next to taskrun.sh and for the same reason. Standard library only, and it must stay readable for Python 3.9.
"""

import os
import re
import sys

LINE = re.compile(r"""^[ \t]*(?:export[ \t]+)?(?P<name>[A-Za-z_][A-Za-z0-9_.]*)[ \t]*=[ \t]*(?:'(?P<raw>[^']*)'|"(?P<esc>(?:\\.|[^"\\])*)"|`(?P<tick>[^`]*)`|(?P<bare>[^\n]*))""", re.M | re.S)
REF = re.compile(r"(\\?)\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
ESCAPES = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\", "$": "$"}
PLAIN = re.compile(r"[A-Za-z0-9_./:@+-]*")
MAX = 1 << 20
# What /usr/bin/python3 adds to the environment on its way to the real Python. The app must not get those.
NOT_OURS = ("SDKROOT", "CPATH", "LIBRARY_PATH", "MANPATH", "LC_CTYPE", "__PYVENV_LAUNCHER__")


class Unwritable(ValueError):
    """No way of quoting this value is read back the same."""


def spans(text):
    """[(name, start, end)] of every active line; a value in quotes can go on for several lines."""
    return [(m["name"], m.start(), m.end()) for m in LINE.finditer(text)]


def parse(text, env=()):
    """{name: value}, the last one counts. `${NAME}` is filled in from `env` and the lines above, except in single quotes; an unknown name stays as it is."""
    out, env = {}, dict(env)

    def filled(s):
        return REF.sub(lambda m: m[0] if m[1] else env.get(m[2], out.get(m[2], m[0])), s)

    for m in LINE.finditer(text.replace("\r\n", "\n").lstrip("\ufeff")):
        if m["esc"] is not None:
            v = re.sub(r"\\(.)", lambda e: ESCAPES.get(e[1], e[0]), filled(m["esc"]), flags=re.S)
        elif m["bare"] is not None:
            v = filled(re.split(r"(?:^|\s)#", m["bare"], maxsplit=1)[0].strip())
        else:
            v = m["raw"] if m["raw"] is not None else m["tick"]
        out[m["name"]] = v
    return out


def quoted(value, kind):
    """The value as it goes behind `=`, for the app of this kind (projects.KINDS). Next.js reads the file itself and fills in every $NAME, in any quotes; the dotenv
    library of Node keeps a backslash in front of a quote, so there the kind of quotes has to fit the value."""
    if PLAIN.fullmatch(value):
        return value
    node = kind in ("node", "nextjs")
    text = value.replace("$", "\\$") if kind == "nextjs" else value
    if "'" not in value and (node or not value.endswith("\\")):
        return f"'{text}'"
    if not node:
        return '"' + re.sub(r'([\\"$])', r"\\\1", value) + '"'
    if '"' not in value and not re.search(r"[\\$]", value):
        return f'"{text}"'
    if "`" in value:
        raise Unwritable
    return f"`{text}`"


def main(argv):
    file, cmd = argv[0], argv[1:]
    env = {k: v for k, v in os.environ.items() if k not in NOT_OURS}
    try:
        with open(file, encoding="utf-8", errors="surrogateescape") as f:
            env = {**parse(f.read(MAX), env), **env}
    except FileNotFoundError:
        pass
    except OSError as e:  # an external disk that this Python may not read: the app can still have a way of its own
        print(f"MacPanel: {file} tidak terbaca ({e.strerror})", flush=True)
    try:
        os.execvpe(cmd[0], cmd, env)
    except (OSError, ValueError) as e:  # ValueError: a NUL in the file
        print(f"MacPanel: {cmd[0]} tidak bisa dijalankan ({e})", flush=True)
        return 127


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
