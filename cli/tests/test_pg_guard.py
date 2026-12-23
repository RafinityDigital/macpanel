"""Penjaga postmaster.pid basi: bertindak hanya bila benar-benar basi."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "pg-stale-pid-guard.sh"


def run(data: Path, kick_log: Path):
    env = dict(os.environ, PGDATA=str(data), PG_LABEL="test.pg", KICK=f"/bin/echo kick >> {kick_log};:")
    # KICK dijalankan tanpa shell: pakai pembungkus skrip kecil
    k = data.parent / "kick.sh"
    k.write_text(f'#!/bin/sh\necho "$@" >> {kick_log}\n')
    k.chmod(0o755)
    env["KICK"] = str(k)
    return subprocess.run(["/bin/bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=20)


@pytest.fixture
def d(tmp_path):
    data = tmp_path / "pgdata"
    data.mkdir()
    return data, tmp_path / "kick.log"


def spawn(tag, *extra):
    # proses dengan kata kunci di command line, supaya `ps -o command=` memuatnya
    return subprocess.Popen([sys.executable, "-c", "import time;time.sleep(60)", tag, *extra])


def dead_pid():
    p = subprocess.Popen(["/usr/bin/true"])
    p.wait()
    return p.pid


def test_tanpa_berkas_tidak_melakukan_apa_apa(d):
    data, kick = d
    r = run(data, kick)
    assert r.returncode == 0 and r.stdout == "" and not kick.exists()


def test_pid_mati_dipindah_dan_start_ulang(d):
    data, kick = d
    (data / "postmaster.pid").write_text(f"{dead_pid()}\n{data}\n")
    r = run(data, kick)
    assert r.returncode == 0
    assert not (data / "postmaster.pid").exists()
    assert len(list(data.glob("postmaster.pid.stale.*"))) == 1  # dipindah, bukan dihapus
    assert kick.read_text().strip() == "test.pg"


def test_pid_dipakai_proses_lain_dianggap_basi(d):
    data, kick = d
    other = spawn("bukan-db")
    try:
        (data / "postmaster.pid").write_text(f"{other.pid}\n{data}\n")
        run(data, kick)
        assert not (data / "postmaster.pid").exists() and kick.exists()
    finally:
        other.kill()


def test_pid_postgres_hidup_tidak_disentuh(d):
    data, kick = d
    pg = spawn("postgres")
    try:
        (data / "postmaster.pid").write_text(f"{pg.pid}\n{data}\n")
        run(data, kick)
        assert (data / "postmaster.pid").exists() and not kick.exists()
    finally:
        pg.kill()


def test_postgres_lain_untuk_data_dir_ini_tidak_disentuh(d):
    data, kick = d
    pg = spawn("postgres", "-D", str(data))
    try:
        (data / "postmaster.pid").write_text(f"{dead_pid()}\n{data}\n")
        run(data, kick)
        assert (data / "postmaster.pid").exists() and not kick.exists()
    finally:
        pg.kill()


def test_isi_berkas_rusak_diabaikan(d):
    data, kick = d
    (data / "postmaster.pid").write_text("bukan angka\n")
    run(data, kick)
    assert (data / "postmaster.pid").exists() and not kick.exists()


def test_salinan_lama_dipangkas_jadi_lima(d):
    data, kick = d
    for i in range(8):
        f = data / f"postmaster.pid.stale.2020010{i}-000000"
        f.write_text("x")
        os.utime(f, (1000 + i, 1000 + i))
    (data / "postmaster.pid").write_text(f"{dead_pid()}\n")
    run(data, kick)
    assert len(list(data.glob("postmaster.pid.stale.*"))) == 5


def test_pid_postgres_dengan_path_panjang_tetap_dikenali(d):
    """`ps` di Linux memotong baris menurut COLUMNS; postgres yang hidup tidak boleh dianggap basi karenanya."""
    data, kick = d
    pg = spawn("x" * 300, "postgres")
    try:
        (data / "postmaster.pid").write_text(f"{pg.pid}\n{data}\n")
        run(data, kick)
        assert (data / "postmaster.pid").exists() and not kick.exists()
    finally:
        pg.kill()
