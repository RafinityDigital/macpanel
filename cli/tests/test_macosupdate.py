"""Reading the updates that macOS found by itself (labcli/macosupdate.py)."""

import plistlib
from datetime import datetime

import pytest
from labcli import macosupdate

AT = datetime(2026, 1, 2, 3, 4, 5)  # plistlib writes and reads this as UTC


@pytest.fixture
def plist(tmp_path, monkeypatch):
    f = tmp_path / "su.plist"
    monkeypatch.setattr(macosupdate, "PLIST", f)
    return lambda **d: f.write_bytes(plistlib.dumps(d))


def row(name, ver):
    return {"Display Name": name, "Display Version": ver, "Identifier": "x"}


def test_lists_what_macos_found_with_the_time_in_utc(plist):
    plist(RecommendedUpdates=[row("macOS 27.3.1", "27.3.1"), row("Command Line Tools for Xcode 27.2", "27.2")], LastSuccessfulDate=AT)
    got = macosupdate.read(have="27.3")
    assert got == {"version": "27.3", "updates": [{"name": "macOS 27.3.1", "version": "27.3.1"}, {"name": "Command Line Tools for Xcode 27.2", "version": "27.2"}], "checked": 1767323045}


@pytest.mark.parametrize("have", ["27.3.1", "27.4", "28.0"])
def test_a_version_that_is_already_installed_is_left_out(plist, have):
    plist(RecommendedUpdates=[row("macOS 27.3.1", "27.3.1")], LastSuccessfulDate=AT)
    assert macosupdate.read(have=have)["updates"] == []


def test_strange_rows_are_dropped_and_the_list_is_short(plist):
    plist(RecommendedUpdates=["x", row("<b>macOS</b>", "27.4"), row("macOS 27.4", "27.4; rm"), row("", "1")] + [row(f"Tool {i}", "1.0") for i in range(20)])
    got = macosupdate.read(have="27.3")
    assert [u["name"] for u in got["updates"]] == [f"Tool {i}" for i in range(macosupdate.MAX)]
    assert got["checked"] == 0


def test_nothing_is_said_when_it_cannot_be_read(plist, tmp_path):
    assert macosupdate.read(have="27.3") is None
    (tmp_path / "su.plist").write_bytes(b"not a plist")
    assert macosupdate.read(have="27.3") is None
    plist(RecommendedUpdates="odd")
    assert macosupdate.read(have="27.3")["updates"] == []
