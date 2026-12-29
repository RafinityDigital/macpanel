"""File system errors and size readings during `macpanel clean`: they must become an item error / an uncertain size, not a traceback or a 0 that looks certain."""

import json
import os
import types

import pytest
from labcli import clean
from test_clean import mk


@pytest.fixture
def env(tmp_path, monkeypatch):
    h, r = mk(tmp_path)
    monkeypatch.setattr(clean, "running", lambda names: [])
    return h, r, clean.catalog(h, r)


def test_tree_entry_that_cannot_be_removed_is_an_item_error_and_recorded(env, monkeypatch, tmp_path):
    """A Careful folder (bk:*) that can only partly be deleted: the OSError used to escape as a traceback and the history was not recorded."""
    h, r, cat = env

    def boom(p, *a, **k):
        os.unlink(os.path.join(p, "k.db"))  # part of it was already deleted when the error came up
        raise PermissionError(13, "Permission denied", str(p))

    monkeypatch.setattr(clean.shutil, "rmtree", boom)
    hist = tmp_path / "riwayat.jsonl"
    res = clean.run(["bk:migrasi-x-bot"], True, True, cat, history_path=hist)
    assert res["items"] and "Permission denied" in res["items"][0]["error"]
    assert (h / "MacPanel/backup/migrasi-x-bot").is_dir()
    rec = json.loads(hist.read_text().splitlines()[-1])
    assert rec["items"][0]["error"], "a real run that fails must still go into the history"


def test_unreadable_entry_folder_is_an_item_error_not_a_crash(env, monkeypatch):
    """The folder of an entry cannot be listed (macOS permission): an item error, the other entries are still processed."""
    h, r, cat = env
    real = clean.Path.iterdir

    def deny(self):
        if self.name == "go-build":
            raise PermissionError(1, "Operation not permitted", str(self))
        return real(self)

    monkeypatch.setattr(clean.Path, "iterdir", deny)
    res = clean.run(["go-build", "homebrew-cache"], True, False, cat)
    by = {i["id"]: i for i in res["items"]}
    assert "Operation not permitted" in by["go-build"]["error"]
    assert by["homebrew-cache"]["error"] is None and not (h / "Library/Caches/Homebrew/b").exists()


class _Cp:
    def __init__(self, out="", rc=0):
        self.stdout, self.stderr, self.returncode = out, "", rc


@pytest.mark.parametrize("reclaim", ['"?"', '""', "null", '"banyak"'])
def test_unparsable_build_cache_size_is_uncertain_not_a_crash(env, monkeypatch, reclaim):
    """`docker system df` with a number that is not recognized: it used to give bytes=None, and the whole `macpanel clean scan` crashed while sorting."""
    h, r, cat = env
    monkeypatch.setattr(clean, "present", lambda e: True)  # also on a Mac without Docker
    monkeypatch.setattr(clean, "docker_ready", lambda: True)
    monkeypatch.setattr(clean, "sh", lambda cmd, **kw: _Cp('{"Type":"Build Cache","Reclaimable":%s}\n' % reclaim) if cmd[:3] == ["docker", "system", "df"] else _Cp())
    assert clean.docker_build_cache_bytes() == (0, False)
    d = clean.scan(cat)
    row = next(x for x in d["rows"] if x["id"] == "docker-build-all")
    assert row["bytes"] == 0 and row["complete"] is False


def test_failed_docker_listing_is_uncertain_not_zero(env, monkeypatch):
    """`docker image ls` fails (the daemon has just died): the size is unknown, not "0 bytes, certain"."""
    monkeypatch.setattr(clean, "docker_ready", lambda: True)
    monkeypatch.setattr(clean, "sh", lambda cmd, **kw: _Cp("", 1))
    e = next(x for x in clean.catalog() if x["id"] == "docker-prune")
    assert clean.entry_size(e) == (0, False)


def test_failed_docker_inspect_is_uncertain_not_zero(env, monkeypatch):
    monkeypatch.setattr(clean, "docker_ready", lambda: True)
    monkeypatch.setattr(clean, "sh", lambda cmd, **kw: _Cp("sha256:aa\n") if cmd[:3] == ["docker", "image", "ls"] else _Cp("", 1))
    e = next(x for x in clean.catalog() if x["id"] == "docker-prune")
    assert clean.entry_size(e) == (0, False)


def test_log_whose_size_is_unreadable_marks_entry_incomplete(env, monkeypatch, tmp_path):
    h, r, cat = env
    f = h / "Library/Logs/a.log.1"
    f.write_text("x" * 10)
    monkeypatch.setattr(clean, "old_logs", lambda d: [f, h / "Library/Logs/hilang.log.2"])
    e = next(x for x in cat if x["id"] == "logs-rotated")
    assert clean.entry_size(e) == (10, False)


def test_cli_run_reports_fs_error_as_json_and_exit_code(env, monkeypatch, capsys):
    h, r, cat = env
    monkeypatch.setattr(clean, "catalog", lambda *a, **k: cat)
    monkeypatch.setattr(clean.shutil, "rmtree", lambda p, *a, **k: (_ for _ in ()).throw(OSError(66, "Directory not empty")))
    a = types.SimpleNamespace(cact="run", ids=["bk:migrasi-x-bot"], apply=True, confirm_careful=True, confirm_review=False)
    assert clean.clean_cmd(a) == 1
    assert "Directory not empty" in json.loads(capsys.readouterr().out)["items"][0]["error"]
