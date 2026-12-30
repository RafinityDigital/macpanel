"""The record of the test copies (previewrec.py): names, damage, the folder of a copy, how long its outgoing connections may stay open,
and when somebody last opened it."""

import json

import pytest
from labcli import core, preview, previewrec

MARK = "ab" * 6  # a token of a copy


@pytest.fixture
def rec(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "APPS_DIR", tmp_path / "www")
    monkeypatch.setattr(core, "SITES", tmp_path / "sites")
    monkeypatch.setattr(core, "OPS", tmp_path / "server")
    monkeypatch.setattr(previewrec, "DIR", tmp_path / "server/preview")
    previewrec.DIR.mkdir(parents=True)
    core.APPS_DIR.mkdir()
    return previewrec


def put(rec, **copies):
    with rec.change() as d:
        d["copies"].update({n.replace("_", "-"): {"parent": "toko", "branch": "b", **c} for n, c in copies.items()})


@pytest.mark.parametrize(
    ("site", "branch", "taken", "want"),
    [
        ("toko", "feature/Login_Baru#12", (), "toko-feature-login-baru-12"),
        ("toko", "feature-login", ("toko-feature-login",), "toko-feature-login-7080"),
        ("toko", "日本語", (), "toko-469f"),
        ("toko-kue-ibu-sari-bandung", "feature/login", (), "toko-kue-ibu-s-feature-lo-626b"),
    ],
)
def test_addresses(rec, site, branch, taken, want):
    n = rec.address(site, branch, lambda x: x in taken)
    assert n == want and len(n) <= 30 and rec.NAME.fullmatch(n)


def test_branches(rec):
    assert all(rec.branch_ok(b) for b in ("main", "feature/Login_Baru#12", "fix/ongkir@2", "日本語"))
    assert not any(rec.branch_ok(b) for b in ("", "-force", "--upload-pack=x", "a..b", "a b", "@", "a\nb", "x.lock", "a" * 201))


@pytest.mark.parametrize(
    "text",
    [
        "",
        "{",
        "[]",
        '{"version": 2, "limits": {}, "sites": {}, "copies": {}}',
        '{"version": 1, "limits": {}, "sites": {}, "copies": {"../x": {"parent": "a", "branch": "b"}}}',
        '{"version": 1, "limits": {}, "sites": {}, "copies": {"a": {}}}',
    ],
)
def test_a_damaged_record_is_never_read_as_empty(rec, text):
    rec.file().write_text(text)
    with pytest.raises(rec.Damaged):
        rec.load()
    with pytest.raises(SystemExit), rec.change():
        pass
    assert rec.file().read_text() == text


def test_a_copy_is_still_one_when_the_record_is_damaged(rec):
    put(rec, toko_b={})
    (rec.DIR / "toko-b").mkdir()
    rec.file().write_text("{")
    assert rec.is_copy("toko-b") and not rec.is_copy("toko")


def test_a_late_write_does_not_bring_a_copy_back(rec):
    assert rec.update("toko-b", state="ok") == {} and json.loads(rec.file().read_text())["copies"] == {}
    assert rec.file().stat().st_mode & 0o777 == 0o600


def test_only_the_folder_with_the_mark_is_the_one_of_a_copy(rec, tmp_path):
    c = {"token": MARK}
    d = rec.folder("toko-b")
    assert rec.not_ours("toko-b", c)
    (d / ".git").mkdir(parents=True)
    assert rec.not_ours("toko-b", c)
    rec.own(d, MARK)
    assert rec.not_ours("toko-b", c) == ""
    assert rec.not_ours("toko-b", {"token": "cd" * 6}) and rec.not_ours("toko-b", {}) and rec.not_ours("toko-b", {"token": ""})
    real = tmp_path / "lain"
    d.rename(real)
    d.symlink_to(real)
    assert rec.not_ours("toko-b", c), "a link"


def test_leftovers_need_the_token(rec):
    for x in (f".toko-b.{MARK}.new", ".toko-b.ffffffffffff.new", f".toko-b-c.{MARK}.new", "toko"):
        (core.APPS_DIR / x).mkdir()
    assert [p.name for p in rec.leftovers("toko-b", MARK)] == [f".toko-b.{MARK}.new"]
    assert rec.leftovers("toko-b", "") == rec.leftovers("toko-b", "*") == rec.leftovers("*", MARK) == []


T = 1_800_000_000


@pytest.mark.parametrize(
    ("since", "until", "want"),
    [
        (T - 60, T + 3540, 3540),
        (T - 60, T, 0),
        (0, 0, 0),
        (T, -1, -1),
        (T + 600, T + 4200, 0),  # the clock was put back
        (T - 60, T + 9 * 3600, 0),  # longer than can be chosen
        (T, str(T + 60), 0),
        (T, True, 0),
        (None, T + 60, 0),
        (T, None, 0),
        (T, T + 60.5, 0),
    ],
)
def test_how_long_the_box_may_be_open(rec, since, until, want):
    assert rec.net_left({"net_from": since, "net_until": until}, now=T) == want
    assert rec.net_left({}, now=T) == 0


@pytest.mark.parametrize(
    ("ip", "agent", "counts"),
    [("127.0.0.1", "panel-probe", False), ("::1", "panel-probe", False), ("127.0.0.1", "Mozilla/5.0", True), ("203.0.113.9", "panel-probe", True)],
)
def test_only_the_checks_of_this_mac_are_no_visit(tmp_path, monkeypatch, ip, agent, counts):
    monkeypatch.setattr(preview, "LOG_DIR", tmp_path)
    (tmp_path / "toko-b.log").write_text(f'{ip} - - [30/Dec/2026:10:00:00 +0700] "GET / HTTP/2.0" 200 10 "-" "{agent}"\n')
    assert bool(preview.last_opened("toko-b")) is counts
