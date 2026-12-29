"""The introduction page in site/ (GitHub Pages): no missing picture, link or heading, nothing loaded from another site, the same commands as the README, and the same
content in both languages. Reads files only, no internet."""

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from labcli.cli import build_parser
from test_docs import problem

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
PAGES = {"en": SITE / "index.html", "id": SITE / "id/index.html"}
REPO = "https://github.com/RafinityDigital/macpanel"
HOME = "https://rafinitydigital.github.io/macpanel/"
CSS = (SITE / "style.css").read_text()


class Page(HTMLParser):
    """Tags with their attributes, and the text of every command. What is inside a comment (the place for the video) does not count."""

    def __init__(self, path):
        super().__init__()
        self.path, self.tags, self.commands, self._pre = path, [], [], False
        self.feed(path.read_text())

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag == "pre":
            self._pre = True
            self.commands.append("")
        elif tag == "span" and self._pre and self.commands[-1]:
            self.commands[-1] += "\n"

    def handle_endtag(self, tag):
        self._pre = self._pre and tag != "pre"

    def handle_data(self, data):
        if self._pre:
            self.commands[-1] += data

    def loads(self):
        """Every address that the browser fetches by itself."""
        for tag, a in self.tags:
            if tag == "link" and a["rel"] not in ("canonical", "alternate"):
                yield a["href"]
            yield from (a[k] for k in ("src", "srcset", "poster", "data") if a.get(k))

    def links(self):
        return [a["href"] for tag, a in self.tags if tag == "a"]

    def ids(self):
        return [a["id"] for _, a in self.tags if "id" in a]


DOCS = {lang: Page(p) for lang, p in PAGES.items()}
both = pytest.mark.parametrize("lang", PAGES)


def webp_size(path):
    b = path.read_bytes()
    assert b[:4] == b"RIFF" and b[8:12] == b"WEBP", path
    if b[12:16] == b"VP8X":
        return int.from_bytes(b[24:27], "little") + 1, int.from_bytes(b[27:30], "little") + 1
    if b[12:16] == b"VP8L":
        n = int.from_bytes(b[21:25], "little")
        return (n & 0x3FFF) + 1, (n >> 14 & 0x3FFF) + 1
    return int.from_bytes(b[26:28], "little") & 0x3FFF, int.from_bytes(b[28:30], "little") & 0x3FFF


def slugs(md):
    """The addresses that GitHub gives to the headings of a document."""
    heads = re.findall(r"^#+ (.+)$", re.sub(r"^```.*?^```", "", md.read_text(), flags=re.S | re.M), flags=re.M)
    return {re.sub(r"[^\w\- ]", "", h.lower()).strip().replace(" ", "-") for h in heads}


@both
def test_files_and_headings_exist(lang):
    page = DOCS[lang]
    here = page.path.parent
    local = [x for x in [*page.loads(), *page.links()] if not x.startswith("https://")]
    # Relative, because the page lives in /macpanel/ and also has to open from the disk. A folder instead of index.html would show a file list there.
    assert [x for x in local if re.match(r"/|[a-z]+:", x) or not (x.startswith("#") or (here / x.split("#")[0]).is_file())] == []
    assert [x for x in local if x.startswith("#") and x[1:] not in page.ids()] == []
    assert len(page.ids()) == len(set(page.ids()))


@both
def test_nothing_comes_from_another_site(lang):
    page = DOCS[lang]
    assert [x for x in page.loads() if ":" in x or x.startswith("//")] == []
    assert [t for t, _ in page.tags if t in ("script", "iframe", "form", "object", "embed")] == []
    assert [k for _, a in page.tags for k in a if k.startswith("on")] == []


def test_style_uses_its_own_fonts():
    urls = re.findall(r"url\(\"?([^)\"]+)", CSS)
    assert urls and [u for u in urls if not (SITE / u).is_file()] == []
    assert "@import" not in CSS


@both
def test_pictures_have_their_real_size_and_a_description(lang):
    page = DOCS[lang]
    shots = [(a.get("src") or a.get("srcset"), a) for tag, a in page.tags if tag in ("img", "source") and (a.get("src") or a.get("srcset")).endswith(".webp")]
    assert shots and [x for x, a in shots if (int(a["width"]), int(a["height"])) != webp_size(page.path.parent / x)] == []
    assert [a for tag, a in page.tags if tag == "img" and ("alt" not in a or not a.get("width") or not a.get("height"))] == []


def test_every_picture_is_used():
    used = {(p.path.parent / x).resolve() for p in DOCS.values() for x in p.loads()}
    assert [str(f.relative_to(SITE)) for f in (SITE / "img").rglob("*.*") if f.resolve() not in used] == []


@both
def test_links_to_the_repository_exist(lang):
    wrong = []
    for url in DOCS[lang].links():
        if m := re.fullmatch(re.escape(REPO) + r"/blob/stable/([^#]+)(?:#(.+))?", url):
            f = ROOT / m[1]
            if not f.is_file() or (m[2] and m[2] not in slugs(f)):
                wrong.append(url)
        elif url.startswith(REPO) and url[len(REPO) :] not in ("", "/issues", "/security/advisories/new"):
            wrong.append(url)
    assert wrong == []


@both
def test_commands_are_the_real_ones(lang):
    one, read, dry, remove = DOCS[lang].commands
    readme = re.findall(r"^```sh\n(.*?)\n```", (ROOT / "README.md").read_text(), flags=re.S | re.M)
    assert one in readme and one.startswith("/bin/bash -c ")
    assert read in readme
    assert dry == "bash get.sh --dry-run" and "--dry-run)" in (ROOT / "get.sh").read_text()
    assert remove.startswith("macpanel uninstall ") and problem(remove, build_parser()) is None


def test_both_languages_have_the_same_content():
    en, id_ = DOCS["en"], DOCS["id"]
    assert [t for t, _ in en.tags] == [t for t, _ in id_.tags]
    assert en.ids() == id_.ids()
    assert [c.replace(" --lang en", "") for c in en.commands] == id_.commands
    assert [x.replace("img/en/", "img/id/") for x in en.loads()] == [x.removeprefix("../") for x in id_.loads()]
    for lang, p in DOCS.items():
        assert p.tags[0] == ("html", {"lang": lang})
        assert {(a["rel"], a.get("hreflang"), a["href"]) for t, a in p.tags if t == "link" and a["rel"] in ("canonical", "alternate")} == {
            ("canonical", None, HOME + ("" if lang == "en" else "id/")),
            ("alternate", "en", HOME),
            ("alternate", "id", HOME + "id/"),
        }


def test_looks_like_the_panel():
    """The colors are those of Studio, the default style. A color that changes there has to change here too."""
    skins = (ROOT / "ui/src/skins.css").read_text()
    light, dark = CSS.split("@media (prefers-color-scheme: dark)", 1)
    for theme, mine in (("light", light), ("dark", dark.split("}")[0])):
        block = skins.split(f'html[data-skin="studio"][data-theme="{theme}"] {{', 1)[1].split("}")[0]
        want, have = (dict(re.findall(r"(--[\w-]+): ([^;]+);", x)) for x in (block, mine))
        shared = have.keys() & want.keys()
        assert len(shared) >= 14
        assert {k: have[k] for k in shared} == {k: want[k] for k in shared}
    for name in ("favicon.svg", "icon-180.png"):
        assert (SITE / name).read_bytes() == (ROOT / "ui/public" / name).read_bytes()


def test_no_dash_as_punctuation():
    texts = [*PAGES.values(), SITE / "video/NASKAH.md"]
    assert [str(p.relative_to(ROOT)) for p in texts if re.search("[\u2013\u2014]", p.read_text())] == []
