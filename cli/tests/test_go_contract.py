"""Daftar dan batas yang ditulis dua kali, di panel (Go, UI) dan di lab (Python, bash), harus sama. Panel menolak lebih dulu dan lab menolak lagi,
jadi beda satu nama atau satu angka berarti aksi yang tampak diterima lalu gagal, atau yang lolos di satu pintu saja.
Sejarahnya: nama situs 31-40 huruf diterima panel tetapi ditolak `lab deploy` dan `lab public`.
"""

import re
from pathlib import Path

import pytest
from labcli import apache, core, firewall, nginx, projects

REPO = Path(__file__).resolve().parents[2]


def source(path, pattern):
    m = re.search(pattern, (REPO / path).read_text(), re.S)
    assert m, f"{path}: pola {pattern!r} tidak ditemukan lagi; sesuaikan tes ini, jangan dihapus"
    return m.group(1)


def names(path, pattern):
    return set(re.findall(r'"([a-z0-9-]+)"', source(path, pattern)))


def ports(path, pattern):
    return {int(n) for n in re.findall(r"\b(\d{2,5})\b", source(path, pattern))}


def test_protected_and_reserved_site_names():
    protected = names("internal/core/runner.go", r"var ProtectedSites = map\[string\]bool\{(.*?)\}")
    reserved = names("internal/sites/install.go", r"var ReservedNames = map\[string\]bool\{(.*?)\}")
    assert protected == core.PROTECTED
    assert protected | reserved == projects.RESERVED


def test_firewall_guards_the_same_ports():
    helper = "internal/fwhelper/fwhelper.go"
    assert ports(helper, r"ProtectedAny\s*=\s*map\[int\]string\{(\d+):") == set(firewall.PROTECTED)
    assert ports(helper, r"ProtectedNone = map\[int\]string\{(.*?)\n\t\}") == set(firewall.PROTECTED_NONE)
    assert int(source(helper, r"\nconst Version = (\d+)")) == firewall.HELPER_VERSION


SITE = r"[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?"
NEW = r"[a-z0-9]([a-z0-9-]{0,28}[a-z0-9])?"


@pytest.mark.parametrize(
    "path,pattern,want",
    [
        ("internal/core/runner.go", r"var SiteRE = regexp\.MustCompile\(`\^(.*?)\$`\)", SITE),
        ("internal/sites/access.go", r"var aliasLabel = regexp\.MustCompile\(`\^(.*?)\$`\)", SITE),
        ("cli/addsite.sh", r"valid_name\(\) \{ \[\[ \"\$1\" =~ \^(.*?)\$ \]\]", SITE),
        ("internal/sites/install.go", r"var newSiteRE = regexp\.MustCompile\(`\^(.*?)\$`\)", NEW),
        ("ui/src/pages/Installer.tsx", r'const NAME = "(.*?)";', NEW),
    ],
)
def test_site_name_rules(path, pattern, want):
    assert source(path, pattern).replace(r"\\-", "-") == want  # atribut `pattern` di browser meminta tanda hubung di-escape


def test_site_name_rules_in_lab():
    assert nginx.LABEL == SITE and apache.NAME_RE.pattern == f"^{SITE}\\Z"
    assert projects.new_name.__defaults__[1] == NEW
    for ok in ("toko", "a", "my-site", "a1", "x" * 40):
        assert re.fullmatch(nginx.LABEL, ok), ok
    for bad in ("", "-a", "a-", "UP", "a_b", "a.b", "a b", "x" * 41, "../etc", "a;b", "toko\n"):
        assert not re.fullmatch(nginx.LABEL, bad), bad
