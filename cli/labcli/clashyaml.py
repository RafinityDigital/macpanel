"""Small YAML reader for one purpose: getting the `proxies` list out of an UNTRUSTED Clash file.

Plain Python has no YAML and the panel installs no extra packages. Only what Clash files use in that part is supported: block lists and maps, the
[..] and {..} forms, plain or quoted text, comments, and JSON. Anchors, aliases, merge keys, text blocks (| >), tags other than text, and duplicate
keys are REJECTED, not guessed. Other parts of the file (dns, tun, rules, ...) are never read.
No objects are created other than dict, list and str. Error messages only give the line number, never the content.
"""

import json
import re

MAX_DEPTH = 12


class YamlError(ValueError):
    def __init__(self, line, why):
        super().__init__(f"baris {line}: {why}")
        self.line = line


class Plain(str):
    """Text without quotes, kept as it is: `0123` stays "0123" and does not become an octal number."""

    __slots__ = ()


_TOP = re.compile(r"""^(?:proxies|"proxies"|'proxies')[ \t]*:(?=[ \t\r\n]|$)""", re.M)
_ITEM = re.compile(r"""^[ \t]*-[ \t]+(?:\{|["']?[a-z-]+["']?[ \t]*:(?:[ \t]|\r?$))|^(?:type|server)[ \t]*:[ \t]""", re.M)
_SPACE = re.compile(r"[ \t]*")
_COMMENT = re.compile(r"#[^\n]*")
_KEY_END = re.compile(r"[ \t]*:(?=[ \t\n]|$)")
_PLAIN_BLOCK = re.compile(r"(?:[^\n#:]|:(?![ \t\n]|$)|(?<![ \t])#)+")
_PLAIN_FLOW = re.compile(r"(?:[^\n#:,\[\]{}]|:(?![ \t\n,\[\]{}]|$)|(?<![ \t])#)+")
_STR_TAG = re.compile(r"!(?:<str>|<tag:yaml\.org,2002:str>|!str)?(?=[ \t])")
_ESC = {"0": "\0", "a": "\a", "b": "\b", "t": "\t", "\t": "\t", "n": "\n", "v": "\v", "f": "\f", "r": "\r", "e": "\x1b", " ": " ", '"': '"', "/": "/", "\\": "\\", "N": "\x85", "_": "\xa0", "L": "\u2028", "P": "\u2029"}  # fmt: skip
_RUN = re.compile(r"""[^'"\\\n]+""")
_SURROGATE = re.compile("[\ud800-\udfff]")
_DOC = re.compile(r"(?:---|\.\.\.)(?=[ \t\n]|$)")
_HEX = {"x": 2, "u": 4, "U": 8}


class _Reader:
    def __init__(self, text, pos=0):
        self.s, self.i, self.n = text, pos, len(text)

    def fail(self, why):
        raise YamlError(self.s.count("\n", 0, self.i) + 1, why)

    def peek(self):
        return self.s[self.i] if self.i < self.n else ""

    def col(self):
        return self.i - (self.s.rfind("\n", 0, self.i) + 1)

    def inline(self):
        """Skip spaces and comments on this line. True when the line has ended."""
        self.i = _SPACE.match(self.s, self.i).end()
        if self.peek() == "#" and (self.i == 0 or self.s[self.i - 1] in " \t\n"):
            self.i = _COMMENT.match(self.s, self.i).end()
        return self.peek() in ("", "\n")

    def next_line(self):
        """Go to the next content; return its column, or -1 when the text or document ends. Stays put when already at the start of the content of a line."""
        while self.inline():
            if self.i >= self.n:
                return -1
            self.i += 1
        c = self.col()
        if "\t" in self.s[self.i - c : self.i]:
            self.fail("indentasi memakai tab")
        if c == 0 and _DOC.match(self.s, self.i):
            return -1
        return c

    # ---- skalar

    def quoted(self):
        q = self.peek()
        out, self.i = [], self.i + 1
        while True:
            m = _RUN.match(self.s, self.i)
            if m:
                out.append(m.group())
                self.i = m.end()
            c = self.peek()
            if c == "":
                self.fail("tanda kutip tidak ditutup")
            if c == "\n":
                self.fail("teks berkutip lebih dari satu baris tidak didukung")
            self.i += 1
            if c == q:
                if q == "'" and self.peek() == "'":
                    self.i += 1
                    out.append("'")
                    continue
                v = "".join(out)
                return v.encode("utf-16", "surrogatepass").decode("utf-16", "replace") if _SURROGATE.search(v) else v  # JSON-style surrogate pairs
            if c == "\\" and q == '"':
                e = self.peek()
                self.i += 1
                if e in _HEX:
                    h = self.s[self.i : self.i + _HEX[e]]
                    if len(h) != _HEX[e] or not re.fullmatch(r"[0-9A-Fa-f]+", h) or int(h, 16) > 0x10FFFF:
                        self.fail("escape tidak valid")
                    self.i += _HEX[e]
                    out.append(chr(int(h, 16)))
                elif e in _ESC:
                    out.append(_ESC[e])
                else:
                    self.fail("escape tidak valid")
            else:
                out.append(c)

    def scalar(self, flow):
        m = _STR_TAG.match(self.s, self.i)
        if m:
            self.i = _SPACE.match(self.s, m.end()).end()
        c = self.peek()
        if c and c in "'\"":
            return self.quoted()
        if c and c in "&*!|>%@`" or (c and c in "-?" and self.s[self.i + 1 : self.i + 2] in ("", " ", "\t", "\n")):
            self.fail("anchor, alias, tag, atau blok teks tidak didukung")
        m = (_PLAIN_FLOW if flow else _PLAIN_BLOCK).match(self.s, self.i)
        if not m:
            return Plain("")
        self.i = m.end()
        return Plain(m.group().rstrip(" \t"))

    # ---- the [..] and {..} forms

    def flow_gap(self):
        while self.inline() and self.i < self.n:
            self.i += 1

    def flow(self, depth):
        if depth > MAX_DEPTH:
            self.fail("terlalu dalam")
        c = self.peek()
        if c not in ("[", "{"):
            return self.scalar(True)
        end, out = ("]", []) if c == "[" else ("}", {})
        self.i += 1
        while True:
            self.flow_gap()
            if self.peek() == end:
                self.i += 1
                return out
            if self.peek() in ("", ",", "]", "}"):
                self.fail("daftar atau peta tidak ditutup")
            if end == "]":
                out.append(self.flow(depth + 1))
            else:
                quoted = self.peek() in ("'", '"')
                k = self.scalar(True)
                self.flow_gap()
                v = None
                if self.peek() == ":" and (quoted or self.s[self.i + 1 : self.i + 2] in ("", " ", "\t", "\n", ",", "[", "]", "{", "}")):
                    self.i += 1
                    self.flow_gap()
                    v = Plain("") if self.peek() in (",", "}") else self.flow(depth + 1)
                self.put(out, k, v)
            self.flow_gap()
            if self.peek() == ",":
                self.i += 1
            elif self.peek() != end:
                self.fail("pemisah koma hilang")

    # ---- block form

    def put(self, d, k, v):
        if k == "<<":
            self.fail("anchor, alias, tag, atau blok teks tidak didukung")
        if k in d:
            self.fail("kunci ganda")
        d[str(k)] = v

    def line_end(self):
        if not self.inline():
            self.fail("isi tidak dikenali di akhir baris")

    def dash(self):
        return self.peek() == "-" and self.s[self.i + 1 : self.i + 2] in ("", " ", "\t", "\n")

    def value(self, col, depth):
        """The value after `key:` in the map at column `col`."""
        if not self.inline():
            v = self.flow(depth) if self.peek() in ("[", "{") else self.scalar(False)
            self.line_end()
            c = self.next_line()
            if c > col:
                self.fail("teks lebih dari satu baris tidak didukung")
            return v
        c = self.next_line()
        if c > col or (c == col and self.dash()):
            return self.block(c, depth)
        return Plain("")

    def block(self, col, depth):
        if depth > MAX_DEPTH:
            self.fail("terlalu dalam")
        if self.dash():
            return self.seq(col, depth)
        if self.peek() not in ("[", "{"):
            start = self.i
            k = self.scalar(False)
            m = _KEY_END.match(self.s, self.i)
            if m:
                return self.map(col, depth, k, m.end())
            self.i = start
        v = self.flow(depth) if self.peek() in ("[", "{") else self.scalar(False)
        self.line_end()
        if self.next_line() > col:
            self.fail("teks lebih dari satu baris tidak didukung")
        return v

    def seq(self, col, depth):
        out = []
        while True:
            self.i += 1
            if self.inline():
                c = self.next_line()
                out.append(self.block(c, depth + 1) if c > col else Plain(""))
            else:
                out.append(self.block(self.col(), depth + 1))
            c = self.next_line()
            if c < col or (c == col and not self.dash()):
                return out
            if c != col:
                self.fail("indentasi tidak rata")

    def map(self, col, depth, k, after):
        out = {}
        while True:
            self.i = after
            self.put(out, k, self.value(col, depth + 1))
            c = self.next_line()
            if c < col or (c == col and self.dash()):
                return out
            if c != col:
                self.fail("indentasi tidak rata")
            k = self.scalar(False)
            m = _KEY_END.match(self.s, self.i)
            if not m:
                self.fail("tanda titik dua hilang")
            after = m.end()


def looks_like(text):
    """Is this text a Clash file (or a piece of a proxies list), and not a list of links?"""
    head = text.lstrip("\ufeff \t\r\n")
    return bool(_TOP.search(text)) or head[:1] in ("{", "[") or bool(_ITEM.search(text))


def read_proxies(text):
    """The content of `proxies:` as a list. Accepts a full file, only the list, only one account, or JSON. Raises YamlError when it is not readable."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    got = None
    if text.lstrip()[:1] in ("{", "["):
        try:
            got = json.loads(text)
        except (ValueError, RecursionError):
            got = None
    if got is None:
        tops = [] if text.lstrip()[:1] in ("{", "[") else list(_TOP.finditer(text))
        if len(tops) > 1:
            raise YamlError(text.count("\n", 0, tops[1].start()) + 1, "kunci ganda")
        r = _Reader(text, tops[0].end() if tops else 0)
        if tops:
            got = {"proxies": r.value(0, 1)}
        else:
            c = r.next_line()
            if c == -1 and r.s.startswith("---", r.i):
                r.i += 3
                c = r.next_line()
            got = r.block(c, 1) if c >= 0 else []
            if r.next_line() != -1:
                r.fail("isi tidak dikenali di akhir baris")
    if isinstance(got, dict):
        got = got["proxies"] if "proxies" in got else [got] if "type" in got and "server" in got else None
    if isinstance(got, str) and got in ("", "~", "null"):
        got = []
    if not isinstance(got, list):
        raise YamlError(1, "daftar proxies tidak ditemukan")
    return got
