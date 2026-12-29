"""macpanel sys folder: only folders below the allowed ones, sizes counted once, and nothing changed."""

import os

import pytest
from labcli import diskfolder as D


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "rumah"
    h.mkdir()
    monkeypatch.setattr(D, "HOME", h)
    monkeypatch.setattr(D, "TOPS", (h,))
    monkeypatch.setattr(D, "opened", lambda apps: dict.fromkeys(apps, 77))
    return h


def test_only_below_the_allowed_folders(home, tmp_path):
    (tmp_path / "luar").mkdir()
    (home / "pintu").symlink_to(tmp_path / "luar")
    (home / "a").mkdir()
    assert D.resolve("~") == home and D.resolve("~/a") == home / "a"
    for bad in (str(tmp_path / "luar"), "~/pintu", "~/../luar", "/etc", "~/tidak-ada", "~/a\nb"):
        with pytest.raises(SystemExit):
            D.resolve(bad)


def test_sizes_order_and_a_file_with_two_names(home):
    (home / "besar").mkdir()
    (home / "besar/x").write_bytes(b"x" * 300_000)
    os.link(home / "besar/x", home / "besar/y")
    (home / "kecil.txt").write_text("a")
    (home / "Alat.app").mkdir()
    os.utime(home / "besar/x", (1000, 1000))
    got = D.look(home)
    rows = {r["name"]: r for r in got["rows"]}
    assert got["rows"][0]["name"] == "besar" and 300_000 <= rows["besar"]["bytes"] < 600_000
    assert (rows["besar"]["files"], rows["besar"]["changed"], rows["besar"]["dir"]) == (2, 1000, True)
    assert (rows["Alat.app"]["opened"], rows["Alat.app"]["dir"]) == (77, False)
    assert got["path"] == "~" and got["complete"] and got["total"] == sum(r["bytes"] for r in got["rows"])


def test_too_much_for_the_time_is_said(home):
    (home / "a").mkdir()
    (home / "a/x").write_text("x")
    assert D.look(home, limit=-1)["complete"] is False


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
def test_a_locked_folder_makes_it_a_minimum(home):
    (home / "kunci").mkdir()
    (home / "kunci").chmod(0)
    try:
        got = D.look(home)
    finally:
        (home / "kunci").chmod(0o700)
    assert got["complete"] is False and got["rows"][0]["complete"] is False


def test_the_small_rest_is_added_up(home, monkeypatch):
    monkeypatch.setattr(D, "ROWS", 2)
    for n in range(5):
        (home / f"f{n}").write_bytes(b"x" * 5000)
    got = D.look(home)
    assert (len(got["rows"]), got["more"]) == (2, 3) and got["more_bytes"] > 0
    assert all("_p" not in r for r in got["rows"])
