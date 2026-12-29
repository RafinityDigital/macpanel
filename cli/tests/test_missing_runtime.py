"""A Mac that got the finished build of MacPanel has no Node, pnpm or Go. What needs them has to say where to get them, not only that a program is not found."""

import subprocess

import pytest
from labcli import deploy, worker


@pytest.fixture
def site(tmp_path, monkeypatch):
    (tmp_path / "pnpm-lock.yaml").touch()
    (tmp_path / "package.json").write_text("{}")
    mise = tmp_path / "mise"
    mise.write_text('#!/bin/bash\nshift; while [ "$1" != -- ]; do shift; done; shift\nPATH=/nowhere "$@" 2>/dev/null || exit 1\n')
    mise.chmod(0o755)
    monkeypatch.setattr(deploy, "MISE", str(mise))
    return tmp_path


def test_a_deploy_step_names_what_is_missing(site, monkeypatch, capfd):
    assert not deploy.run_step("node_install", site, None)
    assert "pnpm belum terpasang; pasang di halaman Runtime" in capfd.readouterr().out
    monkeypatch.setattr(deploy, "MISE", str(site / "gone"))
    assert not deploy.run_step("node_build", site, None)
    assert "mise belum terpasang; pasang di halaman Runtime" in capfd.readouterr().out


def test_a_step_that_fails_for_another_reason_does_not_blame_the_runtime(site, monkeypatch, capfd):
    monkeypatch.setattr(deploy, "sh", lambda cmd, **_: subprocess.CompletedProcess(cmd, 0, "/x/pnpm", ""))
    assert not deploy.run_step("node_install", site, None)
    out = capfd.readouterr().out
    assert "belum terpasang" not in out and "gagal (kode 1)" in out


def test_a_worker_for_node_says_where_to_get_it(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(worker.shutil, "which", lambda *_a, **_k: None)
    with pytest.raises(SystemExit):
        worker.missing_program("node")
    assert "node belum terpasang; pasang di halaman Runtime" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        worker.missing_program("phq")
    assert "program tidak ditemukan: phq" in capsys.readouterr().err
