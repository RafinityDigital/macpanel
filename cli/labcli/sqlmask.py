"""The shape of an SQL statement without the values in it, so that slow queries can be shown without showing data of customers.

Texts, numbers, and parameters become `?`, comments are dropped (frameworks put addresses and user ids there). Whatever is not understood completely hides the
whole statement: mask() returns None. The panel checks the result once more (internal/databases/slow.go).
"""

import re

TEXT_MAX = 1500  # characters; the cut is made after masking

VERBS = set(
    "SELECT INSERT UPDATE DELETE REPLACE WITH CALL LOAD COPY MERGE TABLE VALUES CREATE ALTER DROP TRUNCATE RENAME OPTIMIZE ANALYZE CHECK REPAIR VACUUM REINDEX CLUSTER REFRESH "
    "EXPLAIN SHOW SET USE DO BEGIN START COMMIT ROLLBACK END SAVEPOINT RELEASE LOCK UNLOCK PREPARE EXECUTE DEALLOCATE DECLARE FETCH CLOSE FLUSH GRANT REVOKE".split()
)

NAME = r"[A-Za-z_][A-Za-z0-9_$]*"
# A quoted name that looks like the name of a table or column is kept. Anything else in quotes can be a value: `Budi Santoso` as a column of a pivot query.
PLAIN = re.compile(rf"{NAME}(?:-{NAME})*\Z")

_NUM = r"(?P<num>(?:[0-9]|\.[0-9])[A-Za-z0-9_.$]*(?:(?<=[eE])[+-][0-9]+)?)"
_TAIL = rf"""
  | (?P<word>{NAME})
  | (?P<space>\s+)
"""


def _mysql(texts):
    """String literals are matched before words: x'41', n'..', _utf8mb4'..'. Without a closing quote nothing matches, and the statement is hidden."""
    return re.compile(
        r"""
    (?P<line>(?:--(?=\s|\Z)|\#)[^\n]*)
  | (?P<block>/\*)
  | (?P<str>(?:[xXbBnN](?=')|_[A-Za-z0-9]+\s*(?=['"]))?(?:"""
        + texts
        + r"""))
  | `(?P<name>(?:[^`]|``)*)`
  | (?P<param>\?)
  | """
        + _NUM
        + _TAIL
        + r"  | (?P<op>[-+*/%=<>!&|^~,.():\[\]{}@])",
        re.X | re.S,
    )


MY = _mysql(r"""'[^'\\]*(?:(?:\\.|'')[^'\\]*)*'|"[^"\\]*(?:(?:\\.|"")[^"\\]*)*\x22""")
MY_PLAIN = _mysql(r"""'[^']*(?:''[^']*)*'|"[^"]*(?:""[^"]*)*\x22""")  # with NO_BACKSLASH_ESCAPES, where 'C:\' is a complete string
PG = re.compile(
    r"""
    (?P<line>--[^\n]*)
  | (?P<block>/\*)
  | (?P<str>[eE]'[^'\\]*(?:(?:\\.|'')[^'\\]*)*'|(?:[xXbBnN]|[uU]&)?'[^']*(?:''[^']*)*'|(?P<tag>\$(?:[A-Za-z_][A-Za-z0-9_]*)?\$).*?(?P=tag))
  | "(?P<name>(?:[^"]|"")*)"
  | (?P<param>\$[0-9]+|\?)
  | """
    + _NUM
    + _TAIL
    + r"  | (?P<op>[-+*/%=<>!&|^~,.():\[\]{}@\#])",
    re.X | re.S,
)
MARK = re.compile(r"/\*|\*/")

LIST = r"\(\s*(?:\?|\.\.\.)(?:\s*,\s*(?:\?|\.\.\.))*\s*\)"
SIGN = re.compile(r"([=(,<>]\s*)[-+]\s*\?")
IN = re.compile(rf"\bIN\s*{LIST}", re.I)
ROW = re.compile(rf"\b(VALUES?)\s*{LIST}(?:\s*,\s*{LIST})*", re.I)
ROWS = re.compile(r"\b(VALUES?)\s*(\((?:[^()]|\([^()]*\))*\))(?:\s*,\s*\2)+", re.I)
FIRST = re.compile(r"[(\s]*([A-Za-z]+)")
LEAK = re.compile(r"'|(?<![A-Za-z0-9_$])[0-9]|[^\x20-\x7e]")  # same rule as valueLeft in internal/databases/slow.go


def _after_comment(text, at, nested):
    """Position after the comment that starts at `at`; -1 when it does not end. PostgreSQL comments can be nested."""
    if not nested:
        end = text.find("*/", at + 2)
        return end + 2 if end >= 0 else -1
    depth = 0
    for m in MARK.finditer(text, at):
        depth += 1 if m.group() == "/*" else -1
        if not depth:
            return m.end()
    return -1


def _shape(text, lexer):
    out, at, quote = [], 0, '"' if lexer is PG else "`"
    while at < len(text):
        m = lexer.match(text, at)
        if not m:
            return None  # an open quote, a backslash, a `;` in the middle, or a character that belongs inside quotes
        at, kind, tok = m.end(), m.lastgroup, m.group()
        if kind == "block":
            at = _after_comment(text, m.start(), lexer is PG)
            if at < 0:
                return None
            out.append(" ")
        elif kind in ("line", "space"):
            out.append(" ")
        elif kind in ("word", "op"):
            out.append("?" if tok.upper() in ("TRUE", "FALSE") else tok)
        elif kind == "name":
            out.append(quote + (m.group("name") if PLAIN.match(m.group("name")) else "?") + quote)
        else:
            out.append("?")
    s = re.sub(r"\s+", " ", "".join(out)).strip()
    s = IN.sub("IN (...)", SIGN.sub(r"\1?", s))
    return ROWS.sub(r"\1 \2", ROW.sub(r"\1 (...)", s))


def mask(text, eng):
    """The statement with every value replaced by `?`, or None when the whole text has to stay hidden."""
    text = text.strip()
    while text.endswith(";"):
        text = text[:-1].rstrip()
    out = _shape(text, PG if eng == "pgsql" else MY)
    if out and eng != "pgsql" and "\\" in text:
        other = _shape(text, MY_PLAIN)  # what a backslash means depends on a setting of the connection, which is not in the log
        if other is not None and other != out:
            return None
    first = FIRST.match(out or "")
    if not first or first.group(1).upper() not in VERBS or LEAK.search(out):
        return None
    return out if len(out) <= TEXT_MAX else out[: TEXT_MAX - 3].rstrip() + "..."
